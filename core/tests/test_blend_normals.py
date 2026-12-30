"""Independent readers and geometry oracles for the native camera-normal pass."""
import json
import math
from pathlib import Path
import resource
import signal
import struct
import subprocess
import sys
import tempfile
import unittest

from test_blend_color import cross
from test_blend_depth import CC, read_depth, triangle_depth
from test_blend_inspect import BIN
from test_blend_video import FFMPEG

FIXTURES = Path(__file__).with_name('fixtures')


def read_normals(path):
    frames = []
    with path.open('rb') as stream:
        assert stream.read(8) == b'BFNORM3\n'
        length, = struct.unpack('<I', stream.read(4))
        manifest = json.loads(stream.read(length))
        w, h = manifest['width'], manifest['height']
        for _ in manifest['frames']:
            start = stream.tell()
            assert stream.readline() == b'PF\n'
            assert stream.readline() == f'{w} {h}\n'.encode()
            assert stream.readline() == b'-1.0\n'
            values = list(struct.iter_unpack('<fff', stream.read(12*w*h)))
            assert len(values) == w*h
            assert stream.tell() - start == manifest['frame_bytes']
            frames.append([values[y*w:(y+1)*w] for y in reversed(range(h))])
        assert not stream.read(1)
    return manifest, frames


class BlendNormalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        self.output = self.cwd / 'output.bnormals'

    def run_pass(self, fixture, *args, mode='--camera-normals', output=None, **kwargs):
        source = FIXTURES / f'{fixture}.blend'
        original = source.read_bytes()
        result = self.invoke('video', source, mode, '-o', output or self.output, *args, **kwargs)
        self.assertEqual(source.read_bytes(), original)
        return result

    def invoke(self, *args, env=None, **kwargs):
        return subprocess.run([BIN, 'stage', *args], cwd=self.cwd,
                              env={'PATH': '/nonexistent', **(env or {})}, capture_output=True,
                              text=True, timeout=90, **kwargs)

    def assert_vector(self, actual, expected, where):
        self.assertTrue(all(math.isclose(a, b, abs_tol=2e-6) for a, b in zip(actual, expected)),
                        (where, actual, expected))

    def test_clipped_oblique_face_and_overlap_keep_the_raster_winner(self):
        # Independently intersect the original authored triangle, not the raster's clipped fan.
        tilted = ((-.4, -.4, -.5), (1.6, -1.6, -4), (0, 1.6, -3))
        unscaled = cross((2, -1.2, -3.5), (.4, 2, -2.5))
        normal = tuple(c/math.hypot(*unscaled) for c in unscaled)
        self.assertTrue(all(abs(c) > .2 for c in normal))
        previous = None
        depth_file = self.cwd / 'output.bdepth'
        for fixture in ('color', 'color-reversed'):
            result = self.run_pass(fixture, '--end', '.01')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, f'{self.output}\n')
            self.assertEqual(list(self.cwd.iterdir()), [self.output])
            manifest, (pixels,) = read_normals(self.output)
            self.output.unlink()
            self.assertEqual((manifest['format'], manifest['width'], manifest['height'], manifest['space'],
                              manifest['axes'], manifest['normal'], manifest['background']),
                             ('bloodforge-camera-normals-v1', 96, 96, 'camera',
                              ['right', 'up', 'backward'], 'winding-geometric-triangle', [0, 0, 0]))
            result = self.run_pass(fixture, '--end', '.01', mode='--linear-depth', output=depth_file)
            self.assertEqual(result.returncode, 0, result.stderr)
            _, (depth,) = read_depth(depth_file)
            depth_file.unlink()
            if previous is not None:
                self.assertEqual(previous, pixels)
            previous = pixels
            totals = dict(overlap=0, clipped=0, oblique=0, background=0)
            for y, row in enumerate(pixels):
                for x, value in enumerate(row):
                    self.assertEqual(any(value), depth[y][x] > 0, (fixture, x, y))
                    ray = ((x+.5)/48-1, 1-(y+.5)/48, -1)
                    z = triangle_depth(ray, tilted)
                    px, py = ray[0]*1.2, ray[1]*1.2
                    if min(abs(px-a) for a in (.1, .5)) < 1e-8 or abs(py+.35) < 1e-8:
                        continue  # Exact coverage edges and near-plane ties.
                    if z is not None and abs(z-1) < 1e-7:
                        continue
                    if .1 < px < .5 and -.35 < py < 0 and (z is None or z < 1 or z > 1.2):
                        expected = (0, 0, 1)
                        totals['overlap'] += z is not None and z > 1.2
                    elif z is not None and z >= 1:
                        expected = normal
                        totals['oblique'] += 1
                    else:
                        expected = (0, 0, 0)
                        totals['clipped' if z is not None else 'background'] += 1
                    self.assert_vector(value, expected, (fixture, x, y))
            self.assertTrue(all(n > 20 for n in totals.values()), totals)

    def test_saved_cuts_and_camera_motion_rotate_the_same_world_normal(self):
        args = ['--time', '.5', '--end', '2.25', '--width', '160']
        fixture = 'camera-cuts-three-shot'
        result = self.run_pass(fixture, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest, frames = read_normals(self.output)
        depth_file = self.cwd / 'output.bdepth'
        result = self.run_pass(fixture, *args, mode='--linear-depth', output=depth_file)
        self.assertEqual(result.returncode, 0, result.stderr)
        depth_manifest, depths = read_depth(depth_file)
        oracle = json.loads((FIXTURES / 'camera-cuts-oracle.json').read_text())
        samples = [s for s in oracle['samples'] if 23 <= s['frame'] <= 29]
        self.assertEqual((manifest['width'], manifest['height'], manifest['fps'], len(frames), len(depths)),
                         (160, 120, 4, len(samples), len(samples)))
        expected_vectors = []
        for i, (meta, pixels, depth, sample) in enumerate(zip(manifest['frames'], frames, depths, samples)):
            identity = (i, sample['frame'], sample['camera'])
            self.assertEqual(tuple(meta[k] for k in ('index', 'source_frame', 'camera')), identity)
            self.assertEqual(tuple(depth_manifest['frames'][i][k] for k in ('index', 'source_frame', 'camera')), identity)
            # Both landmarks are +Z world-facing. For this rigid evaluated Blender camera,
            # the signed camera-space result is R^T * (0,0,1), the third row of R.
            expected = tuple(sample['matrix'][2][:3])
            expected_vectors.append(expected)
            self.assertTrue(all(abs(c) > .01 for c in expected))
            hits = 0
            for y, row in enumerate(pixels):
                for x, value in enumerate(row):
                    self.assertEqual(any(value), depth[y][x] > 0, (identity, x, y))
                    if depth[y][x] > 0:
                        hits += 1
                        self.assert_vector(value, expected, (identity, x, y))
                    else:
                        self.assertEqual(value, (0, 0, 0))
            self.assertGreater(hits, 100)
        self.assertGreater(len(set(expected_vectors)), 4)

    def test_mirrored_nonuniform_transform_preserves_back_facing_winding(self):
        result = self.run_pass('normals-winding')
        self.assertEqual(result.returncode, 0, result.stderr)
        _, (pixels,) = read_normals(self.output)
        # Saved authored view-space edges are (-3,0,.5) and (-1.5,1.5,0).
        # The model's mirrored scale reverses the normal; do not face-forward it.
        expected = tuple(c/math.sqrt(38) for c in (-1, -1, -6))
        self.assert_vector(pixels[32][32], expected, (32, 32))
        foreground = [value for row in pixels for value in row if any(value)]
        self.assertGreater(len(foreground), 100)
        for value in foreground:
            self.assert_vector(value, expected, 'mirrored triangle')
        self.assertEqual(pixels[0][0], (0, 0, 0))

    @unittest.skipUnless(FFMPEG, 'requires FFmpeg to encode and independently decode the clay preview')
    def test_normal_foreground_matches_decoded_clay_preview_across_cuts(self):
        fixture = 'camera-cuts-three-shot'
        args = ['--time', '.5', '--end', '2.25', '--width', '160']
        result = self.run_pass(fixture, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest, frames = read_normals(self.output)
        clip = self.cwd / 'clay.mp4'
        result = self.run_pass(fixture, *args, mode='--clay', output=clip,
                               env={'PATH': str(Path(FFMPEG).parent)})
        self.assertEqual(result.returncode, 0, result.stderr)
        rgb = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', clip,
                                       '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], timeout=30)
        stride = 3*manifest['width']*manifest['height']
        self.assertEqual(len(rgb), len(frames)*stride)
        for i, pixels in enumerate(frames):
            normal_mask = {k for k, n in enumerate(n for row in pixels for n in row) if any(n)}
            raw = memoryview(rgb)[i*stride:(i+1)*stride]
            clay_mask = {k for k in range(stride//3) if min(raw[3*k:3*k+3]) > 85}
            # Codec edge ringing makes this comparison approximate. The numeric
            # normal/depth mask comparisons above are exact for every pixel.
            self.assertGreater(len(normal_mask & clay_mask)/len(normal_mask | clay_mask), .94, i)

    def test_refuses_incompatible_modes_and_input_types(self):
        source = FIXTURES / 'depth-scaled.blend'
        for verb, operand, output, flags, reason in (
            ('snapshot', source, self.output, (), 'requires native .blend video'),
            ('video', 'missing.bfs.json', self.output, (), 'requires native .blend video'),
            ('video', source, self.cwd / 'output.bdepth', (), 'must end in .bnormals'),
            ('video', source, self.output, ('--linear-depth',), 'exclusive'),
            ('video', source, self.output, ('--clay',), 'exclusive'),
            ('video', source, self.output, ('--color',), 'exclusive'),
            ('video', source, self.output, ('--layout',), 'exclusive'),
            ('video', source, self.output, ('--lit-color',), 'exclusive'),
            ('video', source, self.output, ('--backend', 'egl-software'), 'CPU'),
            ('video', source, self.output, ('--cpu-frame-workers', '2'), 'serial'),
            ('video', source, self.output, ('--timings',), '--timings'),
            ('video', source, self.output, ('--extended-work',), '--extended-work'),
        ):
            with self.subTest(verb=verb, flags=flags, output=output):
                result = self.invoke(verb, operand, '--camera-normals', '-o', output, *flags)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(list(self.cwd.iterdir()), [])

    def test_bounds_rgb_payload_before_publication(self):
        result = self.run_pass('camera-cuts-three-shot', '--end', '.75', '--width', '4096', '--height', '4096')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('camera normals output exceeds 512 MiB', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_refuses_existing_file_and_dangling_symlink(self):
        for symlink in (False, True):
            with self.subTest(symlink=symlink):
                if symlink:
                    self.output.symlink_to(self.cwd / 'missing')
                else:
                    self.output.write_bytes(b'keep')
                try:
                    result = self.run_pass('depth-scaled')
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn('output already exists', result.stderr)
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(list(self.cwd.iterdir()), [self.output])
                    if symlink:
                        self.assertEqual(self.output.readlink(), self.cwd / 'missing')
                    else:
                        self.assertEqual(self.output.read_bytes(), b'keep')
                finally:
                    self.output.unlink(missing_ok=True)

    def test_late_write_error_does_not_publish(self):
        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (160000, 160000))

        # Allow the first 128x96 RGB PFM but fail during the second one.
        result = self.run_pass('camera-cuts-three-shot', '--end', '.5', preexec_fn=limit_file_size)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('write preview', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_delayed_staging_close_error_does_not_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            shim = Path(directory) / 'fail_close.so'
            source = Path(__file__).with_name('fail_depth_close.c').resolve()
            subprocess.run([CC, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                            source, '-o', shim, '-ldl'], check=True, timeout=30)
            result = self.run_pass('depth-scaled', env={
                'LD_PRELOAD': str(shim),
                'BLOODFORGE_TEST_DEPTH_STAGING_PREFIX': str(self.cwd / f'.{self.output.name}.blood-tmp-'),
                'BLOODFORGE_TEST_DEPTH_OUTPUT': str(self.output),
            })
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('injected staging close EIO (destination absent)', result.stderr)
        self.assertIn('write preview', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])
