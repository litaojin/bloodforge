"""Regenerate Blender 5.2 camera-cut fixtures, not used at runtime.

From the repository root, using the existing Blender Python environment:
    .venv/bin/python -E core/tests/fixtures/author_camera_cuts.py core/tests/fixtures
Or use ``blender -b --python author_camera_cuts.py -- OUTPUT_DIRECTORY``.

The oracle is sampled after reopening the saved file. The active camera comes
from Blender's scene evaluation, not a reconstruction of marker selection.
"""

import argparse
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view


W, H, FPS = 128, 96, 4
START, END, SAVED = 21, 31, 26
FIXED_A, MOVING, FIXED_B = 'Fixed wide', 'Moving middle', 'Fixed tight'
FIRST_MARKER, FIRST_CUT, SECOND_CUT = 22, 24, 29
SCENE_FILE = 'camera-cuts-three-shot.blend'
ORTHO_FILE = 'camera-cuts-orthographic.blend'
ORACLE_FILE = 'camera-cuts-oracle.json'


def camera(scene, name, location, rotation, lens):
    obj = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_mode = 'XYZ'
    obj.rotation_euler = rotation
    data = obj.data
    data.type = 'PERSP'
    data.lens = lens
    data.sensor_fit = 'HORIZONTAL'
    data.sensor_width, data.sensor_height = 36, 24
    data.clip_start, data.clip_end = .1, 50
    return obj


def animate(obj):
    for frame, xyz, euler in (
        (FIRST_CUT, (.55, .20, 5.7), (.04, .035, .04)),
        (SECOND_CUT - 1, (1.02, -.08, 5.5), (-.025, .075, .11)),
    ):
        obj.location = xyz
        obj.rotation_euler = euler
        for path in ('location', 'rotation_euler'):
            obj.keyframe_insert(path, frame=frame)
    anim = obj.animation_data
    anim.action.name = 'Middle shot transform'
    curves = anim.action.layers[0].strips[0].channelbag(anim.action_slot).fcurves
    for curve in curves:
        constant = curve.data_path == 'rotation_euler' and curve.array_index == 0
        for point in curve.keyframe_points:
            point.interpolation = 'CONSTANT' if constant else 'LINEAR'


def landmark(scene, name, verts, rgb):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], [(0, 1, 2, 3)])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    inputs = mat.node_tree.nodes.get('Principled BSDF').inputs
    inputs['Base Color'].default_value = (*rgb, 1)
    # Also visible in Blender with no lights; the native color path uses Base Color.
    inputs['Emission Color'].default_value = (*rgb, 1)
    inputs['Emission Strength'].default_value = 1
    mesh.materials.append(mat)
    return obj


def save(path):
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)


def opened(path):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    scene = bpy.context.scene
    assert scene.frame_current == SAVED and scene.camera.name == MOVING
    return scene


def matrix_rows(matrix):
    return [list(row) for row in matrix]


def sample(scene, frame, landmarks):
    scene.frame_set(frame)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    obj = scene.camera.evaluated_get(depsgraph)
    data = obj.data
    projected = []
    for name in landmarks:
        landmark_obj = scene.objects[name].evaluated_get(depsgraph)
        corners = [landmark_obj.matrix_world @ vertex.co for vertex in landmark_obj.data.vertices]
        center = sum(corners[1:], corners[0]) / len(corners)
        projected.append({
            'center': list(world_to_camera_view(scene, obj, center)),
            'corners': [list(world_to_camera_view(scene, obj, corner)) for corner in corners],
        })
    return {
        'frame': frame,
        'camera': obj.name,
        'matrix': matrix_rows(obj.matrix_world),
        'intrinsics': {
            'type': data.type,
            'lens_mm': data.lens,
            'sensor_fit': data.sensor_fit,
            'sensor_width_mm': data.sensor_width,
            'sensor_height_mm': data.sensor_height,
            'shift_x': data.shift_x,
            'shift_y': data.shift_y,
            'clip_start': data.clip_start,
            'clip_end': data.clip_end,
        },
        'projection_matrix': matrix_rows(obj.calc_matrix_camera(
            depsgraph, x=W, y=H, scale_x=scene.render.pixel_aspect_x,
            scale_y=scene.render.pixel_aspect_y,
        )),
        'landmarks': projected,
    }


