"""Public Blender 5.2.6 whole-shot and moving finals regressions."""
from collections import Counter
import json
import math
import os
from pathlib import Path
import shutil
import signal
import struct
import subprocess as sp
import tempfile
import time
import unittest

from test_blend_finals import read_exr
from test_blend_inspect import BIN
from test_blender_lts import digest, run
import test_blender52_moving_passes as passes


class Blender52MovingFinals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        blender = os.environ.get('BLENDER52_LTS')
        if not blender:
            raise unittest.SkipTest('set BLENDER52_LTS to Blender 5.2.6')
        for name in ('ffmpeg', 'ffprobe', 'zstd'):
            if not shutil.which(name):
                raise AssertionError(f'BLENDER52_LTS moving finals requires {name} on PATH')
        temp = tempfile.TemporaryDirectory(prefix='bloodforge-52-moving-finals-')
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        author_env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        author_env.update(HOME=temp.name, LC_ALL='C', **{
            'XDG_' + key + '_HOME': str(cls.folder / key.lower()) for key in ('CONFIG', 'CACHE', 'DATA')
        })
        run(Path(blender).resolve(), '--background', '--factory-startup', '--disable-autoexec',
            '--threads', '2', '--python-exit-code', '71', '--python', passes.AUTHOR, '--', cls.folder,
            env=author_env)
        cls.oracle = json.loads((cls.folder / 'moving-passes-oracle.json').read_text())
        cls.tools = cls.folder / 'runtime-bin'
        cls.tools.mkdir()
        (cls.tools / 'ffmpeg').symlink_to(shutil.which('ffmpeg'))

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.folder, prefix='unrelated-')
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)

    def command(self, src, *options, spp=32, threads=2):
        return [BIN, 'stage', 'finals', src, '--spp', str(spp), '--depth', '2', '--threads', str(threads), *options]

    def run_cli(self, command, *, video=False, timeout):
        return sp.run(command, cwd=self.cwd, env={'PATH': str(self.tools) if video else '/nonexistent'},
                      capture_output=True, text=True, timeout=timeout)

    def start_cli(self, command):
        return sp.Popen(command, cwd=self.cwd, env={'PATH': '/nonexistent'},
                        stdout=sp.PIPE, stderr=sp.PIPE, text=True)

    def stop_cli(self, child, start):
        child.send_signal(signal.SIGSTOP)
        while True:
            pid, status = os.waitpid(child.pid, os.WUNTRACED | os.WNOHANG)
            if pid != 0:
                if not os.WIFSTOPPED(status):
                    child.returncode = os.waitstatus_to_exitcode(status)
                    self.fail('renderer exited before it could be stopped')
                return
            self.assertLess(time.monotonic()-start, 60, 'renderer did not stop')
            time.sleep(.002)

    def kill_cli(self, child):
        if child.poll() is None:
            child.kill()

    killed_exit = -signal.SIGKILL if hasattr(signal, 'SIGKILL') else None

    def invoke(self, src, *options, **kwargs):
        return self.run_cli(self.command(src, *options, **kwargs), timeout=90)

    def unchanged_source(self, src):
        before = digest(src)
        self.addCleanup(lambda: self.assertEqual(digest(src), before, f'{src.name} changed'))

    def test_motion_preserves_edges_when_scaled_local_coordinates_lose_precision(self):
        oracle = json.loads((self.folder / 'finals-precision-oracle.json').read_text())
        for kind, x_extent in (('collapsed', (-8, 4)), ('shifted', (-4, 8))):
            with self.subTest(kind=kind):
                src = self.folder / f'precision-{kind}.blend'
                self.unchanged_source(src)
                expected = []
                for frame, points in zip((11, 12), oracle[kind], strict=True):
                    self.assertEqual((min(p[0] for p in points), max(p[0] for p in points)), x_extent)
                    self.assertEqual(min(p[1] for p in points), -2+3*(frame-11))
                    control = self.folder / f'precision-{kind}-static-{frame}.blend'
                    self.unchanged_source(control)
                    static = self.cwd / f'{kind}-static-{frame}'
                    result = self.invoke(control, '-o', static)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    w, h, rgb, _ = read_exr(static / 'frame-000000.exr')
                    self.assertEqual((w, h), (160, 96))
                    self.assertGreater(sum(r == 4.0 for r, _, _ in rgb), 100)
                    expected.append(rgb)
                self.assertNotEqual(*expected)

                dst = self.cwd / kind
                result = self.invoke(src, '-o', dst)
                self.assertEqual(result.returncode, 0, result.stderr)
                first, second = (dst / f'frame-{i:06d}.exr' for i in range(2))
                for i, frame in enumerate((first, second)):
                    w, h, rgb, tags = read_exr(frame)
                    self.assertEqual((w, h), (160, 96))
                    self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', 11+i)))
                    self.assertTrue(rgb == expected[i], f'{kind}: saved frame {11+i} differs from its static pose')
                before = (first.stat().st_ino, first.stat().st_mtime_ns, digest(first))
                later = second.read_bytes()
                second.unlink()
                result = self.invoke(src, '--resume', '-o', dst, threads=1)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((first.stat().st_ino, first.stat().st_mtime_ns, digest(first)), before)
                self.assertTrue(second.read_bytes() == later, f'{kind}: resumed later EXR differs')

    def test_linear_exr_winners_match_reopened_camera_and_trimmed_preview(self):
        for start, stop in ((0, 6), (1, 6)):
            window = ('--time', str(start/24), '--end', str(stop/24))
            decoded = {}
            for encoding in ('raw', 'zstd'):
                with self.subTest(start=start, encoding=encoding):
                    src = self.folder / f'finals-{encoding}.blend'
                    self.unchanged_source(src)
                    raw = src.read_bytes()
                    if encoding == 'zstd':
                        self.assertEqual(raw[:4], b'\x28\xb5\x2f\xfd')
                        raw = run('zstd', '-dc', src)
                    self.assertEqual(raw[:17], b'BLENDER17-01v0502')
                    dst = self.cwd / f'{encoding}-{start}'
                    result = self.invoke(src, *window, '-o', dst)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, f'{dst}\n')
                    samples = self.oracle[src.name]['frames'][start:stop]
                    self.assertEqual([s['frame'] for s in samples], list(range(11+start, 11+stop)))
                    self.assertEqual([s['camera'] for s in samples], (['A']*3+['B']*3)[start:stop])
                    exr, masks = self.check_exrs(src, dst, samples)
                    preview = dst.with_suffix('.mp4')
                    result = self.invoke_video(src, 'color', preview, *window, video=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    info = self.oracle[src.name]
                    decoded[encoding] = (exr, passes.check_video(
                        self, preview, 'color', samples, masks, info['width'], info['height'], info['fps']))
            if len(decoded) == 2:
                self.assertEqual(decoded['raw'], decoded['zstd'])

    def invoke_video(self, src, mode, dst, *window, video=False):
        return self.run_cli([BIN, 'stage', 'video', src, f'--{mode}', *window, '-o', dst],
                            video=video, timeout=60)

    def check_exrs(self, src, dst, samples, masks=None):
        w, h = (self.oracle[src.name][key] for key in ('width', 'height'))
        outputs, overlaps = [], Counter()
        if masks is None:
            masks = [passes.winner_labels(w, h, sample) for sample in samples]
        clipped = 0
        for i, sample in enumerate(samples):
            path = dst / f'frame-{i:06d}.exr'
            ew, eh, rgb, tags = read_exr(path)
            self.assertEqual((ew, eh), (w, h))
            self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i)))
            self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', sample['frame'])))
            floats = run('ffmpeg', '-v', 'error', '-xerror', '-i', path, '-frames:v', '1',
                         '-pix_fmt', 'gbrpf32le', '-c:v', 'rawvideo', '-threads', '1', '-f', 'rawvideo', '-')
            n = w*h
            self.assertEqual(len(floats), 3*n*4)
            g, b, r = (struct.unpack_from(f'<{n}f', floats, c*n*4) for c in range(3))
            self.assertEqual(list(zip(r, g, b)), rgb)
            uncut = list(passes.ray_hits(w, h, dict(sample, near=.001)))
            counts = Counter()
            # Keep jitter pixels away from edges/cut planes, including thin
            # projected tips that can pass between adjacent pixel centres.
            for at, name in passes.interior_labels(w, h, masks[i], 2):
                pixel = rgb[at]
                self.assertTrue(all(math.isfinite(v) and v >= 0 for v in pixel))
                if name == 'background':
                    correct = pixel == (0., 0., 0.)
                else:
                    # The other channel can contain indirect radiance;
                    # only the primary winner supplies this full 4.0.
                    correct = abs(pixel[0 if name == 'Mover' else 2] - 4.0) < .01
                if not correct:
                    y, x = divmod(at, w)
                    self.fail(f'{src.name} frame {sample["frame"]} at {(x,y)}: {pixel} != {name}')
                counts[name] += 1
                if uncut[at] and uncut[at][0][1] != name:
                    clipped += 1
            for hits in passes.ray_hits(w, h, sample):
                if hits and len(hits) > 1:
                    overlaps[hits[0][1]] += 1
            self.assertGreater(counts['Stationary'], 100)
            self.assertGreater(counts['background'], 100)
            outputs.append(floats)
        self.assertEqual(len(list(dst.glob('*.exr'))), len(samples))
        self.assertGreater(clipped, 20, 'saved near plane must change actual winners')
        self.assertGreater(overlaps['Mover'], 50)
        self.assertGreater(overlaps['Stationary'], 50)
        return outputs, masks

    def test_rotation_keys_fail_before_checkpoint(self):
        src = self.folder / 'unsupported.blend'
        self.unchanged_source(src)
        dst = self.cwd / 'unsupported'
        result = self.invoke(src, '-o', dst)
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn('mesh animation supports only location keys', result.stderr)
        self.assertFalse(dst.exists())

    def test_motion_does_not_widen_geometry_or_material_admission(self):
        controls = (('modifier', 'animated meshes must have no modifiers'),
                    ('material', 'Material animation and drivers are not supported'),
                    ('translation', 'mesh location samples exceed its geometry or numeric limits'))
        for control, diagnostic in controls:
            with self.subTest(control=control):
                src = self.folder / f'finals-{control}.blend'
                self.unchanged_source(src)
                dst = self.cwd / control
                rejected = self.invoke(src, '-o', dst, spp=1)
                self.assertEqual((rejected.returncode, rejected.stdout), (1, ''), rejected.stderr)
                self.assertIn(diagnostic, rejected.stderr)
                self.assertFalse(dst.exists())

    def test_motion_pose_and_bvh_refit_work_limits(self):
        cases = (('pose-budget', 1024, 'mesh location sampling work limit exceeded'),
                 ('refit-budget', 1000, 'mesh BVH refit work limit exceeded'))
        for fixture, count, reason in cases:
            with self.subTest(fixture=fixture):
                src = self.folder / f'{fixture}.blend'
                self.unchanged_source(src)
                dimensions = ('--width', '16', '--height', '16')
                probe = self.invoke(src, *dimensions, '--end', str(count/24), '--probe', spp=1)
                self.assertEqual(probe.returncode, 0, probe.stderr)
                report = json.loads(probe.stdout)
                self.assertEqual(report['frames'], count)
                self.assertEqual([p['saved_frame'] for p in report['probes']], [11, 11+(count-1)//2, 10+count])
                self.assertEqual(list(self.cwd.iterdir()), [])
                dst = self.cwd / fixture
                rejected = self.invoke(src, *dimensions, '-o', dst, spp=1)
                self.assertEqual((rejected.returncode, rejected.stdout), (1, ''), rejected.stderr)
                self.assertIn(reason, rejected.stderr)
                self.assertFalse(dst.exists())

    @unittest.skipUnless(hasattr(signal, 'SIGSTOP') and hasattr(os, 'WUNTRACED'),
                         'whole-shot gate requires POSIX process job control')
    def test_whole_shot(self):
        outputs = {}
        for encoding, other in (('raw', 'zstd'), ('zstd', 'raw')):
            with self.subTest(encoding=encoding):
                src = self.folder / f'finals-{encoding}.blend'
                self.unchanged_source(src)
                raw = src.read_bytes()
                if encoding == 'zstd':
                    self.assertEqual(raw[:4], b'\x28\xb5\x2f\xfd')
                    raw = run('zstd', '-dc', src)
                self.assertEqual(raw[:17], b'BLENDER17-01v0502')
                info = self.oracle[src.name]
                w, h, fps, scale = (info[key] for key in ('width', 'height', 'fps', 'scale'))
                self.assertEqual((w, h, fps, scale), (160, 96, 24, .375))
                samples = info['frames'][1:6]
                self.assertEqual([s['frame'] for s in samples], list(range(12, 17)))
                self.assertEqual([s['camera'] for s in samples], ['A', 'A', 'B', 'B', 'B'])
                window = ('--time', str(1/fps), '--end', str(6/fps),
                          '--width', str(w), '--height', str(h))

                before = set(self.cwd.iterdir())
                result = self.run_cli([BIN, 'stage', 'preflight', src, '--color', *window], timeout=30)
                self.assertEqual((result.returncode, result.stderr), (0, ''), result.stdout)
                self.assertEqual(set(self.cwd.iterdir()), before, 'preflight must not publish files')
                report = json.loads(result.stdout)
                self.assertEqual(report, dict(schema_version=1, mode='color', backend='cpu', admitted=True,
                                              diagnostic=None, context=None, clip=dict(
                                                  first_frame=12, last_frame=16, frames=5,
                                                  fps=fps, width=w, height=h, cameras=2)))

                preview = self.cwd / f'{encoding}.mp4'
                result = self.invoke_video(src, 'color', preview, *window, video=True)
                self.assertEqual((result.returncode, result.stdout), (0, f'{preview}\n'), result.stderr)
                data, masks = passes.check_data_passes(
                    self, self.cwd, self.invoke_video, src, window, samples, w, h, fps, scale,
                    ids={'Mover': 1, 'Stationary': 2, 'Offscreen BVH faces': 3})

                # The codec-safe interiors must distinguish two successive
                # poses in camera A, and the correct camera at both cut edges.
                def interior(labels):
                    return dict(passes.interior_labels(w, h, labels, 4))

                def changes(expected, control):
                    return sum(expected[p] != control[p] for p in expected.keys() & control.keys())

                self.assertGreater(changes(interior(masks[0]), interior(masks[1])), 40,
                                   'within-shot motion must change interior winners')
                for i, wrong in zip((1, 2), info['wrong_cut_views'], strict=True):
                    self.assertEqual(wrong['frame'], samples[i]['frame'])
                    self.assertNotEqual(wrong['camera'], samples[i]['camera'])
                    self.assertGreater(changes(interior(masks[i]), interior(passes.winner_labels(w, h, wrong))),
                                       40, f'wrong camera must change winners at saved frame {wrong["frame"]}')
                rgb = passes.check_video(self, preview, 'color', samples, masks, w, h, fps)

                dst = self.cwd / f'{encoding}-resumed'
                full = self.cwd / f'{encoding}-uninterrupted'
                self.check_interrupted(src, self.folder / f'finals-{other}.blend', window,
                                       dst, full, len(samples), (w, h))
                exr, _ = self.check_exrs(src, dst, samples, masks)
                outputs[encoding] = (data, rgb, exr)
        if len(outputs) == 2:
            self.assertEqual(outputs['raw'], outputs['zstd'], 'decoded shot differs between save encodings')

    def check_interrupted(self, src, alternate_src, args, dst, uninterrupted, frames, dimensions):
        # Enough work per frame to observe a proper prefix on fast hosts,
        # without substituting a higher-resolution or otherwise different shot.
        spp = 128
        settings = dict(spp=spp, threads=1)

        def stamp(p):
            stat = p.stat()
            return (stat.st_ino, stat.st_mtime_ns, digest(p))

        job = dst / 'job.txt'
        child = self.start_cli(self.command(src, *args, '-o', dst, **settings))
        try:
            start = time.monotonic()
            while not (dst / 'frame-000000.exr').is_file():
                self.assertIsNone(child.poll(), 'renderer exited before first completed frame')
                self.assertLess(time.monotonic()-start, 60)
                time.sleep(.002)
            self.stop_cli(child, start)
            retained = sorted(dst.glob('*.exr'))
            self.assertTrue(0 < len(retained) < frames, retained)
            self.assertEqual([p.name for p in retained], [f'frame-{i:06d}.exr' for i in range(len(retained))])
            for frame in retained:
                self.assertEqual(read_exr(frame)[:2], dimensions)
            before = {p: stamp(p) for p in [job, dst / '.job.txt.lock', *retained]}
            self.assertIn('renderer=cpu-bvh-4\n', job.read_text())
            competing = self.invoke(src, *args, '--resume', '-o', dst, **settings)
            self.assertEqual((competing.returncode, competing.stdout), (1, ''), competing.stderr)
            self.assertIn('job directory is busy', competing.stderr)
            self.assertEqual({p: stamp(p) for p in before}, before)
        finally:
            self.kill_cli(child)
            stdout, stderr = child.communicate(timeout=10)
        self.assertEqual((child.returncode, stdout), (self.killed_exit, ''), stderr)

        # Both semantic setting mismatch and a different exact saved stream
        # (same decoded scene) must fail without modifying anything retained.
        for source, samples in ((src, spp+1), (alternate_src, spp)):
            mismatch = self.invoke(source, *args, '--resume', '-o', dst, spp=samples)
            self.assertEqual((mismatch.returncode, mismatch.stdout), (1, ''), mismatch.stderr)
            self.assertIn('job mismatch', mismatch.stderr)
            self.assertEqual({p: stamp(p) for p in before}, before)
            self.assertEqual(sorted(dst.glob('*.exr')), retained)

        partial = dst / f'frame-{frames-1:06d}.exr'
        partial.write_bytes(b'partial EXR')
        rejected = self.invoke(src, *args, '--resume', '-o', dst, **settings)
        self.assertEqual((rejected.returncode, rejected.stdout), (1, ''), rejected.stderr)
        self.assertIn('invalid completed frame', rejected.stderr)
        self.assertEqual(partial.read_bytes(), b'partial EXR')
        self.assertEqual(sorted(dst.glob('*.exr')), [*retained, partial])
        self.assertEqual({p: stamp(p) for p in before}, before)
        partial.unlink()

        resume = self.invoke(src, *args, '--resume', '-o', dst, spp=spp, threads=2)
        self.assertEqual((resume.returncode, resume.stdout), (0, f'{dst}\n'), resume.stderr)
        self.assertEqual({p: stamp(p) for p in before}, before)
        full = self.invoke(src, *args, '-o', uninterrupted, **settings)
        self.assertEqual((full.returncode, full.stdout), (0, f'{uninterrupted}\n'), full.stderr)
        self.assertEqual(job.read_bytes(), (uninterrupted / 'job.txt').read_bytes())
        completed = sorted(dst.glob('*.exr'))
        self.assertEqual([p.name for p in completed], [f'frame-{i:06d}.exr' for i in range(frames)])
        self.assertEqual(sorted(p.name for p in uninterrupted.glob('*.exr')), [p.name for p in completed])
        for p in completed:
            self.assertEqual(p.read_bytes(), (uninterrupted / p.name).read_bytes(), p.name)