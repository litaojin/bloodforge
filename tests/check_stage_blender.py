"""Run in the optional Blender environment, as an external GLB receiver only."""
import json
import math
from pathlib import Path
import sys

import bpy


def assert_vec(value, expected, label):
    assert len(value) == len(expected) and all(math.isclose(a,b,abs_tol=2e-4) for a,b in zip(value, expected)), (label, list(value), expected)


def main(source, reverse):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = 24
    bpy.context.scene.render.fps_base = 1
    bpy.context.scene.frame_start = 0
    assert 'FINISHED' in bpy.ops.import_scene.gltf(filepath=str(source.resolve()))
    scene = bpy.context.scene
    objects = scene.objects
    for name in ('Wide', 'Follow'):
        assert objects[name].type == 'CAMERA'
    assert objects['Key'].data.type == 'POINT' and objects['Fill'].data.type == 'SUN'
    assert objects['ActorHead'].parent == objects['Walker']
    floor = objects['Floor']
    assert floor.data.uv_layers
    material = floor.data.materials[0]
    images = [n.image for n in material.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image]
    assert images and list(images[0].size) == [512,384]
    positions = []
    for frame, actor_expected, camera_expected in (
        (0, [-2.8,0.9,0], [-3,-3.5,2.3]),
        (36, [-0.6,0,0], [-1,-3.6,2.3]),
        (72, [1,-0.11,0], [0.55,-3.55,2.3]),
    ):
        scene.frame_set(frame)
        actor = objects['Walker'].matrix_world.translation
        camera = objects['Follow'].matrix_world.translation
        assert_vec(actor,actor_expected,('Walker',frame))
        assert_vec(camera,camera_expected,('Follow',frame))
        assert_vec(objects['Wide'].matrix_world.translation,[3,-7.6,4.7],('Wide',frame))
        positions.append({'frame':frame,'actor':list(actor),'follow':list(camera)})
    # Bake one full scene timeline with Blender's own writer.
    scene.frame_end = 72
    scene.frame_set(0)
    result = bpy.ops.export_scene.gltf(filepath=str(reverse.resolve()), export_format='GLB',
                                       export_cameras=True, export_lights=True, export_animations=True,
                                       export_animation_mode='SCENE', export_anim_scene_split_object=False)
    assert 'FINISHED' in result and reverse.is_file()
    print(json.dumps({'blender':bpy.app.version_string, 'positions':positions, 'uv':len(floor.data.uv_layers), 'image':list(images[0].size), 'reverse':str(reverse)}))


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
