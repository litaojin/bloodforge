"""Scene project reader and deterministic transform evaluation (Z-up, metres)."""
import bisect
import copy
import json
import math
from pathlib import Path

from bloodforge import evaluate, validate


VECTOR_SIZES = {'translation': 3, 'rotation': 4, 'scale': 3}
DEFAULTS = {'translation': [0, 0, 0], 'rotation': [0, 0, 0, 1], 'scale': [1, 1, 1]}


def normalize(vector):
    n = math.hypot(*vector)
    if not n or not math.isfinite(n):
        raise ValueError('cannot normalize a zero or non-finite vector')
    return [v / n for v in vector]


def cross(a, b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def look_at(position, target):
    z = normalize([a - b for a, b in zip(position, target)])
    x = normalize(cross([0, 0, 1] if abs(z[2]) < 0.999999 else [0, 1, 0], z))
    y = cross(z, x)
    m = list(zip(x, y, z))
    trace = sum(m[i][i] for i in range(3))
    if trace > 0:
        s = math.sqrt(trace + 1) * 2
        return normalize([(m[2][1]-m[1][2])/s, (m[0][2]-m[2][0])/s, (m[1][0]-m[0][1])/s, s/4])
    i = max(range(3), key=lambda a: m[a][a])
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(1 + m[i][i] - m[j][j] - m[k][k]) * 2
    q = [0., 0., 0., (m[k][j] - m[j][k])/s]
    q[i], q[j], q[k] = s/4, (m[j][i]+m[i][j])/s, (m[k][i]+m[i][k])/s
    return normalize(q)


def sample_track(track, time):
    times, values = track['times'], track['values']
    i = bisect.bisect_right(times, time) - 1
    if i < 0:
        return values[0]
    if i == len(times) - 1 or track.get('interpolation', 'LINEAR') == 'STEP':
        return values[i]
    a, b = values[i:i+2]
    w = (time - times[i]) / (times[i+1] - times[i])
    if track['path'] != 'rotation':
        return [(1-w)*x + w*y for x, y in zip(a, b)]
    a, b = normalize(a), normalize(b)
    dot = sum(x*y for x, y in zip(a, b))
    if dot < 0:
        dot, b = -dot, [-x for x in b]
    if dot > 0.9995:
        return normalize([(1-w)*x + w*y for x, y in zip(a, b)])
    angle = math.acos(dot)
    left, right = math.sin((1-w)*angle)/math.sin(angle), math.sin(w*angle)/math.sin(angle)
    return normalize([left*x + right*y for x, y in zip(a, b)])


def local_matrix(translation, rotation, scale):
    x, y, z, w = normalize(rotation)
    r = [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
         [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
         [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]
    return [[r[i][j]*scale[j] for j in range(3)] + [translation[i]] for i in range(3)] + [[0., 0., 0., 1.]]


def world_matrices(scene, time):
    nodes = {node['name']: node for node in scene['nodes']}
    animated = {(t['node'], t['path']): sample_track(t, time) for t in scene.get('tracks', [])}
    active, matrices = set(), {}

    def visit(name):
        if name in matrices:
            return matrices[name]
        if name in active:
            raise ValueError(f'parent cycle at {name}')
        if name not in nodes:
            raise ValueError(f'unknown parent {name}')
        active.add(name)
        node = nodes[name]
        matrix = local_matrix(*(animated.get((name, key), node.get(key, DEFAULTS[key])) for key in DEFAULTS))
        if 'parent' in node:
            parent = visit(node['parent'])
            matrix = [[sum(parent[i][k] * matrix[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
        matrices[name] = matrix
        active.remove(name)
        return matrix

    for name in nodes:
        visit(name)
    return matrices


def numeric(x):
    return type(x) in (int, float) and math.isfinite(x)


def vector(values, n, label):
    if not isinstance(values, list) or len(values) != n or not all(numeric(v) for v in values):
        raise ValueError(f'{label}: expected {n} finite numbers')
    return values


def safe_asset(base, name):
    asset = (base / name).resolve(strict=True)
    if not asset.is_relative_to(base) or not asset.is_file():
        raise ValueError(f'asset must be a file within the project directory: {name}')
    return asset


def check_fields(row, fields, label):
    unknown = row.keys() - fields
    if unknown:
        raise ValueError(f'{label}: unknown fields: {", ".join(sorted(unknown))}')


def check_project_scene(scene):
    duration, fps = scene['duration'], scene['fps']
    if not numeric(duration) or not 0 < duration <= 120 or type(fps) is not int or not 1 <= fps <= 60:
        raise ValueError('duration must be 0–120 seconds (exclusive at zero) and fps an integer from 1 to 60')
    names = [node['name'] for node in scene['nodes']]
    if any(not isinstance(n, str) or not n for n in names) or len(set(names)) != len(names):
        raise ValueError('node names must be nonempty and unique')
    for node in scene['nodes']:
        name = node['name']
        for path, size in VECTOR_SIZES.items():
            if path in node:
                vector(node[path], size, f'{name}.{path}')
        if 'rotation' in node:
            node['rotation'] = normalize(node['rotation'])
        if 'scale' in node and min(node['scale']) <= 0:
            raise ValueError(f'{name}: scale must be positive')
        if 'camera' in node:
            c = node['camera']
            vector([c['yfov'], c['znear'], c['zfar']], 3, name)
            if not (0 < c['yfov'] < math.pi and 0 < c['znear'] < c['zfar']):
                raise ValueError(f'{name}: invalid camera parameters')
        if 'light' in node:
            l = node['light']
            if l['type'] not in ('point', 'spot', 'directional') or not numeric(l['intensity']) or l['intensity'] < 0:
                raise ValueError(f'{name}: invalid light type or intensity')
            if any(v < 0 or v > 1 for v in vector(l['color'], 3, name)):
                raise ValueError(f'{name}: light color must be in [0,1]')
            if 'range' in l and (not numeric(l['range']) or l['range'] <= 0 or l['type'] == 'directional'):
                raise ValueError(f'{name}: invalid light range')
            if l['type'] == 'spot' and not 0 <= l.get('inner', 0) < l.get('outer', math.pi / 4) <= math.pi / 2:
                raise ValueError(f'{name}: invalid spot light angles')
    seen = set()
    for track in scene['tracks']:
        name, path = track['node'], track['path']
        key = (name, path)
        if name not in names or path not in VECTOR_SIZES or key in seen:
            raise ValueError(f'invalid or duplicate track: {name}.{path}')
        seen.add(key)
        times, values = track['times'], track['values']
        if not times or not all(numeric(t) and 0 <= t <= duration for t in times) or any(a >= b for a, b in zip(times, times[1:])) or len(times) != len(values):
            raise ValueError(f'{name}.{path}: key times must strictly increase within the duration')
        if track.get('interpolation', 'LINEAR') not in ('LINEAR', 'STEP'):
            raise ValueError(f'{name}.{path}: interpolation must be LINEAR or STEP')
        for value in values:
            vector(value, VECTOR_SIZES[path], f'{name}.{path}')
            if path == 'scale' and min(value) <= 0:
                raise ValueError(f'{name}: scale keys must be positive')
        if path == 'rotation':
            track['values'] = [normalize(v) for v in values]
    world_matrices(scene, 0)


def load_project(path, core):
    base = path.resolve().parent
    with path.open(encoding='utf-8') as stream:
        doc = json.load(stream)
    check_fields(doc, {'version', 'geometry', 'fps', 'duration', 'nodes', 'materials', 'textures', 'tracks'}, 'project')
    if doc.get('version') != 1:
        raise ValueError('expected project version 1')
    scene = {'fps': doc.get('fps', 24), 'duration': doc.get('duration', 3), 'nodes': [], 'materials': {}, 'textures': {}, 'tracks': copy.deepcopy(doc.get('tracks', []))}
    for name, rel in doc.get('textures', {}).items():
        asset = safe_asset(base, rel)
        mime = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg'}.get(asset.suffix.lower())
        if not mime or asset.stat().st_size > 32 * 1024 * 1024:
            raise ValueError(f'{name}: supported textures are PNG/JPEG up to 32 MiB')
        scene['textures'][name] = {'mime': mime, 'data': asset.read_bytes()}
    for name, row in doc.get('materials', {}).items():
        check_fields(row, {'base_color', 'metallic', 'roughness', 'texture'}, f'material {name}')
        mat = {'base_color': [1,1,1,1], 'metallic': 0., 'roughness': 0.7, **row}
        if not all(numeric(x) and 0 <= x <= 1 for x in [*vector(mat['base_color'], 4, name), mat['metallic'], mat['roughness']]):
            raise ValueError(f'{name}: material values must be in [0,1]')
        if 'texture' in mat and mat['texture'] not in scene['textures']:
            raise ValueError(f'{name}: unknown texture {mat["texture"]}')
        scene['materials'][name] = mat
    by_name = {}
    if 'geometry' in doc:
        geometry = safe_asset(base, doc['geometry'])
        if geometry.suffix != '.bf':
            raise ValueError('geometry must reference a .bf script')
        by_name = {row['name']: row for row in validate(evaluate(geometry, core))['objects']}
    specs = list(doc.get('nodes', []))
    supplied = {row['name'] for row in specs}
    specs.extend({'name': name} for name in by_name if name not in supplied)
    for spec in specs:
        node = copy.deepcopy(spec)
        name = node['name']
        check_fields(node, {'name','translation','rotation','scale','parent','look_at','camera','light','uv_axes','material'}, f'node {name}')
        if 'look_at' in node:
            if 'rotation' in node:
                raise ValueError(f'{name}: look_at and rotation are mutually exclusive')
            node['rotation'] = look_at(vector(node.get('translation', [0,0,0]), 3, name), vector(node.pop('look_at'), 3, name))
        if 'camera' in node:
            check_fields(node['camera'], {'yfov_degrees','znear','zfar'}, f'camera {name}')
            cam = node['camera']
            node['camera'] = {'yfov': math.radians(cam.get('yfov_degrees', 48)), 'znear': cam.get('znear', .05), 'zfar': cam.get('zfar', 100.)}
        if 'light' in node:
            check_fields(node['light'], {'type','color','intensity','range','inner','outer'}, f'light {name}')
            node['light'] = {'color': [1,1,1], 'intensity': 1., **node['light']}
        axes, material = node.pop('uv_axes', None), node.pop('material', None)
        if name in by_name:
            obj = by_name[name]
            if material is None:
                material = '@' + name
                if material in scene['materials']:
                    raise ValueError(f'{name}: reserved implicit material name {material}')
                scene['materials'][material] = {'base_color': [*obj['color'], 1.], 'metallic': 0., 'roughness': 0.7}
            if material not in scene['materials']:
                raise ValueError(f'{name}: unknown material {material}')
            primitive = {'positions': obj['vertices'], 'triangles': obj['faces'], 'material': material}
            if axes not in (None, 'xy', 'xz', 'yz'):
                raise ValueError(f'{name}: uv_axes must be xy, xz or yz')
            if axes is not None:
                x, y = ['xyz'.index(axis) for axis in axes]
                min_x, max_x = min(p[x] for p in obj['vertices']), max(p[x] for p in obj['vertices'])
                min_y, max_y = min(p[y] for p in obj['vertices']), max(p[y] for p in obj['vertices'])
                if max_x == min_x or max_y == min_y:
                    raise ValueError(f'{name}: degenerate UV projection')
                primitive['uv'] = [[(p[x] - min_x)/(max_x - min_x), (max_y - p[y])/(max_y - min_y)] for p in obj['vertices']]
            if 'texture' in scene['materials'][material] and 'uv' not in primitive:
                raise ValueError(f'{name}: textured material needs uv_axes')
            node['mesh'] = {'primitives': [primitive]}
        elif material is not None or axes is not None:
            raise ValueError(f'{name}: cannot assign material/UV without a mesh')
        scene['nodes'].append(node)
    check_project_scene(scene)
    return scene
