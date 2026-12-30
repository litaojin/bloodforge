"""Author and reopen a neutral, packed-PNG Bevel video fixture in Blender 5.2.3.

Run with isolated Blender directories and HOME=/, passing an output directory.
The authored fold comes from this directory's video-bevel-three.blend.
"""
import json
from pathlib import Path
import struct
import sys
import zlib

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform

assert bpy.app.version == (5, 2, 3)
out = Path(sys.argv[-1]).resolve(strict=True)
source = Path(__file__).with_name('video-bevel-three.blend')
bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
fold = scene.objects['Fold']
mesh = fold.data
bevel = fold.modifiers[0]
assert (len(mesh.loops), len(mesh.materials), len(mesh.uv_layers), bevel.type,
        bevel.segments, bevel.offset_type, bevel.material) == (8, 3, 0, 'BEVEL', 3, 'OFFSET', 2), 'unexpected fold template'
bpy.data.objects.remove(scene.objects['Depth Witness'], do_unlink=True)
uv = mesh.uv_layers.new(name='Band UV')
for i, loop in enumerate(mesh.loops):
    p = mesh.vertices[loop.vertex_index].co
    uv.uv[i].vector = (.5, .5 + .375*p.y/.78)


def chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


# Opaque, metadata-free RGB PNG; top rows are red, bottom rows blue.
red, blue = (244, 32, 19), (25, 49, 239)
rows = b''.join(b'\0' + bytes(rgb)*4 for rgb in (red, red, blue, blue))
png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 4, 4, 8, 2, 0, 0, 0))
       + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
image = bpy.data.images.new('Strip Bands', width=4, height=4)
image.source = 'FILE'
image.filepath = '//strip-bands.png'
image.pack(data=png, data_len=len(png))
image.colorspace_settings.name = 'sRGB'
mat = mesh.materials[2]
node = mat.node_tree.nodes.new('ShaderNodeTexImage')
node.image = image
mat.node_tree.links.new(node.outputs['Color'], mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
path = out / 'video-bevel-textured.blend'
bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)

# Use the reopened saved binding, evaluated Blender geometry and saved camera, not
# BloodForge topology/raster output. Choose only uniform texel plateaux well inside
# generated strip surfaces, so interpolation/codec edges cannot define the oracle.
bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
scene = bpy.context.scene
fold = scene.objects['Fold']
assert set(p.material_index for p in fold.data.polygons) == {0, 1}
assert fold.modifiers[0].segments == 3 and fold.modifiers[0].material == 2
mat = fold.material_slots[2].material
surface = mat.node_tree.get_output_node('EEVEE').inputs['Surface'].links[0].from_node
link, = surface.inputs['Base Color'].links
image = link.from_node.image
assert link.from_socket.name == 'Color' and not link.from_node.inputs['Vector'].is_linked
assert (link.from_node.projection, link.from_node.interpolation, link.from_node.extension) == ('FLAT', 'Linear', 'REPEAT')
assert image.source == 'FILE' and image.filepath == '//strip-bands.png'
assert image.colorspace_settings.name == 'sRGB' and bytes(image.packed_file.data) == png
assert tuple(round(c*255) for c in image.pixels[0:3]) == blue
assert tuple(round(c*255) for c in image.pixels[48:51]) == red
ob = fold.evaluated_get(bpy.context.evaluated_depsgraph_get())
mesh = ob.data
assert len(mesh.loops) == 20 > len(fold.data.loops) == 8
mesh.calc_loop_triangles()
triangles = list(mesh.loop_triangles)
vertices = [ob.matrix_world @ v.co for v in mesh.vertices]
bvh = BVHTree.FromPolygons(vertices, [t.vertices[:] for t in triangles], all_triangles=True)
uv, = (layer for layer in mesh.uv_layers if layer.active_render)
assert uv.active_render
cam = scene.camera
origin = cam.matrix_world.translation
rotation = cam.matrix_world.to_quaternion()
corners = cam.data.view_frame(scene=scene)
x0, x1 = min(c.x for c in corners), max(c.x for c in corners)
y0, y1 = min(c.y for c in corners), max(c.y for c in corners)
w, h = scene.render.resolution_x, scene.render.resolution_y
pixels = {}
for y in range(h):
    for x in range(w):
        ray = rotation @ Vector((x0+(x+.5)*(x1-x0)/w, y1-(y+.5)*(y1-y0)/h, corners[0].z)).normalized()
        hit, _, index, _ = bvh.ray_cast(origin, ray)
        if index is None or triangles[index].material_index != 2:
            continue
        tri = triangles[index]
        v = barycentric_transform(hit, *(vertices[k] for k in tri.vertices),
                                  *(Vector((*uv.uv[k].vector, 0)) for k in tri.loops)).y
        if v < .34:
            pixels[x, y] = 'blue'
        elif v > .66:
            pixels[x, y] = 'red'
bands = {}
for name, rgb in [('blue', blue), ('red', red)]:
    points = [(x,y) for (x,y), band in pixels.items() if band == name and
              all(pixels.get((x+dx,y+dy)) == name for dx in range(-4,5) for dy in range(-4,5))]
    assert len(points) > 256, (name, len(points))
    bands[name] = dict(rgb=rgb, pixels=[points[len(points)*i//8] for i in range(1,8)])
(out / 'video-bevel-textured-oracle.json').write_text(json.dumps(dict(width=w, height=h, fps=scene.render.fps,
    source_corners=len(fold.data.loops), evaluated_corners=len(mesh.loops), strip_slot=2, bands=bands),
    separators=(',', ':')) + '\n')
