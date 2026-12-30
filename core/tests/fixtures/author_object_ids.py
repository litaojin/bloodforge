"""Generate object-ids.blend with Blender 5.2 bpy (developer tool only)."""
from pathlib import Path
import sys

import bpy

assert bpy.app.version[:2] == (5, 2)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.resolution_x = scene.render.resolution_y = 96
scene.render.resolution_percentage = 100
scene.render.fps = 4
scene.frame_start, scene.frame_end = 7, 10


def place(name, data, where):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = where
    return obj


for frame, name, where in [(7, 'First', (0, 0, 0)), (9, 'Cut', (.8, .47, 0))]:
    camera = place(name, bpy.data.cameras.new(name), where)
    camera.data.lens, camera.data.sensor_width = 18, 36
    camera.data.clip_start, camera.data.clip_end = .5, 8
    scene.timeline_markers.new(name, frame=frame).camera = camera
    if frame == 7:
        scene.camera = camera

quad = bpy.data.meshes.new('Shared quad')
quad.from_pydata([(-.91, -.79, 0), (.83, -.79, 0), (.83, .71, 0), (-.91, .71, 0)], [], [(0, 1, 2, 3)])
volume = quad.copy()
material = bpy.data.materials.new('Volume only')
material.use_nodes = True
nodes = material.node_tree.nodes
nodes.clear()
output = nodes.new('ShaderNodeOutputMaterial')
fog = nodes.new('ShaderNodeVolumePrincipled')
material.node_tree.links.new(fog.outputs['Volume'], output.inputs['Volume'])
volume.materials.append(material)
# A small conservative volume-only fallback must not hide the coplanar tie oracle.
place('Fog', volume, (.19, .16, -1.5)).scale = (.22, .22, 1)
# Out of name order, with a shared mesh and a first-wins coplanar depth tie.
rear = place('Zulu rear', quad, (-.55, .13, -3))
place('Alpha front', quad, (.37, -.11, -2))
place('Tie', quad, (.37, -.11, -2))
place('Hidden', quad, (.19, .16, -1)).hide_render = True
nested = bpy.data.collections.new('Second link')
scene.collection.children.link(nested)
nested.objects.link(rear)
scene.frame_set(7)
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(Path(sys.argv[-1]).resolve()), compress=True)
