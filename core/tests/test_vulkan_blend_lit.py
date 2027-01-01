"""Actual Vulkan lit MP4 on a reopened Blender cut, with analytical shadow witnesses."""
from fractions import Fraction
import json
from math import floor
import os
from hashlib import sha256
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import tempfile
import unittest

from test_blend_video import BIN, FFMPEG, FFPROBE

AUTHOR = Path(__file__).with_name('fixtures') / 'author_vulkan_blend_lit.py'
W, H = 256, 192
STRIDE = W * H * 3


class VulkanBlendLit(unittest.TestCase):
    def setUp(self):
        blender = os.getenv('BLENDER52_LTS')
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not (blender and icd and FFMPEG and FFPROBE and shutil.which('tee')):
            self.skipTest('requires Blender 5.2, llvmpipe ICD, FFmpeg/FFprobe and tee')
        temp = tempfile.TemporaryDirectory(prefix='vulkan-blend-lit-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cwd = self.root / 'unrelated'
        self.cwd.mkdir()
        tools = self.root / 'tools'
        tools.mkdir()
        self.encoder = tools / 'ffmpeg'
        self.encoder.write_text(f'#!/bin/sh\n{shlex.quote(shutil.which("tee"))} raw.rgb | {shlex.quote(FFMPEG)} "$@"\n')
        self.encoder.chmod(0o700)
        author = sp.run([blender, '-b', '--factory-startup', '--disable-autoexec', '-t', '2',
                         '--python-exit-code', '71', '-P', AUTHOR, '--', self.root],
                        cwd=self.cwd, env=dict(os.environ, HOME=temp.name, XDG_CONFIG_HOME=temp.name),
                        text=True, capture_output=True, timeout=60)
        self.assertEqual(author.returncode, 0, author.stdout+author.stderr)
        self.env = {'PATH': str(tools), 'VK_ICD_FILENAMES': icd, 'VK_DRIVER_FILES': icd,
                    'MESA_SHADER_CACHE_DISABLE': 'true', '__EGL_VENDOR_LIBRARY_FILENAMES':
                    '/usr/share/glvnd/egl_vendor.d/50_mesa.json', 'LIBGL_ALWAYS_SOFTWARE': '1'}
        self.oracle = json.loads((self.root / 'lit-oracle.json').read_text())
        self.sun_oracle = json.loads((self.root / 'sun-oracle.json').read_text())

    def run_cli(self, name, output='test.mp4', backend='vulkan-software', command='video', binary=BIN, **env):
        args = ['--time', '.25', '--end', '1']
        if command == 'video':
            args += ['--timings', '-o', output]
        return sp.run([binary, 'stage', command, self.root / (name + '.blend'), '--lit-color',
                       '--backend', backend, *args], cwd=self.cwd, env=dict(self.env, **env),
                      text=True, capture_output=True, timeout=60)

    def rgb(self, stem, output, backend):
        result = self.run_cli(stem, output, backend)
        self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
        expected_tag = 'Vulkan software: llvmpipe' if backend.startswith('vulkan') else 'llvmpipe'
        self.assertIn(expected_tag, result.stderr)
        self.assertNotIn('raster', result.stderr)
        if stem in self.sun_oracle and backend.startswith('vulkan'):
            self.assertIn('one saved Blender Sun', result.stderr)
        stage = 'vulkan_render' if backend.startswith('vulkan') else 'egl_render'
        records = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                   if line.startswith('bloodforge timing: ')]
        for check in (stage, 'encoder_write'):
            self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == check],
                             [(i, True) for i in range(3)])
        expected_updates = [(2, True)] if backend == 'vulkan-software' and stem.endswith('-motion') else []
        self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == 'vulkan_shadow_update'],
                         expected_updates)
        return (self.cwd / 'raw.rgb').read_bytes()

    def test_unchanged_fixed_paths_match_frozen_binary(self):
        frozen = os.getenv('BLOODFORGE_TEST_VULKAN_STATIC_LIT_CORE')
        if not frozen:
            self.skipTest('requires frozen PR92 executable with original adjacent module')
        for stem in ('solid', 'solid-zstd', 'sun', 'sun-zstd', 'sun-turn', 'sun-tint', 'sun-low',
                     'sun-off', 'sun-hidden', 'builtin-packed-material', 'sun-packed-material',
                     'sun-packed-material-zstd'):
            with self.subTest(stem=stem):
                old_name, new_name = stem+'-old.mp4', stem+'-new.mp4'
                old = self.run_cli(stem, old_name, binary=frozen)
                self.assertEqual((old.returncode, old.stdout), (0, old_name+'\n'), old.stderr)
                self.assertIn('Vulkan software: llvmpipe', old.stderr)
                old_raw = (self.cwd / 'raw.rgb').read_bytes()
                self.assertEqual(old_raw, self.rgb(stem, new_name, 'vulkan-software'))
                self.assertEqual((self.cwd / old_name).read_bytes(), (self.cwd / new_name).read_bytes())

    def check_colors(self, raw, tolerance):
        self.assertEqual(len(raw), 3*STRIDE)

        def channel(v):
            return round(255 * (12.92*v if v < .0031308 else 1.055*v**(1/2.4)-.055))

        factors = [.39] + [.39 + .61*c for c in self.oracle['cosines']]
        for f, samples in enumerate(self.oracle['samples']):
            for (x, y), factor in zip(samples, factors, strict=True):
                expected = tuple(channel(c*factor) for c in self.oracle['base'])
                for dy in (-2, 0, 2):
                    for dx in (-2, 0, 2):
                        offset = f*STRIDE + 3*((y+dy)*W+x+dx)
                        actual = tuple(raw[offset:offset+3])
                        self.assertLessEqual(max(abs(a-b) for a, b in zip(actual, expected)),
                                             tolerance, (f, x, y, actual, expected))

    def test_real_lit_shadow_survives_camera_only_cut(self):
        before = {p: sha256(p.read_bytes()).hexdigest() for p in self.root.glob('solid*.blend')}
        vk = self.rgb('solid', 'test.mp4', 'vulkan-software')
        self.check_colors(vk, 2)
        self.assertNotEqual(vk[:STRIDE], vk[STRIDE:2*STRIDE])
        self.assertEqual(vk[STRIDE:2*STRIDE], vk[2*STRIDE:])
        self.assertEqual(vk, self.rgb('solid-zstd', 'compressed.mp4', 'vulkan-software'))
        egl = self.rgb('solid', 'egl.mp4', 'egl-software')
        self.check_colors(egl, 2)
        same = sum(abs(a-b) <= 2 for a, b in zip(vk, egl))
        self.assertGreater(same / len(vk), .995)
        video = self.cwd / 'test.mp4'
        report = json.loads(sp.check_output([FFPROBE, '-v', 'error', '-show_streams', '-show_frames', '-of', 'json', video]))
        stream, = report['streams']
        self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height']),
                         ('h264', 'yuv420p', W, H))
        self.assertEqual([x.get('pts', x.get('pkt_pts'))*Fraction(stream['time_base']) for x in report['frames']],
                         [Fraction(i, 4) for i in range(3)])
        decoded = sp.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', video,
                                   '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        self.check_colors(decoded, 8)
        self.assertEqual(before, {p: sha256(p.read_bytes()).hexdigest() for p in before})
        self.assertEqual(set(p.name for p in self.cwd.iterdir()), {'test.mp4', 'compressed.mp4', 'egl.mp4', 'raw.rgb'})

    def test_saved_sun_color_shadow_and_camera_cut(self):
        def encode(v):
            return 12.92*v if v < .0031308 else 1.055*v**(1/2.4)-.055

        def decode(v):
            return v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4

        def check(raw, oracle, tolerance):
            self.assertEqual(len(raw), 3*STRIDE)
            witness = []
            for f, samples in enumerate(oracle['samples']):
                colors = []
                for i, (x, y) in enumerate(samples):
                    sun = 0 if i == oracle['shadow'] else oracle['power']*oracle['cosine']
                    target = [round(255*encode(min(1, decode(round(255*encode(b))/255)*(.39+sun*c))))
                              for b, c in zip(oracle['base'], oracle['rgb'])]
                    for dy in (-2, 0, 2):
                        for dx in (-2, 0, 2):
                            offset = f*STRIDE + 3*((y+dy)*W+x+dx)
                            self.assertLessEqual(max(abs(a-b) for a, b in zip(raw[offset:offset+3], target)),
                                                 tolerance, (f, x, y, raw[offset:offset+3], target))
                    offset = f*STRIDE + 3*(y*W+x)
                    colors.append(tuple(raw[offset:offset+3]))
                witness.append(colors)
            return witness

        comparisons = {}
        for name, oracle in self.sun_oracle.items():
            with self.subTest(name=name):
                src = self.root / (name+'.blend')
                before = sha256(src.read_bytes()).hexdigest()
                egl = self.rgb(name, name+'-egl.mp4', 'egl-software')
                check(egl, oracle, 2)
                vk = self.rgb(name, name+'-vk.mp4', 'vulkan-software')
                comparisons[name] = (vk, check(vk, oracle, 2))
                self.assertGreater(sum(abs(a-b) <= 2 for a, b in zip(vk, egl)) / len(vk), .995)
                self.assertNotEqual(vk[:STRIDE], vk[STRIDE:2*STRIDE])
                self.assertEqual(vk[STRIDE:2*STRIDE], vk[2*STRIDE:])
                video = self.cwd / (name+'-vk.mp4')
                report = json.loads(sp.check_output([FFPROBE, '-v', 'error', '-show_streams',
                                                     '-show_frames', '-of', 'json', video]))
                stream, = report['streams']
                self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height']),
                                 ('h264', 'yuv420p', W, H))
                self.assertEqual([x.get('pts', x.get('pkt_pts'))*Fraction(stream['time_base']) for x in report['frames']],
                                 [Fraction(i, 4) for i in range(3)])
                decoded = sp.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', video,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
                check(decoded, oracle, 8)
                self.assertEqual(sha256(src.read_bytes()).hexdigest(), before)
        if comparisons.keys() != self.sun_oracle.keys():
            return  # A subtest already failed; don't obscure it with a missing result.
        self.assertEqual(comparisons['sun'], comparisons['sun-zstd'])
        # Rotating only the saved Sun both vacates the old shadow and darkens
        # the previously lit point, at both cameras. RGB and exposure are
        # controlled independently by the tint and low-power saves above.
        for (old_shadow, old_lit), (new_lit, new_shadow) in zip(comparisons['sun'][1], comparisons['sun-turn'][1]):
            self.assertGreater(new_lit[2]-old_shadow[2], 15)
            self.assertGreater(old_lit[2]-new_shadow[2], 15)
        self.assertEqual(self.rgb('solid', 'no-light.mp4', 'vulkan-software'),
                         self.rgb('sun-hidden', 'hidden-sun.mp4', 'vulkan-software'))

    def test_saved_packed_texture_through_camera_cut(self):
        oracle = json.loads((self.root / 'packed-oracle.json').read_text())
        jpg = sp.check_output([FFMPEG, '-v', 'error', '-i', AUTHOR.with_name('author-tile.jpg'),
                               '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        self.assertEqual(len(jpg), 8 * 8 * 3)
        jpg_rows = [[jpg[3*(y*8+x):3*(y*8+x)+3] for x in range(8)] for y in range(8)]

        def decode(code):
            s = code / 255
            return s / 12.92 if s <= .04045 else ((s+.055)/1.055)**2.4

        def encode(x):
            x = min(1., x)
            return round(255*(12.92*x if x <= .0031308 else 1.055*x**(1/2.4)-.055))

        def sample(rows, uv, factor, nonlinear=False):
            h, w = len(rows), len(rows[0])
            u, v = uv
            x, y = (u % 1)*w-.5, (1-v % 1)*h-.5
            a, b = floor(x), floor(y)
            tx, ty = x-a, y-b
            weighted = [(rows[(b+j) % h][(a+i) % w], wx*wy)
                        for j, wy in enumerate((1-ty, ty)) for i, wx in enumerate((1-tx, tx))]
            tex = [(decode(sum(rgb[c]*weight for rgb, weight in weighted)) if nonlinear else
                    sum(decode(rgb[c])*weight for rgb, weight in weighted)) for c in range(3)]
            return [encode(t*k) for t, k in zip(tex, factor)]

        before = {p: sha256(p.read_bytes()).hexdigest() for p in self.root.glob('*packed*.blend')}
        results = {}
        for name, frames in oracle['scenes'].items():
            with self.subTest(name=name):
                video = name+'-vk.mp4'
                vk = self.rgb(name, video, 'vulkan-software')
                egl = self.rgb(name, name+'-egl.mp4', 'egl-software')
                self.assertEqual(len(vk), 3*STRIDE)
                self.assertNotEqual(vk[:STRIDE], vk[STRIDE:2*STRIDE])
                self.assertEqual(vk[STRIDE:2*STRIDE], vk[2*STRIDE:])
                self.assertGreater(sum(abs(a-b) <= 2 for a, b in zip(vk, egl, strict=True)) / len(vk), .995)
                report = json.loads(sp.check_output([FFPROBE, '-v', 'error', '-show_streams',
                                                     '-show_frames', '-of', 'json', self.cwd / video]))
                stream, = report['streams']
                self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height']),
                                 ('h264', 'yuv420p', W, H))
                self.assertEqual([x.get('pts', x.get('pkt_pts'))*Fraction(stream['time_base']) for x in report['frames']],
                                 [Fraction(i, 4) for i in range(3)])
                results[name] = (vk, (self.cwd / video).read_bytes())
                decoded = sp.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.cwd / video,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
                self.assertEqual(len(decoded), len(vk))
                for f, picks in enumerate(frames):
                    affine_errors = nonlinear_errors = vflip_errors = shadow_count = jpeg_count = decoded_good = 0
                    mistakes = []
                    for x, y, obj, shadow, uv, affine, factor in picks:
                        offset = f*STRIDE+3*(y*W+x)
                        jpeg = obj == 'Static Caster'
                        jpeg_count += jpeg
                        shadow_count += shadow
                        rows = jpg_rows if jpeg else oracle['pixels']
                        expected = sample(rows, uv, factor)
                        for raw in (vk, egl):
                            actual = raw[offset:offset+3]
                            error = max(abs(a-b) for a, b in zip(actual, expected))
                            if error > (5 if jpeg else 2):
                                mistakes.append((error, x, y, obj, shadow, raw is vk))
                        decoded_good += max(abs(a-b) for a, b in zip(decoded[offset:offset+3], expected)) <= 22
                        if obj == 'Tilted Receiver':
                            affine_errors += max(abs(a-b) for a, b in zip(expected, sample(rows, affine, factor))) > 6
                        if not jpeg:
                            nonlinear_errors += max(abs(a-b) for a, b in zip(expected, sample(rows, uv, factor, True))) > 10
                            vflip_errors += max(abs(a-b) for a, b in zip(expected, sample(rows, (uv[0], 1-uv[1]), factor))) > 10
                    self.assertFalse(mistakes, (name, f, len(mistakes), sorted(mistakes, reverse=True)[:8]))
                    self.assertGreater(affine_errors, 10)
                    self.assertGreater(nonlinear_errors, 20)
                    self.assertGreater(vflip_errors, 20)
                    self.assertGreater(shadow_count, 10)
                    self.assertGreater(jpeg_count, 10)
                    self.assertGreater(decoded_good / len(picks), .90, (name, f, decoded_good, len(picks)))
        if results.keys() == oracle['scenes'].keys():
            self.assertEqual(results['sun-packed-material'], results['sun-packed-material-zstd'])
        self.assertEqual(before, {p: sha256(p.read_bytes()).hexdigest() for p in before})

    def test_location_motion_swaps_shadow_witnesses_after_camera_cut(self):
        def encode(v):
            return 12.92*v if v < .0031308 else 1.055*v**(1/2.4)-.055

        def decode(v):
            return v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4

        for name, oracle in json.loads((self.root / 'motion-oracle.json').read_text()).items():
            with self.subTest(name=name):
                video = name+'-vk.mp4'
                source = self.root / (name+'.blend')
                before = sha256(source.read_bytes()).digest()
                admitted = self.run_cli(name, command='preflight', PATH='/nonexistent',
                                        VK_ICD_FILENAMES='/nonexistent', VK_DRIVER_FILES='/nonexistent')
                self.assertEqual(admitted.returncode, 0, admitted.stderr+admitted.stdout)
                preflight = json.loads(admitted.stdout)
                self.assertEqual((preflight['admitted'], preflight['clip']['first_frame'],
                                  preflight['clip']['last_frame'], preflight['clip']['cameras']), (True, 22, 24, 2))
                vk = self.rgb(name, video, 'vulkan-software')
                egl = self.rgb(name, name+'-egl.mp4', 'egl-software')
                self.assertEqual(sha256(source.read_bytes()).digest(), before)
                for f in range(3):
                    start, end = f*STRIDE, (f+1)*STRIDE
                    similar = sum(abs(a-b) <= 2 for a, b in zip(vk[start:end], egl[start:end], strict=True))
                    self.assertGreater(similar / STRIDE, .995, (name, f))
                report = json.loads(sp.check_output([FFPROBE, '-v', 'error', '-show_streams',
                                                     '-show_frames', '-of', 'json', self.cwd / video]))
                stream, = report['streams']
                self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height']),
                                 ('h264', 'yuv420p', W, H))
                self.assertEqual([x.get('pts', x.get('pkt_pts'))*Fraction(stream['time_base']) for x in report['frames']],
                                 [Fraction(i, 4) for i in range(3)])
                decoded = sp.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.cwd / video,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
                for raw, tolerance in ((vk, 2), (egl, 2), (decoded, 8)):
                    self.assertEqual(len(raw), 3*STRIDE)
                    for f, picks in enumerate(oracle['samples']):
                        for i, (x, y) in enumerate(picks):
                            target = [round(255*encode(min(1, decode(round(255*encode(b))/255)*(.39+d))))
                                      for b, d in zip(oracle['base'], [0]*3 if i == (f == 2) else oracle['direct'])]
                            for dy in (-2, 0, 2):
                                for dx in (-2, 0, 2):
                                    idx = f*STRIDE+3*((y+dy)*W+x+dx)
                                    error = max(abs(a-b) for a, b in zip(raw[idx:idx+3], target, strict=True))
                                    self.assertLessEqual(error, tolerance, (name, f, i, x, y, raw[idx:idx+3], target))

    def test_refuses_unsupported_features_before_loading_vulkan(self):
        for name, diagnostic in (('unsupported-rotation', 'mesh animation supports only location keys'),
                                 ('motion-out-of-bounds', 'world position outside preview limits'),
                                 ('unsupported-material', 'supported packed sRGB PNG/JPEG'),
                                 ('transparent', 'opaque materials'),
                                 ('shadow-disabled', 'per-ray visibility'),
                                 ('hidden-animated-light', 'authored lights'),
                                 ('unsupported-light', 'authored lights'),
                                 ('sun-plus-point', 'authored lights'),
                                 ('sun-angle', 'Sun angular diameter must be zero'),
                                 ('sun-multiple', 'multiple render-visible Blender Suns'),
                                 ('sun-animated', 'Sun object animation or drivers'),
                                 ('sun-hidden-animated', 'render-hidden Sun object animation or drivers'),
                                 ('sun-missing-uv', 'saved render UV'),
                                 ('sun-packed-bad-uv', 'saved render UV outside preview limits'),
                                 ('sun-packed-corrupt', 'supported packed sRGB PNG/JPEG'),
                                 ('sun-packed-clip', 'supported packed sRGB PNG/JPEG'),
                                 ('sun-packed-noncolor', 'supported packed sRGB PNG/JPEG'),
                                 ('sun-packed-external', 'supported packed sRGB PNG/JPEG')):
            absent = str(self.root / 'missing-icd.json')
            for command in ('preflight', 'video'):
                with self.subTest(name=name, command=command):
                    result = self.run_cli(name, command=command, PATH='/nonexistent',
                                          VK_ICD_FILENAMES=absent, VK_DRIVER_FILES=absent)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(diagnostic, result.stderr+result.stdout)
                    self.assertFalse(list(self.cwd.iterdir()))

    def test_shadow_refreshes_charge_the_aggregate_triangle_budget(self):
        def run(stem, command):
            args = ['-o', 'budget.mp4'] if command == 'video' else []
            return sp.run([BIN, 'stage', command, self.root / (stem+'.blend'), '--lit-color',
                           '--backend', 'vulkan-software', '--time', '.25', '--end', '375.25', *args],
                          cwd=self.cwd, env=dict(self.env, PATH='/nonexistent', VK_ICD_FILENAMES='/nonexistent',
                                                VK_DRIVER_FILES='/nonexistent'), text=True, capture_output=True, timeout=30)

        exact = run('budget-10000', 'preflight')
        self.assertEqual(exact.returncode, 0, exact.stderr+exact.stdout)
        clip = json.loads(exact.stdout)['clip']
        self.assertEqual((clip['first_frame'], clip['last_frame']), (22, 1521))
        for command in ('preflight', 'video'):
            over = run('budget-10001', command)
            self.assertEqual(over.returncode, 1, over.stderr+over.stdout)
            self.assertIn('triangle work limit exceeded (includes shadow draw)', over.stderr+over.stdout)
            if command == 'video':
                self.assertEqual(over.stdout, '')
        self.assertFalse(list(self.cwd.iterdir()))

    def test_strict_hardware_and_encoder_failure_leave_no_artifacts(self):
        for backend, settings, diagnostic in (('vulkan', {}, 'no eligible Vulkan hardware device'),
                ('vulkan-software', {'PATH': '/nonexistent'}, 'ffmpeg is required')):
            result = self.run_cli('sun', backend=backend, **settings)
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            self.assertIn(diagnostic, result.stderr)
            self.assertFalse(list(self.cwd.iterdir()))

    def test_completed_rgb_is_not_published_when_encoder_exits_nonzero(self):
        # Real FFmpeg consumes all frames and creates the staging MP4. The
        # wrapper then reports failure to exercise publication cleanup.
        self.encoder.write_text(f'#!/bin/sh\n{shlex.quote(FFMPEG)} "$@" || exit $?\nexit 9\n')
        result = self.run_cli('sun-packed-material')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        records = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                   if line.startswith('bloodforge timing: ')]
        self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == 'encoder_write'],
                         [(i, True) for i in range(3)])
        self.assertEqual([r['ok'] for r in records if r['stage'] == 'encoder_drain'], [False])
        self.assertFalse(list(self.cwd.iterdir()))

    @unittest.skipUnless(shutil.which('strace'), 'requires Linux strace')
    def test_preflight_admission_never_opens_device_or_encoder(self):
        trace = self.root / 'preflight.trace'
        result = sp.run([shutil.which('strace'), '-f', '-o', trace, '-e', 'trace=%process,%file', BIN,
                         'stage', 'preflight', self.root / 'sun-packed-material.blend', '--lit-color',
                         '--backend', 'vulkan-software', '--time', '.25', '--end', '1'], cwd=self.cwd,
                        env=self.env, text=True, capture_output=True, timeout=30)
        if 'ptrace' in result.stderr and result.returncode != 0:
            self.skipTest('strace blocked by host')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual((report['admitted'], report['mode'], report['backend']), (True, 'lit-color', 'vulkan-software'))
        self.assertEqual((report['clip']['first_frame'], report['clip']['last_frame'], report['clip']['cameras']), (22, 24, 2))
        syscalls = trace.read_text()
        self.assertEqual(syscalls.count('execve('), 1)
        self.assertNotRegex(syscalls, r'execveat\(|ffmpeg|libEGL|libvulkan|/dev/dri|mkdir|O_WRONLY|O_RDWR')
        self.assertFalse(list(self.cwd.iterdir()))

    def wait_shim(self):
        cc = shutil.which('cc')
        sdk = shlex.split(os.getenv('VULKAN_CPPFLAGS', ''))
        if not cc or sp.run([cc, *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                            text=True, capture_output=True).returncode:
            self.skipTest('requires a C compiler and Vulkan headers (VULKAN_CPPFLAGS)')
        shim = self.root / 'wait.so'
        sp.run([cc, *sdk, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        return shim

    def test_real_pending_shadow_submission_is_quarantined_before_encoder(self):
        shim = self.wait_shim()
        for name in ('sun', 'sun-packed-material'):
            with self.subTest(name=name):
                result = self.run_cli(name, LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_MODE='pending',
                                      BF_TEST_VULKAN_WAIT_FIRST='1')
                self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                self.assertIn('wait inject: submit 1 (1 nonempty draws)', result.stderr)
                self.assertIn('wait inject: real fence not ready before wait 2', result.stderr)
                self.assertIn('lit Color session quarantined', result.stderr)
                self.assertIn('pending at process exit, module resident=1', result.stderr)
                self.assertNotRegex(result.stderr, r'encoder_start|EARLY|destroy device|wait inject: submit 2')
                self.assertFalse(list(self.cwd.iterdir()))
        # On the second submission the same atlas is bound for actual camera
        # shading. A pending camera draw must also abort the encoder and remove
        # staging, without destroying any of its in-flight Vulkan resources.
        self.encoder.write_text(f'#!/bin/sh\nexec {shlex.quote(FFMPEG)} "$@"\n')
        result = self.run_cli('sun-packed-material', LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_MODE='pending')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertEqual(result.stderr.count('wait inject: descriptor sets updated'), 2)
        self.assertEqual(result.stderr.count('wait inject: descriptor sets bound'), 1)
        self.assertIn('wait inject: submit 2 (1 nonempty draws)', result.stderr)
        self.assertIn('wait inject: real fence not ready before wait 2', result.stderr)
        self.assertIn('pending at process exit, module resident=1', result.stderr)
        self.assertNotRegex(result.stderr, r'encoder_write|EARLY|destroy device|wait inject: submit 3')
        self.assertFalse(list(self.cwd.iterdir()))

    def test_pending_moving_shadow_aborts_two_encoded_frames_without_clobber(self):
        shim = self.wait_shim()
        link = shutil.which('ln')
        self.assertIsNotNone(link)
        existing = self.cwd / 'existing.mp4'
        sentinel = self.root / 'sentinel'
        sentinel.write_bytes(b'keep this output')
        initial = sentinel.stat()
        for output in ('absent.mp4', existing.name):
            with self.subTest(output=output):
                # Stage rejects a destination that already exists. Simulate a
                # competing publisher after admission, at real encoder spawn.
                race = ''
                if output == existing.name:
                    race = f'{shlex.quote(link)} {shlex.quote(str(sentinel))} {existing.name} || exit $?\n'
                self.encoder.write_text(f'#!/bin/sh\n{race}exec {shlex.quote(FFMPEG)} "$@"\n')
                result = self.run_cli('packed-motion', output, LD_PRELOAD=str(shim),
                                      BF_TEST_VULKAN_WAIT_SUBMIT='4', BF_TEST_VULKAN_WAIT_MODE='pending-timeout')
                self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                records = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                           if line.startswith('bloodforge timing: ')]
                for stage in ('vulkan_render', 'encoder_write'):
                    self.assertEqual([r['frame'] for r in records if r['stage'] == stage and r['ok']], [0, 1])
                self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == 'vulkan_shadow_update'],
                                 [(2, False)])
                self.assertIn('wait inject: submit 4 (1 nonempty draws)', result.stderr)
                self.assertIn('wait inject: real fence not ready before wait 2', result.stderr)
                self.assertIn('wait inject: initial fence timeout 120000000000 ns', result.stderr)
                self.assertIn('wait inject: recovery fence timeout 100000000 ns', result.stderr)
                self.assertIn('wait inject: real recovery wait 2 => 2', result.stderr)
                self.assertIn('lit Color session quarantined', result.stderr)
                self.assertIn('pending at process exit, module resident=1', result.stderr)
                self.assertEqual(result.stderr.count('wait inject: descriptor sets updated'), 2)
                self.assertEqual(result.stderr.count('wait inject: descriptor sets bound'), 2)
                self.assertNotRegex(result.stderr, r'EARLY|destroy device|wait inject: submit 5')
                self.assertEqual(set(self.cwd.iterdir()), {existing} if race else set())
                if race:
                    self.assertEqual(existing.read_bytes(), b'keep this output')
                    self.assertEqual((existing.stat().st_ino, existing.stat().st_mtime_ns),
                                     (initial.st_ino, initial.st_mtime_ns))

    def test_completed_failed_shadow_refresh_does_not_publish_video(self):
        shim = self.wait_shim()
        self.encoder.write_text(f'#!/bin/sh\nexec {shlex.quote(FFMPEG)} "$@"\n')
        result = self.run_cli('packed-motion', LD_PRELOAD=str(shim),
                              BF_TEST_VULKAN_WAIT_SUBMIT='4', BF_TEST_VULKAN_WAIT_MODE='recover')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('wait inject: submit 4 (1 nonempty draws)', result.stderr)
        self.assertIn('wait inject: real recovery wait 2 => 0', result.stderr)
        self.assertIn('wait inject: destroy device after 2 wait attempts', result.stderr)
        self.assertNotRegex(result.stderr, r'quarantined|EARLY|wait inject: submit 5')
        records = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                   if line.startswith('bloodforge timing: ')]
        self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == 'vulkan_render'],
                         [(0, True), (1, True), (2, False)])
        self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == 'encoder_write'],
                         [(0, True), (1, True)])
        self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == 'vulkan_shadow_update'],
                         [(2, False)])
        self.assertFalse(list(self.cwd.iterdir()))
