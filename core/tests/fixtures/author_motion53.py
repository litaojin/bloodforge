"""Factory Blender 5.3 only. No private inputs; generate both containers at test time."""
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix

out = Path(sys.argv[-1])
assert bpy.app.version[:2] == (5, 3)
s = bpy.context.scene
s.render.resolution_x, s.render.resolution_y = 320, 180
s.render.resolution_percentage = 100
cube = s.objects['Cube']
cube.scale = (.22, .22, .22)
cube.location.x = .65
cube.data.materials.clear()
mat = bpy.data.materials.new('Red')
mat.diffuse_color = (1, 0, 0, 1)
mat.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (1, 0, 0, 1)
cube.data.materials.append(mat)
root = bpy.data.objects.new('Root', None)
s.collection.objects.link(root)
cube.parent = root
cube.matrix_parent_inverse = Matrix.Translation((0, .4, 0))
root.rotation_mode = 'QUATERNION'
for i, x, q in [(1, -2, (1, 0, 0, 0)), (5, 2, (0, 0, 0, 1))]:
    root.location.x = x
    root.rotation_quaternion = q
    root.keyframe_insert('location', frame=i)
    root.keyframe_insert('rotation_quaternion', frame=i)
cam = s.camera
cam.location = (0, 0, 9)
cam.rotation_euler = (0, 0, 0)
second = cam.copy()
s.collection.objects.link(second)
second.location.x = 1.2
for i, c in [(1, cam), (4, second)]:
    s.timeline_markers.new(c.name, frame=i).camera = c
hidden = cube.copy()
hidden.parent = None
hidden.location = (-2, -1, 0)
hidden.hide_render = True
s.collection.objects.link(hidden)
bev = cube.modifiers.new('Edge', 'BEVEL')
bev.segments = 2
bev.width = .05
s.frame_end = 5
s.frame_set(1)
for compressed in (False, True):
    path = out / ('motion-z.blend' if compressed else 'motion.blend')
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=compressed)
    bpy.ops.wm.open_mainfile(filepath=str(path))
    s = bpy.context.scene
    centers = []
    for i in range(1, 6):
        s.frame_set(i)
        p = s.objects['Cube'].matrix_world.translation
        x, y, _ = world_to_camera_view(s, s.camera, p)
        centers.append([320*x, 180*(1-y)])
    path.with_suffix('.json').write_text(json.dumps(centers))
    s.frame_set(1)
