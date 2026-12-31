"""Verify native moving data passes with an independent pixel-centre ray oracle."""
from collections import Counter
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess as sp
import tempfile
import unittest

from test_blend_color import cross, dot
from test_blend_depth import read_depth
from test_blend_inspect import BIN
from test_blend_normals import read_normals
from test_blend_object_ids import read_object_ids
from test_blender_lts import digest, run

AUTHOR = Path(__file__).with_name('fixtures') / 'author_blender52_moving_passes.py'
PASSES = [('linear-depth', 'bdepth', read_depth), ('camera-normals', 'bnormals', read_normals),
          ('object-ids', 'bids', read_object_ids)]


def ray_hits(width, height, sample):
    """Möller–Trumbore in Blender's unreflected camera space (forward -Z)."""
    triangles = []
    for t in sample['triangles']:
        a, b, c = t['points']
        ab, ac = [bi-ai for ai, bi in zip(a, b)], [ci-ai for ai, ci in zip(a, c)]
        normal = cross(ab, ac)
        length = math.hypot(*normal)
        normal = tuple(v / length for v in normal)
        start = [-v for v in a]
        triangles.append((t['name'], ab, ac, normal, start, cross(start, ab)))
    left, right, bottom, top = sample['slopes']
    for y in range(height):
        for x in range(width):
            ray = (left+(right-left)*(x+.5)/width, top-(top-bottom)*(y+.5)/height, -1.)
            hits = []
            for name, ab, ac, normal, start, q in triangles:
                p = cross(ray, ac)
                det = dot(ab, p)
                if abs(det) < 1e-12:
                    continue
                u, v = dot(start, p)/det, dot(ray, q)/det
                z = dot(ac, q)/det
                margin = min(u, v, 1-u-v)
                if sample['near'] <= z <= sample['far']:
                    if abs(margin) < 2e-6:
                        yield None  # float32 authoring can straddle an exact edge
                        break
                    if margin > 0:
                        hits.append((z, name, normal))
            else:
                yield sorted(hits)


def check_data_passes(test, cwd, invoke, src, window, samples, w, h, fps, scale,
                      *, ids, check_full_crossing=False):
    outputs, channels = [], []
    metadata = [dict(index=i, source_frame=s['frame'], camera=s['camera']) for i, s in enumerate(samples)]
    for mode, ext, decode in PASSES:
        dst = cwd / f'{src.stem}.{ext}'
        result = invoke(src, mode, dst, *window)
        test.assertEqual(result.returncode, 0, f'{mode}: {result.stderr}')
        test.assertEqual(result.stdout, f'{dst}\n')
        test.assertEqual(result.stderr, '')
        manifest, values = decode(dst)
        test.assertEqual((manifest['format'], manifest['width'], manifest['height'], manifest['fps']),
                         (f'bloodforge-{mode}-v1', w, h, fps))
        manifests = {
            'linear-depth': dict(units='m', axis='camera_-Z', background=0, meters_per_blender_unit=scale),
            'camera-normals': dict(space='camera', axes=['right', 'up', 'backward'],
                                   normal='winding-geometric-triangle', background=[0, 0, 0]),
            'object-ids': dict(encoding='u32le', row_order='top-to-bottom', background=0,
                               objects=[dict(id=k, name=n) for n, k in ids.items()]),
        }
        fields = manifests[mode]
        test.assertEqual({k: manifest[k] for k in fields}, fields)
        expected = metadata
        if mode == 'linear-depth':
            expected = [dict(m, near_m=s['near']*scale, far_m=s['far']*scale)
                        for m, s in zip(metadata, samples)]
        test.assertEqual(manifest['frames'], expected)
        outputs.append(dst.read_bytes())
        channels.append(values)
    test.assertEqual(sorted(p.name for p in cwd.iterdir() if p.name.startswith(src.stem)),
                     sorted(f'{src.stem}.{ext}' for _, ext, _ in PASSES))

    depth, normals, obj_ids = channels
    masks, overlaps = [], Counter()
    mover_overlap_by_frame = []
    for i, sample in enumerate(samples):
        labels = []
        counts, frame_overlap = Counter(), Counter()
        for at, hits in enumerate(ray_hits(w, h, sample)):
            y, x = divmod(at, w)
            d, n, obj = depth[i][y][x], normals[i][y][x], obj_ids[i][y][x]
            if not (d > 0) == any(n) == (obj > 0):
                test.fail(f'{src.name} frame {sample["frame"]} at {(x,y)}: data masks differ')
            if hits is None:
                labels.append(None)
                continue
            z, name, unit = hits[0] if hits else (0, 'background', (0, 0, 0))
            labels.append(name)
            counts[name] += 1
            if len(hits) > 1:
                frame_overlap[name] += 1
            if (obj != ids.get(name, 0) or not math.isclose(d, z*scale, rel_tol=2e-6) or
                    math.dist(n, unit) > 2e-6 or not math.isclose(math.hypot(*n), bool(z), abs_tol=1e-6)):
                test.fail(f'{src.name} frame {sample["frame"]} at {(x,y)}: '
                          f'{(d,n,obj)} != {(z*scale,unit,ids.get(name, 0))} ({name})')
        test.assertGreater(counts['background'], 100)
        test.assertGreater(counts['Stationary'], 100)
        masks.append(labels)
        overlaps.update(frame_overlap)
        mover_overlap_by_frame.append(frame_overlap['Mover'])
    test.assertGreater(overlaps['Mover'], 100)
    test.assertGreater(overlaps['Stationary'], 100)
    if check_full_crossing:
        test.assertGreater(mover_overlap_by_frame[0], 100)
        test.assertEqual(mover_overlap_by_frame[2], 0, 'mover must pass behind the opaque surface')
        test.assertGreater(mover_overlap_by_frame[-1], 100)
    return outputs, masks


