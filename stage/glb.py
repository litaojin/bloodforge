"""Blender-free glTF 2.0 binary interchange for the stage scene IR.

The exchange subset is one scene and one TRS timeline (LINEAR/STEP), triangle
meshes, positions/normals/TEXCOORD_0, basic metallic-roughness materials with
embedded PNG/JPEG base-color images, finite perspective cameras, and punctual
lights. The file is Y-up; the stage is Z-up. Changing the root TRS basis leaves
mesh data and descendants' local coordinates unchanged. UVs stay top-left.

On read, unsupported required extensions, matrix transforms, nonembedded BIN
buffers and unsupported accessor encodings (e.g. sparse) raise ValueError.
Unsupported optional extensions and skippable features (including other scenes
or animations, skins, morph targets, alternate UV sets, orthographic cameras,
URI images, and extra material channels) emit UserWarning and use any supported
core data. Arbitrary extras are not carried through; timing is stored under
scene.extras.bloodforge. Without it, fps is 24 and duration is the final
imported key time, or zero for a static scene. Storage uses float32 for binary
numeric attributes. Materials use BLEND only if the base-color factor's alpha
is below 1; other explicit blending policies cannot be represented.
"""

import json
import math
import struct
import warnings
from pathlib import Path


_IDENTITY = (0, 0, 0, 1)
_SQRT_HALF = math.sqrt(0.5)
_TRANSFORMS = {'translation': (0, 0, 0), 'rotation': _IDENTITY, 'scale': (1, 1, 1)}
_DIMS = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}
_COMPONENTS = {5121: 'B', 5123: 'H', 5125: 'I', 5126: 'f'}
_UV_NORMALIZATION = {5121: 255, 5123: 65535}
_ATTRIBUTES = {'POSITION': ('positions', 'VEC3'), 'NORMAL': ('normals', 'VEC3'), 'TEXCOORD_0': ('uv', 'VEC2')}
_IMAGE_TYPES = ('image/png', 'image/jpeg')
_LIGHT_EXTENSION = 'KHR_lights_punctual'
_LIGHT_TYPES = ('point', 'directional', 'spot')
_CONE_KEYS = {'inner': 'innerConeAngle', 'outer': 'outerConeAngle'}
_CAMERA_KEYS = ('yfov', 'znear', 'zfar')


def _warn(message):
    warnings.warn(message, UserWarning, stacklevel=3)


def _extensions(doc):
    supported = {_LIGHT_EXTENSION}
    required = set(doc.get('extensionsRequired', [])) - supported
    if required:
        raise ValueError(f'Unsupported required glTF extensions: {", ".join(sorted(required))}')
    optional = set(doc.get('extensionsUsed', [])) - supported
    if optional:
        _warn(f'Ignoring optional glTF extensions: {", ".join(sorted(optional))}')


def _warn_features(label, features):
    if features:
        _warn(f'Ignoring unsupported glTF features on {label}: {", ".join(sorted(features))}')


def _axis(path, value, *, to_gltf):
    """Left-multiply a root TRS by a ±90° X rotation; leave scale intact."""
    value = list(value)
    if path == 'translation':
        x, y, z = value
        return [x, z, -y] if to_gltf else [x, -z, y]
    if path == 'rotation':
        x, y, z, w = value
        c = _SQRT_HALF
        s = -c if to_gltf else c
        return [c*x + s*w, c*y - s*z, c*z + s*y, c*w - s*x]
    return value


def _chunk(kind, data, pad):
    data += pad * (-len(data) % 4)
    return struct.pack('<I4s', len(data), kind) + data


def _float32(value):
    try:
        return struct.unpack('<f', struct.pack('<f', value))[0]
    except (OverflowError, struct.error) as exc:
        raise ValueError('GLB animation time is not representable in float32') from exc


def _check_times(times):
    if not times or times[0] < 0 or not all(map(math.isfinite, times)) or any(a >= b for a, b in zip(times, times[1:])):
        raise ValueError('GLB animation key times must be finite, nonnegative and strictly increasing in float32')


def _check_float_rows(rows):
    if any(not math.isfinite(value) for row in rows for value in row):
        raise ValueError('GLB accessor contains non-finite values')


