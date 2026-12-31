"""Generate one still and one animated/cut scene and measure each reopened save."""
import bpy
from bpy_extras.object_utils import world_to_camera_view
import json
from pathlib import Path
import sys

out = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
version = sys.argv[sys.argv.index('--') + 2]
assert '.'.join(map(str, bpy.app.version)) == version, bpy.app.version_string
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
s = bpy.context.scene
s.name = 'LTS parity'
s.render.resolution_x = 160
s.render.resolution_y = 96
s.render.resolution_percentage = 100
s.render.fps = 24
s.render.filepath = '//'
s.frame_start, s.frame_end = 1, 6
mesh = bpy.data.meshes.new('Marker Mesh')
mesh.from_pydata([(-.65,-.48,0),(.65,-.48,0),(.65,.48,0),(-.65,.48,0)], [], [(0,1,2,3)])
mesh.update()
marker = bpy.data.objects.new('Red Marker', mesh)
s.collection.objects.link(marker)
mat = bpy.data.materials.new('Red')
mat.diffuse_color = (1,0,0,1)
if not mat.use_nodes:
    mat.use_nodes = True
mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (1,0,0,1)
mesh.materials.append(mat)

def camera(name, x):
    data = bpy.data.cameras.new(name)
    data.lens = 45
    ob = bpy.data.objects.new(name, data)
    s.collection.objects.link(ob)
    ob.location = (x,0,7)
    return ob

a = camera('Camera A', 0)
s.camera = a

def save(stem):
    for suffix, compress in (('raw', False), ('zstd', True)):
        bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{stem}-{suffix}.blend'), compress=compress, copy=True)

s.frame_set(1)
save('still')
b = camera('Camera B', 1.2)
s.timeline_markers.new('Start', frame=1).camera = a
s.timeline_markers.new('Cut', frame=4).camera = b
s.frame_set(1)
save('cut')
marker.location.y = .12
marker.delta_location.x = .15
marker.scale.x = .9
for frame, x in ((1, -1), (6, 1)):
    marker.location.x = x
    marker.keyframe_insert(data_path='location', index=0, frame=frame)
s.frame_set(1)
save('motion')
if version.startswith('5.2.'):
    for frame, angle in ((1, 0), (6, .3)):
        marker.rotation_euler.z = angle
        marker.keyframe_insert(data_path='rotation_euler', index=2, frame=frame)
    s.frame_set(1)
    save('rotation')
    marker.animation_data_clear()
    marker.rotation_euler.z = 0
    # At 2**24, adding one to the float32 delta rounds back to the delta.
    a.location.x = b.location.x = marker.delta_location.x = 2**24
    for frame, x in ((1, 0), (6, 1)):
        marker.location.x = x
        marker.keyframe_insert(data_path='location', index=0, frame=frame)
    s.frame_set(1)
    save('precision')
    marker.animation_data_clear()
    marker.location.y = 0
    marker.scale = (.03, .03, 1)
    marker.delta_location.x = -266666.6875
    for cam in (a, b):
        cam.location = (0, 0, .25)
        cam.data.clip_start = .01
    for frame, x in ((1, 800000), (4, -800000)):
        marker.location.x = x
        marker.keyframe_insert(data_path='location', index=0, frame=frame)
    adt = marker.animation_data
    curve = adt.action.layers[0].strips[0].channelbag(adt.action_slot).fcurves[0]
    for key in curve.keyframe_points:
        key.interpolation = 'LINEAR'
    s.frame_set(1)
    save('linear')

oracle = {'version': version, 'build': bpy.app.build_hash.decode(), 'samples': {}}
for path in sorted(out.glob('*.blend')):
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
    scene = bpy.context.scene
    frames = (1,) if path.name.startswith('still') else range(1, 7)
    samples = []
    for frame in frames:
        scene.frame_set(frame)
        dg = bpy.context.evaluated_depsgraph_get()
        ob = bpy.data.objects['Red Marker'].evaluated_get(dg)
        cam = scene.camera.evaluated_get(dg)
        assert ob.is_evaluated and cam.is_evaluated
        if path.name.startswith('precision'):
            # Compose into view space first so the oracle measures Blender's
            # evaluated translation without rounding the world-space vertices.
            view = cam.matrix_world.inverted() @ ob.matrix_world
            projection = cam.calc_matrix_camera(dg, x=160, y=96)
            points = []
            for v in ob.data.vertices:
                p = projection @ (view @ v.co).to_4d()
                points.append(((p.x/p.w + 1)*80, (1 - p.y/p.w)*48))
        else:
            corners = [world_to_camera_view(scene, cam, ob.matrix_world @ v.co) for v in ob.data.vertices]
            points = [(float(p.x*160), float((1-p.y)*96)) for p in corners]
        samples.append({'frame': frame, 'camera': scene.camera.name,
                        'bounds': [min(x for x,y in points), min(y for x,y in points),
                                   max(x for x,y in points), max(y for x,y in points)]})
    oracle['samples'][path.name] = samples
