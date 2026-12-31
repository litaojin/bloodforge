"""Author public 5.2.6 control-pass fixtures and sample reopened Blender geometry."""
import json
from pathlib import Path
import sys

import bpy

out = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
assert bpy.app.version == (5, 2, 6), bpy.app.version_string
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
scene.render.resolution_x, scene.render.resolution_y = 160, 96
scene.render.resolution_percentage = 100
scene.render.fps = 24
scene.render.filepath = '//'
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = .375
scene.frame_start, scene.frame_end = 11, 16


def triangle(name, points, color):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], [(0, 1, 2)])
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    mat = bpy.data.materials.new(name)
    mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (*color, 1)
    mesh.materials.append(mat)
    return obj


def camera(name, x, yaw, near, far):
    data = bpy.data.cameras.new(name)
    data.lens = 45
    data.clip_start, data.clip_end = near, far
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = (x, 0, 10)
    obj.rotation_euler.y = yaw
    return obj


def save(stem, compress=False):
    scene.frame_set(11)
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{stem}.blend'), compress=compress, copy=True)


def save_pair(stem):
    save(f'{stem}-raw')
    save(f'{stem}-zstd', compress=True)


# Reverse mover winding and keep both triangles oblique, to check signed
# normals and perspective depth across interiors, not just planar silhouettes.
mover = triangle('Mover', [(-1.3, -1., .32), (.1, 1.65, -.28), (1.45, -.93, .05)], (1, 0, 0))
triangle('Stationary', [(-2.35, -1.6, -.28), (2.28, -1.4, .23), (.34, 1.9, .12)], (1, 1, 1))
mover.scale = (.91, 1.07, 1.16)
mover.rotation_euler.z = .08
mover.delta_location.x = .15
for frame, x, z in ((11, -.7, 2.45), (13, .18, -1.3), (16, .98, 2.15)):
    mover.location = (x, .1, z)
    for index in (0, 2):
        mover.keyframe_insert(data_path='location', index=index, frame=frame)
a = camera('A', 0, 0, .625, 18)
scene.camera = a
save_pair('fixed')
b = camera('B', .65, -.105, 1.25, 21)
scene.timeline_markers.new('Opening', frame=11).camera = a
scene.timeline_markers.new('Hard cut', frame=14).camera = b
save_pair('cut')

# An actual pose-work limit: 64 moving meshes × 1,024 frames fits; a
# full 1,025-frame render is one frame per mesh over. Avoid large images.
for i in range(63):
    obj = mover.copy()
    obj.name = f'Offscreen mover {i:02}'
    obj.location.y = 100
    scene.collection.objects.link(obj)
scene.frame_end = 1035
save('pose-budget', compress=True)
for obj in list(scene.collection.objects):
    if obj.name.startswith('Offscreen mover '):
        bpy.data.objects.remove(obj, do_unlink=True)
scene.frame_end = 16
mover.keyframe_insert(data_path='rotation_euler', index=2, frame=11)
save('unsupported')


def sample(scene, frame):
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    cam = scene.camera.evaluated_get(dg)
    assert cam.is_evaluated
    view = cam.matrix_world.inverted()
    # Camera.data.view_frame reports the unprojected corners for saved aspect
    # and lens settings. Normalize the directions to Z = -1 for axial depth.
    slopes = [(p.x / -p.z, p.y / -p.z) for p in cam.data.view_frame(scene=scene)]
    sx, sy = zip(*slopes)
    triangles = []
    for name in ('Mover', 'Stationary'):
        obj = bpy.data.objects[name].evaluated_get(dg)
        assert obj.is_evaluated
        obj.data.calc_loop_triangles()
        transform = view @ obj.matrix_world
        for tri in obj.data.loop_triangles:
            points = [list(transform @ obj.data.vertices[i].co) for i in tri.vertices]
            triangles.append(dict(name=name, points=points))
    return dict(frame=frame, camera=cam.name, near=cam.data.clip_start, far=cam.data.clip_end,
                slopes=[min(sx), max(sx), min(sy), max(sy)], triangles=triangles)


oracle = {}
for kind in ('cut', 'fixed'):
    for encoding in ('raw', 'zstd'):
        path = out / f'{kind}-{encoding}.blend'
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
        scene = bpy.context.scene
        oracle[path.name] = dict(width=scene.render.resolution_x, height=scene.render.resolution_y,
                                 fps=scene.render.fps, scale=scene.unit_settings.scale_length,
                                 frames=[sample(scene, f) for f in range(scene.frame_start, scene.frame_end+1)])
(out / 'moving-passes-oracle.json').write_text(json.dumps(oracle, indent=2) + '\n')

# Reproduce the preview-only folded-quad fallback on the public template.
# Frame 10 is unchanged; frame 11 changes only one location channel.
template = Path(__file__).with_name('video-folded-quad.blend')
for kind, animated in (('moving-fold', 'Folded Quad'),
                       ('stationary-fold', 'Depth Witness'), ('glass-fold', 'Folded Quad')):
    bpy.ops.wm.open_mainfile(filepath=str(template), use_scripts=False, load_ui=False)
    scene = bpy.context.scene
    scene.frame_end = 11
    obj = scene.objects[animated]
    x = obj.location.x
    for frame, dx in ((10, 0), (11, .12)):
        obj.location.x = x + dx
        obj.keyframe_insert(data_path='location', index=0, frame=frame)
    if kind == 'glass-fold':
        mat = scene.objects['Folded Quad'].data.materials[0]
        nodes = mat.node_tree.nodes
        nodes.clear()
        output = nodes.new('ShaderNodeOutputMaterial')
        glass = nodes.new('ShaderNodeBsdfGlass')
        mat.node_tree.links.new(glass.outputs[0], output.inputs['Surface'])
    scene.frame_set(10)
    for encoding in ('raw', 'zstd'):
        path = out / f'{kind}-{encoding}.blend'
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=encoding == 'zstd', copy=True)
    for encoding in ('raw', 'zstd'):
        bpy.ops.wm.open_mainfile(filepath=str(out / f'{kind}-{encoding}.blend'), use_scripts=False, load_ui=False)
        scene = bpy.context.scene
        samples = []
        for frame in (10, 11):
            scene.frame_set(frame)
            dg = bpy.context.evaluated_depsgraph_get()
            obj = scene.objects[animated].evaluated_get(dg)
            assert obj.is_evaluated
            samples.append(obj.matrix_world.translation.x)
        assert abs(samples[1] - samples[0] - .12) < 1e-6, (kind, encoding, samples)
