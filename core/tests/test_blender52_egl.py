"""Verify native Blender 5.2 lit mesh animation with a reopened Blender oracle."""
from fractions import Fraction
import json
import os
from pathlib import Path
from shlex import quote
import shutil
import subprocess as sp
import sys
import tempfile
import unittest

from test_blend_inspect import BIN
from test_blender_lts import HEIGHT, VIDEO_EDGE, WIDTH, digest, run

AUTHOR = Path(__file__).with_name('fixtures') / 'author_blender52_egl.py'
MESA = '/usr/share/glvnd/egl_vendor.d/50_mesa.json'
TIMING = 'bloodforge timing: '
STRACE = shutil.which('strace')


class Blender52EGL(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not sys.platform.startswith('linux'):
            raise unittest.SkipTest('Linux EGL only')
        blender = os.environ.get('BLENDER52_LTS')
        if not blender:
            raise unittest.SkipTest('set BLENDER52_LTS to Blender 5.2.6')
        if os.getenv('BLOODFORGE_TEST_EGL') != '1' and os.getenv('BLOODFORGE_TEST_STRICT_EGL') != '1':
            raise unittest.SkipTest('enable the software or strict hardware EGL test lane')
        temp = tempfile.TemporaryDirectory(prefix='bloodforge-52-egl-')
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        author_env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        author_env.update(HOME=temp.name, LC_ALL='C', **{
            'XDG_' + key + '_HOME': str(cls.folder / key.lower()) for key in ('CONFIG', 'CACHE', 'DATA')
        })
        run(Path(blender).resolve(), '--background', '--factory-startup', '--disable-autoexec',
            '--threads', '2', '--python-exit-code', '71', '--python', AUTHOR, '--', cls.folder,
            env=author_env)
        cls.oracle = json.loads((cls.folder / 'oracle.json').read_text())['samples']
        cls.cwd = cls.folder / 'unrelated'
        cls.cwd.mkdir()
        tools = cls.folder / 'runtime-bin'
        tools.mkdir()
        (tools / 'ffmpeg').symlink_to(shutil.which('ffmpeg'))
        cls.runtime = dict(os.environ, PATH=str(tools), LC_ALL='C')

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_EGL') == '1', 'enable explicit software EGL')
    def test_software(self):
        self.check_backend('egl-software', 'software', r'llvmpipe')

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_STRICT_EGL') == '1', 'enable strict hardware EGL')
    def test_strict_hardware(self):
        self.check_backend('egl', 'hardware', os.getenv('BLOODFORGE_TEST_EGL_RENDERER'))

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_EGL') == '1', 'enable explicit software EGL')
    def test_saved_sun_software(self):
        self.check_saved_sun('egl-software', 'software', 'llvmpipe')

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_STRICT_EGL') == '1', 'enable strict hardware EGL')
    def test_saved_sun_hardware(self):
        self.check_saved_sun('egl', 'hardware', os.getenv('BLOODFORGE_TEST_EGL_RENDERER'))

    def preflight(self, src, backend):
        return sp.run([BIN, 'stage', 'preflight', self.folder / src, '--lit-color', '--backend', backend],
                      cwd=self.cwd, env=dict(self.runtime, PATH='/nonexistent'), capture_output=True,
                      text=True, timeout=30)

    def test_saved_sun_refusals(self):
        for stem, reason in (
            ('multiple', 'multiple render-visible Blender Suns'),
            ('angle', 'Sun angular diameter must be zero'),
            ('shadowless', 'Sun must cast shadows'),
            ('shadow-jitter', 'no shadow jitter or custom attenuation'),
            ('temperature', 'Sun color temperature is not supported'),
            ('energy-limit', 'Sun energy/exposure is outside preview limits'),
            ('diffuse', 'Sun light contribution factors must be default'),
            ('nodes', 'Sun requires the default light shader'),
            ('ray-visibility', 'Sun per-ray visibility is not supported'),
            ('parent', 'Sun must be unparented'),
            ('constraint', 'Sun constraints are not supported'),
            ('linking', 'Sun light and shadow linking are not supported'),
            ('object-action', 'Sun object animation or drivers'),
            ('hidden-action', 'render-hidden Sun object animation or drivers'),
            ('data-action', 'Sun light data animation or drivers'),
        ):
            for encoding in ('raw', 'zstd'):
                with self.subTest(stem=stem, encoding=encoding):
                    src = f'sun-{stem}-{encoding}.blend'
                    result = self.preflight(src, 'egl')
                    self.assertEqual(result.returncode, 1, (result.stdout, result.stderr))
                    report = json.loads(result.stdout)
                    self.assertFalse(report['admitted'])
                    self.assertIn(reason, report['diagnostic'])
                    if stem != 'multiple':
                        self.assertEqual(report['context']['object'], 'Public Sun')
                    if stem.endswith('-action'):
                        expected = 'Sun Energy' if stem == 'data-action' else 'Sun Rotation'
                        self.assertEqual(report['context']['action'], expected)
                    self.check_refusal(src, self.folder / 'must-not-exist.mp4', 'egl', reason)

    @unittest.skipUnless(STRACE, 'requires Linux strace')
    def test_sun_preflight_never_loads_egl(self):
        for stem, status in (('base', 0), ('multiple', 1)):
            path = self.folder / f'sun-{stem}-zstd.blend'
            before = digest(path)
            result = sp.run([STRACE, '-f', '-e', 'trace=%process,%file', BIN, 'stage',
                             'preflight', path, '--lit-color', '--backend', 'egl'], cwd=self.cwd,
                            capture_output=True, text=True, timeout=30, env=dict(self.runtime, PATH='/nonexistent'))
            self.assertEqual(result.returncode, status, result.stderr)
            self.assertEqual(json.loads(result.stdout)['admitted'], status == 0)
            self.assertEqual(result.stderr.count('execve('), 1)
            self.assertNotRegex(result.stderr, r'execveat\(|(?:v?fork|clone3?)\(|ffmpeg|libEGL|libGL|/dev/dri|mkdir|O_WRONLY|O_RDWR')
            self.assertEqual(digest(path), before)

    def check_saved_sun(self, backend, mode, renderer):
        def encode(linear):
            return 255 * (12.92 * linear if linear <= .0031308 else 1.055 * linear**(1/2.4) - .055)

        def decode(code):
            v = code / 255
            return v / 12.92 if v <= .04045 else ((v + .055) / 1.055)**2.4

        def rgb(image, point):
            x, y = map(int, point)
            self.assertTrue(1 <= x < WIDTH-1 and 1 <= y < HEIGHT-1, point)
            patch = [image[(row * WIDTH + col)*3:(row * WIDTH + col)*3+3]
                     for row in range(y-1, y+2) for col in range(x-1, x+2)]
            return [sum(c)/9 for c in zip(*patch)]

        def predicted(sample, lit):
            power = sample['energy'] * 2**sample['exposure']
            return [encode(min(1, decode(round(encode(albedo))) * (.39 + (power * channel * sample['cosine'] if lit else 0))))
                    for albedo, channel in zip(sample['base'], sample['rgb'])]

        # Capture actual shader RGB before the real encoder, and independently
        # verify the MP4 after encoding. No runtime test hook in BloodForge.
        capture_bin = self.folder / f'{mode}-capture-bin'
        capture_bin.mkdir()
        capture = self.folder / f'{mode}-shader.rgb'
        ffmpeg = capture_bin / 'ffmpeg'
        ffmpeg.write_text(f'#!/bin/sh\n{quote(shutil.which("tee"))} {quote(str(capture))} | '
                          f'{quote(shutil.which("ffmpeg"))} "$@"\n')
        ffmpeg.chmod(0o700)
        decoded = {}
        for stem in ('base', 'turn', 'rgb', 'energy', 'exposure', 'off', 'hidden', 'static-caster'):
            encodings = []
            for encoding in ('raw', 'zstd'):
                src = f'sun-{stem}-{encoding}.blend'
                path = self.folder / src
                before = digest(path)
                self.assertEqual((run('zstd', '-dc', path) if encoding == 'zstd' else path.read_bytes())[:17], b'BLENDER17-01v0502')
                admission = self.preflight(src, backend)
                self.assertEqual(admission.returncode, 0, (admission.stdout, admission.stderr))
                self.assertNotIn('renderer', admission.stderr)
                output = self.folder / f'{mode}-{src}.mp4'
                result = self.render(src, output, backend, env=dict(self.runtime, PATH=str(capture_bin)))
                self.assertEqual(digest(path), before)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f'{output}\n')
                devices = [line for line in result.stderr.splitlines() if line.startswith('bloodforge stage: EGL ')]
                device, = devices
                self.assertRegex(device, rf'EGL {mode} \d+\.\d+; OpenGL .+; renderer .+; DRM render node ' +
                                 (r'/dev/dri/renderD\d+$' if mode == 'hardware' else 'none$'))
                if renderer:
                    self.assertIn(f'; renderer {renderer}', device)
                if stem == 'base' and encoding == 'raw':
                    print(device, file=sys.stderr)
                self.assertNotIn('raster', result.stderr)
                timings = [json.loads(line[len(TIMING):]) for line in result.stderr.splitlines() if line.startswith(TIMING)]
                self.assertEqual([(e['ok'], e['frame']) for e in timings if e['stage'] == 'egl_render'],
                                 [(True, i) for i in range(6)])
                probe = json.loads(run('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                                       'stream=codec_name,width,height,time_base:frame=best_effort_timestamp', '-of', 'json', output))
                stream, = probe['streams']
                self.assertEqual((stream['codec_name'], stream['width'], stream['height']), ('h264', WIDTH, HEIGHT))
                self.assertEqual([f['best_effort_timestamp'] * Fraction(stream['time_base']) for f in probe['frames']],
                                 [Fraction(i, 24) for i in range(6)])
                pixels = run('ffmpeg', '-v', 'error', '-xerror', '-i', output, '-threads', '1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-')
                stride = WIDTH * HEIGHT * 3
                self.assertEqual(len(pixels), 6 * stride)
                raw = capture.read_bytes()
                self.assertEqual(len(raw), 6 * stride)
                images = [pixels[i:i+stride] for i in range(0, len(pixels), stride)]
                samples = self.oracle[f'sun-{"base" if stem == "hidden" else stem}-{encoding}.blend']
                self.assertEqual([s['frame'] for s in samples], list(range(11, 17)))
                self.assertEqual([s['camera'] for s in samples], ['A'] * 3 + ['B'] * 3)
                bounds = [s['bounds'][0] for s in samples]
                if stem == 'static-caster':
                    self.assertEqual(bounds, [bounds[0]] * 3 + [bounds[3]] * 3)
                else:
                    self.assertGreater(bounds[2]-bounds[0], 2*VIDEO_EDGE)
                    self.assertGreater(bounds[5]-bounds[3], 2*VIDEO_EDGE)
                self.assertGreater(bounds[2]-bounds[3], 2*VIDEO_EDGE)
                for i, (image, sample) in enumerate(zip(images, samples)):
                    for tag in ('shadow', 'lit'):
                        expected = predicted(sample, tag == 'lit')
                        label = f'{src} saved {sample["frame"]} {tag}'
                        for sample_image, tolerance in ((raw[i*stride:(i+1)*stride], 1), (image, 7)):
                            for actual, target in zip(rgb(sample_image, sample[tag]), expected):
                                self.assertAlmostEqual(actual, target, delta=tolerance, msg=label)
                    l, t, r, b = sample['bounds']
                    color = rgb(image, ((l+r)/2, (t+b)/2))
                    self.assertGreater(color[0]-max(color[1:]), 130, f'{src} caster interior')
                self.assertIn('one authored directional light', result.stderr)
                encodings.append((raw, pixels))
            self.assertEqual(*encodings, 'raw and Zstandard shader/decoded RGB differ')
            decoded[stem] = (raw, images)
        self.assertEqual(decoded['base'], decoded['hidden'])
        self.assertEqual(decoded['energy'], decoded['exposure'])
        for i, (base, turn) in enumerate(zip(self.oracle['sun-base-raw.blend'], self.oracle['sun-turn-raw.blend'])):
            # Each position is shadowed only when its corresponding Sun is used.
            for stem, other in (('base', turn), ('turn', base)):
                own = base if stem == 'base' else turn
                image = decoded[stem][1][i]
                self.assertGreater(rgb(image, other['shadow'])[2] - rgb(image, own['shadow'])[2], 18)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_EGL') == '1', 'requires Mesa-only EGL refusal control')
    def test_strict_hardware_refuses_software_only(self):
        self.assertTrue(Path(MESA).is_file(), MESA)
        output = self.folder / 'no-hardware.mp4'
        env = dict(self.runtime, __EGL_VENDOR_LIBRARY_FILENAMES=MESA, LIBGL_ALWAYS_SOFTWARE='1')
        for src in ('fixed-raw.blend', 'sun-base-zstd.blend'):
            self.check_refusal(src, output, 'egl', 'requested EGL backend unavailable; no fallback', env)

    def render(self, src, output, backend, *window, env=None):
        return sp.run([BIN, 'stage', 'video', self.folder / src, '--lit-color', '--backend',
                       backend, '--timings', '-o', output, *window], cwd=self.cwd,
                      env=self.runtime if env is None else env, capture_output=True,
                      text=True, timeout=60)

    def check_refusal(self, src, output, backend, diagnostic, env=None):
        before = digest(self.folder / src)
        files = set(self.folder.iterdir())
        result = self.render(src, output, backend, env=env)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertIn(diagnostic, result.stderr)
        self.assertNotIn('encoder_start', result.stderr)
        self.assertNotIn('bloodforge stage: EGL ', result.stderr)
        self.assertFalse(output.exists())
        self.assertEqual(set(self.folder.iterdir()), files, 'staging residue')
        self.assertEqual(digest(self.folder / src), before)

    def check_backend(self, backend, mode, renderer):
        for encoding in ('raw', 'zstd'):
            with self.subTest(refusal='rotation', encoding=encoding):
                self.check_refusal(f'rotation-{encoding}.blend', self.folder / f'{mode}-rotation.mp4',
                                   backend, 'Blender 5.2 mesh animation supports only location keys')
        for shot, window, frames in (('fixed', (), slice(None)), ('cut', (), slice(None)),
                                      ('cut', ('--time', str(1/24), '--end', str(5/24)), slice(1, 5))):
            encodings = []
            for encoding in ('raw', 'zstd'):
                with self.subTest(shot=shot, window=window, encoding=encoding):
                    src = f'{shot}-{encoding}.blend'
                    path = self.folder / src
                    before = digest(path)
                    if encoding == 'zstd':
                        self.assertTrue(path.read_bytes().startswith(b'\x28\xb5\x2f\xfd'))
                        header = run('zstd', '-dc', path)[:17]
                    else:
                        header = path.read_bytes()[:17]
                    self.assertEqual(header, b'BLENDER17-01v0502')
                    output = self.folder / f'{mode}-{shot}-{bool(window)}-{encoding}.mp4'
                    result = self.render(src, output, backend, *window)
                    self.assertEqual(digest(path), before, 'input changed')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, f'{output}\n')
                    devices = [line for line in result.stderr.splitlines() if line.startswith('bloodforge stage: EGL ')]
                    self.assertEqual(len(devices), 1, result.stderr)
                    node = r'/dev/dri/renderD\d+' if mode == 'hardware' else 'none'
                    self.assertRegex(devices[0], rf'EGL {mode} \d+\.\d+; OpenGL .+; renderer .+; DRM render node {node}$')
                    if renderer:
                        self.assertIn(f'; renderer {renderer}', devices[0])
                    if mode == 'hardware':
                        self.assertNotRegex(devices[0].lower(), r'llvmpipe|softpipe|swrast')
                    if shot == 'fixed' and encoding == 'raw':
                        print(devices[0], file=sys.stderr)
                    samples = self.oracle[src]
                    self.assertEqual([s['frame'] for s in samples], list(range(11, 17)))
                    self.assertEqual([s['camera'] for s in samples],
                                     ['A'] * 6 if shot == 'fixed' else ['A'] * 3 + ['B'] * 3)
                    left = [s['bounds'][0] for s in samples]
                    self.assertGreater(left[2]-left[0], 2*VIDEO_EDGE)
                    self.assertGreater(left[5]-left[3], 2*VIDEO_EDGE)
                    if shot == 'cut':
                        self.assertGreater(left[2]-left[3], 2*VIDEO_EDGE, 'saved cut must move caster left')
                    expected = samples[frames]
                    timings = [json.loads(line[len(TIMING):]) for line in result.stderr.splitlines() if line.startswith(TIMING)]
                    self.assertFalse(any(e['stage'].startswith('raster') for e in timings))
                    self.assertEqual([(e['ok'], e['frame']) for e in timings if e['stage'] == 'egl_render'],
                                     [(True, i) for i in range(len(expected))])
                    encodings.append(self.check_video(output, expected, shot == 'fixed'))
            if len(encodings) == 2:
                self.assertEqual(*encodings, 'raw and Zstandard RGB differ')

    def check_video(self, output, expected, fixed):
        probe = json.loads(run('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                               '-show_entries', 'stream=codec_name,width,height,nb_read_frames,time_base:'
                               'frame=best_effort_timestamp', '-of', 'json', output))
        stream, = probe['streams']
        self.assertEqual((stream['codec_name'], stream['width'], stream['height'], int(stream['nb_read_frames'])),
                         ('h264', WIDTH, HEIGHT, len(expected)))
        self.assertEqual([f['best_effort_timestamp'] * Fraction(stream['time_base']) for f in probe['frames']],
                         [Fraction(i, 24) for i in range(len(expected))])
        pixels = run('ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', output,
                     '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-threads', '1', '-')
        stride = WIDTH * HEIGHT * 3
        self.assertEqual(len(pixels), stride * len(expected))
        images = [pixels[i:i+stride] for i in range(0, len(pixels), stride)]
        for image, sample in zip(images, expected):
            label = f'{output.name} saved frame {sample["frame"]}'
            red = {(j % WIDTH + .5, j // WIDTH + .5)
                   for j, (r, g, b) in enumerate(zip(image[::3], image[1::3], image[2::3]))
                   if r > 145 and g < 80 and b < 80}
            left, top, right, bottom = sample['bounds']
            self.assertTrue(red, f'{label}: no caster')
            x, y = zip(*red)
            for actual, ref in zip((min(x), min(y), max(x), max(y)), sample['bounds']):
                self.assertAlmostEqual(actual, ref, delta=VIDEO_EDGE, msg=f'{label}: caster bounds')
            inset = {(col + .5, row + .5) for col in range(WIDTH) for row in range(HEIGHT)
                     if left + VIDEO_EDGE <= col + .5 <= right - VIDEO_EDGE
                     and top + VIDEO_EDGE <= row + .5 <= bottom - VIDEO_EDGE}
            self.assertTrue(inset and inset <= red, f'{label}: missing caster interior')
            self.check_receiver(image, sample['shadow'], sample['bounds'], False, label)
        if fixed:
            # Same projected receiver locations across the fixed shot. In the
            # opposite endpoint image they must be lit, not covered by the caster.
            self.check_receiver(images[0], expected[-1]['shadow'], expected[0]['bounds'], True, 'new shadow initially lit')
            self.check_receiver(images[-1], expected[0]['shadow'], expected[-1]['bounds'], True, 'old shadow finally lit')
        return pixels

    def check_receiver(self, image, point, caster, lit, label):
        x, y = map(int, point)
        left, top, right, bottom = caster
        for row in range(y-1, y+2):
            for col in range(x-1, x+2):
                self.assertTrue(0 <= col < WIDTH and 0 <= row < HEIGHT, label)
                self.assertTrue(col+2 < left or col-2 > right or row+2 < top or row-2 > bottom,
                                f'{label}: shadow witness overlaps projected caster')
                j = (row * WIDTH + col) * 3
                rgb = image[j:j+3]
                self.assertTrue(max(rgb)-min(rgb) <= 10, f'{label}: not a receiver pixel: {list(rgb)}')
                if lit:
                    self.assertGreater(min(rgb), 220, f'{label}: expected lit receiver at {point}')
                else:
                    self.assertTrue(140 < min(rgb) <= max(rgb) < 195,
                                    f'{label}: expected shadow at {point}, got {list(rgb)}')
