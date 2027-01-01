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
bpy.ops.wm.open_mainfile(filepath=str(out / 'solid.blend'))
s = bpy.context.scene
w, h = s.render.resolution_x, s.render.resolution_y
samples = []
for f in (22, 23, 24):
    s.frame_set(f)
    cam = s.camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
    projected = [world_to_camera_view(s, cam, Vector(p)) for p in
                 ((-.36, .47, 0), (-.85, .47, 0), (.65, .7, .5))]
    samples.append([[int(q.x*w), int((1-q.y)*h)] for q in projected])
assert samples[0] != samples[1] == samples[2]
cosine = 1 / math.sqrt(1 + .36**2 + .25**2)
(out / 'lit-oracle.json').write_text(json.dumps({'samples': samples, 'base': base,
    'cosines': [cosine, cosine*(1 - .5*.36)/math.sqrt(1.25)]}))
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

bpy.ops.wm.open_mainfile(filepath=str(out / 'solid.blend'))
s = bpy.context.scene
lamp = bpy.data.lights.new('Saved Sun', 'SUN')
sun = bpy.data.objects.new('Saved Sun', lamp)
s.collection.objects.link(sun)
lamp.angle = 0
lamp.use_shadow_jitter = False
color = (.19, .45, .70)
direction = Vector((.42, .6, 1))
turn = Vector((-.40, -1.10, 1))
for name, facing, rgb, energy, exposure in (
    ('sun', direction, color, .55, 1),
    ('sun-turn', turn, color, .55, 1),
    ('sun-tint', direction, (.7, .45, .19), .55, 1),
    ('sun-low', direction, color, .55, 0),
    ('sun-off', direction, color, 0, 1),
):
    sun.rotation_euler = facing.to_track_quat('Z', 'Y').to_euler()
    lamp.color, lamp.energy, lamp.exposure = rgb, energy, exposure
    save(name)
    if name == 'sun':
        save('sun-zstd', True)

lamp.energy = .55
lamp.angle = .03
save('sun-angle')
lamp.angle = 0
second = bpy.data.objects.new('Another Sun', lamp)
s.collection.objects.link(second)
save('sun-multiple')
bpy.data.objects.remove(second, do_unlink=True)
point = bpy.data.objects.new('Unsupported Point', bpy.data.lights.new('Point', 'POINT'))
s.collection.objects.link(point)
save('sun-plus-point')
bpy.data.objects.remove(point, do_unlink=True)
sun.keyframe_insert(data_path='rotation_euler', frame=21)
save('sun-animated')
sun.hide_render = True
save('sun-hidden-animated')
sun.animation_data_clear()
save('sun-hidden')
sun.hide_render = False
caster = bpy.data.objects['Static Caster']
caster.keyframe_insert(data_path='location', frame=21)
caster.location.x = .3
caster.keyframe_insert(data_path='location', frame=24)
save('sun-moving-caster')
caster.animation_data_clear()
caster.location.x = 0
mat = bpy.data.materials['Solid Receiver']
image = bpy.data.images.load(str(Path(__file__).resolve().parents[3] / 'examples/room/grid.png'))
image.pack()
assert image.packed_file is not None
texture = mat.node_tree.nodes.new('ShaderNodeTexImage')
texture.image = image
mat.node_tree.links.new(texture.outputs['Color'], mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'])
save('sun-packed-material')

# Independently project two fixed receiver landmarks. On the reopened save,
# cast from each toward the actual saved light; only the matching landmark
# hits the caster. No camera-space light directions or renderer data here.
landmarks = [Vector((-d.x / d.z, -d.y / d.z, 0)) for d in (direction, turn)]
sun_oracle = {}
for name in ('sun', 'sun-turn', 'sun-tint', 'sun-low', 'sun-off', 'sun-zstd'):
    bpy.ops.wm.open_mainfile(filepath=str(out / (name + '.blend')))
    s = bpy.context.scene
    samples = []
    for f in (22, 23, 24):
        s.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        cam = s.camera.evaluated_get(dg)
        light = bpy.data.objects['Saved Sun'].evaluated_get(dg)
        toward = (light.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
        projected = []
        for i, p in enumerate(landmarks):
            hit, _, _, _, obj, _ = s.ray_cast(dg, p + Vector((0, 0, .001)), toward)
            assert (obj.name if hit else None) == ('Static Caster' if i == (name == 'sun-turn') else None)
            q = world_to_camera_view(s, cam, p)
            projected.append([int(q.x*w), int((1-q.y)*h)])
        samples.append(projected)
    assert samples[0] != samples[1] == samples[2]
    sun_oracle[name] = dict(samples=samples, base=base, rgb=list(light.data.color),
                           power=light.data.energy * 2**light.data.exposure, cosine=toward.z,
                           shadow=int(name == 'sun-turn'))
(out / 'sun-oracle.json').write_text(json.dumps(sun_oracle))
