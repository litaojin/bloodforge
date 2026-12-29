"""Regenerate native-beauty test inputs with Blender 5.2 bpy (test-time only)."""
from pathlib import Path
import struct
import sys
import tempfile
import zlib

import bpy


def plane(name, x, material):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(x-0.7, -.8, 0), (x+.7, -.8, 0), (x+.7, .8, 0), (x-.7, .8, 0)], [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new(name='AuthoredUV')
    for record, xy in zip(uv.data, [(0, 0), (1, 0), (1, 1), (0, 1)]):
        record.uv = xy
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(material)
    return obj


def material(name, rgb):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (*rgb, 1)
    bsdf.inputs['Roughness'].default_value = .68
    bsdf.inputs['Metallic'].default_value = .15
    return mat, bsdf


def png():
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    # Top row green, bottom row blue; PNG rows run opposite Blender V.
    pixels = b''.join(bytes([0]) + bytes(rgb)*8 for rgb in [(0, 255, 0)]*4 + [(0, 0, 255)]*4)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', 8, 8, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')


def save(dest, light_kind, codec=None, hidden=False):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = None
    scene.render.resolution_x, scene.render.resolution_y = 96, 64
    scene.render.resolution_percentage = 100
    scene.frame_set(23)
    cam = bpy.data.objects.new('Front', bpy.data.cameras.new('Perspective'))
    cam.location = (0, 0, 4)
    cam.data.lens = 40
    scene.collection.objects.link(cam)
    scene.camera = cam
    alt = bpy.data.objects.new('Offset', cam.data)
    alt.location = (.7, 0, 4)
    scene.collection.objects.link(alt)
    flat, _ = material('Red constant', (.8, .025, .015))
    tile, bsdf = material('Blue-green tile', (.8, .025, .015))
    plane('Left', -.78, flat)
    plane('Right', .78, tile)
    if codec:
        image_data = png() if codec == 'png' else Path(__file__).with_name('author-tile.jpg').read_bytes()
        with tempfile.TemporaryDirectory(dir=dest) as directory:
            external = Path(directory) / f'tile.{codec}'
            external.write_bytes(image_data)
            image = bpy.data.images.load(str(external))
            image.pack()
        node = tile.node_tree.nodes.new('ShaderNodeTexImage')
        node.image = image
        tile.node_tree.links.new(node.outputs['Color'], bsdf.inputs['Base Color'])
    if light_kind == 'INDIRECT':
        # No World or lamp. The small gray receiver at the center gets light
        # only after a secondary ray hits the nearby off-center emissive card.
        plain, gray = material('Gray receiver', (.7, .7, .7))
        gray.inputs['Metallic'].default_value = 0
        receiver = bpy.data.objects['Left']
        receiver.location.x = .78
        receiver.data.materials[0] = plain
        bpy.data.objects.remove(bpy.data.objects['Right'], do_unlink=True)
        em, node = material('Orange emissive bounce card', (0, 0, 0))
        node.inputs['Emission Color'].default_value = (1, .45, .1, 1)
        node.inputs['Emission Strength'].default_value = 7
        near = plane('Emission card', 1.65, em)
        near.location.z = 1.0
        near.scale.y = 2
        bpy.ops.wm.save_as_mainfile(filepath=str(dest / 'beauty-indirect.blend'), compress=True)
        return
    light = bpy.data.objects.new('Only light', bpy.data.lights.new('Saved emitter', light_kind))
    light.location = (0, 0, 2.6)
    light.data.energy = 3 if light_kind == 'SUN' else 500
    if light_kind == 'AREA':
        light.data.shape = 'RECTANGLE'
        light.data.size, light.data.size_y = 1.2, .4
    scene.collection.objects.link(light)
    light.hide_render = hidden
    name = 'dark' if hidden else (codec or light_kind.lower())
    bpy.ops.wm.save_as_mainfile(filepath=str(dest / f'beauty-{name}.blend'), compress=True)


if __name__ == '__main__':
    out = Path(sys.argv[-1]).resolve()
    bpy.context.preferences.filepaths.save_version = 0
    # author-tile.jpg uses the same 8×8 RGB pixels as png(), quality 95,
    # no subsampling. The temporary external texture is gone before saving.
    for kind, codec, hidden in [('POINT', None, False), ('POINT', None, True), ('SUN', None, False),
                                ('AREA', 'png', False), ('AREA', 'jpg', False), ('INDIRECT', None, False)]:
        save(out, kind, codec, hidden)
