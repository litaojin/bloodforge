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

# Keep the existing no-Sun fixtures unchanged. Reopen the supported cut to
# author light-only variants of the same animated geometry and materials.
bpy.ops.wm.open_mainfile(filepath=str(out / 'cut-raw.blend'), use_scripts=False, load_ui=False)
scene = bpy.context.scene
bpy.context.preferences.filepaths.save_version = 0
receiver_mat = bpy.data.materials['Receiver']
receiver_mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (.61, .55, .49, 1)
lamp = bpy.data.lights.new('Public Sun Data', 'SUN')
sun = bpy.data.objects.new('Public Sun', lamp)
scene.collection.objects.link(sun)
lamp.angle = 0
sun.location = (13, -7, 31)  # Directional, not positional.
sun.scale = (1.3, .7, 2)
for stem, direction, rgb, energy, exposure in (
    ('sun-base', (.32, .5, 1), (.19, .45, .70), .55, 0),
    ('sun-turn', (-.28, -.52, 1), (.19, .45, .70), .55, 0),
    ('sun-rgb', (.32, .5, 1), (.75, .43, .14), .55, 0),
    ('sun-energy', (.32, .5, 1), (.19, .45, .70), 1.1, 0),
    ('sun-exposure', (.32, .5, 1), (.19, .45, .70), .55, 1),
    ('sun-off', (.32, .5, 1), (.19, .45, .70), 0, 0),
):
    sun.rotation_mode = 'QUATERNION'
    sun.rotation_quaternion = Vector(direction).normalized().to_track_quat('Z', 'Y')
    lamp.color, lamp.energy, lamp.exposure = rgb, energy, exposure
    save(stem)

lamp.energy = .55
other = sun.copy()
other.name = 'Second Sun'
scene.collection.objects.link(other)
save('sun-multiple')
other.hide_render = True
for name in ('Excluded Lights', 'Render Hidden Lights'):
    group = bpy.data.collections.new(name)
    scene.collection.children.link(group)
    group.objects.link(sun.copy())
scene.view_layers[0].layer_collection.children['Excluded Lights'].exclude = True
bpy.data.collections['Render Hidden Lights'].hide_render = True
point = bpy.data.objects.new('Ignored Point', bpy.data.lights.new('Ignored Point Data', 'POINT'))
scene.collection.objects.link(point)
point.location = (1, 2, 3)
point.data.energy = 5000
save('sun-hidden')
bpy.data.objects.remove(other, do_unlink=True)
for name in ('Excluded Lights', 'Render Hidden Lights'):
    group = bpy.data.collections[name]
    bpy.data.objects.remove(group.objects[0], do_unlink=True)
    bpy.data.collections.remove(group)
bpy.data.objects.remove(point, do_unlink=True)
lamp.angle = .12
save('sun-angle')
lamp.angle = 0
lamp.use_shadow = False
save('sun-shadowless')
lamp.use_shadow = True
lamp.use_shadow_jitter = True
save('sun-shadow-jitter')
lamp.use_shadow_jitter = False
lamp.use_temperature = True
lamp.temperature = 3200
save('sun-temperature')
lamp.use_temperature = False
lamp.energy = 1e15
save('sun-energy-limit')
lamp.energy = .55
lamp.diffuse_factor = .2
save('sun-diffuse')
lamp.diffuse_factor = 1
emission = lamp.node_tree.nodes['Emission']
emission.inputs['Strength'].default_value = 2
save('sun-nodes')
emission.inputs['Strength'].default_value = 1
sun.visible_diffuse = False
save('sun-ray-visibility')
sun.visible_diffuse = True
parent = bpy.data.objects.new('Unsupported Sun Parent', None)
scene.collection.objects.link(parent)
sun.parent = parent
save('sun-parent')
sun.parent = None
bpy.data.objects.remove(parent, do_unlink=True)
constraint = sun.constraints.new('COPY_ROTATION')
constraint.target = bpy.data.objects['Caster']
save('sun-constraint')
sun.constraints.remove(constraint)
receivers = bpy.data.collections.new('Sun Receivers')
receivers.objects.link(bpy.data.objects['Receiver'])
sun.light_linking.receiver_collection = receivers
save('sun-linking')
sun.light_linking.receiver_collection = None
bpy.data.collections.remove(receivers)
sun.keyframe_insert(data_path='rotation_quaternion', frame=11)
sun.rotation_quaternion = Vector((.1, .2, 1)).to_track_quat('Z', 'Y')
sun.keyframe_insert(data_path='rotation_quaternion', frame=16)
sun.animation_data.action.name = 'Sun Rotation'
save('sun-object-action')
sun.hide_render = True
save('sun-hidden-action')
sun.hide_render = False
sun.animation_data_clear()
lamp.keyframe_insert(data_path='energy', frame=11)
lamp.energy = 1.0
lamp.keyframe_insert(data_path='energy', frame=16)
lamp.animation_data.action.name = 'Sun Energy'
save('sun-data-action')

