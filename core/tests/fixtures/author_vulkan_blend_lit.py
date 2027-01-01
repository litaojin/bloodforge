"""Generate tiny public Blender 5.2 lit-preview controls (not shipped assets)."""
import json
import math
from pathlib import Path
import struct
import sys
import zlib

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils.geometry import barycentric_transform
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
pixels = [[(16, 80, 242), (214, 37, 108), (80, 227, 146)],
          [(244, 173, 20), (99, 19, 213), (42, 181, 50)]]


def chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))


png = out / 'swatch.png'
png.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 3, 2, 8, 2, 0, 0, 0)) +
                chunk(b'IDAT', zlib.compress(b''.join(b'\0' + b''.join(map(bytes, row)) for row in pixels))) +
                chunk(b'IEND', b''))
image = bpy.data.images.load(str(png))
image.pack()
assert image.packed_file is not None
png.unlink()
texture = mat.node_tree.nodes.new('ShaderNodeTexImage')
texture.image = image
mat.node_tree.links.new(texture.outputs['Color'], mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'])
save('sun-missing-uv')
for name in ('Receiver', 'Tilted Receiver'):
    mesh = bpy.data.objects[name].data
    uv = mesh.uv_layers.new(name='Saved Render UV')
    coords = ((-.91, -.58), (1.69, -.58), (1.69, 1.62), (-.91, 1.62))
    for i, coord in enumerate(coords):
        uv.uv[i].vector = coord
    uv.active_render = True
    other = mesh.uv_layers.new(name='Wrong Editor UV', do_init=False)
    mesh.uv_layers.active = other
    assert mesh.uv_layers['Saved Render UV'].active_render
tilt = bpy.data.objects['Tilted Receiver']
for v in tilt.data.vertices:
    v.co.x *= 2.4
    v.co.z = v.co.x * -.58
    v.co.y *= 1.65
# Another material/image ID in the same atlas, and a still-slotless lane in
# the surrounding geometry before JPEG is added.
jpeg_path = out / 'swatch.jpg'
jpeg_path.write_bytes(Path(__file__).with_name('author-tile.jpg').read_bytes())
jpeg = bpy.data.images.load(str(jpeg_path))
jpeg.pack()
assert jpeg.packed_file.data.startswith(b'\xff\xd8\xff')
jpeg_path.unlink()
jpegmat = mat.copy()
jpegmat.name = 'Packed JPEG Caster'
jpegnode = next(n for n in jpegmat.node_tree.nodes if n.type == 'TEX_IMAGE')
jpegnode.image = jpeg
jpegmat.node_tree.links.new(jpegmat.node_tree.nodes.new('ShaderNodeTexCoord').outputs['UV'], jpegnode.inputs['Vector'])
caster.data.materials.append(jpegmat)
caster_uv = caster.data.uv_layers.new(name='Caster UV')
for i, coord in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
    caster_uv.uv[i].vector = coord
caster_uv.active_render = True
solid_patch = plane('Slotless Witness', .27, .24, .8)
solid_patch.location = (-1.12, .64, 0)
save('sun-packed-material')
save('sun-packed-material-zstd', True)
src = (out / 'sun-packed-material.blend').read_bytes()
payload = image.packed_file.data
assert src.count(payload) == 1
# Keep the format signature but corrupt the stream, isolating decoder refusal.
(out / 'sun-packed-corrupt.blend').write_bytes(src.replace(payload, payload[:8] + bytes(len(payload)-8)))
bad_uv = bpy.data.objects['Receiver'].data.uv_layers['Saved Render UV'].uv[0]
saved_uv = bad_uv.vector.copy()
bad_uv.vector = (2e12, 0)
save('sun-packed-bad-uv')
bad_uv.vector = saved_uv
sun.hide_render = True
save('builtin-packed-material')
sun.hide_render = False
texture.extension = 'CLIP'
save('sun-packed-clip')
texture.extension = 'REPEAT'
image.colorspace_settings.name = 'Non-Color'
save('sun-packed-noncolor')
image.colorspace_settings.name = 'sRGB'
image.unpack(method='REMOVE')
save('sun-packed-external')


# Independent inputs to the analytic texture oracle: ray-hit triangle and
# barycentric UV at the center of a pixel, and an independent ray to the Sun.
# An affine screen-UV counterfactual checks that the tilted case discriminates.
packed_oracle = {}
for name in ('sun-packed-material', 'sun-packed-material-zstd', 'builtin-packed-material'):
    bpy.ops.wm.open_mainfile(filepath=str(out / (name + '.blend')))
    s = bpy.context.scene
    frames = []
    for f in (22, 23, 24):
        s.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        cam = s.camera.evaluated_get(dg)
        light = bpy.data.objects['Saved Sun'].evaluated_get(dg)
        builtin = light.hide_render
        toward = (Vector((.36, -.25, 1)) if builtin else light.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
        radiance = [.61]*3 if builtin else [c*light.data.energy*2**light.data.exposure for c in light.data.color]
        corners = cam.data.view_frame(scene=s)
        xmin, xmax = min(p.x for p in corners), max(p.x for p in corners)
        ymin, ymax = min(p.y for p in corners), max(p.y for p in corners)
        origin = cam.matrix_world.translation
        picks = []
        for y in range(2, h-2, 3):
            for x in range(2, w-2, 3):
                ray = cam.matrix_world.to_3x3() @ Vector((xmin+(x+.5)/w*(xmax-xmin),
                    ymax-(y+.5)/h*(ymax-ymin), corners[0].z))
                hit, pos, normal, face, obj, matrix = s.ray_cast(dg, origin, ray)
                if not hit or obj.name not in ('Receiver', 'Tilted Receiver', 'Static Caster'):
                    continue
                if obj.name == 'Receiver' and (x % 15 != 2 or y % 15 != 2):
                    # Retain additional samples over the shadow footprints.
                    if not (-.55 < pos.x < -.23 and -.80 < pos.y < .46):
                        continue
                mesh = obj.data
                mesh.calc_loop_triangles()
                layer, = [l for l in mesh.uv_layers if l.active_render]
                axes = [Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))]
                for tri in mesh.loop_triangles:
                    if tri.polygon_index != face:
                        continue
                    xyz = [matrix @ mesh.vertices[i].co for i in tri.vertices]
                    weights = barycentric_transform(pos, *xyz, *axes)
                    if min(weights) < (-1e-5 if obj.name == 'Receiver' else .055):
                        continue
                    uvs = [layer.uv[i].vector for i in tri.loops]
                    uv = [sum(p[i]*a for p, a in zip(uvs, weights)) for i in range(2)]
                    proj = [world_to_camera_view(s, cam, p) for p in xyz]
                    flat = barycentric_transform(Vector(((x+.5)/w, 1-(y+.5)/h, 0)),
                        *(Vector((p.x, p.y, 0)) for p in proj), *axes)
                    affine = [sum(p[i]*a for p, a in zip(uvs, flat)) for i in range(2)]
                    shadow, _, _, _, caster_hit, _ = s.ray_cast(dg, pos + normal*.001, toward)
                    if shadow and caster_hit.name != 'Static Caster':
                        continue
                    if obj.name == 'Receiver' and any(
                        s.ray_cast(dg, pos + normal*.001 + Vector(delta), toward)[0] != shadow
                        for delta in ((.023, 0, 0), (-.023, 0, 0), (0, .023, 0), (0, -.023, 0))
                    ):
                        continue
                    factor = [.39 + (0 if shadow else abs(normal.dot(toward))*c) for c in radiance]
                    picks.append([x, y, obj.name, shadow, uv, affine, factor])
                    break
        assert any(p[3] for p in picks) and any(p[2] == 'Tilted Receiver' and not p[3] for p in picks)
        frames.append(picks)
    packed_oracle[name] = frames
