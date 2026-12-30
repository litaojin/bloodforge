"""Generate normals-winding.blend with Blender 5.2 bpy (developer tool only)."""
from pathlib import Path
import sys

import bpy

assert bpy.app.version[:2] == (5, 2)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.resolution_x = scene.render.resolution_y = 64
scene.render.resolution_percentage = 100
scene.frame_end = scene.frame_start
camera = bpy.data.objects.new('Front', bpy.data.cameras.new('Perspective'))
scene.collection.objects.link(camera)
scene.camera = camera
camera.data.lens, camera.data.sensor_width, camera.data.clip_start = 18, 36, 1

mesh = bpy.data.meshes.new('Triangle')
mesh.from_pydata([(-1, -1, 0), (1, -1, 1), (0, 1, 0)], [], [(0, 1, 2)])
mesh.polygons[0].use_smooth = True
item = bpy.data.objects.new('Mirrored oblique triangle', mesh)
item.location = (0, 0, -3)
item.scale = (-1.5, .75, .5)
scene.collection.objects.link(item)
bpy.context.preferences.filepaths.save_version = 0
output = str(Path(sys.argv[-1]).resolve())
bpy.ops.wm.save_as_mainfile(filepath=output, compress=True)
bpy.ops.wm.open_mainfile(filepath=output)
item = bpy.context.scene.objects['Mirrored oblique triangle']
assert [tuple(item.matrix_world @ v.co) for v in item.data.vertices] == [
    (1.5, -.75, -3), (-1.5, -.75, -2.5), (0, .75, -3),
]
assert tuple(item.data.polygons[0].vertices) == (0, 1, 2)
assert item.data.polygons[0].use_smooth