class _Writer:
    def __init__(self):
        self.doc = {'asset': {'version': '2.0', 'generator': 'BloodForge 0.2'}}
        self.data = bytearray()

    def add(self, key, value):
        table = self.doc.setdefault(key, [])
        table.append(value)
        return len(table) - 1

    def view(self, data, target=None):
        self.data.extend(b'\x00' * (-len(self.data) % 4))
        entry = {'buffer': 0, 'byteOffset': len(self.data), 'byteLength': len(data)}
        if target is not None:
            entry['target'] = target
        self.data.extend(data)
        return self.add('bufferViews', entry)

    def accessor(self, rows, kind, *, component=5126, target=None, bounds=False):
        dims = _DIMS[kind]
        packer = struct.Struct('<' + _COMPONENTS[component] * dims)
        if not rows:
            raise ValueError('GLB accessor cannot be empty')
        if component == 5126:
            _check_float_rows(rows)
        data = b''.join(packer.pack(*row) for row in rows)
        entry = {'bufferView': self.view(data, target), 'componentType': component,
                 'count': len(rows), 'type': kind}
        if bounds:
            stored = zip(*packer.iter_unpack(data))
            ranges = [(min(col), max(col)) for col in stored]
            entry['min'], entry['max'] = map(list, zip(*ranges))
        return self.add('accessors', entry)

    def materials(self, scene):
        textures, materials = {}, {}
        for name, texture in scene.get('textures', {}).items():
            mime, data = texture['mime'], texture['data']
            if mime not in _IMAGE_TYPES or not data:
                raise ValueError(f'GLB texture {name!r} requires a nonempty PNG or JPEG')
            image = self.add('images', {'name': name, 'mimeType': mime, 'bufferView': self.view(data)})
            textures[name] = self.add('textures', {'name': name, 'source': image})
        for name, material in scene.get('materials', {}).items():
            color = material['base_color']
            pbr = {'baseColorFactor': color, 'metallicFactor': material['metallic'],
                   'roughnessFactor': material['roughness']}
            if 'texture' in material:
                pbr['baseColorTexture'] = {'index': textures[material['texture']]}
            entry = {'name': name, 'pbrMetallicRoughness': pbr}
            if material.get('double_sided', False):
                entry['doubleSided'] = True
            if color[3] < 1:
                entry['alphaMode'] = 'BLEND'
            materials[name] = self.add('materials', entry)
        return materials

    def mesh(self, node, materials):
        primitives = []
        for primitive in node['mesh']['primitives']:
            attrs = {semantic: self.accessor(primitive[field], kind, target=34962, bounds=semantic == 'POSITION')
                     for semantic, (field, kind) in _ATTRIBUTES.items() if field in primitive}
            indices = [i for triangle in primitive['triangles'] for i in triangle]
            _check_triangles(indices, len(primitive['positions']))
            for field in ('normals', 'uv'):
                if field in primitive and len(primitive[field]) != len(primitive['positions']):
                    raise ValueError(f'GLB mesh {node["name"]!r} has mismatched {field} count')
            component = 5123 if max(indices) < 65535 else 5125
            entry = {'attributes': attrs, 'mode': 4,
                     'indices': self.accessor([(i,) for i in indices], 'SCALAR', component=component, target=34963)}
            if 'material' in primitive:
                entry['material'] = materials[primitive['material']]
            primitives.append(entry)
        if not primitives:
            raise ValueError(f'GLB mesh {node["name"]!r} has no primitives')
        return self.add('meshes', {'name': node['name'], 'primitives': primitives})

    def light(self, name, light):
        kind = light['type']
        if kind not in _LIGHT_TYPES:
            raise ValueError(f'Unsupported GLB light type {kind!r}')
        entry = {'name': name, **{key: light[key] for key in ('type', 'color', 'intensity', 'range') if key in light}}
        if kind == 'spot':
            entry['spot'] = {external: light[internal] for internal, external in _CONE_KEYS.items() if internal in light}
        self.doc.setdefault('extensionsUsed', [_LIGHT_EXTENSION])
        definitions = self.doc.setdefault('extensions', {}).setdefault(_LIGHT_EXTENSION, {}).setdefault('lights', [])
        definitions.append(entry)
        return {'light': len(definitions) - 1}

    def encode(self):
        if self.data:
            self.doc['buffers'] = [{'byteLength': len(self.data)}]
        chunks = _chunk(b'JSON', json.dumps(self.doc, allow_nan=False, separators=(',', ':')).encode(), b' ')
        if self.data:
            chunks += _chunk(b'BIN\x00', bytes(self.data), b'\x00')
        return struct.pack('<4sII', b'glTF', 2, 12 + len(chunks)) + chunks


