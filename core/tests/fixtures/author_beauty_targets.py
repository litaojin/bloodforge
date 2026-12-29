"""Run with Blender 5.2 bpy to regenerate the output-target fixtures beside this file."""
from pathlib import Path

import bpy

from author_beauty import material, plane


RED = (1, 0, 0)
GREEN = (0, 1, 0)
BLUE = (0, 0, 1)


def outputs(tree, kind, cases, active, expected):
    tree.nodes.clear()
    sinks = []
    for target, rgb in cases:
        sink = tree.nodes.new(f'ShaderNodeOutput{kind}')
        sink.target = target
        sinks.append(sink)
        if kind == 'Material':
            source = tree.nodes.new('ShaderNodeBsdfPrincipled')
            source.inputs['Base Color'].default_value = (0, 0, 0, 1)
            source.inputs['Emission Color'].default_value = (*rgb, 1)
            source.inputs['Emission Strength'].default_value = 4
        else:
            source = tree.nodes.new('ShaderNodeBackground')
            source.inputs['Color'].default_value = (*rgb, 1)
            source.inputs['Strength'].default_value = .4
        tree.links.new(source.outputs[0], sink.inputs['Surface'])
    sinks[active].is_active_output = True
    assert tree.get_output_node('CYCLES') == (None if expected is None else sinks[expected])
    assert [n.is_active_output for n in sinks] == [i == active for i in range(len(sinks))]


def save(name, world_case, left_case, right_case):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.render.resolution_x, scene.render.resolution_y = 96, 64
    scene.render.resolution_percentage = 100
    camera = bpy.data.objects.new('Front', bpy.data.cameras.new('Perspective'))
    camera.location = (0, 0, 4)
    camera.data.lens = 40
    scene.collection.objects.link(camera)
    scene.camera = camera
    for label, x, case in [('Left', -.78, left_case), ('Right', .78, right_case)]:
        mat, _ = material(label, (0, 0, 0))
        mat.diffuse_color = (0, 0, 0, 1)
        outputs(mat.node_tree, 'Material', *case)
        plane(label, x, mat)
    scene.world = bpy.data.worlds.new('Targeted World')
    outputs(scene.world.node_tree, 'World', *world_case)
    dest = Path(__file__).with_name(f'beauty-target-{name}.blend').resolve()
    bpy.ops.wm.save_as_mainfile(filepath=str(dest), compress=True)


if __name__ == '__main__':
    exact = ([('ALL', RED), ('CYCLES', GREEN), ('EEVEE', BLUE)], 0, 1)
    exact_tie = ([('CYCLES', RED), ('CYCLES', GREEN), ('ALL', BLUE)], 1, 1)
    fallback = ([('EEVEE', RED), ('ALL', BLUE), ('ALL', GREEN)], 0, 1)
    fallback_tie = ([('ALL', RED), ('ALL', GREEN), ('EEVEE', BLUE)], 1, 1)
    eevee_only = ([('EEVEE', RED)], 0, None)
    save('exact', exact, exact, exact_tie)
    save('fallback', fallback, fallback, fallback_tie)
    save('eevee-only', eevee_only, eevee_only, fallback_tie)
