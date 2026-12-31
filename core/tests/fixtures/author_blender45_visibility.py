"""Author animated meshes, then reopen to derive independent static-pose controls."""
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector


def author(out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.render.fps = 24
    scene.render.resolution_x, scene.render.resolution_y = 160, 96
    scene.render.resolution_percentage = 100
    scene.frame_start, scene.frame_end = 10, 15
    scene.world = None

    def obj(name, data, location):
        item = bpy.data.objects.new(name, data)
        scene.collection.objects.link(item)
        item.location = location
        return item

    def quad(name, extent, location, emission):
        x, y = extent
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)], [], [(0, 1, 2, 3)])
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        shader = mat.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = (.65, .65, .65, 1)
        shader.inputs['Roughness'].default_value = .7
        shader.inputs['Emission Color'].default_value = (*emission, 1)
        shader.inputs['Emission Strength'].default_value = 4
        mesh.materials.append(mat)
        return obj(name, mesh, location)

    scene.camera = obj('A', bpy.data.cameras.new('A'), (0, 0, 6))
    scene.camera.data.lens = 35
    cut = obj('B', bpy.data.cameras.new('B'), (.25, 0, 6))
    cut.data.lens = 38
    scene.timeline_markers.new('A', frame=10).camera = scene.camera
    scene.timeline_markers.new('B', frame=15).camera = cut
    light = bpy.data.lights.new('Red point', 'POINT')
    light.color, light.energy = (1, 0, 0), 140
    obj('Red point', light, (2, 0, 4))
    quad('Receiver', (4, 3), (0, 0, 0), (0, 0, 0))
    caster = quad('Moving green caster', (.375, .75), (1, 0, 2), (0, 1, 0))
    marker = quad('Fixed blue marker', (.25, .375), (-1, 0, 1), (0, 0, 1))

    for frame, hidden in ((10, True), (12, False), (13, True), (15, False)):
        caster.hide_render = hidden
        caster.keyframe_insert(data_path='hide_render', frame=frame)
        # Contradict render visibility on purpose; this UI lane must not drive rays.
        caster.hide_viewport = not hidden
        caster.keyframe_insert(data_path='hide_viewport', frame=frame)
        marker.hide_render = not hidden
        marker.keyframe_insert(data_path='hide_render', frame=frame)
    for frame, x in ((10, 1.25), (12, 1), (14, 1.5), (15, .75)):
        caster.location.x = x
        caster.keyframe_insert(data_path='location', index=0, frame=frame)
    scene.frame_set(11)
    assert caster.hide_render and not marker.hide_render
    for name in ('raw', 'zstd'):
        bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{name}.blend'), compress=name == 'zstd')
    curve = caster.animation_data.action.layers[0].strips[0].channelbag(caster.animation_data.action_slot).fcurves.find('hide_render')
    curve.keyframe_points[0].interpolation = 'LINEAR'
    bpy.ops.wm.save_as_mainfile(filepath=str(out / 'nonconstant.blend'))
    curve.keyframe_points[0].interpolation = 'CONSTANT'
    curve.keyframe_points[0].co.y = .25
    bpy.ops.wm.save_as_mainfile(filepath=str(out / 'nonboolean.blend'))


def reopen(out, encoding):
    bpy.context.preferences.filepaths.save_version = 0
    source = bpy.data.filepath
    rows = []
    for frame in range(11, 16):
        bpy.ops.wm.open_mainfile(filepath=source)
        scene = bpy.context.scene
        scene.frame_set(frame)
        caster = scene.objects['Moving green caster']
        marker = scene.objects['Fixed blue marker']
        assert caster.hide_viewport != caster.hide_render
        def pixel(p):
            ndc = world_to_camera_view(scene, scene.camera, Vector(p))
            return int(160 * ndc.x), int(96 * (1 - ndc.y))
        x = caster.location.x
        rows.append(dict(frame=frame, cut=scene.camera.name, x=x, caster=not caster.hide_render,
                         marker=not marker.hide_render, primary=pixel((x, 0, 2)),
                         blue=pixel((-1, 0, 1)), shadow=pixel((2*x - 2, 0, 0)),
                         bounce=pixel((2*x - 2, .4, 0))))
        if encoding != 'raw':
            continue
        for item in (caster, marker):
            hidden, location = item.hide_render, item.location.copy()
            item.animation_data_clear()
            item.hide_render, item.hide_viewport, item.location = hidden, False, location
        bpy.ops.wm.save_as_mainfile(filepath=str(out / f'baked-{frame}.blend'))
    (out / f'{encoding}.json').write_text(json.dumps(rows))


assert bpy.app.version == (4, 5, 18), bpy.app.version_string
mode, target, *extra = sys.argv[sys.argv.index('--') + 1:]
(author if mode == 'author' else reopen)(Path(target), *extra)