# Exercise the baked (no model-track) EGL upload as well as the moving caster.
bpy.ops.wm.open_mainfile(filepath=str(out / 'sun-base-raw.blend'), use_scripts=False, load_ui=False)
scene = bpy.context.scene
bpy.context.preferences.filepaths.save_version = 0
scene.frame_set(11)
caster = bpy.data.objects['Caster']
caster.animation_data_clear()
caster.location.x = .35
save('sun-static-caster')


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


def sample_sun(scene, frame):
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    caster, receiver, sun = (bpy.data.objects[name].evaluated_get(dg)
                             for name in ('Caster', 'Receiver', 'Public Sun'))
    cam = scene.camera.evaluated_get(dg)
    assert all(o.is_evaluated for o in (caster, receiver, sun, cam))
    toward = (sun.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
    center = caster.matrix_world.translation
    shadow = center - center.z / toward.z * toward
    lit = Vector((.25, 2.2, 0))
    # Confirm the camera sees the receiver, and independently cast rays from
    # the receiver toward the light to identify a real caster intersection.
    for point, shadowed in ((shadow, True), (lit, False)):
        origin = cam.matrix_world.translation
        hit, pos, normal, _, owner, _ = scene.ray_cast(dg, origin, (point - origin).normalized())
        assert hit and owner.name == 'Receiver' and (pos - point).length < .001
        hit, _, _, _, owner, _ = scene.ray_cast(dg, point + toward * .001, toward)
        if shadowed:
            assert hit and owner.name == 'Caster'
        else:
            assert not hit

    def project(p):
        p = world_to_camera_view(scene, cam, p)
        return [p.x * scene.render.resolution_x, (1 - p.y) * scene.render.resolution_y]

    x, y = zip(*(project(caster.matrix_world @ v.co) for v in caster.data.vertices))
    mat = receiver.material_slots[0].material.node_tree.nodes['Principled BSDF']
    return {'frame': frame, 'camera': cam.name, 'bounds': [min(x), min(y), max(x), max(y)],
            'shadow': project(shadow), 'lit': project(lit), 'toward': list(toward),
            'cosine': abs(normal.dot(toward)), 'rgb': list(sun.data.color),
            'energy': sun.data.energy, 'exposure': sun.data.exposure,
            'base': list(mat.inputs['Base Color'].default_value)[:3]}


refusals = {
    'multiple': lambda s: not bpy.data.objects['Second Sun'].hide_render,
    'angle': lambda s: s.data.angle > 0,
    'shadowless': lambda s: not s.data.use_shadow,
    'shadow-jitter': lambda s: s.data.use_shadow_jitter,
    'temperature': lambda s: s.data.use_temperature,
    'energy-limit': lambda s: s.data.energy > 1e12,
    'diffuse': lambda s: s.data.diffuse_factor < 1,
    'nodes': lambda s: s.data.node_tree.nodes['Emission'].inputs['Strength'].default_value == 2,
    'ray-visibility': lambda s: not s.visible_diffuse,
    'parent': lambda s: s.parent is not None,
    'constraint': lambda s: bool(s.constraints),
    'linking': lambda s: s.light_linking.receiver_collection is not None,
    'object-action': lambda s: s.animation_data.action is not None,
    'hidden-action': lambda s: s.hide_render and s.animation_data.action is not None,
    'data-action': lambda s: s.data.animation_data.action is not None,
}
oracle = {'build': bpy.app.build_hash.decode(), 'samples': {}}
for path in sorted(out.glob('*.blend')):
    stem, _, _ = path.stem.rpartition('-')
    if stem.startswith('sun-') and stem[4:] in refusals:
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
        assert refusals[stem[4:]](bpy.data.objects['Public Sun']), stem
        continue
    if path.name.startswith('sun-'):
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
        oracle['samples'][path.name] = [sample_sun(bpy.context.scene, frame) for frame in range(11, 17)]
        continue
    if not path.name.startswith(('fixed-', 'cut-')):
        continue
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
    oracle['samples'][path.name] = [sample(bpy.context.scene, frame) for frame in range(11, 17)]
(out / 'oracle.json').write_text(json.dumps(oracle, indent=2) + '\n')