assert packed_oracle['sun-packed-material'] == packed_oracle['sun-packed-material-zstd']
(out / 'packed-oracle.json').write_text(json.dumps({'pixels': pixels, 'scenes': packed_oracle}))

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

# Hold the caster through the saved cut (frame 23), then move it on frame 24.
# Frame 21 is deliberately different from the first frame in the output trim.
motion_oracle = {}
for name, source in (('builtin-motion', 'solid'), ('sun-motion', 'sun'),
                     ('packed-motion', 'sun-packed-material')):
    bpy.ops.wm.open_mainfile(filepath=str(out / (source + '.blend')))
    s = bpy.context.scene
    caster = bpy.data.objects['Static Caster']
    if name == 'packed-motion':
        # Keep the moving caster's packed JPEG, but give the receiver an
        # independently predictable solid Base Color at the shadow witnesses.
        mat = bpy.data.materials['Solid Receiver']
        mat.node_tree.nodes.remove(next(n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE'))
        mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (*base, 1)
    for f, x in ((21, -.6), (22, 0), (23, 0), (24, 1.1)):
        caster.location.x = x
        caster.keyframe_insert(data_path='location', frame=f)
    s.frame_set(21)
    save(name, compress=name == 'packed-motion')
    if name == 'builtin-motion':
        caster.animation_data_clear()
        caster.rotation_euler.z = .3
        caster.keyframe_insert(data_path='rotation_euler', frame=21)
        save('unsupported-rotation')
    if name == 'sun-motion':
        # All keys stay within the shared sampler's +/-1e6 limit. A loose
        # vertex crosses the Vulkan world limit only at the last sampled pose.
        old = caster.data
        caster.data = bpy.data.meshes.new('Later pose bounds')
        caster.data.from_pydata([tuple(v.co) for v in old.vertices] + [(9.999996e11, 0, 1)], [], [(0, 1, 2, 3)])
        caster.location.x = 9e5
        caster.keyframe_insert(data_path='location', frame=24)
        save('motion-out-of-bounds')
    bpy.ops.wm.open_mainfile(filepath=str(out / (name + '.blend')))
    s = bpy.context.scene
    frames = []
    for f in (22, 23, 24):
        s.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        cam = s.camera.evaluated_get(dg)
        if name == 'builtin-motion':
            toward = Vector((.36, -.25, 1)).normalized()
            radiance = [.61]*3
            offset_y = .22  # Keep the camera ray outside the visible caster.
        else:
            light = bpy.data.objects['Saved Sun'].evaluated_get(dg)
            toward = (light.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
            radiance = [c*light.data.energy*2**light.data.exposure for c in light.data.color]
            offset_y = 0
        picks = []
        for i, x in enumerate((0, 1.1)):
            p = Vector((x-toward.x/toward.z, offset_y-toward.y/toward.z, 0))
            hit, _, _, _, obj, _ = s.ray_cast(dg, p + Vector((0, 0, .001)), toward)
            assert (obj.name if hit else None) == ('Static Caster' if i == (f == 24) else None), (name, f, i)
            visible, _, _, _, obj, _ = s.ray_cast(dg, cam.matrix_world.translation, p-cam.matrix_world.translation)
            assert visible and obj.name == 'Receiver', (name, f, i)
            q = world_to_camera_view(s, cam, p)
            picks.append([int(q.x*w), int((1-q.y)*h)])
        frames.append(picks)
    assert frames[0] != frames[1] == frames[2]
    motion_oracle[name] = dict(samples=frames, base=base, direct=[c*toward.z for c in radiance])
(out / 'motion-oracle.json').write_text(json.dumps(motion_oracle))

# 1,500 sampled poses, changing on every frame: 1,500 camera draws and
# 1,500 shadow draws. Exactly 10,000 triangles fit the default 30M budget.
bpy.ops.wm.open_mainfile(filepath=str(out / 'solid.blend'))
s = bpy.context.scene
s.frame_end = 1521
for obj in tuple(s.objects):
    if obj.type == 'MESH':
        bpy.data.objects.remove(obj, do_unlink=True)
budget_mesh = None
for n in (10000, 10001):
    mesh = bpy.data.meshes.new(f'{n} casters')
    verts = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)] * 5000
    faces = [(4*i, 4*i+1, 4*i+2, 4*i+3) for i in range(5000)]
    if n == 10001:
        verts.extend(verts[:3])
        faces.append((20000, 20001, 20002))
    mesh.from_pydata(verts, [], faces)
    if budget_mesh is None:
        budget_mesh = bpy.data.objects.new('Budget caster', mesh)
        s.collection.objects.link(budget_mesh)
        for f, x in ((22, 0), (1521, 1.1)):
            budget_mesh.location.x = x
            budget_mesh.keyframe_insert(data_path='location', frame=f)
    else:
        budget_mesh.data = mesh
    s.frame_set(21)
    save(f'budget-{n}', compress=True)