def write_glb(scene, path):
    """Write a stage scene as a single glTF 2.0 binary file."""
    writer = _Writer()
    materials = writer.materials(scene)
    nodes = scene.get('nodes', [])
    names = {node['name']: i for i, node in enumerate(nodes)}
    if len(names) != len(nodes):
        raise ValueError('GLB export needs unique node names')
    root_ids = [i for i, node in enumerate(nodes) if 'parent' not in node]
    roots = set(root_ids)
    timing = {key: scene[key] for key in ('fps', 'duration') if key in scene}
    writer.doc.update(scene=0, scenes=[{'extras': {'bloodforge': timing}} if timing else {}])
    if root_ids:
        writer.doc['scenes'][0]['nodes'] = root_ids
    children = {}
    for i, node in enumerate(nodes):
        if 'parent' in node:
            children.setdefault(names[node['parent']], []).append(i)
    for i, node in enumerate(nodes):
        entry = {'name': node['name']}
        for key, default in _TRANSFORMS.items():
            value = node.get(key, default)
            entry[key] = _axis(key, value, to_gltf=True) if i in roots else list(value)
        if i in children:
            entry['children'] = children[i]
        if 'mesh' in node:
            entry['mesh'] = writer.mesh(node, materials)
        if 'camera' in node:
            perspective = {key: node['camera'][key] for key in _CAMERA_KEYS}
            entry['camera'] = writer.add('cameras', {'name': node['name'], 'type': 'perspective',
                                                     'perspective': perspective})
        if 'light' in node:
            entry['extensions'] = {_LIGHT_EXTENSION: writer.light(node['name'], node['light'])}
        writer.add('nodes', entry)
    if scene.get('tracks'):
        animation = {'name': 'Timeline', 'samplers': [], 'channels': []}
        for track in scene['tracks']:
            index = names[track['node']]
            target = track['path']
            values = track['values']
            interpolation = track.get('interpolation', 'LINEAR')
            if target not in _TRANSFORMS or interpolation not in ('LINEAR', 'STEP'):
                raise ValueError(f'Unsupported GLB animation path {target!r} or interpolation {interpolation!r}')
            if index in roots:
                values = [_axis(target, val, to_gltf=True) for val in values]
            stored_times = [_float32(t) for t in track['times']]
            _check_times(stored_times)
            if len(stored_times) != len(values):
                raise ValueError('GLB animation input and output counts differ')
            times = writer.accessor([(t,) for t in stored_times], 'SCALAR', bounds=True)
            outputs = writer.accessor(values, 'VEC4' if target == 'rotation' else 'VEC3')
            animation['channels'].append({'sampler': len(animation['samplers']),
                                          'target': {'node': index, 'path': target}})
            animation['samplers'].append({'input': times, 'output': outputs,
                                          'interpolation': interpolation})
        writer.add('animations', animation)
    Path(path).write_bytes(writer.encode())


def _decode(data):
    if len(data) < 20 or struct.unpack_from('<4sII', data) != (b'glTF', 2, len(data)):
        raise ValueError('Invalid GLB 2 header or file length')
    offset = 12
    doc, payload = None, None
    while offset < len(data):
        size, kind = struct.unpack_from('<I4s', data, offset)
        start, end = offset + 8, offset + 8 + size
        if size % 4 or end > len(data):
            raise ValueError('Invalid GLB chunk length')
        if offset == 12 and kind == b'JSON':
            doc = json.loads(data[start:end].decode('utf-8'))
        elif doc is None or kind == b'JSON':
            raise ValueError('GLB must begin with exactly one JSON chunk')
        elif kind == b'BIN\x00':
            if payload is not None:
                raise ValueError('GLB contains multiple BIN chunks')
            payload = memoryview(data)[start:end]
        else:
            _warn(f'Ignoring unknown GLB chunk {kind!r}')
        offset = end
    if not isinstance(doc, dict) or doc.get('asset', {}).get('version') != '2.0':
        raise ValueError('Only glTF 2.0 assets are supported')
    return doc, payload


def _at(sequence, index, label):
    if type(index) is not int or not 0 <= index < len(sequence):
        raise ValueError(f'Invalid glTF {label} index: {index!r}')
    return sequence[index]


