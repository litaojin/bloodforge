"""Author genuine Blender 5.2 test files and projection oracle (not runtime code)."""
import json
from pathlib import Path
import sys
import tempfile

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from author_color import png as packed_tile_png


def author(dest, raw):
    assert bpy.app.version[:2] == (5, 2)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.world = None
    scene.render.resolution_x, scene.render.resolution_y = 128, 96
    scene.render.fps = 4
    scene.frame_start, scene.frame_end = 11, 15
    camera = bpy.data.objects.new('Animated perspective', bpy.data.cameras.new('Perspective'))
    scene.collection.objects.link(camera)
    scene.camera = camera
    camera.data.lens = 35
    camera.rotation_mode = 'XYZ'
    camera.location = (-.65, .05, 5)
    camera.rotation_euler = (.04, -.04, -.15)
    for frame, x, euler in ((11, -.65, (.04, -.04, -.15)), (15, .55, (.16, .08, .20))):
        camera.location.x = x
        camera.rotation_euler = euler
        camera.keyframe_insert('location', index=0, frame=frame)
        camera.keyframe_insert('rotation_euler', frame=frame)
    anim = camera.animation_data
    curves = anim.action.layers[0].strips[0].channelbag(anim.action_slot).fcurves
    for curve in curves:
        for point in curve.keyframe_points:
            point.interpolation = 'CONSTANT' if curve.data_path == 'rotation_euler' and curve.array_index == 0 else 'LINEAR'
    quads = [((-.95, -.45, 0), (-.18, -.45, 0), (-.18, .24, 0), (-.95, .24, 0)),
             ((.19, .05, -.4), (.85, .05, -.4), (.85, .78, -.4), (.19, .78, -.4))]
    for i, quad in enumerate(quads):
        name = f'Quad {i}'
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(quad, [], [(0, 1, 2, 3)])
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        mat = bpy.data.materials.new(name)
        mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (
            (1, .015, .02, 1) if i == 0 else (.01, .8, .03, 1))
        mesh.materials.append(mat)
    samples = []
    for f in (11, 12, 13, 14, 15):
        scene.frame_set(f)
        evaluated = camera.evaluated_get(bpy.context.evaluated_depsgraph_get())
        samples.append({'frame': f, 'matrix': [list(row) for row in evaluated.matrix_world],
                        'uv': [[list(world_to_camera_view(scene, evaluated, Vector(v))[:2]) for v in q]
                               for q in quads]})
    (dest / 'camera-video-oracle.json').write_text(json.dumps({'blender': bpy.app.version_string,
                                                               'samples': samples}, indent=2) + '\n')

    def save(name, compress=True, where=dest):
        bpy.ops.wm.save_as_mainfile(filepath=str(where / f'camera-video-{name}.blend'), compress=compress)

    # The saved frame is deliberately neither the start nor end.
    scene.frame_set(13)
    save('direct')
    if raw:
        save('raw', False, raw)
    curve = curves[0]
    old = curve.keyframe_points[0].interpolation
    curve.keyframe_points[0].interpolation = 'BEZIER'
    save('bezier')
    curve.keyframe_points[0].interpolation = old
    camera.data.animation_data_create().action = bpy.data.actions.new('Lens-only action')
    camera.data.keyframe_insert('lens', frame=11)
    save('lens')
    camera.data.animation_data_clear()
    marker = scene.timeline_markers.new('Cut', frame=12)
    marker.camera = camera
    save('cut')
    scene.timeline_markers.remove(marker)
    parent = bpy.data.objects.new('Parent', None)
    scene.collection.objects.link(parent)
    camera.parent = parent
    save('parent')
    camera.parent = None
    bpy.data.objects.remove(parent, do_unlink=True)
    track = anim.nla_tracks.new()
    track.strips.new('Additional animation', 11, anim.action)
    save('nla')
    anim.nla_tracks.remove(track)
    mat = bpy.data.materials['Quad 0']
    mat.diffuse_color = (.8, .01, .02, 1)
    mat.keyframe_insert('diffuse_color', frame=11)
    mat.diffuse_color = (.01, .03, .8, 1)
    mat.keyframe_insert('diffuse_color', frame=15)
    save('material')
    mat.animation_data_clear()
    socket = mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color']
    socket.default_value = (1, .015, .02, 1)
    socket.keyframe_insert('default_value', frame=11)
    socket.default_value = (.01, .03, .8, 1)
    socket.keyframe_insert('default_value', frame=15)
    scene.frame_set(13)
    save('node-color')
    mat.node_tree.animation_data_clear()
    quad = bpy.data.objects['Quad 0']
    quad.hide_render = False
    quad.keyframe_insert('hide_render', frame=11)
    quad.hide_render = True
    quad.keyframe_insert('hide_render', frame=13)
    scene.frame_set(13)
    save('mesh')

    bpy.ops.wm.open_mainfile(filepath=str(dest / 'camera-video-direct.blend'))
    anim = bpy.context.scene.camera.animation_data
    curves = anim.action.layers[0].strips[0].channelbag(anim.action_slot).fcurves
    constant = next(c for c in curves if c.data_path == 'rotation_euler' and c.array_index == 0)
    constant.keyframe_points[1].co.x = 14.00005
    constant.update()
    point = constant.keyframe_points[1]
    assert 14 < point.co.x < 14.0001
    assert abs(constant.evaluate(14) - point.co.y) < 1e-6
    save('fractional')

    # Three broad layers in a title-card backdrop. At 4K one frame is fine,
    # but the full clip requires more raster coverage work than the job cap.
    bpy.ops.wm.open_mainfile(filepath=str(dest / 'camera-video-direct.blend'))
    scene = bpy.context.scene
    for z in (-1, -2, -3):
        mesh = bpy.data.meshes.new(f'Backdrop {z}')
        mesh.from_pydata([(-12,-12,z), (12,-12,z), (12,12,z), (-12,12,z)], [], [(0, 1, 2, 3)])
        scene.collection.objects.link(bpy.data.objects.new(mesh.name, mesh))
    save('backdrop')

    bpy.ops.wm.open_mainfile(filepath=str(dest / 'camera-video-direct.blend'))
    mesh = bpy.data.meshes['Quad 0']
    for corner in mesh.uv_layers.new(name='Packed tile').data:
        corner.uv = (.25, .25)  # Center of the blue texel (bottom left).
    tree = mesh.materials[0].node_tree
    node = tree.nodes.new('ShaderNodeTexImage')
    with tempfile.TemporaryDirectory(dir=dest) as scratch:
        image_path = Path(scratch) / 'tile.png'
        image_path.write_bytes(packed_tile_png())
        node.image = bpy.data.images.load(str(image_path))
        node.image.pack()
    tree.links.new(node.outputs['Color'], tree.nodes.get('Principled BSDF').inputs['Base Color'])
    save('packed')


if __name__ == '__main__':
    author(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None)
