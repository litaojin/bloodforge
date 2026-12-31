"""Run the compiled native preview in a PATH with no Python or Blender."""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

CORE = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get('BLOODFORGE_CORE', CORE / 'bloodforge-core')).resolve()
ROOM = CORE.parent / 'examples' / 'room' / 'room.bfs.json'


def png_rgb(path):
    data = path.read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    offset = 8
    compressed = bytearray()
    while offset < len(data):
        size, kind = struct.unpack_from('>I4s', data, offset)
        payload = data[offset + 8:offset + 8 + size]
        assert zlib.crc32(kind + payload) == struct.unpack_from('>I', data, offset + 8 + size)[0]
        offset += size + 12
        if kind == b'IHDR':
            w, h, depth, color, compression, filters, interlace = struct.unpack('>IIBBBBB', payload)
            assert (depth, color, compression, filters, interlace) == (8, 2, 0, 0, 0)
        elif kind == b'IDAT':
            compressed.extend(payload)
        elif kind == b'IEND':
            break
    assert offset == len(data)
    raw = zlib.decompress(compressed)
    stride = w * 3 + 1
    assert len(raw) == h * stride
    assert not any(raw[::stride]), 'expected filter-free scanlines'
    return w, h, b''.join(raw[i + 1:i + stride] for i in range(0, len(raw), stride))


class PreviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)

    def run_preview(self, cmd, scene, *args, path='/nonexistent'):
        return subprocess.run([BIN, 'stage', cmd, scene, *args], cwd=self.base,
                              env={'PATH': str(path)}, capture_output=True, text=True, timeout=30)

    def success(self, result, output):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{output}\n')
        self.assertFalse(result.stderr)

    def failure(self, result, diagnostic):
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        self.assertIn(diagnostic, result.stderr)

    def scene(self, geometry, camera, **options):
        path = self.base / 'shot.BFS.JSON'
        (self.base / 'geometry.bf').write_text(geometry, encoding='utf-8')
        path.write_text(json.dumps({'version': 1, 'geometry': 'geometry.bf',
                                    'nodes': [{'name': 'Cam', 'camera': camera}],
                                    **options}), encoding='utf-8')
        return path

    def shot(self, name, geometry, camera):
        output = self.base / f'{name}.png'
        self.success(self.run_preview('snapshot', self.scene(geometry, camera),
                                      '--camera', 'Cam', '--clay', '-o', output,
                                      '--width', '96', '--height', '64'), output)
        return png_rgb(output)[2]

    def shot_list(self):
        scene = self.base / 'edit' / ROOM.name
        shutil.copytree(ROOM.parent, scene.parent)
        project = json.loads(scene.read_text())
        project.update(duration=0.5, shots=[
            dict(id='entry', camera='Wide', start=0, end=5),
            dict(id='walk', camera='Follow', start=5, end=12)])
        for track in project['tracks']:
            track['times'] = [x / 6 for x in track['times']]
        scene.write_text(json.dumps(project))
        return scene, project

    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg')
    def test_shots_follow_scene_frames(self):
        scene, _ = self.shot_list()
        raw = self.base / 'frames.rgb'
        encoder = self.base / 'ffmpeg'
        encoder.write_text(f'#!{sys.executable}\n'
                           'import pathlib, subprocess, sys\n'
                           'pixels = sys.stdin.buffer.read()\n'
                           f'pathlib.Path({str(raw)!r}).write_bytes(pixels)\n'
                           f'raise SystemExit(subprocess.run([{shutil.which("ffmpeg")!r}, *sys.argv[1:]], input=pixels).returncode)\n')
        encoder.chmod(0o700)

        def frames(name, *args):
            out = self.base / (name + '.mp4')
            self.success(self.run_preview('video', scene, '--clay', '--width', '160',
                                          '--height', '90', '-o', out, *args, path=self.base), out)
            pixels = raw.read_bytes()
            stride = 160 * 90 * 3
            return [pixels[i:i+stride] for i in range(0, len(pixels), stride)]

        edit = frames('whole', '--shots')
        wide = frames('wide', '--camera', 'Wide')
        follow = frames('follow', '--camera', 'Follow')
        self.assertEqual(len(edit), 12)
        self.assertNotEqual(wide[4], follow[4])
        self.assertNotEqual(wide[5], follow[5])
        self.assertNotEqual(follow[0], follow[5])
        self.assertEqual(edit, wide[:5] + follow[5:])
        self.assertEqual(edit[:5], frames('first', '--shots', '--end', str(5/24)))
        self.assertEqual(edit[5:], frames('second', '--shots', '--time', str(5/24)))
        self.assertEqual(edit[4:7], frames('cross', '--shots', '--time', str(4/24), '--end', str(7/24)))

    def test_shots_reject_invalid_edits_before_encoding(self):
        scene, project = self.shot_list()
        out = self.base / 'bad.mp4'

        def reject(reason, *args):
            result = self.run_preview('video', scene, '--clay', '--shots', '-o', out, *args)
            self.failure(result, reason)
            self.assertFalse(out.exists())

        reject('exclusive', '--camera', 'Wide')
        reject('integer scene frames', '--time', '.01')
        reject('nonempty trim', '--time', '.25', '--end', '.25')
        reject('within the scene', '--end', '1')
        a, b = project.pop('shots')
        for shots, reason in [
                (None, 'requires a project shot list'), ([], 'nonempty array'),
                ([a, dict(b, id='entry')], 'duplicate shot id'),
                ([a, dict(b, camera='ghost')], 'unknown camera'),
                ([a, dict(b, camera='Walker')], 'unknown camera'),
                ([a, dict(b, start=4)], 'gap or overlap'),
                ([a, dict(b, start=6)], 'gap or overlap'),
                ([dict(a, start=1), b], 'expected start 0'),
                ([a, dict(b, end=11)], 'expected final end'),
                ([a, dict(b, start=5.5)], 'integer frames'),
                ([a, dict(b, end=4)], 'integer frames'),
                ([a, dict(b, end=13)], 'integer frames')]:
            with self.subTest(shots=shots):
                scene.write_text(json.dumps(project if shots is None else dict(project, shots=shots)))
                reject(reason)

    def test_snapshot_renders_room_without_external_tools(self):
        output = self.base / 'room.PNG'
        result = self.run_preview('snapshot', ROOM, '--height', '108', '--output', output,
                                  '--clay', '--time', '1.5', '--camera', 'Wide', '--width', '192')
        self.success(result, output)
        w, h, rgb = png_rgb(output)
        self.assertEqual((w, h), (192, 108))
        self.assertGreater(len(set(zip(rgb[::3], rgb[1::3], rgb[2::3]))), 8)

    def test_nearer_geometry_occludes_the_farther_mesh_in_either_order(self):
        far = 'box Far 3 3 0.15\nmove Far 0 0 -5\n'
        near = 'box Near 0.85 0.85 0.1\nrotate Near 0 50 0\nmove Near 0 0 -2\n'
        camera = {'yfov_degrees': 50}
        a = self.shot('near', near, camera)
        b = self.shot('far', far, camera)
        ab = self.shot('near-then-far', near + far, camera)
        ba = self.shot('far-then-near', far + near, camera)
        center = (32 * 96 + 48) * 3
        self.assertNotEqual(a[center:center + 3], b[center:center + 3])
        self.assertEqual(ab[center:center + 3], a[center:center + 3])
        self.assertEqual(ab, ba)

    def test_triangle_crossing_near_plane_is_clipped_not_discarded(self):
        slab = 'box Slab 1.6 0.7 0.03\nrotate Slab 0 54 0\nmove Slab 0 0 -1.4\n'
        def area(rgb):
            return sum(rgb[i:i + 3] != b'\x1c\x1f\x26' for i in range(0, len(rgb), 3))

        visible = self.shot('unclipped', slab, {'znear': 0.1})
        clipped = self.shot('clipped', slab, {'znear': 1.4})
        hidden = self.shot('hidden', slab, {'znear': 3})
        self.assertEqual(area(hidden), 0)
        self.assertGreater(area(clipped), 50)
        self.assertLess(area(clipped), area(visible) * .8)

    def test_snapshot_without_clay_or_with_unknown_camera_creates_nothing(self):
        output = self.base / 'room.PNG'
        self.failure(self.run_preview('snapshot', ROOM, '-o', output, '--camera', 'Wide'), '--clay')
        self.failure(self.run_preview('snapshot', ROOM, '-o', output, '--camera', 'Missing', '--clay'),
                     'unknown camera')
        self.assertFalse(list(self.base.iterdir()))

    def test_existing_output_is_not_replaced_even_when_it_is_a_dangling_symlink(self):
        for cmd, ext in (('snapshot', 'PNG'), ('video', 'MP4')):
            output = self.base / f'room.{ext}'
            missing = self.base / 'missing'
            output.symlink_to(missing)
            result = self.run_preview(cmd, ROOM, '-o', output, '--camera', 'Wide', '--clay')
            self.failure(result, 'output already exists')
            self.assertTrue(output.is_symlink())
            self.assertFalse(missing.exists())
            output.unlink()
            output.write_bytes(b'leave this intact')
            result = self.run_preview(cmd, ROOM, '-o', output, '--camera', 'Wide', '--clay')
            self.failure(result, 'output already exists')
            self.assertEqual(output.read_bytes(), b'leave this intact')
            output.unlink()
        self.assertFalse(list(self.base.iterdir()))

    def test_video_validates_range_and_dimensions_and_cleans_up_missing_encoder(self):
        output = self.base / 'room.MP4'
        common = ('--camera', 'Wide', '--clay', '-o', output)
        self.failure(self.run_preview('video', ROOM, *common, '--width', '65'), 'even width and height')
        self.failure(self.run_preview('video', ROOM, *common, '--time', '1', '--end', '1'),
                     'end must be greater than start')
        self.failure(self.run_preview('video', ROOM, *common, '--end', '0.1'), 'ffmpeg is required')
        self.assertFalse(list(self.base.iterdir()))

    def test_project_lit_video_requires_an_explicit_backend(self):
        output = self.base / 'room.mp4'
        result = self.run_preview('video', ROOM, '--camera', 'Wide', '--lit-color', '-o', output)
        self.assertEqual(result.returncode, 2)
        self.failure(result, '--lit-color requires explicit --backend')
        self.assertFalse(list(self.base.iterdir()))

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and shutil.which('ffmpeg'),
                         'opt in with BLOODFORGE_TEST_EGL=1 on a Mesa EGL software host')
    def test_lit_project_video_follows_parent_animation_with_a_fixed_camera(self):
        ffmpeg = shutil.which('ffmpeg')
        scene = self.scene('box Child 0.6 0.6 0.2\nmove Child 0 0 -3\n', {}, fps=4, duration=1,
                           nodes=[{'name': 'Cam', 'camera': {'yfov_degrees': 60}},
                                  {'name': 'Parent', 'translation': [-1, 0, 0]},
                                  {'name': 'Child', 'parent': 'Parent', 'material': 'Red'}],
                           materials={'Red': {'base_color': [0.85, 0.02, 0.01, 1]}},
                           tracks=[{'node': 'Parent', 'path': 'translation', 'times': [0, 0.75],
                                    'values': [[-1, 0, 0], [1, 0, 0]]}])
        output = self.base / 'parent.mp4'
        result = self.run_preview('video', scene, '--camera', 'Cam', '--lit-color',
                                  '--backend', 'egl-software', '--width', '96', '--height', '64',
                                  '--timings', '-o', output, path=Path(ffmpeg).parent)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{output}\n')
        self.assertIn('EGL software', result.stderr)
        timing = 'bloodforge timing: '
        rows = [json.loads(line[len(timing):]) for line in result.stderr.splitlines() if line.startswith(timing)]
        self.assertEqual(sum(r['stage'] == 'egl_upload' and r['ok'] for r in rows), 1)
        self.assertEqual([r['frame'] for r in rows if r['stage'] == 'egl_render' and r['ok']], list(range(4)))
        raw = subprocess.check_output([ffmpeg, '-v', 'error', '-threads', '1', '-i', output,
                                       '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        self.assertEqual(len(raw), 4 * 96 * 64 * 3)
        for i, world_x in enumerate((-1, -1/3, 1/3, 1)):
            frame = raw[i * 96 * 64 * 3:(i + 1) * 96 * 64 * 3]
            row = frame[32 * 96 * 3:33 * 96 * 3]
            red = [x for x, (r, g) in enumerate(zip(row[::3], row[1::3])) if r > 120 and r > 2*g]
            self.assertGreater(len(red), 7)
            expected = 48 + 32*world_x/(3 * (3**-0.5))
            self.assertAlmostEqual(sum(red)/len(red) + 0.5, expected, delta=2)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and shutil.which('ffmpeg'),
                         'opt in with BLOODFORGE_TEST_EGL=1 on a Mesa EGL software host')
    def test_lit_project_video_projects_texture_in_authored_uv_orientation(self):
        ffmpeg = shutil.which('ffmpeg')
        def chunk(name, data):
            return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))
        top, bottom = bytes([245, 40, 35]), bytes([35, 205, 230])
        image = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 8, 8, 8, 2, 0, 0, 0))
        image += chunk(b'IDAT', zlib.compress((b'\0' + top*8)*4 + (b'\0' + bottom*8)*4)) + chunk(b'IEND', b'')
        (self.base / 'pattern.png').write_bytes(image)
        scene = self.scene('box Board 2 2 0.05\nmove Board 0 0 -3\n', {}, fps=1, duration=1,
                           nodes=[{'name': 'Cam', 'camera': {'yfov_degrees': 60}},
                                  {'name': 'Board', 'material': 'Pattern', 'uv_axes': 'xy'}],
                           textures={'Mark': 'pattern.png'},
                           materials={'Pattern': {'texture': 'Mark', 'base_color': [0.4, 1, 1, 1]}})
        output = self.base / 'pattern.mp4'
        args = ('--camera', 'Cam', '--lit-color', '--backend', 'egl-software', '--width', '96', '--height', '64', '-o', output)
        absent = self.run_preview('video', scene, *args)
        self.failure(absent, 'ffmpeg is required')
        self.assertCountEqual([p.name for p in self.base.iterdir()], ['pattern.png', 'geometry.bf', scene.name])
        result = self.run_preview('video', scene, *args, path=Path(ffmpeg).parent)
        self.assertEqual(result.returncode, 0, result.stderr)
        rgb = subprocess.check_output([ffmpeg, '-v', 'error', '-threads', '1', '-i', output,
                                       '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        self.assertEqual(len(rgb), 96*64*3)
        upper = rgb[(22*96 + 48)*3:(22*96 + 49)*3]
        lower = rgb[(42*96 + 48)*3:(42*96 + 49)*3]
        self.assertTrue(130 < upper[0] < 190 and upper[1] < 65 and upper[2] < 65, upper)
        self.assertTrue(lower[0] < 65 and lower[1] > 150 and lower[2] > 180, lower)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and shutil.which('ffmpeg'),
                         'opt in with BLOODFORGE_TEST_EGL=1 on a Mesa EGL software host')
    def test_project_directional_light_colors_receiver_and_moves_shadow(self):
        ffmpeg = shutil.which('ffmpeg')
        width, height = 96, 64
        geometry = 'box Blocker 0.6 0.6 0.2\nmove Blocker 0 0 -3\nbox Wall 6 4 0.1\nmove Wall 0 0 -5\n'
        # Light's local -Z points toward the receiver. At +/-45 degrees the
        # wall shadow is ~2 world units away from the screen-centered blocker.
        a = [0, 0.382683432365, 0, 0.923879532511]
        b = [0, -a[1], 0, a[3]]

        def render(label, intensity):
            scene = self.scene(geometry, {}, fps=2, duration=1,
                               nodes=[{'name': 'Cam', 'camera': {'yfov_degrees': 60}},
                                      {'name': 'Wall', 'material': 'Gray'},
                                      {'name': 'Aim', 'rotation': a},
                                      {'name': 'Sun', 'parent': 'Aim', 'light': {
                                          'type': 'directional', 'intensity': intensity, 'color': [1, 0, 0]}}],
                               materials={'Gray': {'base_color': [0.45, 0.45, 0.45, 1]}},
                               tracks=[{'node': 'Aim', 'path': 'rotation', 'times': [0, 0.5], 'values': [a, b]}])
            output = self.base / f'{label}.mp4'
            result = self.run_preview('video', scene, '--camera', 'Cam', '--lit-color',
                                      '--backend', 'egl-software', '--width', str(width), '--height', str(height),
                                      '-o', output, path=Path(ffmpeg).parent)
            self.assertEqual(result.returncode, 0, result.stderr)
            raw = subprocess.check_output([ffmpeg, '-v', 'error', '-threads', '1', '-i', output,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
            self.assertEqual(len(raw), 2 * width * height * 3)
            return raw

        def rgb(raw, frame, x):
            start = ((frame * height + 32) * width + x) * 3
            return tuple(raw[start:start + 3])

        strong, weak = render('strong', 1.5), render('weak', 0.2)
        for frame, shadow_x, lit_x in [(0, 26, 70), (1, 70, 26)]:
            lit, shadow, dim = rgb(strong, frame, lit_x), rgb(strong, frame, shadow_x), rgb(weak, frame, lit_x)
            self.assertGreater(lit[0], shadow[0] + 35, (frame, lit, shadow))
            self.assertGreater(lit[0], dim[0] + 25, (frame, lit, dim))
            self.assertGreater(lit[0], max(lit[1:]) + 35, lit)
            self.assertLess(max(shadow) - min(shadow), 10, shadow)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and shutil.which('ffmpeg'),
                         'opt in with BLOODFORGE_TEST_EGL=1 on a Mesa EGL software host')
    def test_project_point_light_attenuates_and_follows_animated_parent(self):
        ffmpeg = shutil.which('ffmpeg')
        w, h = 96, 64
        scene = self.scene('box Wall 6 4 0.1\nmove Wall 0 0 -5\n', {}, fps=3, duration=1,
                           nodes=[{'name': 'Cam', 'camera': {'yfov_degrees': 60}},
                                  {'name': 'Wall', 'material': 'Gray'},
                                  {'name': 'Rig'},
                                  {'name': 'Lamp', 'parent': 'Rig', 'translation': [0, 0, -3],
                                   'light': {'type': 'point', 'intensity': 6, 'color': [1, 0, 0], 'range': 4}}],
                           materials={'Gray': {'base_color': [0.35, 0.35, 0.35, 1]}},
                           tracks=[{'node': 'Rig', 'path': 'translation', 'times': [0, 1/3, 2/3],
                                    'values': [[-2, 0, 0], [-2, 0, 0.8], [2, 0, 0]]}])
        output = self.base / 'point.mp4'
        result = self.run_preview('video', scene, '--camera', 'Cam', '--lit-color',
                                  '--backend', 'egl-software', '--width', str(w), '--height', str(h),
                                  '-o', output, path=Path(ffmpeg).parent)
        self.assertEqual(result.returncode, 0, result.stderr)
        raw = subprocess.check_output([ffmpeg, '-v', 'error', '-threads', '1', '-i', output,
                                       '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        self.assertEqual(len(raw), 3 * w * h * 3)

        def rgb(frame, x):
            start = ((frame * h + h//2) * w + x) * 3
            return tuple(raw[start:start + 3])

        # The wall samples are at x ~= +/-2, z=-4.95. The opposite sample
        # is beyond the range of 4 even before accounting for its depth.
        near, far, outside = rgb(0, 25), rgb(1, 25), rgb(2, 25)
        self.assertGreater(near[0], far[0] + 30, (near, far))
        self.assertGreater(far[0], outside[0] + 20, (far, outside))
        self.assertLess(max(outside) - min(outside), 8, outside)
        self.assertLess(max(abs(a-b) for a, b in zip(outside, rgb(0, 70))), 8)
        moved = rgb(2, 70)
        self.assertGreater(moved[0], max(moved[1:]) + 50, moved)
        self.assertLess(abs(moved[0] - near[0]), 8, (moved, near))
        self.assertIn('authored point light with shadows', result.stderr)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1',
                         'opt in with BLOODFORGE_TEST_EGL=1')
    def test_project_point_shadow_tracks_caster_and_light_across_cube_faces(self):
        ffmpeg = shutil.which('ffmpeg')
        self.assertIsNotNone(ffmpeg, 'FFmpeg is required for the point-shadow oracle')
        backend = os.environ.get('BLOODFORGE_TEST_POINT_SHADOW_BACKEND', 'egl-software')
        self.assertIn(backend, ('egl', 'egl-software'))
        w, h = 192, 128
        geometry = ('box Wall 6 4 0.1\nmove Wall 0 0 -5\n'
                    'box Blocker 0.28 0.6 0.12\nmove Blocker 0 0 -4.5\n')
        blocker_x, light_x = (-.53, .53, .53), (0, 0, -.55)

        def render(label, intensity, range_):
            lamp = {'type': 'point', 'intensity': intensity, 'color': [1, 0, 0]}
            if range_ is not None:
                lamp['range'] = range_
            scene = self.scene(geometry, {}, fps=3, duration=1,
                               nodes=[{'name': 'Cam', 'camera': {'yfov_degrees': 60}},
                                      {'name': 'Wall', 'material': 'Gray'}, {'name': 'Blocker'},
                                      {'name': 'Sun', 'light': {'type': 'directional', 'intensity': .55}},
                                      {'name': 'Rig'}, {'name': 'Lamp', 'parent': 'Rig',
                                       'translation': [0, 0, -4], 'light': lamp}],
                               materials={'Gray': {'base_color': [.35, .35, .35, 1]}},
                               tracks=[{'node': node, 'path': 'translation', 'times': [0, 1/3, 2/3],
                                        'values': [[x, 0, 0] for x in positions]}
                                       for node, positions in [('Blocker', blocker_x), ('Rig', light_x)]])
            output = self.base / f'{label}.mp4'
            result = self.run_preview('video', scene, '--camera', 'Cam', '--lit-color',
                                      '--backend', backend, '--width', str(w), '--height', str(h),
                                      '-o', output, path=Path(ffmpeg).parent)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('EGL hardware' if backend == 'egl' else 'EGL software', result.stderr)
            raw = subprocess.check_output([ffmpeg, '-v', 'error', '-threads', '1', '-i', output,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
            self.assertEqual(len(raw), 3*w*h*3)
            return raw

        def sample(raw, frame, x):
            # Independently project x onto the front of the wall at z=-4.95.
            px = int(w/2 + h/2*x/(4.95 * (3**-0.5)))
            start = ((frame*h + h//2)*w + px)*3
            return tuple(raw[start:start+3])

        # Rays to .86 and 1.11 hit the same blocker, but lie on opposite
        # sides of the cube seam at |x|=.95. Neither sample is camera-occluded.
        # Between frames 0 and 1 only the blocker moves; between 1 and 2 only
        # the point's parent moves, shifting the projected shadow right again.
        samples = [((-1.11, -.86), (.86, 1.11)),
                   ((.86, 1.11), (-.86, -1.11, 1.66)),
                   ((1.66,), (.86,))]
        off = render('point-off', 0, 4)
        for label, range_ in [('finite', 4), ('unlimited', None)]:
            with self.subTest(range=range_):
                on = render(label, 8, range_)
                for frame, (_, visible) in enumerate(samples):
                    for x in visible:
                        bright, reference = sample(on, frame, x), sample(off, frame, x)
                        self.assertGreater(bright[0], reference[0] + 35, (frame, x, bright, reference))
                for frame, (occluded, _) in enumerate(samples):
                    for x in occluded:
                        shadow, reference = sample(on, frame, x), sample(off, frame, x)
                        self.assertLessEqual(max(abs(a-b) for a, b in zip(shadow, reference)), 8,
                                             f'frame {frame} x={x}: point shadow should preserve ambient + sun; '
                                             f'got {shadow}, point-off control {reference}')

    def test_layout_changes_only_safe_frame_pixels_in_animated_room(self):
        ffmpeg = shutil.which('ffmpeg')
        if not ffmpeg:
            self.skipTest('ffmpeg is required for video verification')
        tools = self.base / 'tools'
        tools.mkdir()
        raw = self.base / 'raw.rgb'
        encoder = tools / 'ffmpeg'
        encoder.write_text(f'#!{sys.executable}\n'
                           'import pathlib, subprocess, sys\n'
                           'pixels = sys.stdin.buffer.read()\n'
                           f'pathlib.Path({str(raw)!r}).write_bytes(pixels)\n'
                           f'raise SystemExit(subprocess.run([{ffmpeg!r}, *sys.argv[1:]], input=pixels).returncode)\n')
        encoder.chmod(0o700)
        outputs = []
        for mode in ('clay', 'layout'):
            output = self.base / f'{mode}.mp4'
            result = self.run_preview('video', ROOM, '--camera', 'Follow', '--end', '.25',
                                      '--width', '160', '--height', '90', f'--{mode}', '-o', output, path=tools)
            self.success(result, output)
            outputs.append(raw.read_bytes())
        clean, layout = outputs
        stride = 160*90*3
        self.assertEqual(len(clean), 6*stride)
        self.assertGreater(len({clean[i:i+stride] for i in range(0, len(clean), stride)}), 1)
        expected = bytearray(clean)
        for base in range(0, len(clean), stride):
            for y in range(9, 81):
                for x in range(16, 144):
                    if x in (16, 143) or y in (9, 80):
                        offset = base + (y*160+x)*3
                        expected[offset:offset+3] = b'\xff\xff\xff'
        self.assertTrue(layout == expected, 'layout differs from the clean RGB plus the safe frame')

    def test_video_encodes_animated_room_at_scene_fps(self):
        ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
        if not ffmpeg or not ffprobe:
            self.skipTest('ffmpeg and ffprobe are required for video verification')
        tools = self.base / 'tools'
        tools.mkdir()
        # Assert the encoder's pathname stays private while it is open for writing.
        encoder = tools / 'ffmpeg'
        encoder.write_text(f'#!{sys.executable}\n'
                           'import pathlib, os, stat, sys\n'
                           'path = pathlib.Path(sys.argv[-1].removeprefix("file:"))\n'
                           'assert path.parent.parent == pathlib.Path.cwd(), "stage on output filesystem"\n'
                           'assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700, "private stage"\n'
                           f'os.execv({ffmpeg!r}, [{ffmpeg!r}, *sys.argv[1:]])\n')
        encoder.chmod(0o700)
        output = self.base / 'room.MP4'
        result = self.run_preview('video', ROOM, '--end', '0.25', '-o', output,
                                  '--clay', '--camera', 'Follow', '--width', '160', '--height', '90', path=tools)
        self.success(result, output)
        self.assertCountEqual(self.base.iterdir(), [tools, output])
        probe = subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'v:0',
                                         '-count_frames', '-show_streams', '-of', 'json', output])
        stream, = json.loads(probe)['streams']
        with ROOM.open() as authored:
            fps = json.load(authored)['fps']
        self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height']),
                         ('h264', 'yuv420p', 160, 90))
        self.assertEqual(stream['r_frame_rate'], f'{fps}/1')
        self.assertEqual(int(stream['nb_read_frames']), (fps + 3) // 4)
        hashes = subprocess.check_output([ffmpeg, '-v', 'error', '-i', output, '-f', 'framemd5', '-'])
        frames = [line.split(b',')[-1].strip() for line in hashes.splitlines() if not line.startswith(b'#')]
        self.assertGreater(len(set(frames)), 1)


if __name__ == '__main__':
    unittest.main()
