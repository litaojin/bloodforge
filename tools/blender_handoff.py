#!/usr/bin/env python3
"""Explicit BloodForge project → editable Blender layout (not a native CLI backend)."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

MAX_SOURCE = 512 * 1024
MAX_GLB = 16 * 1024 * 1024
MAX_FRAMES = 600
MAX_NODES = 256
MAX_NODE_FRAMES = 65_536
MAX_TRIANGLES = 150_000
MAX_BLEND = 64 * 1024 * 1024


class Refusal(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Refusal(message)


def fields(row, allowed, context):
    require(isinstance(row, dict), f'{context}: expected an object')
    unknown = row.keys() - set(allowed.split())
    require(not unknown, f'unsupported {context} field(s): {", ".join(sorted(unknown))}')


def unique_fields(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), 'duplicate JSON key')
    return result


def reject_constant(value):
    raise Refusal(f'non-finite JSON number: {value}')


def decode(data):
    return json.loads(data, object_pairs_hook=unique_fields, parse_constant=reject_constant)


def read_bounded(path, limit):
    require(path.is_file(), f'expected regular file: {str(path)!r}')
    with path.open('rb') as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, f'file size limit exceeded: {path.name!r}')
    return data


def finite(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def label(value):
    return isinstance(value, str) and 0 < len(value.encode('utf-8')) <= 63 and value.isprintable()


def rows(project, key, limit):
    result = project.get(key, [])
    require(isinstance(result, list) and len(result) <= limit, f'{key}: expected array of at most {limit} entries')
    return result


def project_profile(project):
    fields(project, 'version geometry axis_up unit fps duration nodes materials tracks shots events', 'project')
    require(type(project.get('version')) is int and project['version'] == 1 and
            project.get('axis_up', 'Z') == 'Z' and project.get('unit', 'm') == 'm',
            'expected a version-1 Z-up metre project')
    fps, duration = project.get('fps'), project.get('duration')
    require(type(fps) is int and 1 <= fps <= 60, 'expected an explicit integer fps in 1..60')
    require(finite(duration, 0, 120), 'duration or frame limit exceeded')
    scaled = duration * fps
    count = round(scaled)
    require(abs(scaled - count) <= 1e-9 and 1 <= count <= MAX_FRAMES,
            f'duration must land on an integer frame within the {MAX_FRAMES}-frame limit')
    nodes = {}
    cameras = set()
    for row in rows(project, 'nodes', MAX_NODES):
        fields(row, 'name parent translation rotation scale look_at camera material', 'node')
        name = row.get('name')
        require(label(name) and name not in nodes, 'invalid, long or duplicate node name')
        if 'camera' in row:
            fields(row['camera'], 'yfov_degrees znear zfar', 'camera')
            cameras.add(name)
        require('look_at' not in row or name in cameras, f'{name!r}: look_at requires a camera')
        nodes[name] = row
    require(len(nodes) * count <= MAX_NODE_FRAMES, f'node-frame limit {MAX_NODE_FRAMES} exceeded')
    for name, row in nodes.items():
        if 'parent' in row:
            require(label(row['parent']) and row['parent'] in nodes, f'{name!r}: unknown parent')
    materials = project.get('materials', {})
    require(isinstance(materials, dict) and len(materials) <= MAX_NODES, 'invalid material table')
    for name, row in materials.items():
        require(label(name), 'invalid material name')
        fields(row, 'base_color metallic roughness', 'material')
        rgba = row.get('base_color', [1, 1, 1, 1])
        require(isinstance(rgba, list) and len(rgba) == 4 and rgba[3] == 1 and
                all(finite(v, 0, 1) for v in rgba) and finite(row.get('metallic', 0), 0, 1) and
                finite(row.get('roughness', .7), 0, 1), f'{name!r}: unsupported material; expected opaque PBR factors')
    keys = 0
    for row in rows(project, 'tracks', 3 * MAX_NODES):
        fields(row, 'node path times frames values interpolation', 'track')
        require(label(row.get('node')) and row['node'] in nodes and
                row.get('path') in ('translation', 'rotation', 'scale', 'look_at'),
                'unsupported track: expected node translation, rotation, scale or camera look_at')
        keys += len(rows(row, 'values', 8192))
        require(keys <= 8192, 'track key limit exceeded')
    markers = set()
    winners = []
    for row in rows(project, 'shots', count):
        fields(row, 'id camera start end', 'shot')
        ident, camera, start, end = (row.get(k) for k in ('id', 'camera', 'start', 'end'))
        require(label(ident) and ident not in markers and label(camera) and camera in cameras,
                'shot requires a unique ID and a mapped perspective camera')
        require(type(start) is int and type(end) is int and start == len(winners) and start < end <= count,
                'shots must cover the project with contiguous integer frame ranges')
        markers.add(ident)
        winners.extend([(ident, camera)] * (end - start))
    require(len(winners) == count, 'shots must cover the project with contiguous integer frame ranges')
    for row in rows(project, 'events', MAX_NODES):
        fields(row, 'id frame', 'event')
        ident, frame = row.get('id'), row.get('frame')
        require(label(ident) and ident not in markers and type(frame) is int and 0 <= frame < count,
                'event needs a unique marker ID and a frame inside the handoff')
        markers.add(ident)
    return nodes, winners


def geometry_profile(source, project, nodes):
    name = project.get('geometry')
    require(isinstance(name, str) and name and '\\' not in name and ':' not in name,
            'expected a relative geometry path with / separators')
    relative = Path(name)
    require(not relative.is_absolute() and '..' not in relative.parts and relative.suffix == '.bf',
            'expected a relative geometry .bf path within the project directory')
    geometry = (source.parent / relative).resolve(strict=True)
    require(geometry.is_relative_to(source.parent), 'relative geometry escapes the project directory')
    raw = read_bounded(geometry, MAX_SOURCE)
    mesh_names, triangles = set(), 0
    commands = [line.split('#', 1)[0].split() for line in raw.decode('utf-8').splitlines()]
    require(len(commands) <= 1024, 'geometry line limit exceeded')
    for words in filter(None, commands):
        op = words[0]
        require(op in ('box', 'cylinder', 'sphere', 'scale', 'rotate') and len(words) == 5,
                f'unsupported geometry command or arity: {op!r}')
        name = words[1]
        require(name in nodes, f'geometry {name!r} has no mapped project node')
        if op in ('box', 'cylinder', 'sphere'):
            require(name not in mesh_names and 'camera' not in nodes[name], f'unmapped mesh or camera collision: {name!r}')
            mesh_names.add(name)
            triangles += 12 if op == 'box' else (4 * int(words[4]) if op == 'cylinder'
                                                 else 2 * int(words[3]) * int(words[4]))
        else:
            require(name in mesh_names, f'geometry transform precedes mesh {name!r}')
        values = [float(v) for v in words[2:]]
        require(all(finite(v, -1e5, 1e5) for v in values), f'geometry numeric limit: {name!r}')
        if op == 'cylinder':
            require(3 <= values[2] <= 64, 'cylinder side limit: 3..64')
        if op == 'sphere':
            require(3 <= values[1] <= 64 and 2 <= values[2] <= 64, 'sphere side/ring limits: 3..64 / 2..64')
        require(triangles <= MAX_TRIANGLES, 'geometry triangle limit exceeded')
    require(mesh_names, 'expected at least one mapped mesh')
    for name, node in nodes.items():
        if 'material' in node:
            require(name in mesh_names, f'{name!r}: material assigned to non-mesh node')
    return relative, geometry, raw, mesh_names


def invoke(executable, args, cwd, seconds):
    result = subprocess.run([str(executable), *map(str, args)], cwd=cwd,
                            capture_output=True, timeout=seconds, check=False)
    if result.returncode:
        diagnostic = (result.stderr or result.stdout).decode('utf-8', errors='replace').strip()
        raise Refusal(f'{executable.name} {args[0]} failed ({result.returncode}): {diagnostic[-3000:]}')
    return result.stdout


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('blender', 'bloodforge', 'input', 'output'):
        parser.add_argument(f'--{arg}', required=True, type=Path)
    parser.add_argument('--width', type=int, default=1920)
    parser.add_argument('--height', type=int, default=1080)
    args = parser.parse_args()
    require(4 <= args.width <= 4096 and 4 <= args.height <= 4096 and args.width * args.height <= 8_388_608,
            'resolution limit 4..4096 on each axis and 8,388,608 pixels total')
    # Do not resolve the executable itself: launch symlinks such as /snap/bin/blender by their supplied names.
    blender, binary = args.blender.absolute(), args.bloodforge.absolute()
    for path in (blender, binary):
        require(path.is_file() and os.access(path, os.X_OK), f'expected explicit executable file: {str(path)!r}')
    source = args.input.absolute()
    source = source.parent.resolve(strict=True) / source.name
    require(source.name.endswith('.bfs.json') and not source.is_symlink(), 'input must be a regular .bfs.json project, not a symlink')
    dest = args.output.parent.resolve(strict=True) / args.output.name
    require(dest.suffix == '.blend', 'output must end in .blend')
    require(not os.path.lexists(dest), f'output already exists: {str(dest)!r}')
    original = read_bounded(source, MAX_SOURCE)
    project = decode(original)
    nodes, winners = project_profile(project)
    relative, geometry, geometry_raw, meshes = geometry_profile(source, project, nodes)
    with tempfile.TemporaryDirectory(prefix='.bf-blender-', dir=dest.parent) as tmp:
        temp = Path(tmp)
        stage = temp / 'stage'
        staged_mesh = stage / relative
        staged_mesh.parent.mkdir(parents=True)
        staged_mesh.write_bytes(geometry_raw)
        # Reuse the basename too: an unrelated staging name could be an asset directory.
        static = stage / source.name
        static.write_text(json.dumps({k: v for k, v in project.items() if k not in ('tracks', 'shots', 'events')}),
                          encoding='utf-8')
        glb = temp / 'geometry.glb'
        invoke(binary, ['stage', 'export', static, '-o', glb], temp, 30)
        require(glb.is_file() and 0 < glb.stat().st_size <= MAX_GLB, 'static GLB size limit or empty bridge')
        deadline = time.monotonic() + 120
        samples = []
        for index, (shot, camera) in enumerate(winners):
            remaining = deadline - time.monotonic()
            require(remaining > 0, 'native frame sampling deadline exceeded')
            result = decode(invoke(binary, ['stage', 'inspect', source, '--frame', index], temp, min(10, remaining)))
            require(result.get('frame') == index and result.get('axis_up') == 'Z' and result.get('unit') == 'm' and
                    result.get('fps') == project['fps'] and result.get('active_camera') == camera and
                    result.get('active_shot') == shot and result.get('meshes') == len(meshes) and
                    result.get('world_transforms', {}).keys() == nodes.keys(),
                    f'frame {index}: incompatible native inspect report (requires stage inspect --frame)')
            samples.append(result['world_transforms'])
        manifest = temp / 'job.json'
        manifest.write_text(json.dumps({'project': project, 'samples': samples, 'meshes': sorted(meshes),
                                         'resolution': [args.width, args.height], 'source': source.name,
                                         'project_hash': hashlib.sha256(original).hexdigest(),
                                         'geometry_hash': hashlib.sha256(geometry_raw).hexdigest()}), encoding='utf-8')
        invoke(blender, ['--background', '--factory-startup', '--disable-autoexec', '--threads', 4,
                         '--python-exit-code', 71, '--python', Path(__file__).resolve(),
                         '--', '--build-worker', manifest], temp, 120)
        staged = temp / 'handoff.blend'
        require(staged.is_file() and 0 < staged.stat().st_size <= MAX_BLEND, 'Blender produced no bounded .blend')
        require(read_bounded(source, MAX_SOURCE) == original and (source.parent / relative).resolve() == geometry and
                read_bounded(geometry, MAX_SOURCE) == geometry_raw, 'source project or geometry changed during handoff')
        # Publish only after save, without replacement even if a file/symlink appeared during conversion.
        try:
            os.link(staged, dest)
        except FileExistsError as exc:
            raise Refusal(f'output already exists: {str(dest)!r}') from exc
    print(f'Saved {len(nodes)} objects, {len(meshes)} meshes, {len(winners)} frames to {dest}')


def glb_document(path):
    raw = read_bounded(path, MAX_GLB)
    magic, version, total, size, kind = struct.unpack_from('<4sIII4s', raw)
    require((magic, version, total, kind) == (b'glTF', 2, len(raw), b'JSON') and 20 + size <= len(raw),
            'unexpected static GLB header')
    data = decode(raw[20:20 + size])
    fields(data, 'asset scene scenes materials meshes nodes cameras buffers bufferViews accessors', 'GLB')
    require(data['asset'].get('generator') == 'BloodForge', 'expected the BloodForge static GLB layout')
    for buffer in data['buffers']:
        fields(buffer, 'byteLength', 'GLB buffer')
    return data


def build(manifest):
    import bpy
    from mathutils import Matrix

    require(bpy.app.version[:2] == (5, 3), 'this authoring companion is verified for Blender 5.3.x')
    job = decode(manifest.read_bytes())
    project, samples = job['project'], job['samples']
    nodes = {n['name']: n for n in project['nodes']}
    glb = manifest.with_name('geometry.glb')
    bridge = glb_document(glb)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    require(bpy.ops.import_scene.gltf(filepath=str(glb), import_pack_images=True) == {'FINISHED'}, 'static GLB import failed')
    scene = bpy.context.scene
    objects = {obj.name: obj for obj in scene.objects}
    require(objects.keys() == nodes.keys(), 'static GLB import did not map all named nodes one-to-one')
    meshes = set(job['meshes'])
    bridge_nodes = {n['name']: n for n in bridge['nodes']}
    unrotate = Matrix.Rotation(-math.pi / 2, 4, 'X')
    fixed_meshes = set()
    for name, obj in objects.items():
        node = nodes[name]
        require((obj.parent.name if obj.parent else None) == node.get('parent'), f'{name!r}: hierarchy did not map')
        expected_type = 'CAMERA' if 'camera' in node else 'MESH' if name in meshes else 'EMPTY'
        require(obj.type == expected_type, f'{name!r}: expected Blender {expected_type}, got {obj.type}')
        obj.matrix_parent_inverse.identity()
        obj.rotation_mode = 'QUATERNION'
        if obj.type == 'MESH':
            mesh = obj.data
            # Stage writes source-local Z-up vertices beneath compensating GLB roots. The glTF importer
            # rotates mesh data separately. Undo that before replacing the imported node transforms.
            if mesh not in fixed_meshes:
                mesh.transform(unrotate)
                fixed_meshes.add(mesh)
            prim, = bridge['meshes'][bridge_nodes[name]['mesh']]['primitives']
            accessor = bridge['accessors'][prim['attributes']['POSITION']]
            require(len(mesh.polygons) * 3 == bridge['accessors'][prim['indices']]['count'],
                    f'{name!r}: unexpected GLB topology')
            for axis in range(3):
                low = min(v.co[axis] for v in mesh.vertices)
                high = max(v.co[axis] for v in mesh.vertices)
                require(all(math.isclose(a, b, abs_tol=1e-5, rel_tol=1e-6) for a, b in
                            ((low, accessor['min'][axis]), (high, accessor['max'][axis]))),
                        f'{name!r}: GLB mesh-local basis mismatch')
            material = node.get('material')
            if material is not None:
                require(len(mesh.materials) == 1 and mesh.materials[0].name == material,
                        f'{name!r}: material assignment did not map')
        elif obj.type == 'CAMERA':
            camera = bridge['cameras'][bridge_nodes[name]['camera']]['perspective']
            data = obj.data
            data.sensor_fit = 'VERTICAL'
            data.lens = data.sensor_height / (2 * math.tan(camera['yfov'] / 2))
            data.clip_start, data.clip_end = camera['znear'], camera['zfar']
            require(all(math.isclose(a, b, abs_tol=1e-7, rel_tol=1e-6) for a, b in
                        ((data.angle_y, camera['yfov']), (data.clip_start, camera['znear']),
                         (data.clip_end, camera['zfar']))), f'{name!r}: camera optics outside Blender limits')
    require(not bpy.data.libraries and not [i for i in bpy.data.images if i.source == 'FILE'],
            'unexpected external assets in static bridge')
    # glTF import need not instantiate unreferenced materials. Keep authored retake swatches,
    # and explicitly map the limited PBR factors to both editable nodes and Workbench settings.
    for name, row in project.get('materials', {}).items():
        material = bpy.data.materials.get(name)
        if material is None:
            material = bpy.data.materials.new(name)
        require(material.name == name, f'{name!r}: material name did not map')
        material.use_fake_user = material.users == 0
        shader, = [n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED']
        material.diffuse_color = shader.inputs['Base Color'].default_value = row.get('base_color', [1, 1, 1, 1])
        material.metallic = shader.inputs['Metallic'].default_value = row.get('metallic', 0)
        material.roughness = shader.inputs['Roughness'].default_value = row.get('roughness', .7)
    moving = {track['node'] for track in project.get('tracks', [])}
    # Set exactly the transform channels; subframes interpolate the baked frame poses, not source curves.
    bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
    previous = {}
    stasis = {}
    for frame, sample in enumerate(samples, start=1):
        world = {k: Matrix(v + [[0, 0, 0, 1]]) for k, v in sample.items()}
        for name, obj in objects.items():
            matrix = world[name]
            require(all(math.isfinite(x) and abs(x) <= 1e6 for row in matrix for x in row),
                    f'{name!r}: unrepresentable transform at frame {frame - 1}')
            local = world[obj.parent.name].inverted() @ matrix if obj.parent else matrix
            loc, rot, scale = local.decompose()
            rebuilt = Matrix.LocRotScale(loc, rot, scale)
            require(min(abs(x) for x in scale) >= 1e-6 and matrices_close(local, rebuilt),
                    f'{name!r}: singular or non-TRS local pose at frame {frame - 1}')
            if obj.type == 'CAMERA':
                camera_pose = Matrix.LocRotScale(matrix.to_translation(), matrix.to_quaternion(), (1, 1, 1))
                require(matrices_close(matrix, camera_pose), f'{name!r}: camera must have a rigid world pose')
            if name not in moving:
                if frame == 1:
                    stasis[name] = local
                else:
                    require(matrices_close(stasis[name], local), f'{name!r}: unmapped animated local pose')
                    continue
            if name in previous:
                rot.make_compatible(previous[name])
            obj.location, obj.rotation_quaternion, obj.scale = loc, rot, scale
            if name in moving:
                previous[name] = rot.copy()
                for prop in ('location', 'rotation_quaternion', 'scale'):
                    require(obj.keyframe_insert(data_path=prop, frame=frame, group='BloodForge frame samples'),
                            f'{name!r}: key insertion failed')
    scene.name = 'BloodForge handoff'
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = 1.0
    scene.render.fps, scene.render.fps_base = project['fps'], 1.0
    scene.frame_start, scene.frame_end = 1, len(samples)
    scene.render.resolution_x, scene.render.resolution_y = job['resolution']
    scene.render.resolution_percentage = 100
    scene.render.engine = 'BLENDER_WORKBENCH'
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = '//'
    shading = scene.display.shading
    shading.light, shading.color_type = 'STUDIO', 'MATERIAL'
    shading.show_shadows = shading.show_cavity = shading.show_specular_highlight = False
    scene.view_settings.view_transform = 'Standard'
    scene['BloodForge project'] = job['source']
    scene['BloodForge geometry'] = project['geometry']
    scene['BloodForge project SHA-256'] = job['project_hash']
    scene['BloodForge geometry SHA-256'] = job['geometry_hash']
    scene['BloodForge timeline'] = 'Blender frame = BloodForge frame + 1; integer-frame TRS bake'
    for shot in project['shots']:
        scene.timeline_markers.new(shot['id'], frame=shot['start'] + 1).camera = objects[shot['camera']]
    for event in project.get('events', []):
        scene.timeline_markers.new(event['id'], frame=event['frame'] + 1)
    scene.camera = objects[project['shots'][0]['camera']]
    scene.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == 'VIEW_3D':
                area.spaces.active.region_3d.view_perspective = 'CAMERA'
                area.spaces.active.shading.color_type = 'MATERIAL'
    bpy.context.preferences.filepaths.save_version = 0
    require(bpy.ops.wm.save_as_mainfile(filepath=str(manifest.with_name('handoff.blend')), compress=True)
            == {'FINISHED'}, 'Blender save failed')


def matrices_close(a, b):
    return all(math.isclose(x, y, abs_tol=2e-5, rel_tol=1e-6)
               for row_a, row_b in zip(a, b) for x, y in zip(row_a, row_b))


if __name__ == '__main__':
    if '--' in sys.argv and sys.argv[sys.argv.index('--') + 1:][:1] == ['--build-worker']:
        build(Path(sys.argv[-1]))
    else:
        try:
            cli()
        except (ValueError, KeyError, TypeError, OSError, OverflowError, RecursionError, subprocess.TimeoutExpired) as exc:
            print(f'Blender handoff refused: {exc}', file=sys.stderr)
            sys.exit(1)
