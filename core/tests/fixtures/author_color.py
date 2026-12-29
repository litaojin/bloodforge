"""Regenerate color snapshot fixtures with Blender 5.2 bpy (test-time only)."""
from pathlib import Path
import struct
import sys
import tempfile
import zlib

import bpy

VERTICES = ((-.4, -.4, -.5), (1.6, -1.6, -4), (0, 1.6, -3))
UV = ((.1, .1), (.85, .15), (.45, .9))
# Top-first PNG rows; make the channels and the two UV axes distinguishable.
TEXELS = (((229, 23, 42), (12, 180, 77)), ((51, 79, 205), (221, 160, 8)))


def png():
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    pixels = b''.join(bytes([0, *row[0], *row[1]]) for row in TEXELS)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>2I5B', 2, 2, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')


def mesh_object(name, vertices, uv, material, collection):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], [tuple(range(len(vertices)))])
    if uv:
        layer = mesh.uv_layers.new(name='AuthoredUV')
        for corner, value in zip(layer.data, uv):
            corner.uv = value
    mesh.materials.append(material)
    collection.objects.link(bpy.data.objects.new(name, mesh))


def save(dest, reverse):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = None
    scene.frame_set(31)
    scene.render.resolution_x = scene.render.resolution_y = 96
    camera = bpy.data.objects.new('Front', bpy.data.cameras.new('Perspective'))
    camera.data.lens, camera.data.sensor_width, camera.data.clip_start = 18, 36, 1
    scene.collection.objects.link(camera)
    scene.camera = camera

    material = bpy.data.materials.new('Packed tile')
    tree = material.node_tree
    bsdf = tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (.9, .01, .2, 1)
    image_node = tree.nodes.new('ShaderNodeTexImage')
    with tempfile.TemporaryDirectory(dir=dest) as scratch:
        source = Path(scratch) / 'tile.png'
        source.write_bytes(png())
        image_node.image = bpy.data.images.load(str(source))
        image_node.image.pack()
    tree.links.new(tree.nodes.new('ShaderNodeTexCoord').outputs['UV'], image_node.inputs['Vector'])
    tree.links.new(image_node.outputs['Color'], bsdf.inputs['Base Color'])

    flat = bpy.data.materials.new('Unsupported graph with saved diffuse fallback')
    flat.diffuse_color = (.02, .4, .85, 1)
    tree = flat.node_tree
    tree.nodes.remove(tree.nodes.get('Principled BSDF'))
    tree.links.new(tree.nodes.new('ShaderNodeBsdfDiffuse').outputs['BSDF'], tree.nodes.get('Material Output').inputs['Surface'])
    meshes = [
        ('Tilted clipped tile', VERTICES, UV, material),
        ('Occluder', ((.1, -.35, -1.2), (.5, -.35, -1.2), (.5, 0, -1.2), (.1, 0, -1.2)), None, flat),
    ]
    for name, xyz, uv, mat in (reversed(meshes) if reverse else meshes):
        mesh_object(name, xyz, uv, mat, scene.collection)
    bpy.context.preferences.filepaths.save_version = 0
    name = 'color-reversed.blend' if reverse else 'color.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(dest / name), compress=True)


def save_targets(dest, name, engine):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = engine
    scene.world = None
    scene.render.resolution_x, scene.render.resolution_y = 96, 64
    camera = bpy.data.objects.new('Front', bpy.data.cameras.new('Perspective'))
    camera.location = (0, 0, 4)
    camera.data.lens = 40
    scene.collection.objects.link(camera)
    scene.camera = camera

    red, yellow, blue = (1, 0, 0), (1, 1, 0), (0, 0, 1)
    magenta, cyan = (1, 0, 1), (0, 1, 1)
    cases = [
        ('Eevee only', -.78, .48, [('EEVEE', red)], (0, None, None)),
        ('Exact before active All', .78, .48, [('ALL', yellow), ('CYCLES', blue), ('EEVEE', red)], (2, 1, 0)),
        ('Cycles only', -.78, -.48, [('CYCLES', magenta)], (None, 0, None)),
        ('All fallback', .78, -.48, [('CYCLES', yellow), ('ALL', cyan)], (1, 0, 1)),
    ]
    for label, x, y, cases_by_target, expected in cases:
        material = bpy.data.materials.new(label)
        material.diffuse_color = (0, 1, 0, 1)
        tree = material.node_tree
        tree.nodes.clear()
        outputs = []
        for target, rgb in cases_by_target:
            output = tree.nodes.new('ShaderNodeOutputMaterial')
            output.target = target
            outputs.append(output)
            bsdf = tree.nodes.new('ShaderNodeBsdfPrincipled')
            bsdf.inputs['Base Color'].default_value = (*rgb, 1)
            tree.links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])
        outputs[0].is_active_output = True
        for target, index in zip(('EEVEE', 'CYCLES', 'ALL'), expected):
            assert tree.get_output_node(target) == (None if index is None else outputs[index])
        assert [node.is_active_output for node in outputs] == [True] + [False] * (len(outputs) - 1)
        coords = [(x + dx, y + dy, 0) for dx, dy in ((-.6, -.38), (.6, -.38), (.6, .38), (-.6, .38))]
        mesh_object(label, coords, None, material, scene.collection)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(dest / f'color-target-{name}.blend'), compress=True)


if __name__ == '__main__':
    out = Path(sys.argv[-1]).resolve()
    for reverse in (False, True):
        save(out, reverse)
    for name, engine in (('eevee', 'BLENDER_EEVEE'), ('cycles', 'CYCLES'), ('workbench', 'BLENDER_WORKBENCH')):
        save_targets(out, name, engine)