def winner_labels(w, h, sample):
    return [None if hits is None else hits[0][1] if hits else 'background'
            for hits in ray_hits(w, h, sample)]


def interior_labels(w, h, labels, radius):
    for y in range(radius, h-radius):
        for x in range(radius, w-radius):
            at = y*w+x
            name = labels[at]
            if name is not None and all(
                labels[yy*w+xx] == name for yy in range(y-radius, y+radius+1)
                for xx in range(x-radius, x+radius+1)
            ):
                yield at, name


def check_video(test, dst, mode, samples, masks, w, h, fps):
    probe = json.loads(run('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_frames', '-show_streams',
                           '-show_entries', 'stream=codec_name,width,height,avg_frame_rate,time_base:'
                           'frame=pts,pkt_pts', '-of', 'json', dst))
    stream, = probe['streams']
    test.assertEqual((stream['codec_name'], stream['width'], stream['height'], Fraction(stream['avg_frame_rate'])),
                     ('h264', w, h, fps))
    # Older FFprobe (e.g. 4.4) names the decoded-frame PTS field pkt_pts.
    pts = [f.get('pts', f.get('pkt_pts')) for f in probe['frames']]
    test.assertTrue(all(isinstance(value, int) for value in pts), f'missing decoded-frame PTS: {pts}')
    test.assertEqual([value * Fraction(stream['time_base']) for value in pts],
                     [Fraction(i, fps) for i in range(len(samples))])
    rgb = run('ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', dst,
              '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-threads', '1', '-')
    test.assertEqual(len(rgb), w*h*3*len(samples))
    swatches = dict(background=(28, 31, 38), Mover=(105,)*3 if mode == 'clay' else (255, 0, 0),
                    Stationary=(205,)*3 if mode == 'clay' else (255,)*3)
    counts = Counter()
    # Exclude the codec halo near boundaries. Both previews are checked
    # against the *same* winner as the three numerical passes.
    for i, labels in enumerate(masks):
        for at, name in interior_labels(w, h, labels, 4):
            offset = 3*(i*w*h+at)
            pixel = rgb[offset:offset+3]
            closest = min(swatches, key=lambda k: math.dist(pixel, swatches[k]))
            if closest != name:
                y, x = divmod(at, w)
                test.fail(f'{dst.name} frame {samples[i]["frame"]} at {(x,y)}: '
                          f'expected {name}, got {tuple(pixel)}')
            counts[name] += 1
    test.assertTrue(all(counts[k] > 100 for k in swatches), counts)
    return rgb

