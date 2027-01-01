"""Run by Blender in a fresh process on each saved handoff and retake."""
import hashlib
import json
import math
import subprocess
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

mode, source, binary, output = sys.argv[sys.argv.index('--') + 1:]
output = Path(output)
source = Path(source)
project = json.loads(source.read_text())
scene = bpy.context.scene
nodes = {obj.name: obj for obj in scene.objects}

assert (scene.frame_start, scene.frame_end, scene.render.fps, scene.render.fps_base) == (1, 144, 24, 1.0)
assert (scene.render.resolution_x, scene.render.resolution_y) == (320, 180)
assert len(nodes) == 104
assert sum(obj.type == 'MESH' for obj in nodes.values()) == 91
assert {obj.name for obj in nodes.values() if obj.type == 'CAMERA'} == {'Wide', 'Medium', 'Close'}
assert {obj.name for obj in nodes.values() if obj.animation_data} == {t['node'] for t in project['tracks']}
assert not bpy.data.libraries and not [i.name for i in bpy.data.images if i.source == 'FILE' and not i.packed_file]
assert scene['BloodForge project SHA-256'] == hashlib.sha256(source.read_bytes()).hexdigest()
assert scene['BloodForge geometry SHA-256'] == hashlib.sha256((source.parent / project['geometry']).read_bytes()).hexdigest()
assert {m.name: (m.frame, m.camera.name if m.camera else None) for m in scene.timeline_markers} == {
    'wide': (1, 'Wide'), 'medium': (49, 'Medium'), 'close': (97, 'Close'), 'cup_lands': (109, None)}
fov = {'Wide': 22, 'Medium': 22.8 if mode == 'retake' else 25, 'Close': 26}
for name, degrees in fov.items():
    camera = nodes[name].data
    assert abs(math.degrees(camera.angle_y) - degrees) < 1e-4
    assert abs(camera.clip_start - .05) < 1e-6 and camera.clip_end == 100.0
for row in project['nodes']:
    obj = nodes[row['name']]
    assert (obj.parent.name if obj.parent else None) == row.get('parent')
    if 'material' in row:
        material, = obj.data.materials
        assert material.name == row['material']
        expected = project['materials'][material.name]['base_color']
        shader, = [node for node in material.node_tree.nodes if node.type == 'BSDF_PRINCIPLED']
        for actual in (shader.inputs['Base Color'].default_value, material.diffuse_color):
            assert max(abs(a - b) for a, b in zip(actual, expected)) < 1e-6

floor = nodes['Floor']
expected_corners = [(x, y, z) for x in (-6.5, 6.5) for y in (-4, 4) for z in (-.06, .06)]
assert len(floor.data.polygons) == 12
actual_corners = {tuple(round(v, 5) for v in vertex.co) for vertex in floor.data.vertices}
assert actual_corners == set(expected_corners), actual_corners


def sample(frame):
    return json.loads(subprocess.check_output([binary, 'stage', 'inspect', str(source), '--frame', str(frame)],
                                              timeout=10))


def matrix(rows):
    return Matrix(rows + [[0, 0, 0, 1]])


