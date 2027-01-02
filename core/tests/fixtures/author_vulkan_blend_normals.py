"""Author a triangulated gear and sample its reopened saved cameras/geometry."""
import json
import math
from pathlib import Path
import sys

import bpy

out = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
assert bpy.app.version in ((4, 5, 18), (5, 2, 6)), bpy.app.version_string
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
scene.render.resolution_x, scene.render.resolution_y = 160, 96
scene.render.resolution_percentage = 100
scene.render.fps = 24
scene.render.filepath = '//'
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = .375
scene.frame_start, scene.frame_end = 11, 16


def camera(name, x, yaw):
    data = bpy.data.cameras.new(name)
    data.lens = 42
    data.clip_start, data.clip_end = .5, 20
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = (x, .1, 8)
    obj.rotation_euler.y = yaw
    return obj


scene.camera = camera('A', -.2, -.025)
scene.timeline_markers.new('Opening', frame=11).camera = scene.camera
scene.timeline_markers.new('Hard cut', frame=14).camera = camera('B', .8, .09)

# An explicitly triangulated, stepped gear ring (no modifier or shading
# evaluation). A mirrored, nonuniform transform turns even smooth-marked
# faces into distinct signed camera-space winding witnesses.
n = 24
verts = []
for ring in range(2):
    for i in range(n):
        angle = math.tau * i / n
        radius = (1.45 if i % 4 in (1, 2) else 1.13) if ring else .54
        verts.append((radius*math.cos(angle), radius*math.sin(angle), .19 if ring else -.14))
faces = []
for i in range(n):
    j = (i + 1) % n
    faces.extend(((i, n+i, n+j), (i, n+j, j)))
mesh = bpy.data.meshes.new('Teeth')
mesh.from_pydata(verts, [], faces)
for poly in mesh.polygons:
    poly.use_smooth = True
gear = bpy.data.objects.new('Gear', mesh)
scene.collection.objects.link(gear)
gear.scale = (-1.12, .81, 1.35)
gear.rotation_euler = (.29, -.24, .11)
for frame, x, z in ((11, -.48, .4), (14, .18, -.35), (16, .62, .35)):
    gear.location = (x, .13, z)
    for axis in (0, 2):
        gear.keyframe_insert(data_path='location', index=axis, frame=frame)

# Identical positions and opposite winding make first-wins ties observable
# in the normal attachment, not just in the integer ID route.
tie = [(2.2, -1, -.5), (3, -1, -.5), (2.6, .4, -.5)]
for name, corners in (('Tie first', (0, 1, 2)), ('Tie second', (0, 2, 1))):
    tie_mesh = bpy.data.meshes.new(name)
    tie_mesh.from_pydata(tie, [], [corners])
    scene.collection.objects.link(bpy.data.objects.new(name, tie_mesh))


def sample(frame):
    scene = bpy.context.scene
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    cam = scene.camera.evaluated_get(dg)
    obj = scene.objects['Gear'].evaluated_get(dg)
    assert obj.is_evaluated and cam.is_evaluated
    assert obj.matrix_world.to_3x3().determinant() < 0
    # Use Blender's evaluated affine coefficients but transform in binary64.
    # Rounding separate endpoints to float32 near z=-8 amplifies subtraction
    # error in the short triangle edges and spoils the winding reference.
    pose = cam.matrix_world

    def view_point(world, vertex):
        relative = [math.fsum([*(world[i][j]*vertex[j] for j in range(3)),
                               world[i][3], -pose[i][3]]) for i in range(3)]
        return [math.fsum(pose[i][j]*relative[i] for i in range(3)) for j in range(3)]
    sx, sy = zip(*[(p.x / -p.z, p.y / -p.z) for p in cam.data.view_frame(scene=scene)])
    triangles = []
    for name in ('Gear', 'Tie first', 'Tie second'):
        ob = scene.objects[name].evaluated_get(dg)
        assert ob.is_evaluated
        ob.data.calc_loop_triangles()
        world = ob.matrix_world
        triangles.extend(dict(name=name, points=[view_point(world, ob.data.vertices[i].co) for i in tri.vertices])
                         for tri in ob.data.loop_triangles)
    assert len(triangles) == 50
    first, second = [row['points'] for row in triangles[-2:]]
    assert first == [second[0], second[2], second[1]]
    assert list(scene.collection.objects).index(scene.objects['Tie first']) < list(scene.collection.objects).index(scene.objects['Tie second'])
    triangles.pop()  # The later triangle has identical coverage and depth.
    return dict(frame=frame, camera=cam.name, near=cam.data.clip_start, far=cam.data.clip_end,
                slopes=[min(sx), max(sx), min(sy), max(sy)], triangles=triangles)


paths = {}
for encoding in ('raw', 'zstd'):
    path = out / f'gear-{encoding}.blend'
    scene.frame_set(11)
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=encoding == 'zstd', copy=True)
    paths[encoding] = path
oracle = {}
for encoding, path in paths.items():
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
    oracle[encoding] = [sample(frame) for frame in range(11, 17)]
(out / 'gear-oracle.json').write_text(json.dumps(oracle))
