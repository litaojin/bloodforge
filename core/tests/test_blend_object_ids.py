"""Black-box integer ID export and independent camera-ray oracle."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

from test_blend_depth import CC, read_depth
from test_blend_inspect import BIN
from test_blend_normals import read_normals

FIXTURES = Path(__file__).with_name('fixtures')
SOURCE = FIXTURES / 'object-ids.blend'


def read_object_ids(path):
    with path.open('rb') as stream:
        assert stream.read(8) == b'BFOBJID\n'
        length, = struct.unpack('<I', stream.read(4))
        manifest = json.loads(stream.read(length))
        w, h = manifest['width'], manifest['height']
        assert manifest['frame_bytes'] == 4*w*h
        frames = []
        for _ in manifest['frames']:
            pixels = struct.unpack(f'<{w*h}I', stream.read(4*w*h))
            frames.append([pixels[y*w:(y+1)*w] for y in range(h)])
        assert not stream.read(1)
    return manifest, frames


class BlendObjectIdTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        self.output = self.cwd / 'output.bids'

    def run_pass(self, *args, mode='--object-ids', output=None, env=None,
                 source=SOURCE, verb='video'):
        return subprocess.run([BIN, 'stage', verb, source, mode, '-o', output or self.output, *args],
                              cwd=self.cwd, env={'PATH': '/nonexistent', **(env or {})},
                              capture_output=True, text=True, timeout=90)

    def test_saved_objects_win_at_opaque_pixels_across_cuts(self):
        original = SOURCE.read_bytes()
        result = self.run_pass()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{self.output}\n')
        manifest, frames = read_object_ids(self.output)
        keys = ('format', 'width', 'height', 'fps', 'background', 'encoding', 'row_order')
        self.assertEqual(tuple(manifest[k] for k in keys),
                         ('bloodforge-object-ids-v1', 96, 96, 4, 0, 'u32le', 'top-to-bottom'))
        objects = [{'id': i, 'name': name} for i, name in enumerate(
            ['Fog', 'Zulu rear', 'Alpha front', 'Tie'], 1)]
        self.assertEqual(manifest['objects'], objects)
        expected_meta = [{'index': i, 'source_frame': i+7, 'camera': 'First' if i < 2 else 'Cut'}
                         for i in range(4)]
        self.assertEqual(manifest['frames'], expected_meta)
        for mode, ext, decode in [('--linear-depth', 'bdepth', read_depth),
                                  ('--camera-normals', 'bnormals', read_normals)]:
            path = self.cwd / f'control.{ext}'
            result = self.run_pass(mode=mode, output=path)
            self.assertEqual(result.returncode, 0, result.stderr)
            meta, control = decode(path)
            self.assertEqual([{k: m[k] for k in ('index', 'source_frame', 'camera')} for m in meta['frames']],
                             expected_meta)
            for ids, reference in zip(frames, control, strict=True):
                for row, refrow in zip(ids, reference, strict=True):
                    self.assertEqual(tuple(v != 0 for v in row),
                                     tuple(any(v) if isinstance(v, tuple) else v > 0 for v in refrow))
        for i, frame in enumerate(frames):
            cx, cy = (0, 0) if i < 2 else (.8, .47)
            counts = dict(front=0, rear=0, overlap=0, fog=0, background=0)
            for y, row in enumerate(frame):
                for x, value in enumerate(row):
                    # Direct perspective ray intersections with the original authored quad planes.
                    # Skip exact edge ties against float32 saved coordinates.
                    u, v = (x+.5)/48-1, 1-(y+.5)/48
                    hits = []
                    for ox, oy, z, scale in [(.19, .16, 1.5, .22), (.37, -.11, 2, 1), (-.55, .13, 3, 1)]:
                        px, py = (cx + u*z - ox)/scale, (cy + v*z - oy)/scale
                        if min(abs(px+.91), abs(px-.83), abs(py+.79), abs(py-.71)) < 1e-6:
                            break
                        hits.append(-.91 < px < .83 and -.79 < py < .71)
                    if len(hits) != 3:
                        continue
                    fog, front, rear = hits
                    # A volume-only output is unsupported, not direct glass.
                    self.assertEqual(value, 1 if fog else 3 if front else 2 if rear else 0, (i, x, y))
                    region = 'fog' if fog else 'overlap' if front and rear else 'front' if front else 'rear' if rear else 'background'
                    counts[region] += 1
            self.assertTrue(all(n > 20 for n in counts.values()), counts)
        self.assertEqual(frames[0], frames[1])
        self.assertEqual(frames[2], frames[3])
        self.assertNotEqual(frames[0], frames[2])
        trimmed = self.cwd / 'trim.bids'
        result = self.run_pass('--time', '.5', '--end', '.75', output=trimmed)
        self.assertEqual(result.returncode, 0, result.stderr)
        trim_meta, trim_frames = read_object_ids(trimmed)
        self.assertEqual(trim_meta['objects'], objects)
        self.assertEqual(trim_meta['frames'], [dict(expected_meta[2], index=0)])
        self.assertEqual(trim_frames, [frames[2]])
        self.assertEqual(SOURCE.read_bytes(), original)

    def test_rejects_unsupported_modes_and_bounded_output_without_staging(self):
        for args, reason, kwargs in [
            (('--linear-depth',), 'mutually exclusive', {}),
            (('--camera-normals',), 'mutually exclusive', {}),
            (('--color',), 'exclusive', {}),
            (('--backend', 'egl-software'), 'CPU', {}),
            (('--cpu-frame-workers', '2'), 'serial', {}),
            ((), 'native .blend video', {'verb': 'snapshot'}),
            ((), 'native .blend video', {'source': self.cwd / 'input.bfs.json'}),
            ((), 'output must end in .bids', {'output': self.cwd / 'out.pfm'}),
            (('--width', '97'), 'even width', {}),
            (('--width', '8192', '--height', '2048'), '512 MiB',
             {'source': FIXTURES / 'camera-cuts-three-shot.blend'}),
        ]:
            with self.subTest(args=args, reason=reason):
                result = self.run_pass(*args, **kwargs)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(reason, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(list(self.cwd.iterdir()), [])

    def test_existing_files_and_dangling_symlinks_are_not_replaced(self):
        self.output.write_bytes(b'keep')
        result = self.run_pass()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('output already exists', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(self.output.read_bytes(), b'keep')
        self.output.unlink()
        missing = self.cwd / 'missing'
        self.output.symlink_to(missing)
        result = self.run_pass()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('output already exists', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(self.output.readlink(), missing)
        self.assertEqual(list(self.cwd.iterdir()), [self.output])

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_delayed_staging_close_error_does_not_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            shim = Path(directory) / 'fail_depth_close.so'
            source = Path(__file__).with_name('fail_depth_close.c').resolve()
            subprocess.run([CC, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                            source, '-o', shim, '-ldl'], check=True, timeout=30)
            result = self.run_pass(env={
                'LD_PRELOAD': str(shim),
                'BLOODFORGE_TEST_DEPTH_STAGING_PREFIX': str(self.cwd / f'.{self.output.name}.blood-tmp-'),
                'BLOODFORGE_TEST_DEPTH_OUTPUT': str(self.output),
            })
        self.assertIn('injected staging close EIO (destination absent)', result.stderr)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('write preview', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])
