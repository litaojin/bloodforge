"""Regenerate native World fixtures with Blender 5.2 bpy (test-time only)."""
from math import pi
from pathlib import Path

import bpy

from author_beauty import material, plane


def background(tree, color, strength):
    b = tree.nodes.new('ShaderNodeBackground')
    b.inputs['Color'].default_value = (*color, 1)
    b.inputs['Strength'].default_value = strength
    return b


def gradient(tree, *, unsupported=False):
    link = tree.links.new
    b = background(tree, (0., 1., 0.), .67)
    coord = tree.nodes.new('ShaderNodeTexCoord')
    xyz = tree.nodes.new('ShaderNodeSeparateXYZ')
    mapping = tree.nodes.new('ShaderNodeMapRange')
    mapping.clamp = True
    mapping.interpolation_type = 'SMOOTHERSTEP' if unsupported else 'LINEAR'
    for name, value in zip(('From Min', 'From Max', 'To Min', 'To Max'), (-.85, .75, .08, .90)):
        mapping.inputs[name].default_value = value
    ramp = tree.nodes.new('ShaderNodeValToRGB')
    lo, hi = ramp.color_ramp.elements
    lo.position, lo.color = .16, (.9, .10, .07, 1.)
    hi.position, hi.color = .78, (.04, .25, .85, 1.)
    link(coord.outputs['Normal'], xyz.inputs['Vector'])
    link(xyz.outputs['Z'], mapping.inputs['Value'])
    link(mapping.outputs['Result'], ramp.inputs['Fac'])
    link(ramp.outputs['Color'], b.inputs['Color'])
    return b


def save(case):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.render.resolution_x, scene.render.resolution_y = 96, 64
    scene.render.resolution_percentage = 100
    scene.view_settings.view_transform = 'Standard'
    camera = bpy.data.objects.new('Saved View', bpy.data.cameras.new('Perspective'))
    camera.data.lens = 40
    scene.collection.objects.link(camera)
    scene.camera = camera
    if case in ('camera', 'direct'):
        camera.rotation_euler.x = pi / 2  # look along +Y, image up is +Z
    else:
        camera.location.z = 4  # look down at a +Z facing neutral receiver
        mat, bsdf = material('Neutral receiver', (.7, .7, .7))
        bsdf.inputs['Metallic'].default_value = 0
        plane('Receiver', 0, mat)
    scene.world = bpy.data.worlds.new('Directional Test World')
    scene.world.use_nodes = True
    tree = scene.world.node_tree
    tree.nodes.clear()
    output = tree.nodes.new('ShaderNodeOutputWorld')
    output.target = 'CYCLES'
    output.is_active_output = True
    assert tree.get_output_node('CYCLES') == output
    ramp = gradient(tree, unsupported=case == 'unsupported')
    if case == 'direct':
        tree.links.new(ramp.outputs['Background'], output.inputs['Surface'])
    else:
        light_path = tree.nodes.new('ShaderNodeLightPath')
        mix = tree.nodes.new('ShaderNodeMixShader')
        const = background(tree, (0., 1., 0.) if case == 'camera' else (0., 0., 0.), 1.)
        non_camera, visible = (const, ramp) if case == 'camera' else (ramp, const)
        tree.links.new(light_path.outputs['Is Camera Ray'], mix.inputs['Fac'])
        tree.links.new(non_camera.outputs['Background'], mix.inputs[1])
        tree.links.new(visible.outputs['Background'], mix.inputs[2])
        tree.links.new(mix.outputs['Shader'], output.inputs['Surface'])
    dest = Path(__file__).with_name(f'beauty-world-{case}.blend').resolve()
    bpy.ops.wm.save_as_mainfile(filepath=str(dest), compress=True)


if __name__ == '__main__':
    for variant in ('camera', 'lighting', 'direct', 'unsupported'):
        save(variant)