class Blender52MovingPasses(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        blender = os.environ.get('BLENDER52_LTS')
        if not blender:
            raise unittest.SkipTest('set BLENDER52_LTS to Blender 5.2.6')
        temp = tempfile.TemporaryDirectory(prefix='bloodforge-52-moving-passes-')
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        author_env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        author_env.update(HOME=temp.name, LC_ALL='C', **{
            'XDG_' + key + '_HOME': str(cls.folder / key.lower()) for key in ('CONFIG', 'CACHE', 'DATA')
        })
        run(Path(blender).resolve(), '--background', '--factory-startup', '--disable-autoexec',
            '--threads', '2', '--python-exit-code', '71', '--python', AUTHOR, '--', cls.folder,
            env=author_env)
        cls.oracle = json.loads((cls.folder / 'moving-passes-oracle.json').read_text())
        cls.tools = cls.folder / 'runtime-bin'
        cls.tools.mkdir()
        ffmpeg = shutil.which('ffmpeg')
        if not ffmpeg:
            raise AssertionError('requires FFmpeg with libx264')
        (cls.tools / 'ffmpeg').symlink_to(ffmpeg)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.folder, prefix='unrelated-')
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)

    def invoke(self, src, mode, dst, *extra, video=False, **kwargs):
        return sp.run([BIN, 'stage', 'video', src, f'--{mode}', *extra, '-o', dst], cwd=self.cwd,
                      env={'PATH': str(self.tools) if video else '/nonexistent', 'LC_ALL': 'C'},
                      capture_output=True, text=True, timeout=60, **kwargs)

    def test_passes_follow_opaque_crossing_saved_cut_and_offset_trim(self):
        for kind, window, frames, cameras in (
            ('cut', (), slice(None), ['A']*3 + ['B']*3),
            ('fixed', ('--time', str(1/24), '--end', str(4/24)), slice(1, 4), ['A']*3),
        ):
            encodings = {}
            for encoding in ('raw', 'zstd'):
                src = self.folder / f'{kind}-{encoding}.blend'
                before = digest(src)
                self.addCleanup(lambda p=src, h=before: self.assertEqual(digest(p), h, 'input changed'))
                with self.subTest(kind=kind, encoding=encoding):
                    if encoding == 'zstd':
                        self.assertEqual(src.read_bytes()[:4], b'\x28\xb5\x2f\xfd')
                        header = run('zstd', '-dc', src)[:17]
                    else:
                        header = src.read_bytes()[:17]
                    self.assertEqual(header, b'BLENDER17-01v0502')
                    info = self.oracle[src.name]
                    samples = info['frames'][frames]
                    w, h, fps, scale = (info[k] for k in ('width', 'height', 'fps', 'scale'))
                    self.assertEqual((w, h, fps, scale), (160, 96, 24, .375))
                    self.assertEqual([s['frame'] for s in samples], list(range(11, 17))[frames])
                    self.assertEqual([s['camera'] for s in samples], cameras)
                    encodings[encoding] = self.check_clip(src, window, samples, w, h, fps, scale)
            if all(encodings.get(k) is not None for k in ('raw', 'zstd')):
                self.assertEqual(encodings['raw'], encodings['zstd'], kind)

    def check_clip(self, src, window, samples, w, h, fps, scale):
        outputs, masks = check_data_passes(
            self, self.cwd, self.invoke, src, window, samples, w, h, fps, scale,
            ids={'Mover': 1, 'Stationary': 2}, check_full_crossing=not window)
        for mode in ('clay', 'color'):
            dst = self.cwd / f'{src.stem}-{mode}.mp4'
            result = self.invoke(src, mode, dst, *window, video=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs.append(check_video(self, dst, mode, samples, masks, w, h, fps))
        return outputs

    def test_opaque_folded_quad_in_moving_scene_is_refused_before_publication(self):
        oracle = json.loads(AUTHOR.with_name('video-folded-quad-oracle.json').read_text())
        w, h = oracle['width'], oracle['height']
        for kind in ('moving-fold', 'stationary-fold'):
            previews = []
            for encoding in ('raw', 'zstd'):
                src = self.folder / f'{kind}-{encoding}.blend'
                before = digest(src)
                self.addCleanup(lambda p=src, d=before: self.assertEqual(digest(p), d))
                preview = self.cwd / f'{src.stem}.mp4'
                result = self.invoke(src, 'color', preview, video=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                rgb = run('ffmpeg', '-v', 'error', '-xerror', '-i', preview,
                          '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-threads', '1', '-')
                self.assertEqual(len(rgb), 2*w*h*3)
                self.assertNotEqual(rgb[:w*h*3], rgb[w*h*3:])
                for name, points in oracle['witnesses'].items():
                    for x, y in points:
                        at = 3*(y*w+x)
                        r, g, b = rgb[at:at+3]
                        self.assertGreater(b-max(r, g) if name == 'Folded Quad' else r-max(g, b),
                                           90, (src.name, name, x, y, r, g, b))
                previews.append(rgb)
                preview.unlink()
                for mode, ext, _ in PASSES:
                    with self.subTest(kind=kind, encoding=encoding, mode=mode):
                        result = self.invoke(src, mode, self.cwd / f'{src.stem}.{ext}')
                        files = sorted(p.name for p in self.cwd.iterdir())
                        self.assertEqual((result.returncode, result.stdout, files), (1, '', []), result.stderr)
                        self.assertIn('object "Folded Quad", face 0: folded quad requires preview-only tessellation',
                                      result.stderr)
                    for p in self.cwd.iterdir():
                        p.unlink()  # Keep RED subtests independent even when the old CLI publishes.
            self.assertEqual(*previews)

    def test_folded_glass_in_moving_scene_still_exposes_rear_surface(self):
        for mode, ext, decode in PASSES:
            with self.subTest(mode=mode):
                outputs = []
                for encoding in ('raw', 'zstd'):
                    src = self.folder / f'glass-fold-{encoding}.blend'
                    before = digest(src)
                    dst = self.cwd / f'{src.stem}.{ext}'
                    result = self.invoke(src, mode, dst)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, '')
                    manifest, frames = decode(dst)
                    self.assertEqual([f['source_frame'] for f in manifest['frames']], [10, 11])
                    self.assertEqual(frames[0], frames[1], 'the moving glass must not affect the opaque data')
                    value = frames[0][45][83]  # Interior point of the public rear depth witness.
                    if mode == 'object-ids':
                        ids = {o['name']: o['id'] for o in manifest['objects']}
                        self.assertIn('Folded Quad', ids)
                        self.assertEqual(value, ids['Depth Witness'])
                        self.assertEqual({v for row in frames[0] for v in row}, {0, ids['Depth Witness']})
                    elif mode == 'camera-normals':
                        self.assertAlmostEqual(math.hypot(*value), 1)
                    else:
                        self.assertGreater(value, 0)
                    self.assertEqual(digest(src), before)
                    outputs.append(dst.read_bytes())
                self.assertEqual(*outputs)

    def test_unsupported_rotation_is_rejected_without_publication(self):
        source = self.folder / 'unsupported.blend'
        before = digest(source)
        for mode, ext, _ in PASSES:
            with self.subTest(mode=mode):
                result = self.invoke(source, mode, self.cwd / f'unsupported.{ext}')
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('mesh animation supports only location keys', result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(list(self.cwd.iterdir()), [])
        self.assertEqual(digest(source), before)

    def test_pose_budget_exact_fit_and_over_limit(self):
        source = self.folder / 'pose-budget.blend'
        out = self.cwd / 'pose-budget.bids'
        dims = ('--width', '16', '--height', '16')
        accepted = self.invoke(source, 'object-ids', out, *dims, '--end', str(1024/24))
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        manifest, frames = read_object_ids(out)
        self.assertEqual(len(frames), 1024)
        self.assertEqual(len(manifest['objects']), 65)
        out.unlink()
        rejected = self.invoke(source, 'object-ids', out, *dims)
        self.assertEqual(rejected.returncode, 1, rejected.stderr)
        self.assertIn('mesh location sampling work limit exceeded', rejected.stderr)
        self.assertEqual(rejected.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_late_write_failure_cleans_staging(self):
        try:
            import resource
        except ImportError:
            self.skipTest('requires RLIMIT_FSIZE')

        def limit_file_size():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            # First 160x96 PFM plus metadata fits; writing frame two fails.
            resource.setrlimit(resource.RLIMIT_FSIZE, (65536, 65536))

        source = self.folder / 'cut-raw.blend'
        before = digest(source)
        result = self.invoke(source, 'linear-depth', self.cwd / 'partial.bdepth', preexec_fn=limit_file_size)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('write preview', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])
        self.assertEqual(digest(source), before)