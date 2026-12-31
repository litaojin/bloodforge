"""Author and independently reopen public Blender 5.2 lit-preview witnesses."""
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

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


def plane(name, x, y, color):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)], [], [(0, 1, 2, 3)])
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    if not mat.use_nodes:
        mat.use_nodes = True
    mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (*color, 1)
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
    for suffix, compress in (('raw', False), ('zstd', True)):
        bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{stem}-{suffix}.blend'), compress=compress, copy=True)


caster = plane('Caster', .44, .30, (1, 0, 0))
plane('Receiver', 6, 4, (1, 1, 1))
caster.location = (0, .12, 3)
caster.delta_location.x = .15
caster.scale.x = .9
a = camera('A', 0)
scene.camera = a
save('static')
for frame, x in ((11, -1.8), (16, 1.5)):
    caster.location.x = x
    caster.keyframe_insert(data_path='location', index=0, frame=frame)
caster.animation_data.action.name = 'Caster Position'
save('fixed')
b = camera('B', 1.4)
scene.timeline_markers.new('Start', frame=11).camera = a
scene.timeline_markers.new('Cut', frame=14).camera = b
save('cut')
receiver = bpy.data.objects['Receiver']
modifier = receiver.modifiers.new('Saved Subdivision', 'SUBSURF')
save('modifier')
receiver.modifiers.remove(modifier)
modifier = caster.modifiers.new('Animated Subdivision', 'SUBSURF')
save('animated-modifier')
caster.modifiers.remove(modifier)
for frame, angle in ((11, 0), (16, .3)):
    caster.rotation_euler.z = angle
    caster.keyframe_insert(data_path='rotation_euler', index=2, frame=frame)
save('rotation')


def sample(scene, frame):
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    obj = bpy.data.objects['Caster'].evaluated_get(dg)
    receiver = bpy.data.objects['Receiver'].evaluated_get(dg)
    cam = scene.camera.evaluated_get(dg)
    assert obj.is_evaluated and receiver.is_evaluated and cam.is_evaluated

    def project(point):
        p = world_to_camera_view(scene, cam, point)
        return [p.x * scene.render.resolution_x, (1 - p.y) * scene.render.resolution_y]

    points = [project(obj.matrix_world @ v.co) for v in obj.data.vertices]
    x, y = zip(*points)
    center = obj.matrix_world.translation
    # The built-in preview light points toward the source along (.36,-.25,1).
    # Intersect the ray away from the light with the receiver's z=0 plane.
    shadow = center - center.z * Vector((.36, -.25, 1))
    origin = cam.matrix_world.translation
    hit, pos, _, _, owner, _ = scene.ray_cast(dg, origin, (shadow - origin).normalized())
    assert hit and owner.name == receiver.name and (shadow - pos).length < .001
    return {'frame': frame, 'camera': cam.name, 'bounds': [min(x), min(y), max(x), max(y)],
            'shadow': project(shadow)}


oracle = {'build': bpy.app.build_hash.decode(), 'samples': {}}
for path in sorted(out.glob('*.blend')):
    if not path.name.startswith(('fixed-', 'cut-')):
        continue
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
    oracle['samples'][path.name] = [sample(bpy.context.scene, frame) for frame in range(11, 17)]
(out / 'oracle.json').write_text(json.dumps(oracle, indent=2) + '\n')