if mode == 'original':
    max_matrix_error = max_pixel_error = 0.0
    worst_pixel = None
    composition_witnesses = 0
    floor_witnesses = {name: 0 for name in fov}
    for frame in range(144):
        native = sample(frame)
        scene.frame_set(frame + 1)
        assert scene.camera.name == native['active_camera']
        dg = bpy.context.evaluated_depsgraph_get()
        models = native['world_transforms']
        for name, expected in models.items():
            actual = nodes[name].evaluated_get(dg).matrix_world
            max_matrix_error = max(max_matrix_error, *(abs(actual[r][c] - expected[r][c])
                                                       for r in range(3) for c in range(4)))
        camera_world = matrix(models[scene.camera.name])
        inverse = camera_world.inverted()
        factor = math.tan(math.radians(fov[scene.camera.name]) / 2)
        pairs = [(Vector(models[name][r][3] for r in range(3)), nodes[name].matrix_world.translation)
                 for name in ('Floor', 'TableTop', 'Helmet', 'Bowl', 'Boot0Toe', 'Wrist')]
        # Check source-authored floor geometry too: identical node transforms alone do not detect a rotated floor.
        pairs.extend((matrix(models['Floor']) @ Vector(corner), floor.matrix_world @ Vector(corner))
                     for corner in [*actual_corners, (-1, 0, .06), (0, 0, .06), (1, 0, .06)])
        for source_point, blender_point in pairs:
            view = inverse @ source_point
            if -view.z < .05:
                continue
            x = .5 + .5 * view.x / (-view.z * factor * 320/180)
            y = .5 + .5 * view.y / (-view.z * factor)
            # Off-screen corners grazing the near clip amplify float32 error; test actual framing.
            if not (-.05 <= x <= 1.05 and -.05 <= y <= 1.05):
                continue
            actual = world_to_camera_view(scene, scene.camera, blender_point)
            error = max(abs(actual.x - x)*320, abs(actual.y - y)*180)
            if error > max_pixel_error:
                max_pixel_error = error
                worst_pixel = (frame, tuple(view), (x, y), tuple(actual))
            composition_witnesses += 1
        if frame in (30, 70, 108):
            for x in (.15, .35, .5, .65, .85):
                for y in (.05, .15, .25, .35, .45):
                    ray = (camera_world.to_3x3() @ Vector(((2*x - 1)*factor*320/180,
                                                            (2*y - 1)*factor, -1))).normalized()
                    origin = camera_world.translation
                    hit, point, _, _, obj, _ = scene.ray_cast(dg, origin, ray)
                    if hit and obj.name == 'Floor':
                        assert ray.z < 0
                        expected = origin - (origin.z / ray.z) * ray
                        assert (expected - point).length < 1e-4
                        floor_witnesses[scene.camera.name] += 1
    assert max_matrix_error < 1e-5, max_matrix_error
    assert max_pixel_error < .01 and composition_witnesses > 200, (max_pixel_error, composition_witnesses, worst_pixel)
    assert floor_witnesses['Wide'] > 0 and floor_witnesses['Medium'] > 0, floor_witnesses
    scene.frame_set(108)
    pre_landing = nodes['Cup'].matrix_world.translation.copy()
    scene.frame_set(109)
    assert pre_landing.z > nodes['Cup'].matrix_world.translation.z
    print('Native transform and same-camera projection errors:', max_matrix_error, max_pixel_error,
          'witnesses:', composition_witnesses, floor_witnesses)


def render(frame):
    scene.frame_set(frame)
    path = output / f'{mode}-{frame}.png'
    scene.render.filepath = str(path)
    assert bpy.ops.render.render(write_still=True) == {'FINISHED'}
    image = bpy.data.images.load(str(path), check_existing=False)
    assert tuple(image.size) == (320, 180)
    rgb = image.pixels[:]
    assert len(rgb) == 320 * 180 * 4 and max(rgb[::4]) - min(rgb[::4]) > .1
    bpy.data.images.remove(image)
    return rgb


for frame in (31, 71, 109):
    rgb = render(frame)
    if mode == 'retake':
        original = bpy.data.images.load(str(output / f'original-{frame}.png'), check_existing=False)
        assert (rgb != original.pixels[:]) == (frame == 71)
        bpy.data.images.remove(original)
if mode == 'original':
    medium = nodes['Medium'].data
    medium.lens = medium.sensor_height / (2 * math.tan(math.radians(22.8) / 2))
    scene.render.filepath = '//'
    scene.frame_set(49)
    bpy.context.preferences.filepaths.save_version = 0
    assert bpy.ops.wm.save_as_mainfile(filepath=str(output / 'retake.blend'), compress=True) == {'FINISHED'}
print(f'{mode} verified', flush=True)
