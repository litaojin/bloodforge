"""Generate depth-scaled.blend with Blender 5.2 bpy (developer tool only)."""
from pathlib import Path
import sys

import bpy

assert bpy.app.version[:2] == (5, 2)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = .25
scene.render.resolution_x, scene.render.resolution_y = 64, 48
scene.render.resolution_percentage = 100
scene.frame_end = scene.frame_start
camera = bpy.data.objects.new('Front', bpy.data.cameras.new('Perspective'))
scene.collection.objects.link(camera)
scene.camera = camera
camera.data.lens, camera.data.sensor_width = 18, 36
camera.data.clip_start, camera.data.clip_end = 1, 4
for name, left, right, z in [('In range', -.75, -.1, 2), ('Beyond far', .1, .75, 5)]:
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(left*z, -.5*z, -z), (right*z, -.5*z, -z),
                      (right*z, .5*z, -z), (left*z, .5*z, -z)], [], [(0, 1, 2, 3)])
    scene.collection.objects.link(bpy.data.objects.new(name, mesh))
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(Path(sys.argv[-1]).resolve()), compress=True)
