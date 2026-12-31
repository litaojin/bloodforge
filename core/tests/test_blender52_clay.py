"""Verify CPU Clay and Color against reopened Blender 5.2.6 video geometry."""
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile
import unittest

from test_blend_inspect import BIN
from test_blender_lts import HEIGHT, VIDEO_EDGE, WIDTH, digest, run

AUTHOR = Path(__file__).with_name('fixtures') / 'author_blender52_clay.py'
TIMING = 'bloodforge timing: '
WORK = 'bloodforge raster: '
TRIM = ('--time', str(1/24), '--end', str(4/24))


class Blender52Clay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        blender = os.environ.get('BLENDER52_LTS')
        if not blender:
            raise unittest.SkipTest('set BLENDER52_LTS to Blender 5.2.6')
        temp = tempfile.TemporaryDirectory(prefix='bloodforge-52-clay-')
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        author_env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        author_env.update(HOME=temp.name, LC_ALL='C', **{
            'XDG_' + key + '_HOME': str(cls.folder / key.lower()) for key in ('CONFIG', 'CACHE', 'DATA')
        })
        run(Path(blender).resolve(), '--background', '--factory-startup', '--disable-autoexec',
            '--threads', '2', '--python-exit-code', '71', '--python', AUTHOR, '--', cls.folder,
            env=author_env)
        cls.oracle = json.loads((cls.folder / 'clay-oracle.json').read_text())
        cls.cwd = cls.folder / 'unrelated'
        cls.cwd.mkdir()
        tools = cls.folder / 'runtime-bin'
        tools.mkdir()
        ffmpeg = shutil.which('ffmpeg')
        if not ffmpeg:
            raise AssertionError('requires FFmpeg with libx264')
        (tools / 'ffmpeg').symlink_to(ffmpeg)
        cls.runtime = {'PATH': str(tools), 'LC_ALL': 'C'}

    def cli(self, command, src, *args, video=False):
        return sp.run([BIN, 'stage', command, src, *args], cwd=self.cwd,
                      env=self.runtime if video else {'PATH': '/nonexistent'},
                      capture_output=True, text=True, timeout=60)

    def clip(self, kind, window, frames, cameras):
        encodings = []
        for encoding in ('raw', 'zstd'):
            with self.subTest(encoding=encoding):
                src = self.folder / f'{kind}-{encoding}.blend'
                before = digest(src)
                self.addCleanup(lambda p=src, h=before: self.assertEqual(digest(p), h, 'input changed'))
                if encoding == 'zstd':
                    self.assertTrue(src.read_bytes().startswith(b'\x28\xb5\x2f\xfd'))
                    header = run('zstd', '-dc', src)[:17]
                else:
                    header = src.read_bytes()[:17]
                self.assertEqual(header, b'BLENDER17-01v0502')
                expected = self.oracle[src.name][frames]
                self.assertEqual([s['frame'] for s in expected], list(range(12, 15) if window else range(11, 17)))
                self.assertEqual([s['camera'] for s in expected], cameras)
                mover_left = [next(r['bounds'][0] for r in s['rectangles'] if r['name'] == 'Mover') for s in expected]
                if kind == 'cut':
                    self.assertGreater(mover_left[2] - mover_left[0], 2*VIDEO_EDGE)
                    self.assertGreater(mover_left[5] - mover_left[3], 2*VIDEO_EDGE)
                    self.assertGreater(mover_left[2] - mover_left[3], 2*VIDEO_EDGE, 'saved hard cut')
                elif kind == 'fixed':
                    self.assertGreater(mover_left[-1] - mover_left[0], 2*VIDEO_EDGE)
                else:
                    self.assertEqual(mover_left, mover_left[:1] * 6)
                videos, work = [], []
                for mode in ('clay', 'color'):
                    flags = (f'--{mode}', *window)
                    preflight = self.cli('preflight', src, *flags)
                    self.assertEqual(preflight.returncode, 0, preflight.stdout + preflight.stderr)
                    self.assertEqual(json.loads(preflight.stdout), dict(
                        schema_version=1, mode=mode, backend='cpu', admitted=True, context=None, diagnostic=None,
                        clip=dict(first_frame=expected[0]['frame'], last_frame=expected[-1]['frame'],
                                  frames=len(expected), fps=24, width=WIDTH, height=HEIGHT, cameras=len(set(cameras)))))
                    dst = self.folder / f'{kind}-{encoding}-{mode}.mp4'
                    rendered = self.cli('video', src, *flags, '--timings', '-o', dst, video=True)
                    self.assertEqual(rendered.returncode, 0, rendered.stderr)
                    self.assertEqual(rendered.stdout, f'{dst}\n')
                    self.assertIn(f'Blender native {mode} camera preview', rendered.stderr)
                    self.assertNotIn('egl_init', rendered.stderr)
                    timings = [json.loads(line[len(TIMING):]) for line in rendered.stderr.splitlines()
                               if line.startswith(TIMING)]
                    self.assertEqual([(e['ok'], e['frame']) for e in timings if e['stage'] == 'raster'],
                                     [(True, i) for i in range(len(expected))])
                    counters = [json.loads(line[len(WORK):]) for line in rendered.stderr.splitlines()
                                if line.startswith(WORK)]
                    self.assertEqual([(e['complete'], e['frame'], e['submitted']) for e in counters],
                                     [(True, i, 6) for i in range(len(expected))])
                    work.append(counters)
                    videos.append(self.check_video(dst, mode, expected))
                self.assertEqual(*work, 'CPU modes should charge identical geometric/raster work')
                encodings.append(videos)
        if len(encodings) == 2:
            self.assertEqual(*encodings, 'decoded raw and Zstandard clips differ')

    def test_mesh_location_and_saved_cut(self):
        self.clip('cut', (), slice(None), ['A']*3 + ['B']*3)

    def test_fixed_camera_offset_trim_samples_each_saved_pose(self):
        self.clip('fixed', TRIM, slice(1, 4), ['A']*3)

    def test_static_scene_keeps_silhouette_and_occlusion(self):
        self.clip('static', (), slice(None), ['A']*6)

    def test_mesh_location_remains_excluded_from_layout_data_passes_and_finals(self):
        src = self.folder / 'cut-raw.blend'
        before = digest(src)
        for command, flags, output in (
            ('video', ('--layout',), 'refused.mp4'),
            ('video', ('--linear-depth',), 'refused.bdepth'),
            ('video', ('--camera-normals',), 'refused.bnormals'),
            ('video', ('--object-ids',), 'refused.bids'),
            ('finals', (), 'refused-finals'),
        ):
            with self.subTest(command=command, flags=flags):
                dst = self.cwd / output
                result = self.cli(command, src, *flags, '-o', dst)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('static mesh scenes cannot have object animation', result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(list(self.cwd.iterdir()), [], 'refusal left output or staging files')
        self.assertEqual(digest(src), before)

    def check_video(self, dst, mode, expected):
        probe = json.loads(run('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                               '-show_entries', 'stream=codec_name,width,height,nb_read_frames,time_base:'
                               'frame=best_effort_timestamp', '-of', 'json', dst))
        stream, = probe['streams']
        self.assertEqual((stream['codec_name'], stream['width'], stream['height'], int(stream['nb_read_frames'])),
                         ('h264', WIDTH, HEIGHT, len(expected)))
        self.assertEqual([f['best_effort_timestamp'] * Fraction(stream['time_base']) for f in probe['frames']],
                         [Fraction(i, 24) for i in range(len(expected))])
        pixels = run('ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', dst,
                     '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-threads', '1', '-')
        self.assertEqual(len(pixels), WIDTH * HEIGHT * 3 * len(expected))
        swatches = dict(background=(28, 31, 38), Mover=(105,)*3 if mode == 'clay' else (255, 0, 0),
                        Behind=(209,)*3 if mode == 'clay' else (255,)*3)
        swatches['In front'] = swatches['Behind']
        overlaps = {'Mover': 0, 'In front': 0}
        for i, sample in enumerate(expected):
            counts = dict.fromkeys(swatches, 0)
            for y in range(HEIGHT):
                for x in range(WIDTH):
                    hits = []
                    for rect in sample['rectangles']:  # nearest first
                        left, top, right, bottom = rect['bounds']
                        margin = min(x+.5-left, right-x-.5, y+.5-top, bottom-y-.5)
                        if abs(margin) < VIDEO_EDGE:
                            break  # Ignore only the narrow codec/raster edge band.
                        if margin >= VIDEO_EDGE:
                            hits.append(rect['name'])
                    else:
                        winner = hits[0] if hits else 'background'
                        counts[winner] += 1
                        if len(hits) > 1 and 'Mover' in hits:
                            overlaps[winner] += 1
                        at = 3*((i*HEIGHT + y)*WIDTH + x)
                        rgb = pixels[at:at+3]
                        reference = swatches[winner]
                        # Compare decoded classes, not exact RGB; the encoder
                        # can introduce ringing and shifts even inside a swatch.
                        nearest = min(swatches.values(), key=lambda s: sum((a-b)**2 for a, b in zip(rgb, s)))
                        if nearest != reference:
                            self.fail(f'{dst.name} frame {sample["frame"]} at {(x,y)}: '
                                      f'expected {winner} {reference}, got {tuple(rgb)}')
            self.assertTrue(all(n > 20 for n in counts.values()), counts)
        self.assertTrue(all(n > 20 for n in overlaps.values()), f'missing depth witnesses: {overlaps}')
        return pixels
