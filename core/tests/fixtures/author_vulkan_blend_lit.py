"""Generate tiny public Blender 5.2 lit-preview controls (not shipped assets)."""
import json
import math
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

out = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
s = bpy.context.scene
s.render.resolution_x, s.render.resolution_y = 256, 192
s.render.resolution_percentage = 100
s.render.fps = 4
s.frame_start, s.frame_end = 21, 24


def plane(name, x, y, z):
    m = bpy.data.meshes.new(name)
    m.from_pydata([(-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z)], [], [(0, 1, 2, 3)])
    o = bpy.data.objects.new(name, m)
    s.collection.objects.link(o)
    return o


def save(name, compress=False):
    bpy.ops.wm.save_as_mainfile(filepath=str(out / (name + '.blend')), compress=compress)


floor = plane('Receiver', 3, 3, 0)
mat = bpy.data.materials.new('Solid Receiver')
mat.use_nodes = True
base = (.4, .25, .1)
node = mat.node_tree.nodes.get('Principled BSDF')
node.inputs['Base Color'].default_value = (*base, 1)
floor.data.materials.append(mat)
caster = plane('Static Caster', .14, .32, 1)
# Same material and full light visibility as the floor, but a different
# geometric normal. Distinguishes actual directional shading from a mask.
tilt = plane('Tilted Receiver', .16, .24, 0)
tilt.location = (.65, .7, .5)
for v in tilt.data.vertices:
    v.co.z = .5*v.co.x
tilt.data.materials.append(mat)
for i, x in enumerate((0, .85)):
    cam = bpy.data.objects.new(f'Camera {i}', bpy.data.cameras.new(f'Camera {i}'))
    s.collection.objects.link(cam)
    cam.location = (x, 0, 6)
    cam.data.lens = 50
    m = s.timeline_markers.new(f'Cut {i}', frame=21 + 2*i)
    m.camera = cam
    if not i:
        s.camera = cam
s.frame_set(21)
save('solid')
save('solid-zstd', True)

# Reopen the actual input. For these parallel planes the light ray from the
# receiver at (-.36, .25, 0) to the caster center follows (.36, -.25, 1).
def reopen_samples(stem):
    bpy.ops.wm.open_mainfile(filepath=str(out / (stem + '.blend')))
    scene = bpy.context.scene
    w, h = scene.render.resolution_x, scene.render.resolution_y
    samples = []
    for f in (22, 23, 24):
        scene.frame_set(f)
        cam = scene.camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
        projected = [world_to_camera_view(scene, cam, Vector(p)) for p in
                     ((-.36, .47, 0), (-.85, .47, 0), (.65, .7, .5))]
        samples.append([[int(q.x*w), int((1-q.y)*h)] for q in projected])
    return samples


samples = reopen_samples('solid')
assert reopen_samples('solid-zstd') == samples
assert samples[0] != samples[1] == samples[2]
cosine = 1 / math.sqrt(1 + .36**2 + .25**2)
(out / 'lit-oracle.json').write_text(json.dumps({'samples': samples, 'base': base,
    'cosines': [cosine, cosine*(1 - .5*.36)/math.sqrt(1.25)]}))
s = bpy.context.scene
s.frame_set(21)
caster = bpy.data.objects['Static Caster']
caster.location.x = .1
caster.keyframe_insert(data_path='location', frame=21)
caster.location.x = -.1
caster.keyframe_insert(data_path='location', frame=24)
save('moving')
caster.animation_data_clear()
caster.location.x = 0
mat = bpy.data.materials['Solid Receiver']
mat.node_tree.links.new(mat.node_tree.nodes.new('ShaderNodeTexImage').outputs['Color'],
                        mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'])
save('unsupported-material')
mat.node_tree.nodes.remove(next(n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE'))
alpha = mat.node_tree.nodes.get('Principled BSDF').inputs['Alpha']
alpha.default_value = .5
save('transparent')
alpha.default_value = 1
caster.visible_shadow = False
save('shadow-disabled')
caster.visible_shadow = True
light = bpy.data.objects.new('Unsupported Point', bpy.data.lights.new('Point', 'POINT'))
s.collection.objects.link(light)
save('unsupported-light')
light.hide_render = True
light.keyframe_insert(data_path='hide_render', frame=21)
light.hide_render = False
light.keyframe_insert(data_path='hide_render', frame=23)
s.frame_set(21)
save('hidden-animated-light')

if bpy.app.version[:2] == (5, 2):
    # Keep local geometry and camera-to-receiver pose identical. Do not use
    # Blender's float32 world-to-camera projection as the large-offset oracle.
    bpy.ops.wm.open_mainfile(filepath=str(out / 'solid.blend'))
    s = bpy.context.scene
    s.timeline_markers.clear()
    s.camera = bpy.data.objects['Camera 0']
    for name in ('Static Caster', 'Tilted Receiver', 'Camera 1'):
        bpy.data.objects.remove(bpy.data.objects[name], do_unlink=True)
    for x in (0, 1000000000):
        stem = f'offset-{x}'
        floor = bpy.data.objects['Receiver']
        floor.location.x = s.camera.location.x = x
        save(stem, x != 0)
        bpy.ops.wm.open_mainfile(filepath=str(out / (stem + '.blend')))
        s = bpy.context.scene
        floor = bpy.data.objects['Receiver']
        assert floor.location.x == s.camera.location.x == x
        assert s.camera.location.z - floor.location.z == 6
        assert sorted(v.co.x for v in floor.data.vertices) == [-3, -3, 3, 3]
    # No one common origin keeps this clip within the supported local extent.
    s.camera.location.x = 0
    save('offset-separated')

    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.resolution_x, s.render.resolution_y = 256, 192
    s.render.resolution_percentage = 100
    s.render.fps = 4
    s.frame_start, s.frame_end = 21, 24
    depth = 22/2048
    receiver = plane('Tight Receiver', .1, .1, 0)
    receiver.location.z = 8192 - depth
    for i, z in enumerate((4, 8192)):
        cam = bpy.data.objects.new(f'Camera {i}', bpy.data.cameras.new(f'Camera {i}'))
        s.collection.objects.link(cam)
        cam.location.z = z
        s.timeline_markers.new(f'Cut {i}', frame=21 + 2*i).camera = cam
        if i == 0:
            s.camera = cam
    s.frame_set(21)
    for shifted in (False, True):
        # The shifted receiver is individually valid, but its local Z offset
        # cannot survive the full clip's shared binary32 caster upload.
        delta = 1/32768 if shifted else 0
        for v in receiver.data.vertices:
            v.co.z = delta
        cam.data.clip_start, cam.data.clip_end = depth-delta-1e-6, depth-delta+1e-6
        for suffix, compress in (('raw', False), ('zstd', True)):
            save(f'tight-{int(shifted)}-{suffix}', compress)
    for shifted in (False, True):
        for suffix in ('raw', 'zstd'):
            bpy.ops.wm.open_mainfile(filepath=str(out / f'tight-{int(shifted)}-{suffix}.blend'))
            s = bpy.context.scene
            s.frame_set(23)
            receiver = bpy.data.objects['Tight Receiver']
            cam = s.camera
            assert cam.name == 'Camera 1'
            for v in receiver.data.vertices:
                # Compose translations before transforming mesh-local points;
                # Blender's world-space vector would discard the local delta.
                x, y, z = v.co
                distance = cam.location.z - receiver.location.z - z
                assert cam.data.clip_start < distance < cam.data.clip_end
                assert abs(x/distance) > 1 and abs(y/distance) > 1