def _check_triangles(indices, vertex_count):
    if not indices or len(indices) % 3 or min(indices) < 0 or max(indices) >= vertex_count:
        raise ValueError('GLB triangle indices must be a nonempty multiple of three within the vertex range')


class _Reader:
    def __init__(self, doc, payload):
        self.doc = doc
        buffers = doc.get('buffers', [])
        if buffers:
            if len(buffers) != 1 or 'uri' in buffers[0] or payload is None:
                raise ValueError('GLB requires a single embedded BIN buffer; external buffers are unsupported')
            size = buffers[0]['byteLength']
            if type(size) is not int or size < 1 or not size <= len(payload) <= size + 3:
                raise ValueError('GLB BIN buffer size does not match its declaration')
            self.data = payload[:size]
        else:
            self.data = memoryview(b'')

    def at(self, key, index):
        return _at(self.doc.get(key, []), index, key)

    def view(self, index):
        view = self.at('bufferViews', index)
        start = view.get('byteOffset', 0)
        length = view['byteLength']
        if view['buffer'] != 0 or start < 0 or length <= 0 or start + length > len(self.data):
            raise ValueError(f'Invalid GLB bufferView range at {index}')
        return view, self.data[start:start + length]

    def accessor(self, index, kind, components=(5126,), *, uv=False):
        entry = self.at('accessors', index)
        component = entry['componentType']
        normalization = _UV_NORMALIZATION.get(component) if uv else None
        if entry['type'] != kind or not (component in components or normalization) or (
                entry.get('normalized', False) != (normalization is not None)):
            raise ValueError(f'Unsupported type, component type or normalization in GLB accessor {index}')
        if 'sparse' in entry or 'bufferView' not in entry:
            raise ValueError(f'GLB accessor {index} is sparse or has no bufferView (unsupported)')
        view, data = self.view(entry['bufferView'])
        packer = struct.Struct('<' + _COMPONENTS[component] * _DIMS[kind])
        offset, count = entry.get('byteOffset', 0), entry['count']
        stride = view.get('byteStride', packer.size)
        if offset < 0 or count < 1 or stride < packer.size or offset + (count - 1) * stride + packer.size > len(data):
            raise ValueError(f'GLB accessor {index} exceeds its bufferView or has an invalid layout')
        rows = [list(packer.unpack_from(data, offset + i * stride)) for i in range(count)]
        if component == 5126:
            _check_float_rows(rows)
        if normalization:
            return [[value / normalization for value in row] for row in rows]
        return rows

    def materials(self, result):
        textures = self.doc.get('textures', [])
        texture_names = _named(textures, 'texture')
        for name, texture in zip(texture_names, textures):
            if 'source' not in texture:
                _warn(f'Skipping glTF texture {name!r} without a core image source')
                continue
            image = self.at('images', texture['source'])
            mime = image.get('mimeType')
            if 'bufferView' not in image or mime not in _IMAGE_TYPES:
                _warn(f'Skipping glTF texture {name!r}: only embedded PNG and JPEG bufferViews are supported')
                continue
            if 'sampler' in texture:
                sampler = self.at('samplers', texture['sampler'])
                settings = sampler.keys() & {'magFilter', 'minFilter'}
                settings |= {axis for axis in ('wrapS', 'wrapT') if sampler.get(axis, 10497) != 10497}
                _warn_features(f'texture {name!r} sampler', settings)
            _, data = self.view(image['bufferView'])
            result['textures'][name] = {'mime': mime, 'data': bytes(data)}
        materials = self.doc.get('materials', [])
        names = _named(materials, 'material')
        for name, material in zip(names, materials):
            pbr = material.get('pbrMetallicRoughness', {})
            entry = {'base_color': pbr.get('baseColorFactor', [1, 1, 1, 1]),
                     'metallic': pbr.get('metallicFactor', 1), 'roughness': pbr.get('roughnessFactor', 1)}
            features = material.keys() & {'normalTexture', 'occlusionTexture', 'emissiveTexture'}
            features |= pbr.keys() & {'metallicRoughnessTexture'}
            if material.get('doubleSided', False):
                entry['double_sided'] = True
            if material.get('emissiveFactor', [0, 0, 0]) != [0, 0, 0]:
                features.add('emissiveFactor')
            implied_alpha = 'BLEND' if entry['base_color'][3] < 1 else 'OPAQUE'
            if material.get('alphaMode', 'OPAQUE') != implied_alpha:
                features.add('alphaMode')
            _warn_features(f'material {name!r}', features)
            if 'baseColorTexture' in pbr:
                ref = pbr['baseColorTexture']
                texture = _at(texture_names, ref['index'], 'base color texture')
                if ref.get('texCoord', 0) != 0:
                    _warn(f'Ignoring glTF base color texture on {name!r}: only TEXCOORD_0 is supported')
                elif texture in result['textures']:
                    entry['texture'] = texture
            result['materials'][name] = entry
        return names

    def mesh(self, index, materials):
        mesh = self.at('meshes', index)
        _warn_features(f'mesh {index}', mesh.keys() & {'weights'})
        primitives = []
        for source in mesh['primitives']:
            if source.get('mode', 4) != 4:
                _warn(f'Skipping glTF mesh {index} primitive: only TRIANGLES mode is supported')
                continue
            attrs = source['attributes']
            features = attrs.keys() - _ATTRIBUTES.keys()
            if 'targets' in source:
                features.add('morph targets')
            _warn_features(f'mesh {index} primitive', features)
            if 'POSITION' not in attrs:
                raise ValueError(f'GLB mesh {index} primitive has no POSITION attribute')
            primitive = {field: self.accessor(attrs[semantic], kind, uv=field == 'uv')
                         for semantic, (field, kind) in _ATTRIBUTES.items() if semantic in attrs}
            count = len(primitive['positions'])
            if any(len(rows) != count for rows in primitive.values()):
                raise ValueError(f'GLB mesh {index} primitive has mismatched attribute counts')
            indices = ([row[0] for row in self.accessor(source['indices'], 'SCALAR', (5121, 5123, 5125))]
                       if 'indices' in source else list(range(count)))
            _check_triangles(indices, count)
            primitive['triangles'] = [indices[i:i + 3] for i in range(0, len(indices), 3)]
            if 'material' in source:
                primitive['material'] = _at(materials, source['material'], 'material')
            primitives.append(primitive)
        return {'primitives': primitives} if primitives else None

    def camera(self, index):
        camera = self.at('cameras', index)
        if camera['type'] != 'perspective':
            _warn(f'Skipping glTF camera {index}: only perspective cameras are supported')
            return None
        perspective = camera['perspective']
        if 'zfar' not in perspective:
            _warn(f'Skipping glTF camera {index}: infinite far planes are unsupported')
            return None
        if 'aspectRatio' in perspective:
            _warn(f'Ignoring fixed aspect ratio on glTF camera {index}; the viewport controls aspect ratio')
        return {key: perspective[key] for key in _CAMERA_KEYS}

    def light(self, index):
        lights = self.doc.get('extensions', {}).get(_LIGHT_EXTENSION, {}).get('lights', [])
        light = _at(lights, index, 'light')
        kind = light['type']
        if kind not in _LIGHT_TYPES:
            raise ValueError(f'Unsupported GLB light type {kind!r}')
        entry = {'type': kind, 'color': light.get('color', [1, 1, 1]), 'intensity': light.get('intensity', 1)}
        if 'range' in light:
            entry['range'] = light['range']
        if kind == 'spot':
            spot = light.get('spot', {})
            entry.update({internal: spot[external] for internal, external in _CONE_KEYS.items() if external in spot})
        return entry