def author(dest):
    if bpy.app.version[:2] != (5, 2):
        raise RuntimeError(f'Fixture requires Blender 5.2, got {bpy.app.version_string}')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = None
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 4
    scene.cycles.use_denoising = False
    scene.view_settings.view_transform = 'Standard'
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = W, H, 100
    scene.render.fps, scene.render.fps_base = FPS, 1
    scene.frame_start, scene.frame_end = START, END

    wide = camera(scene, FIXED_A, (-.92, -.28, 5.3), (-.025, -.035, -.08), 39)
    middle = camera(scene, MOVING, (.55, .20, 5.7), (.04, .035, .04), 45)
    tight = camera(scene, FIXED_B, (-.20, .10, 5.2), (.075, -.015, .18), 54)
    animate(middle)
    scene.camera = wide
    for name, frame, obj in (
        ('Opening', FIRST_MARKER, wide),
        ('Cut to moving', FIRST_CUT, middle),
        ('Ordinary marker (no camera)', 27, None),
        ('Cut to tight', SECOND_CUT, tight),
    ):
        scene.timeline_markers.new(name, frame=frame).camera = obj

    # Unequal silhouettes at different depths; both stay inside the frame.
    red = landmark(scene, 'Red plate', [(-.98, -.49, .08), (-.19, -.49, .08),
                                      (-.19, .23, .08), (-.98, .23, .08)], (1, .015, .02))
    green = landmark(scene, 'Green plate', [(.19, -.02, -.38), (.94, .08, -.38),
                                          (.80, .78, -.38), (.24, .69, -.38)], (.01, .85, .03))
    landmark_names = [red.name, green.name]
    scene.frame_set(SAVED)
    assert scene.camera == middle
    save(dest / SCENE_FILE)

    scene = opened(dest / SCENE_FILE)
    marker_rows = [dict(name=m.name, frame=m.frame, camera=m.camera.name if m.camera else None)
                   for m in sorted(scene.timeline_markers, key=lambda m: m.frame)]
    # Seek directly from the saved middle shot as well as back from the final shot.
    samples = [sample(scene, frame, landmark_names) for frame in range(START, END + 1)]
    pre_first_seek = sample(scene, START, landmark_names)
    assert pre_first_seek == samples[0] and samples[0]['camera'] == FIXED_A
    for entry in samples:
        frame = entry['frame']
        expected = FIXED_A if frame < FIRST_CUT else MOVING if frame < SECOND_CUT else FIXED_B
        assert entry['camera'] == expected
        assert all(.02 < u < .98 and .02 < v < .98 and depth > 0
                   for shape in entry['landmarks'] for u, v, depth in shape['corners'])
    assert samples[FIRST_CUT - START]['matrix'] != samples[SECOND_CUT - 1 - START]['matrix']

    scene = opened(dest / SCENE_FILE)
    scene.timeline_markers['Cut to tight'].camera.data.type = 'ORTHO'
    save(dest / ORTHO_FILE)
    scene = opened(dest / ORTHO_FILE)
    before = sample(scene, SECOND_CUT - 1, landmark_names)
    ortho = sample(scene, SECOND_CUT, landmark_names)
    assert before == samples[SECOND_CUT - 1 - START]
    assert ortho['camera'] == FIXED_B and ortho['intrinsics']['type'] == 'ORTHO'

    oracle = {
        'blender': bpy.app.version_string,
        'fixture': SCENE_FILE,
        'unsupported': {'fixture': ORTHO_FILE, 'marker_frame': ortho['frame'],
                        'camera': ortho['camera'], 'type': ortho['intrinsics']['type']},
        'width': W, 'height': H, 'fps': FPS,
        'pixel_aspect': [scene.render.pixel_aspect_x, scene.render.pixel_aspect_y],
        'frame_start': START, 'frame_end': END, 'saved_frame': SAVED, 'saved_camera': MOVING,
        'markers': marker_rows,
        'cut_frames': [FIRST_CUT, SECOND_CUT],
        'pre_first_marker_probe': {'frame': START, 'camera': pre_first_seek['camera']},
        'landmarks': [{'name': name, 'dominant_channel': channel}
                      for name, channel in zip(landmark_names, ('R', 'G'))],
        'coordinates': 'Matrices are row-major; landmark [u,v,depth] uses bottom-left origin, '
                       'normalized image dimensions and positive forward depth in Blender units.',
        'samples': samples,
    }
    (dest / ORACLE_FILE).write_text(json.dumps(oracle, indent=2, allow_nan=False) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output_directory', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    dest = args.output_directory.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    author(dest)
