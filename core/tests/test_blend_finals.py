"""Native saved-camera EXR finals, exercised from an unrelated working directory."""
import fcntl
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from test_blend_inspect import BIN

FIXTURES = Path(__file__).with_name('fixtures')
CUT = FIXTURES / 'camera-cuts-three-shot.blend'
CC = shutil.which('cc')


def read_exr(path):
    """Independent reader for the documented uncompressed scanline subset."""
    data = path.read_bytes()
    assert struct.unpack_from('<II', data) == (20000630, 2)
    pos = 8
    attrs = {}
    while data[pos]:
        end = data.index(0, pos)
        name = data[pos:end].decode('ascii')
        pos = end + 1
        end = data.index(0, pos)
        kind = data[pos:end].decode('ascii')
        size, = struct.unpack_from('<I', data, end + 1)
        pos = end + 5
        attrs[name] = kind, data[pos:pos+size]
        pos += size
    pos += 1
    assert attrs['compression'] == ('compression', b'\0')
    assert attrs['lineOrder'] == ('lineOrder', b'\0')
    kind, channels = attrs['channels']
    assert kind == 'chlist'
    chunk = struct.pack('<iB3xii', 2, 0, 1, 1)
    assert channels == b''.join(c + b'\0' + chunk for c in (b'B', b'G', b'R')) + b'\0'
    kind, window = attrs['dataWindow']
    assert kind == 'box2i' and attrs['displayWindow'] == (kind, window)
    x0, y0, x1, y1 = struct.unpack('<4i', window)
    assert x0 == y0 == 0
    w, h = x1+1, y1+1
    pixels = []
    start = pos + 8*h
    for y in range(h):
        offset, = struct.unpack_from('<Q', data, pos+8*y)
        assert offset == start
        assert struct.unpack_from('<ii', data, offset) == (y, 12*w)
        b, g, r = (struct.unpack_from(f'<{w}f', data, offset+8+4*w*c) for c in range(3))
        pixels.extend(zip(r, g, b))
        start += 8 + 12*w
    assert start == len(data)
    return w, h, pixels, attrs


class BlendFinalsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.out = self.base / 'finals'
        self.bin = Path(os.environ.get('BLOODFORGE_FINALS_TEST_BIN', BIN)).resolve()

    def command(self, *flags, source=CUT, out=None):
        return [self.bin, 'stage', 'finals', source, '--spp', '4', '--depth', '2',
                '--threads', '1', *flags, '-o', out or self.out]

    def run_finals(self, *flags, env=None, **kwargs):
        return subprocess.run(self.command(*flags, **kwargs), cwd=self.base,
                              env={'PATH': '/nonexistent', **(env or {})}, capture_output=True, text=True, timeout=90)

    def test_one_saved_frame_is_native_linear_exr(self):
        run = self.run_finals('--time', '.5', '--end', '.75')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, f'{self.out}\n')
        files = sorted(self.out.glob('*.exr'))
        self.assertEqual([p.name for p in files], ['frame-000000.exr'])
        w, h, rgb, tags = read_exr(files[0])
        self.assertEqual((w, h), (128, 96))
        self.assertEqual(tags['pixelAspectRatio'], ('float', struct.pack('<f', 1)))
        self.assertEqual(tags['chromaticities'], ('chromaticities', struct.pack('<8f', .64, .33, .30, .60, .15, .06, .3127, .329)))
        self.assertGreater(max(r for r, _, _ in rgb), .5)
        self.assertEqual(rgb[0], (0., 0., 0.))

    def test_blender_52_point_and_sun_light_saved_surfaces(self):
        for lamp in ('point', 'sun', 'dark'):
            with self.subTest(lamp=lamp):
                out = self.base / lamp
                run = self.run_finals('--end', '.04', source=FIXTURES / f'beauty-{lamp}.blend', out=out)
                self.assertEqual(run.returncode, 0, run.stderr)
                w, h, rgb, _ = read_exr(out / 'frame-000000.exr')
                self.assertEqual((w, h), (96, 64))
                r, g, b = rgb[32*w+26]  # center of the red receiver; the fixture has no World
                if lamp == 'dark':
                    self.assertEqual((r, g, b), (0., 0., 0.))
                else:
                    self.assertGreater(r, .05)
                    self.assertGreater(r, 4*max(g, b))

    def test_completed_job_resumes_without_replacing_frame(self):
        args = ('--time', '.5', '--end', '.75')
        first = self.run_finals(*args)
        self.assertEqual(first.returncode, 0, first.stderr)
        frame = self.out / 'frame-000000.exr'
        before = frame.stat(), frame.read_bytes()
        resumed = self.run_finals(*args, '--resume')
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertEqual(resumed.stdout, f'{self.out}\n')
        self.assertEqual((frame.stat().st_ino, frame.stat().st_mtime_ns), (before[0].st_ino, before[0].st_mtime_ns))
        self.assertEqual(frame.read_bytes(), before[1])

    def test_aggregate_packed_image_work_exhaustion_publishes_nothing(self):
        source = FIXTURES / 'beauty-decode-exhausted.blend'
        run = self.run_finals('--end', '.04', source=source)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn('aggregate packed-image decode budget exceeded', run.stderr)
        self.assertEqual(run.stdout, '')
        self.assertFalse(self.out.exists())

        # The same unsupported images still fall back in a normal beauty still.
        image = self.base / 'still.png'
        run = subprocess.run([self.bin, 'stage', 'beauty', source, '--spp', '4',
                              '--threads', '1', '-o', image], cwd=self.base,
                             env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=90)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('9 failed/unsupported image bindings', run.stderr)
        self.assertTrue(image.is_file())

    def test_resume_rejects_settings_and_source_mismatch(self):
        args = ('--time', '.5', '--end', '.75')
        first = self.run_finals(*args)
        self.assertEqual(first.returncode, 0, first.stderr)
        frame = self.out / 'frame-000000.exr'
        before = frame.read_bytes()
        # Valid alternate byte stream for the same decoded .blend: Zstd skippable frame.
        alternate = self.base / 'alternate.blend'
        alternate.write_bytes(struct.pack('<II', 0x184D2A50, 3) + b'pad' + CUT.read_bytes())
        control = self.run_finals(*args, source=alternate, out=self.base / 'control')
        self.assertEqual(control.returncode, 0, control.stderr)
        for run in (self.run_finals(*args, '--resume', '--width', '126'),
                    self.run_finals(*args, '--resume', source=alternate)):
            self.assertEqual(run.returncode, 1, run.stderr)
            self.assertEqual(run.stdout, '')
            self.assertIn('job mismatch', run.stderr)
            self.assertEqual(frame.read_bytes(), before)

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_transient_texture_allocation_failure_cannot_publish_or_mix_frames(self):
        shim = self.base / 'fail_finals_decode_alloc.so'
        src = Path(__file__).with_name('fail_finals_decode_alloc.c').resolve()
        subprocess.run([CC, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC', src, '-o', shim, '-ldl'],
                       check=True, timeout=30)
        source = FIXTURES / 'beauty-png.blend'
        env = {'LD_PRELOAD': str(shim)}
        receipt = 'injected PNG decode malloc ENOMEM'
        # Confirm the injected request actually reaches the decoder; a still
        # preserves its existing base-color fallback for that same failure.
        still = subprocess.run([self.bin, 'stage', 'beauty', source, '--spp', '4', '--threads', '1',
                               '-o', self.base / 'still.png'], cwd=self.base,
                               env={'PATH': '/nonexistent', **env}, capture_output=True, text=True, timeout=90)
        self.assertEqual(still.returncode, 0, still.stderr)
        self.assertIn(receipt, still.stderr)
        self.assertIn('1 failed/unsupported image bindings', still.stderr)

        args = ('--end', '.08')
        run = self.run_finals(*args, source=source)
        self.assertEqual(run.returncode, 0, run.stderr)
        frame0, frame1 = (self.out / f'frame-{i:06d}.exr' for i in range(2))
        checkpoint = self.out / 'job.txt'
        saved = {p: (p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()) for p in (frame0, checkpoint)}
        expected = frame1.read_bytes()
        frame1.unlink()
        fresh = self.base / 'fresh'
        for flags, out in ((('--resume',), self.out), ((), fresh)):
            with self.subTest(flags=flags):
                run = self.run_finals(*args, *flags, out=out, source=source, env=env)
                self.assertIn(receipt, run.stderr)
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertIn('packed-image decoder allocation failed', run.stderr)
                self.assertEqual(run.stdout, '')
                self.assertFalse(frame1.exists())
                self.assertFalse(fresh.exists())
                for p, before in saved.items():
                    self.assertEqual((p.stat().st_ino, p.stat().st_mtime_ns, p.read_bytes()), before)

        run = self.run_finals(*args, '--resume', source=source)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(frame1.read_bytes(), expected)

    def test_resume_refuses_changed_pixel_bytes(self):
        args = ('--time', '.5', '--end', '1')
        first = self.run_finals(*args)
        self.assertEqual(first.returncode, 0, first.stderr)
        missing = self.out / 'frame-000000.exr'
        corrupt = self.out / 'frame-000001.exr'
        missing.unlink()
        data = corrupt.read_bytes()
        bad = data[:-1] + bytes([data[-1] ^ 1])
        corrupt.write_bytes(bad)
        run = self.run_finals(*args, '--resume')
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stdout, '')
        self.assertIn('invalid completed frame', run.stderr)
        self.assertFalse(missing.exists())
        self.assertEqual(corrupt.read_bytes(), bad)

    def test_probe_traces_unique_first_middle_last_without_writes(self):
        for end, expected, count in (('2.25', [0, 3, 6], 7), ('.75', [0], 1), ('1', [0, 1], 2)):
            with self.subTest(end=end):
                cmd = self.command('--time', '.5', '--end', end, '--probe')[:-2]
                run = subprocess.run(cmd, cwd=self.base, env={'PATH': '/nonexistent'},
                                     capture_output=True, text=True, timeout=90)
                self.assertEqual(run.returncode, 0, run.stderr)
                report = json.loads(run.stdout)
                self.assertEqual((report['width'], report['height'], report['fps'], report['frames']), (128, 96, 4, count))
                self.assertGreater(report['prepare_ns'], 0)
                probes = report['probes']
                self.assertEqual([p['index'] for p in probes], expected)
                self.assertEqual([p['saved_frame'] for p in probes], [23+i for i in expected])
                self.assertTrue(all(p['trace_ns'] > 0 for p in probes))
                self.assertEqual(report['estimated_trace_ns'], sum(p['trace_ns'] for p in probes) // len(probes) * count)
                self.assertEqual(list(self.base.iterdir()), [])

    def test_live_lock_refuses_concurrent_resume_stale_staging_ignored(self):
        args = ('--time', '.5', '--end', '1')
        run = self.run_finals(*args)
        self.assertEqual(run.returncode, 0, run.stderr)
        second = self.out / 'frame-000001.exr'
        expected = second.read_bytes()
        second.unlink()
        stale = self.out / '.frame-000001.exr.blood-tmp-orphan'
        stale.write_bytes(b'partial staging')
        with (self.out / '.job.txt.lock').open('r+b') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            run = self.run_finals(*args, '--resume')
            self.assertEqual(run.returncode, 1, run.stderr)
            self.assertEqual(run.stdout, '')
            self.assertIn('job directory is busy', run.stderr)
            self.assertFalse(second.exists())
        run = self.run_finals(*args, '--resume')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(second.read_bytes(), expected)
        self.assertEqual(stale.read_bytes(), b'partial staging')

    def test_empty_resume_does_not_claim_a_directory(self):
        self.out.mkdir()
        run = self.run_finals('--resume', '--end', '.25')
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stdout, '')
        self.assertIn('missing or invalid job checkpoint', run.stderr)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_symlinked_job_directory_is_not_resumed_even_with_trailing_slash(self):
        args = ('--time', '.5', '--end', '.75')
        run = self.run_finals(*args)
        self.assertEqual(run.returncode, 0, run.stderr)
        alias = self.base / 'alias'
        alias.symlink_to(self.out, target_is_directory=True)
        run = self.run_finals(*args, '--resume', out=f'{alias}/')
        self.assertNotEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, '')

    def test_invalid_clip_and_work_bound_publish_nothing(self):
        malformed = self.base / 'bad.blend'
        malformed.write_bytes(b'not a Blender file')
        cases = ((malformed, (), 'Blender'), (CUT, ('--time', '.5', '--end', '.5'), 'greater than start'),
                 (CUT, ('--time', '.125'), 'align'), (CUT, ('--width', '4096', '--height', '4096'), 'work limit'))
        for source, args, diagnostic in cases:
            with self.subTest(args=args):
                run = self.run_finals(*args, source=source)
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertEqual(run.stdout, '')
                self.assertIn(diagnostic, run.stderr)
                self.assertFalse(self.out.exists())

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_delayed_close_failure_keeps_completed_frame_resumable(self):
        shim = self.base / 'fail_close.so'
        src = Path(__file__).with_name('fail_depth_close.c').resolve()
        subprocess.run([CC, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC', src, '-o', shim, '-ldl'],
                       check=True, timeout=30)
        args = ('--time', '.5', '--end', '1')
        first = self.out / 'frame-000000.exr'
        second = self.out / 'frame-000001.exr'
        run = self.run_finals(*args, env={
            'LD_PRELOAD': str(shim),
            'BLOODFORGE_TEST_DEPTH_STAGING_PREFIX': str(self.out / '.frame-000001.exr.blood-tmp-'),
            'BLOODFORGE_TEST_DEPTH_OUTPUT': str(second),
        })
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stdout, '')
        self.assertIn('injected staging close EIO (destination absent)', run.stderr)
        self.assertFalse(second.exists())
        self.assertEqual(list(self.out.glob('.*.blood-tmp-*')), [])
        stat, data = first.stat(), first.read_bytes()
        run = self.run_finals(*args, '--resume')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(second.exists())
        self.assertEqual(first.stat().st_ino, stat.st_ino)
        self.assertEqual(first.read_bytes(), data)

    def test_saved_cuts_and_motion_match_landmark_projection(self):
        run = self.run_finals('--time', '.5', '--end', '2.25')
        self.assertEqual(run.returncode, 0, run.stderr)
        oracle = json.loads((FIXTURES / 'camera-cuts-oracle.json').read_text())
        samples = [s for s in oracle['samples'] if 23 <= s['frame'] <= 29]
        files = sorted(self.out.glob('*.exr'))
        self.assertEqual(len(files), len(samples))
        centers = []
        for i, (path, sample) in enumerate(zip(files, samples)):
            w, h, rgb, tags = read_exr(path)
            self.assertEqual((w, h), (128, 96))
            self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', sample['frame'])))
            self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i)))
            # Job ID from the original Blender-only renderer on this exact trim.
            self.assertEqual(tags['bfJob'], ('string', b'620dda267e62e05838d82d67231bd9067c369d8d8e8867833c0f4a3208b06d08'))
            # Fit an unweighted centroid of fully covered red interior pixels;
            # half-pixel tolerance would ignore sampling at the silhouettes.
            red = [(j%w+.5, j//w+.5) for j, (r, g, b) in enumerate(rgb) if r > .8 and r > max(g, b)*8]
            center = tuple(sum(v)/len(red) for v in zip(*red))
            centers.append(center)
            u, v, _ = sample['landmarks'][0]['center']
            self.assertAlmostEqual(center[0], u*w, delta=1.2)
            self.assertAlmostEqual(center[1], (1-v)*h, delta=1.2)
        self.assertGreater(math.dist(centers[0], centers[1]), 10)  # cut at 24
        self.assertGreater(math.dist(centers[1], centers[5]), 8)   # motion within shot
        self.assertGreater(math.dist(centers[5], centers[6]), 10)  # cut at 29

    def test_float_exr_preserves_authored_hdr_emission(self):
        fixture = FIXTURES / 'beauty-target-exact.blend'
        run = self.run_finals('--end', '.04', source=fixture)
        self.assertEqual(run.returncode, 0, run.stderr)
        w, h, rgb, _ = read_exr(self.out / 'frame-000000.exr')
        self.assertEqual((w, h), (96, 64))
        self.assertTrue(all(math.isfinite(c) for pixel in rgb for c in pixel))
        # The authored Cycles material emits pure green at strength 4. Its
        # black base means the isolated center sample has no diffuse lighting.
        r, g, b = rgb[32*w+26]
        self.assertAlmostEqual(g, 4., delta=.15)
        self.assertLess(max(r, b), .05)
