"""Author a small Blender 5.2 camera Bézier fixture and its evaluation oracle.

From the repository root:
    .venv/bin/python -E core/tests/fixtures/author_camera_bezier.py core/tests/fixtures
Or use ``blender -b --python author_camera_bezier.py -- OUTPUT_DIRECTORY``.

The oracle is sampled from the reopened file with Blender's evaluated active
camera and world-space projection. No native preview code is used.
"""

import argparse
import json
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view


W, H, FPS = 128, 96, 4
START, END, SAVED = 21, 39, 27
FIRST_MARKER, FIRST_CUT, LAST_CUT = 22, 23, 38
WIDE, MOVING, TIGHT = 'Bezier opening', 'Bezier middle', 'Bezier closing'
SCENE_FILE = 'camera-bezier-shot.blend'
ORACLE_FILE = 'camera-bezier-oracle.json'


def camera(scene, name, location, rotation, lens):
    obj = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_mode = 'XYZ'
    obj.rotation_euler = rotation
    obj.data.type = 'PERSP'
    obj.data.lens = lens
    obj.data.sensor_fit = 'HORIZONTAL'
    obj.data.sensor_width, obj.data.sensor_height = 36, 24
    obj.data.clip_start, obj.data.clip_end = .1, 50
    return obj


def landmark(scene, name, corners, rgb):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(corners, [], [(0, 1, 2, 3)])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    inputs = mat.node_tree.nodes.get('Principled BSDF').inputs
    inputs['Base Color'].default_value = (*rgb, 1)
    inputs['Emission Color'].default_value = (*rgb, 1)
    inputs['Emission Strength'].default_value = 1
    mesh.materials.append(mat)
    return obj.name


def action_curves(obj):
    anim = obj.animation_data
    return anim.action.layers[0].strips[0].channelbag(anim.action_slot).fcurves


def animate(obj):
    # Each tuple has frame, value, outgoing mode. Unspecified Bézier handles
    # are AUTO_CLAMPED. Unkeyed Euler Y keeps its authored nonzero value.
    channels = {
        ('location', 0): [(24, -.55, 'BEZIER'), (30, .22, 'CONSTANT'),
                          (33, -.34, 'LINEAR'), (36, .51, 'LINEAR')],
        ('location', 1): [(24, .20, 'BEZIER'), (30, -.15, 'BEZIER'),
                          (33, .36, 'BEZIER'), (36, -.31, 'BEZIER')],
        ('location', 2): [(25, 5.45, 'BEZIER'), (32, 5.75, 'LINEAR')],
        ('rotation_euler', 0): [(24, .035, 'BEZIER'), (28, .125, 'BEZIER'),
                                (33, -.08, 'BEZIER'), (36, .02, 'BEZIER')],
        ('rotation_euler', 2): [(24, .04, 'LINEAR'), (28, -.10, 'CONSTANT'),
                                (31, .035, 'BEZIER'), (36, .14, 'LINEAR')],
    }
    for (path, axis), keys in channels.items():
        for frame, value, _ in keys:
            getattr(obj, path)[axis] = value
            obj.keyframe_insert(path, index=axis, frame=frame)

    obj.animation_data.action.name = 'Asymmetric Bezier camera transform'
    for curve in action_curves(obj):
        curve.extrapolation = 'CONSTANT'
        curve.auto_smoothing = 'CONT_ACCEL'
        key = (curve.data_path, curve.array_index)
        for point, (_, _, mode) in zip(curve.keyframe_points, channels[key], strict=True):
            point.interpolation = mode
            point.handle_left_type = point.handle_right_type = 'AUTO_CLAMPED'
        if curve.data_path == 'location':
            left, right = curve.keyframe_points[:2]
            # X's unequal timing handles and high outgoing ordinate overshoot.
            # Y's timing handles cross without exceeding their segment span.
            # Z's handles both extend past the adjacent knots; Blender must
            # correct each independently, including its ordinate, to evaluate.
            outgoing, incoming = (
                ((25.125, 1.75), (27.375, .94)),
                ((29.375, -.93), (26.625, .54)),
                ((39, 7.65), (21.5, 4.25)),
            )[curve.array_index]
            for point in (left, right):
                point.handle_left_type = point.handle_right_type = 'FREE'
            left.handle_left = (left.co.x - .625, left.co.y - .125)
            left.handle_right = outgoing
            right.handle_left = incoming
            right.handle_right = (right.co.x + .875, right.co.y + .0625)
        curve.update()