assert oracle['samples']['motion-raw.blend'][3]['camera'] == 'Camera B'
(out / 'oracle.json').write_text(json.dumps(oracle, indent=2) + '\n')

if version.startswith('4.5.'):
    bpy.ops.wm.open_mainfile(filepath=str(out / 'cut-raw.blend'), use_scripts=False, load_ui=False)
    cam = bpy.context.scene.camera
    cam.keyframe_insert('location', index=0, frame=1)
    cam.animation_data.action.name = 'Camera position'
    # With matching ID names, Blender can add a Camera slot to the Object's
    # action by default. Force distinct actions so attribution is observable.
    cam.data.animation_data_create().action = bpy.data.actions.new('Camera lens')
    cam.data.keyframe_insert('lens', frame=1)
    assert cam.animation_data.action != cam.data.animation_data.action

    def key(owner):
        adt = owner.animation_data
        return adt.action.layers[0].strips[0].channelbag(adt.action_slot).fcurves[0].keyframe_points[0]

    key(cam).co.x = 1.5
    save('fractional-camera-object')
    key(cam).co.x = 1
    key(cam.data).co.x = 1.5
    save('fractional-camera-data')

    bpy.ops.wm.open_mainfile(filepath=str(out / 'cut-raw.blend'), use_scripts=False, load_ui=False)
    scene = bpy.context.scene
    cam = scene.camera

    def position_action(owner, name):
        owner.keyframe_insert('location', index=0, frame=1)
        owner.animation_data.action.name = name

    def empty(name):
        ob = bpy.data.objects.new(name, None)
        scene.collection.objects.link(ob)
        return ob

    position_action(cam, 'Camera local valid action')
    direct = empty('Camera mount')
    rig = empty('Camera rig parent')
    cam.parent = direct
    direct.parent = rig
    position_action(direct, 'Mount local valid action')
    position_action(rig, 'Parent fractional action')
    assert len({ob.animation_data.action for ob in (cam, direct, rig)}) == 3
    key(rig).co.x = 1.5
    save('fractional-object-parent')
    key(rig).co.x = 1
    save('integral-object-parent')

    # Both animated parents and Camera A now validate. A later cut must not
    # inherit their context, even though Camera B also has a saved action.
    camera_b = bpy.data.objects['Camera B']
    position_action(camera_b, 'Unrelated orthographic action')
    camera_b.data.type = 'ORTHO'
    save('parent-then-orthographic')
    camera_b.data.type = 'PERSP'

    # Exercise the same recursive track reader from mesh preparation.
    cam.parent = None
    bpy.data.objects['Red Marker'].parent = direct
    key(rig).co.x = 1.5
    save('fractional-mesh-parent')

    # Rigid bone parenting uses a separate action reader on the armature
    # Object, not on its data or the child camera Object.
    bpy.ops.wm.open_mainfile(filepath=str(out / 'cut-raw.blend'), use_scripts=False, load_ui=False)
    scene = bpy.context.scene
    cam = scene.camera
    position_action(cam, 'Bone child local valid action')
    arm = bpy.data.armatures.new('Parent skeleton')
    rig = bpy.data.objects.new('Bone rig parent', arm)
    scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    arm.edit_bones.new('Mount').tail = (0, 1, 0)
    bpy.ops.object.mode_set(mode='OBJECT')
    cam.parent = rig
    cam.parent_type = 'BONE'
    cam.parent_bone = 'Mount'
    position_action(rig, 'Bone rig fractional action')
    assert cam.animation_data.action != rig.animation_data.action
    key(rig).co.x = 1.5
    save('fractional-bone-parent')
    key(rig).co.x = 1
    save('integral-bone-parent')
