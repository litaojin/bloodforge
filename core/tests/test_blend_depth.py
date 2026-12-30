"""Read the native depth artifact without renderer, Blender, or FFmpeg APIs."""
import json
import math
from pathlib import Path
import resource
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import unittest

from test_blend_color import cross, dot
from test_blend_inspect import BIN
from test_blend_video import FFMPEG, FFPROBE

FIXTURES = Path(__file__).with_name('fixtures')
CC = shutil.which('cc')


def read_depth(path):
    frames = []
    with path.open('rb') as stream:
        assert stream.read(8) == b'BFDEPTH\n'
        length, = struct.unpack('<I', stream.read(4))
        manifest = json.loads(stream.read(length))
        width, height = manifest['width'], manifest['height']
        for _ in manifest['frames']:
            start = stream.tell()
            assert stream.readline() == b'Pf\n'
            assert stream.readline() == f'{width} {height}\n'.encode()
            assert stream.readline() == b'-1.0\n'
            values = struct.unpack(f'<{width*height}f', stream.read(4*width*height))
            assert stream.tell() - start == manifest['frame_bytes']
            # PFM rows are bottom-first. Expose a top-left pixel array to tests.
            frames.append([values[y*width:(y+1)*width] for y in reversed(range(height))])
        assert not stream.read(1)
    return manifest, frames


def triangle_depth(ray, points):
    a, b, c = points
    ab, ac = [bi-ai for ai, bi in zip(a, b)], [ci-ai for ai, ci in zip(a, c)]
    normal = cross(ab, ac)
    det = dot(ray, normal)
    if abs(det) < 1e-12:
        return None
    u = -dot(ray, cross(a, ac))/det
    v = -dot(ray, cross(ab, a))/det
    if u >= 0 and v >= 0 and u+v <= 1:
        return dot(a, normal)/det
    return None


class BlendDepthTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        self.output = self.cwd / 'output.bdepth'

    def run_depth(self, fixture, *args, program=BIN, preexec_fn=None, env=None):
        source = FIXTURES / f'{fixture}.blend'
        original = source.read_bytes()
        result = subprocess.run([program, 'stage', 'video', source, '--linear-depth',
                                 '-o', self.output, *args], cwd=self.cwd,
                                env={'PATH': '/nonexistent', **(env or {})}, capture_output=True,
                                text=True, timeout=90, preexec_fn=preexec_fn)
        self.assertEqual(source.read_bytes(), original)
        return result

    def test_trimmed_depth_follows_the_saved_camera_cuts(self):
        result = self.run_depth('camera-cuts-three-shot', '--time', '.5', '--end', '2.25')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{self.output}\n')
        self.assertEqual(set(self.cwd.iterdir()), {self.output})
        manifest, frames = read_depth(self.output)
        oracle = json.loads((FIXTURES / 'camera-cuts-oracle.json').read_text())
        self.assertEqual((manifest['format'], manifest['width'], manifest['height'], manifest['fps'],
                          manifest['units'], manifest['axis'], manifest['background'], manifest['meters_per_blender_unit']),
                         ('bloodforge-linear-depth-v1', 128, 96, 4, 'm', 'camera_-Z', 0, 1))
        samples = [s for s in oracle['samples'] if 23 <= s['frame'] <= 29]
        self.assertEqual(len(frames), len(samples))
        for index, (meta, pixels, sample) in enumerate(zip(manifest['frames'], frames, samples)):
            self.assertEqual((meta['index'], meta['source_frame'], meta['camera']),
                             (index, sample['frame'], sample['camera']))
            self.assertAlmostEqual(meta['near_m'], sample['intrinsics']['clip_start'])
            self.assertAlmostEqual(meta['far_m'], sample['intrinsics']['clip_end'])
            # Build a ray-plane oracle from Blender's independently projected
            # corners. (u*z, v*z, z) is an affine view-space basis; the
            # intersection parameter along (u,v,1) is still forward depth.
            patches = [[(u*z, v*z, z) for u, v, z in shape['corners']]
                       for shape in sample['landmarks']]
            hits = 0
            for y, row in enumerate(pixels):
                for x, value in enumerate(row):
                    ray = ((x+.5)/128, 1-(y+.5)/96, 1)
                    expected = [triangle_depth(ray, [patch[i] for i in tri])
                                for patch in patches for tri in ((0, 1, 2), (0, 2, 3))]
                    expected = min((z for z in expected if z is not None), default=0)
                    if expected:
                        hits += 1
                        self.assertTrue(math.isclose(value, expected, rel_tol=2e-6),
                                        (sample['frame'], x, y, value, expected))
                    else:
                        self.assertEqual(value, 0, (sample['frame'], x, y))
            self.assertGreater(hits, 100)
            self.assertEqual(pixels[0][0], 0)

    def test_clipped_overlap_uses_nearest_forward_depth_in_either_order(self):
        # Geometry, optics and near plane in fixtures/author_color.py. Use
        # direct ray/triangle intersection rather than clipping/raster code.
        tilted = ((-.4, -.4, -.5), (1.6, -1.6, -4), (0, 1.6, -3))
        totals = {'overlap': 0, 'clipped': 0, 'tilted': 0, 'background': 0}
        previous = None
        for fixture in ('color', 'color-reversed'):
            result = self.run_depth(fixture, '--end', '.01')
            self.assertEqual(result.returncode, 0, result.stderr)
            meta, (pixels,) = read_depth(self.output)
            self.output.unlink()
            self.assertEqual((meta['width'], meta['height']), (96, 96))
            if previous is not None:
                self.assertEqual(previous, pixels)
                continue
            previous = pixels
            for y, row in enumerate(pixels):
                for x, value in enumerate(row):
                    ray = ((x+.5)/48-1, 1-(y+.5)/48, -1)
                    z = triangle_depth(ray, tilted)
                    front = .1 < ray[0]*1.2 < .5 and -.35 < ray[1]*1.2 < 0
                    # Ignore exact authored edges (float32 and coverage tie).
                    if min(abs(ray[0]*1.2-a) for a in (.1, .5)) < 1e-8 or abs(ray[1]*1.2+.35) < 1e-8:
                        continue
                    if z is not None and abs(z-1) < 1e-7:
                        continue
                    if front and (z is None or z < 1 or z > 1.2):
                        expected = 1.2
                        totals['overlap'] += z is not None and z > 1.2
                    elif z is not None and z >= 1:
                        expected = z
                        totals['tilted'] += 1
                    else:
                        expected = 0
                        totals['clipped' if z is not None else 'background'] += 1
                    self.assertAlmostEqual(value, expected, delta=2e-6, msg=f'{x},{y}')
        self.assertTrue(all(n > 20 for n in totals.values()), totals)

    def test_metric_scale_and_far_clipping(self):
        result = self.run_depth('depth-scaled')
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest, (pixels,) = read_depth(self.output)
        self.assertEqual(manifest['meters_per_blender_unit'], .25)
        frame, = manifest['frames']
        self.assertEqual((frame['near_m'], frame['far_m']), (.25, 1.0))
        self.assertEqual(pixels[24][20], .5)
        self.assertEqual(pixels[24][44], 0)  # This panel is behind the far plane.

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_depth_coverage_agrees_with_both_clean_mp4_modes(self):
        fixture = 'camera-cuts-three-shot'
        args = ['--time', '.5', '--end', '2.25', '--width', '160']
        result = self.run_depth(fixture, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest, frames = read_depth(self.output)
        width, height = manifest['width'], manifest['height']
        self.assertEqual((width, height), (160, 120))
        stride = 3*width*height
        for mode in ('--clay', '--color'):
            with self.subTest(mode=mode):
                output = self.cwd / f'{mode[2:]}.mp4'
                source = FIXTURES / f'{fixture}.blend'
                result = subprocess.run([BIN, 'stage', 'video', source, mode, *args, '-o', output],
                                        cwd=self.cwd, capture_output=True, text=True, timeout=90)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(subprocess.check_output([FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                                                             '-count_frames', '-show_streams', '-of', 'json', output]))
                stream, = report['streams']
                self.assertEqual((stream['codec_name'], stream['width'], stream['height'], stream['avg_frame_rate'],
                                  int(stream['nb_read_frames'])), ('h264', width, height, '4/1', len(frames)))
                rgb = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', output,
                                               '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
                self.assertEqual(len(rgb), len(frames)*stride)
                for i, pixels in enumerate(frames):
                    depth_mask = {k for k, depth in enumerate(z for row in pixels for z in row) if depth > 0}
                    color_mask = set()
                    frame = memoryview(rgb)[i*stride:(i+1)*stride]
                    for k in range(width*height):
                        r, g, b = frame[3*k:3*k+3]
                        if (min(r, g, b) > 85 if mode == '--clay' else max(r, g) > 110 and max(r, g) > 1.5*b):
                            color_mask.add(k)
                    self.assertGreater(len(depth_mask & color_mask)/len(depth_mask | color_mask), .94, (mode, i))

    def test_no_publication_on_late_write_error(self):
        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (65536, 65536))

        # The first 128x96 PFM fits; the second one exceeds the total limit.
        result = self.run_depth('camera-cuts-three-shot', '--end', '.5', preexec_fn=limit_file_size)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('write preview', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_no_publication_on_staging_close_error(self):
        with tempfile.TemporaryDirectory() as directory:
            shim = Path(directory) / 'fail_depth_close.so'
            source = Path(__file__).with_name('fail_depth_close.c').resolve()
            subprocess.run([CC, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                            source, '-o', shim, '-ldl'], check=True, timeout=30)
            result = self.run_depth('depth-scaled', env={
                'LD_PRELOAD': str(shim),
                'BLOODFORGE_TEST_DEPTH_STAGING_PREFIX': str(self.cwd / f'.{self.output.name}.blood-tmp-'),
                'BLOODFORGE_TEST_DEPTH_OUTPUT': str(self.output),
            })
        self.assertIn('injected staging close EIO', result.stderr)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('injected staging close EIO (destination absent)', result.stderr)
        self.assertIn('write preview', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_refuses_existing_file_and_dangling_symlink(self):
        self.output.write_bytes(b'keep')
        result = self.run_depth('camera-cuts-three-shot', '--end', '.25')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('output already exists', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(self.output.read_bytes(), b'keep')
        self.output.unlink()
        self.output.symlink_to(self.cwd / 'missing')
        result = self.run_depth('camera-cuts-three-shot', '--end', '.25')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('output already exists', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertTrue(self.output.is_symlink())
        self.assertEqual(list(self.cwd.iterdir()), [self.output])

    def test_rejects_unsupported_depth_options_and_bounded_output(self):
        for args, reason in (
            (('--clay',), 'exclusive'), (('--color',), 'exclusive'),
            (('--layout',), 'exclusive'), (('--lit-color',), 'exclusive'),
            (('--backend', 'egl-software'), 'CPU'), (('--cpu-frame-workers', '2'), 'serial'),
            (('--timings',), '--timings'), (('--extended-work',), '--extended-work'),
            (('--camera', 'Fixed tight'), 'omit --camera'), (('--width', '97'), 'even width'),
            (('--width', '4096', '--height', '4096'), '512 MiB'),
        ):
            with self.subTest(args=args):
                result = self.run_depth('camera-cuts-three-shot', *args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(list(self.cwd.iterdir()), [])

    def test_rejects_unsupported_camera_before_publication(self):
        result = self.run_depth('camera-cuts-orthographic')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('requires a perspective camera', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_rejects_non_blend_inputs_snapshot_and_wrong_extension(self):
        source = FIXTURES / 'depth-scaled.blend'
        for verb, operand, output, reason in (
            ('snapshot', source, self.output, 'requires native .blend video'),
            ('video', 'missing.bfs.json', self.output, 'requires native .blend video'),
            ('video', source, self.cwd / 'output.mp4', 'must end in .bdepth'),
        ):
            with self.subTest(verb=verb, input=operand, output=output):
                result = subprocess.run([BIN, 'stage', verb, operand, '--linear-depth', '-o', output],
                                        cwd=self.cwd, env={'PATH': '/nonexistent'}, capture_output=True,
                                        text=True, timeout=90)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(list(self.cwd.iterdir()), [])