def sample(scene, frame, landmark_names):
    scene.frame_set(frame)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    obj = scene.camera.evaluated_get(depsgraph)
    data = obj.data
    projected = []
    for name in landmark_names:
        plate = scene.objects[name].evaluated_get(depsgraph)
        corners = [plate.matrix_world @ vertex.co for vertex in plate.data.vertices]
        center = sum(corners[1:], corners[0]) / len(corners)
        projected.append({
            'center': list(world_to_camera_view(scene, obj, center)),
            'corners': [list(world_to_camera_view(scene, obj, p)) for p in corners],
        })
    return {
        'frame': frame,
        'camera': obj.name,
        'matrix': [list(row) for row in obj.matrix_world][:3],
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
        'projection_matrix': [list(row) for row in obj.calc_matrix_camera(
            depsgraph, x=W, y=H, scale_x=scene.render.pixel_aspect_x,
            scale_y=scene.render.pixel_aspect_y,
        )],
        'landmarks': projected,
    }


def curve_rows(curves):
    return [{
        'data_path': curve.data_path,
        'array_index': curve.array_index,
        'extrapolation': curve.extrapolation,
        'auto_smoothing': curve.auto_smoothing,
        'keys': [{
            'co': list(key.co),
            'handle_left': list(key.handle_left),
            'handle_right': list(key.handle_right),
            'handle_left_type': key.handle_left_type,
            'handle_right_type': key.handle_right_type,
            'interpolation': key.interpolation,
        } for key in curve.keyframe_points],
    } for curve in curves]


def verify_handles(obj, samples):
    # Contrast Blender evaluations on an unsaved Action copy. X must differ
    # from identical value handles with time mapped linearly to parameter.
    original = action_curves(obj)
    copy = obj.animation_data.action.copy()
    curves = copy.layers[0].strips[0].channelbag(copy.slots[0]).fcurves
    x = curves.find('location', index=0)
    a, b = x.keyframe_points[:2]
    third = (b.co.x - a.co.x) / 3
    a.handle_right = (a.co.x + third, a.handle_right.y)
    b.handle_left = (b.co.x - third, b.handle_left.y)
    x.update()
    assert max(abs(x.evaluate(f) - samples[f]['matrix'][0][3]) for f in range(25, 30)) > .1

    # Explicitly capped handles must match the saved oversized ones. A shared
    # span/(length1+length2) factor must not match, even for crossing-only Y.
    for axis in (1, 2):
        source = original.find('location', index=axis)
        curve = curves.find('location', index=axis)
        low, high = source.keyframe_points[:2]
        a, b = curve.keyframe_points[:2]
        out = low.handle_right - low.co
        incoming = high.handle_left - high.co
        span = high.co.x - low.co.x
        assert out.x + abs(incoming.x) > span
        assert (max(out.x, abs(incoming.x)) > span) == (axis == 2)
        frames = range(int(low.co.x) + 1, int(high.co.x))
        expected = [samples[f]['matrix'][axis][3] for f in frames]
        assert all(abs(source.evaluate(f) - v) < 2e-6 for f, v in zip(frames, expected))
        a.handle_right = low.co + out * min(1, span / out.x)
        b.handle_left = high.co + incoming * min(1, span / abs(incoming.x))
        curve.update()
        assert all(abs(curve.evaluate(f) - v) < 2e-6 for f, v in zip(frames, expected))
        shared = span / (out.x + abs(incoming.x))
        a, b = curve.keyframe_points[:2]  # update() can invalidate key wrappers.
        a.handle_right = low.co + out * shared
        b.handle_left = high.co + incoming * shared
        curve.update()
        difference = max(abs(curve.evaluate(f) - v) for f, v in zip(frames, expected))
        assert difference > .025, (axis, difference)
    bpy.data.actions.remove(copy)