def _named(entries, prefix):
    """Map optional and nonunique glTF labels to unique scene identifiers."""
    result, used = [], set()
    for i, entry in enumerate(entries):
        base = entry.get('name') or f'{prefix}_{i}'
        name, suffix = base, 1
        while name in used:
            suffix += 1
            name = f'{base}_{suffix}'
        used.add(name)
        result.append(name)
    return result


def _scene_graph(doc):
    nodes = doc.get('nodes', [])
    scenes = doc.get('scenes', [])
    if not scenes:
        referenced = {idx for node in nodes for idx in node.get('children', [])}
        scene = {'nodes': [i for i in range(len(nodes)) if i not in referenced]}
    else:
        scene = _at(scenes, doc.get('scene', 0), 'scene')
        if len(scenes) > 1:
            _warn('Only the active glTF scene is imported')
    parents = {}
    stack = [(index, None) for index in reversed(scene.get('nodes', []))]
    while stack:
        index, parent = stack.pop()
        node = _at(nodes, index, 'nodes')
        if index in parents:
            raise ValueError(f'GLB node {index} has multiple parents or a hierarchy cycle')
        parents[index] = parent
        stack.extend((child, index) for child in reversed(node.get('children', [])))
    if not scenes and len(parents) != len(nodes):
        raise ValueError('GLB node hierarchy has a cycle')
    return scene, parents


