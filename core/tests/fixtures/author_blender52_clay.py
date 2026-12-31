"""Generate public Blender 5.2.6 video cases and project their reopened geometry."""
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view

out = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
assert bpy.app.version == (5, 2, 6), bpy.app.version_string
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
scene.render.resolution_x, scene.render.resolution_y = 160, 96
scene.render.resolution_percentage = 100
scene.render.fps = 24
scene.render.filepath = '//'
scene.frame_start, scene.frame_end = 11, 16


def plane(name, x, y, center, moving=False):
    mesh = bpy.data.meshes.new(name)
    # Opposite winding makes the moving mesh distinguishable in neutral Clay.
    face = (3, 2, 1, 0) if moving else (0, 1, 2, 3)
    mesh.from_pydata([(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)], [], [face])
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj.location = center
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (
        (1, 0, 0, 1) if moving else (1, 1, 1, 1))
    mesh.materials.append(mat)
    return obj


def camera(name, x):
    data = bpy.data.cameras.new(name)
    data.lens = 45
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = (x, 0, 10)
    return obj


def save(stem):
    scene.frame_set(11)
    for encoding, compress in (('raw', False), ('zstd', True)):
        bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{stem}-{encoding}.blend'), compress=compress, copy=True)


mover = plane('Mover', .58, .60, (-.35, .12, 3), moving=True)
plane('Behind', 1.2, .52, (0, -.48, 0))
plane('In front', .47, .30, (0, .53, 4))
a = camera('A', 0)
scene.camera = a
save('static')
for frame, x in ((11, -1.6), (16, 1.4)):
    mover.location.x = x
    mover.keyframe_insert(data_path='location', index=0, frame=frame)
mover.animation_data.action.name = 'Mover Position'
mover.delta_location.x = .15
mover.scale.x = .9
save('fixed')
b = camera('B', 1.45)
scene.timeline_markers.new('Opening', frame=11).camera = a
scene.timeline_markers.new('Hard cut', frame=14).camera = b
save('cut')


def sample(scene, frame):
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    cam = scene.camera.evaluated_get(dg)
    assert cam.is_evaluated
    rectangles = []
    for name in ('Mover', 'Behind', 'In front'):
        obj = bpy.data.objects[name].evaluated_get(dg)
        assert obj.is_evaluated
        points = [world_to_camera_view(scene, cam, obj.matrix_world @ v.co) for v in obj.data.vertices]
        x, y, z = zip(*points)
        assert len(set(x)) == len(set(y)) == 2 and len(set(z)) == 1 and z[0] > 0
        w, h = scene.render.resolution_x, scene.render.resolution_y
        rectangles.append(dict(name=name, depth=z[0], bounds=[min(x)*w, (1-max(y))*h, max(x)*w, (1-min(y))*h]))
    return dict(frame=frame, camera=cam.name, rectangles=sorted(rectangles, key=lambda r: r['depth']))


oracle = {}
for path in sorted(out.glob('*.blend')):
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
    oracle[path.name] = [sample(bpy.context.scene, frame) for frame in range(11, 17)]
(out / 'clay-oracle.json').write_text(json.dumps(oracle, indent=2) + '\n')