def author(dest):
    if bpy.app.version[:2] != (5, 2):
        raise RuntimeError(f'Fixture requires Blender 5.2, got {bpy.app.version_string}')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = None
    scene.render.engine = 'CYCLES'
    scene.view_settings.view_transform = 'Standard'
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = W, H, 100
    scene.render.fps, scene.render.fps_base = FPS, 1
    scene.frame_start, scene.frame_end = START, END

    wide = camera(scene, WIDE, (-.72, -.24, 5.7), (.015, -.045, -.07), 37)
    middle = camera(scene, MOVING, (0, 0, 5.5), (.03, .025, 0), 42)
    tight = camera(scene, TIGHT, (.08, -.02, 5.2), (.045, -.025, .17), 50)
    animate(middle)
    scene.camera = wide
    for name, frame, obj in (
        ('Opening marker', FIRST_MARKER, wide),
        ('Cut to Bezier action', FIRST_CUT, middle),
        ('Unbound marker inside action', 29, None),
        ('Cut to closing camera', LAST_CUT, tight),
    ):
        scene.timeline_markers.new(name, frame=frame).camera = obj

    landmark_names = [
        landmark(scene, 'Red plate', [(-1.16, -.56, .12), (-.19, -.56, .12),
                                      (-.19, .30, .12), (-1.16, .30, .12)], (1, .015, .02)),
        landmark(scene, 'Green plate', [(.25, -.03, -.34), (1.13, .08, -.34),
                                        (1.00, .94, -.34), (.31, .79, -.34)], (.01, .85, .03)),
    ]
    scene.frame_set(SAVED)
    assert scene.camera == middle
    scene_path = dest / SCENE_FILE
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(scene_path), compress=True)

    bpy.ops.wm.open_mainfile(filepath=str(scene_path), use_scripts=False, load_ui=False)
    scene = bpy.context.scene
    assert scene.frame_current == SAVED and scene.camera.name == MOVING
    middle = scene.camera
    curves = action_curves(middle)
    saved_curves = curve_rows(curves)
    markers = [dict(name=m.name, frame=m.frame, camera=m.camera.name if m.camera else None)
               for m in sorted(scene.timeline_markers, key=lambda m: m.frame)]
    samples = {f: sample(scene, f, landmark_names) for f in range(START, END + 1)}
    assert sample(scene, START, landmark_names) == samples[START]
    for f, entry in samples.items():
        assert entry['camera'] == (WIDE if f < FIRST_CUT else MOVING if f < LAST_CUT else TIGHT)
        assert all(.02 < u < .98 and .02 < v < .98 and depth > 0
                   for shape in entry['landmarks'] for u, v, depth in shape['corners'])
    assert samples[23]['matrix'] == samples[24]['matrix']  # Before all keys, including Z.
    assert samples[36]['matrix'] == samples[37]['matrix']  # After all keys.
    assert len({tuple(sum(samples[f]['matrix'], [])) for f in range(24, 37)}) == 13
    x = {f: samples[f]['matrix'][0][3] for f in range(FIRST_CUT, LAST_CUT)}
    assert max(x[f] for f in range(25, 30)) > max(x[24], x[30]) + .25
    assert x[30] == x[31] == x[32] and x[33] != x[32]
    assert abs(x[34] - (x[33] + (x[36] - x[33]) / 3)) < 2e-6
    auto = curves.find('rotation_euler', index=0)
    for key in auto.keyframe_points[1:3]:
        assert key.handle_left_type == key.handle_right_type == 'AUTO_CLAMPED'
        assert key.handle_left.y == key.co.y == key.handle_right.y
    verify_handles(middle, samples)

    oracle = {
        'blender': bpy.app.version_string,
        'fixture': SCENE_FILE,
        'width': W, 'height': H, 'fps': FPS,
        'pixel_aspect': [scene.render.pixel_aspect_x, scene.render.pixel_aspect_y],
        'frame_start': START, 'frame_end': END, 'saved_frame': SAVED, 'saved_camera': MOVING,
        'markers': markers,
        'cut_frames': [FIRST_CUT, LAST_CUT],
        'landmarks': [{'name': name, 'dominant_channel': ch}
                      for name, ch in zip(landmark_names, ('R', 'G'), strict=True)],
        'coordinates': 'Matrices are row-major (world matrix first 3x4); landmark [u,v,depth] '
                       'uses bottom-left origin, normalized image dimensions and positive '
                       'forward depth in Blender units.',
        'curves': saved_curves,
        'samples': list(samples.values()),
    }
    (dest / ORACLE_FILE).write_text(json.dumps(oracle, indent=2, allow_nan=False) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output_directory', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
    dest = args.output_directory.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    author(dest)