def _restore_timing(scene, result):
    extras = scene.get('extras')
    timing = extras.get('bloodforge') if isinstance(extras, dict) else None
    if not isinstance(timing, dict):
        return
    if 'fps' in timing:
        fps = timing['fps']
        if type(fps) is int and fps > 0:
            result['fps'] = fps
        else:
            _warn('Ignoring invalid BloodForge fps metadata')
    if 'duration' in timing:
        duration = timing['duration']
        if type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0:
            _warn('Ignoring invalid BloodForge duration metadata')
            return
        inferred = result['duration']
        # glTF stores timestamps as float32; restore an endpoint rounded from
        # the JSON duration so the final key still lands on the scene boundary.
        if inferred and math.isclose(inferred, duration, rel_tol=2**-23) and inferred == _float32(duration):
            for track in result['tracks']:
                if track['times'][-1] == inferred:
                    track['times'][-1] = duration
        elif inferred > duration:
            _warn('Ignoring BloodForge duration metadata shorter than the animation')
            return
        result['duration'] = duration


def _read_scene(doc, reader):
    scene, parents = _scene_graph(doc)
    nodes = doc.get('nodes', [])
    names = _named(nodes, 'node')
    result = {'fps': 24, 'duration': 0.0, 'nodes': [], 'tracks': [], 'materials': {}, 'textures': {}}
    materials = reader.materials(result)
    for i, source in enumerate(nodes):
        if i not in parents:
            continue
        node = {'name': names[i]}
        _warn_features(f'node {names[i]!r}', source.keys() & {'skin', 'weights'})
        if 'matrix' in source:
            raise ValueError(f'GLB node {names[i]!r} uses a matrix transform; only TRS is supported')
        parent = parents[i]
        for key, default in _TRANSFORMS.items():
            value = source.get(key, default)
            node[key] = _axis(key, value, to_gltf=False) if parent is None else list(value)
        if parent is not None:
            node['parent'] = names[parent]
        if 'mesh' in source:
            mesh = reader.mesh(source['mesh'], materials)
            if mesh is not None:
                node['mesh'] = mesh
        if 'camera' in source:
            camera = reader.camera(source['camera'])
            if camera is not None:
                node['camera'] = camera
        extension = source.get('extensions', {}).get(_LIGHT_EXTENSION)
        if extension is not None:
            node['light'] = reader.light(extension['light'])
        result['nodes'].append(node)
    animations = doc.get('animations', [])
    if len(animations) > 1:
        _warn('Only the first glTF animation is imported')
    if animations:
        animation = animations[0]
        for channel in animation['channels']:
            target = channel['target']
            i, key = target.get('node'), target.get('path')
            if i not in parents or key not in _TRANSFORMS:
                _warn(f'Ignoring glTF animation channel targeting node {i!r}, path {key!r}')
                continue
            sampler = _at(animation['samplers'], channel['sampler'], 'animation sampler')
            interpolation = sampler.get('interpolation', 'LINEAR')
            if interpolation not in ('LINEAR', 'STEP'):
                _warn(f'Ignoring glTF animation channel with {interpolation!r} interpolation')
                continue
            times = [row[0] for row in reader.accessor(sampler['input'], 'SCALAR')]
            _check_times(times)
            values = reader.accessor(sampler['output'], 'VEC4' if key == 'rotation' else 'VEC3')
            if len(times) != len(values):
                raise ValueError('GLB animation input and output counts differ')
            if parents[i] is None:
                values = [_axis(key, value, to_gltf=False) for value in values]
            result['tracks'].append({'node': names[i], 'path': key, 'times': times, 'values': values,
                                     'interpolation': interpolation})
            result['duration'] = max(result['duration'], times[-1])
    _restore_timing(scene, result)
    return result


def read_glb(path):
    """Read the active scene of a glTF 2.0 binary file into the stage IR."""
    data = Path(path).read_bytes()
    try:
        doc, payload = _decode(data)
        _extensions(doc)
        return _read_scene(doc, _Reader(doc, payload))
    except (AttributeError, KeyError, TypeError, struct.error) as exc:
        raise ValueError(f'Malformed GLB: {exc}') from exc
