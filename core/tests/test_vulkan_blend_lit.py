"""Actual Vulkan lit MP4 on a reopened Blender cut, with analytical shadow witnesses."""
from fractions import Fraction
import json
import os
from hashlib import sha256
from pathlib import Path
import shlex
import shutil
import signal
import subprocess as sp
import tempfile
import time
import unittest

from test_blend_video import BIN, FFMPEG, FFPROBE
from test_vulkan_single import EMBEDDED, wait_shim_flags

AUTHOR = Path(__file__).with_name('fixtures') / 'author_vulkan_blend_lit.py'
W, H = 256, 192
STRIDE = W * H * 3


@unittest.skipUnless(EMBEDDED, 'requires the embedded Vulkan executable')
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
        sp.run([blender, '-b', '--factory-startup', '--disable-autoexec', '-t', '2',
                '--python-exit-code', '71', '-P', AUTHOR, '--', self.root],
               cwd=self.cwd, env=dict(os.environ, HOME=temp.name, XDG_CONFIG_HOME=temp.name),
               check=True, capture_output=True, timeout=60)
        self.env = {'PATH': str(tools), 'VK_ICD_FILENAMES': icd, 'VK_DRIVER_FILES': icd,
                    'MESA_SHADER_CACHE_DISABLE': 'true', '__EGL_VENDOR_LIBRARY_FILENAMES':
                    '/usr/share/glvnd/egl_vendor.d/50_mesa.json', 'LIBGL_ALWAYS_SOFTWARE': '1'}
        self.oracle = json.loads((self.root / 'lit-oracle.json').read_text())

    def run_cli(self, name, output='test.mp4', backend='vulkan-software', command='video', start='.25', **env):
        args = ['--time', start, '--end', '1']
        if command == 'video':
            args += ['--timings', '-o', output]
        return sp.run([BIN, 'stage', command, self.root / (name + '.blend'), '--lit-color',
                       '--backend', backend, *args], cwd=self.cwd, env=dict(self.env, **env),
                      text=True, capture_output=True, timeout=60)

    def rgb(self, stem, output, backend):
        result = self.run_cli(stem, output, backend)
        self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
        expected_tag = 'Vulkan software: llvmpipe' if backend.startswith('vulkan') else 'llvmpipe'
        self.assertIn(expected_tag, result.stderr)
        stage = 'vulkan_render' if backend.startswith('vulkan') else 'egl_render'
        records = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                   if line.startswith('bloodforge timing: ')]
        for check in (stage, 'encoder_write'):
            self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == check],
                             [(i, True) for i in range(3)])
        return (self.cwd / 'raw.rgb').read_bytes()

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

    def test_refuses_unsupported_features_before_loading_vulkan(self):
        for name, diagnostic in (('moving', 'object animation outside the cameras'),
                                 ('unsupported-material', 'opaque solid materials'),
                                 ('transparent', 'opaque solid materials'),
                                 ('shadow-disabled', 'per-ray visibility'),
                                 ('hidden-animated-light', 'authored lights'),
                                 ('unsupported-light', 'authored lights')):
            absent = str(self.root / 'missing-icd.json')
            for command in ('preflight', 'video'):
                with self.subTest(name=name, command=command):
                    result = self.run_cli(name, command=command, PATH='/nonexistent',
                                          VK_ICD_FILENAMES=absent, VK_DRIVER_FILES=absent)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(diagnostic, result.stderr+result.stdout)
                    self.assertFalse(list(self.cwd.iterdir()))

    def test_common_large_offset_does_not_erase_geometry(self):
        origin = self.rgb('offset-0', 'origin.mp4', 'vulkan-software')
        offset = self.rgb('offset-1000000000', 'offset.mp4', 'vulkan-software')
        self.assertEqual(len(origin), 3*STRIDE)
        self.assertNotEqual(origin[:3], bytes((28, 32, 40)))
        self.assertEqual((origin[:3], sha256(origin).hexdigest()),
                         (offset[:3], sha256(offset).hexdigest()))

    def test_later_camera_preserves_receiver_inside_tight_clip(self):
        for encoding in ('raw', 'zstd'):
            with self.subTest(encoding=encoding):
                name = f'tight-0-{encoding}'
                pixels = []
                for start, count in (('.25', 3), ('.5', 2)):
                    output = f'{encoding}-{count}.mp4'
                    result = self.run_cli(name, output, start=start)
                    self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
                    self.assertIn('Vulkan software: llvmpipe', result.stderr)
                    raw = (self.cwd / 'raw.rgb').read_bytes()
                    self.assertEqual(len(raw), count*STRIDE)
                    pixels.append(raw)
                full, trim = pixels
                self.assertEqual(full[:STRIDE], bytes((28, 32, 40))*(W*H))
                self.assertEqual(trim, bytes((226, 226, 226))*(2*W*H))
                self.assertTrue(full[STRIDE:] == trim, 'visible receiver lost in the untrimmed camera cut')

    def test_later_camera_refuses_unrepresentable_shared_depth(self):
        for encoding in ('raw', 'zstd'):
            name = f'tight-1-{encoding}'
            for command in ('preflight', 'video'):
                with self.subTest(encoding=encoding, command=command):
                    result = self.run_cli(name, command=command, PATH='/nonexistent',
                                          VK_DRIVER_FILES='/nonexistent', VK_ICD_FILENAMES='/nonexistent')
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn('camera-relative depth precision limit', result.stdout+result.stderr)
                    self.assertFalse(list(self.cwd.iterdir()))
            # With the later camera as the origin, the same saved mesh has
            # enough precision. Full-range refusal is not a blanket optics ban.
            output = f'{encoding}.mp4'
            result = self.run_cli(name, output=output, start='.5')
            self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
            self.assertEqual((self.cwd / 'raw.rgb').read_bytes(), bytes((226, 226, 226))*(2*W*H))
            (self.cwd / output).unlink()
            (self.cwd / 'raw.rgb').unlink()

    def test_unrepresentable_local_extent_is_scene_only_refusal(self):
        for route in ('preflight', 'video'):
            with self.subTest(route=route):
                result = self.run_cli('offset-separated', command=route, PATH='/nonexistent',
                                      VK_DRIVER_FILES='/nonexistent', VK_ICD_FILENAMES='/nonexistent')
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('Vulkan lit Color scene-local precision limit', result.stdout+result.stderr)
                if route == 'preflight':
                    self.assertFalse(json.loads(result.stdout)['admitted'])
                else:
                    self.assertEqual(result.stdout, '')
                self.assertFalse(list(self.cwd.iterdir()))

    def test_45_raw_zstd_are_excluded_only_from_vulkan_lit(self):
        blender = os.getenv('BLENDER45_LTS')
        if not blender:
            self.skipTest('set BLENDER45_LTS to author 4.5 exclusion controls')
        self.assertIn('Blender 4.5.18', sp.check_output([blender, '--version'], text=True))
        legacy = self.root / 'legacy'
        legacy.mkdir()
        sp.run([blender, '-b', '--factory-startup', '--disable-autoexec', '-t', '2',
                '--python-exit-code', '71', '-P', AUTHOR, '--', legacy],
               cwd=self.cwd, env=dict(os.environ, HOME=str(legacy), XDG_CONFIG_HOME=str(legacy)),
               check=True, capture_output=True, timeout=60)
        for stem in ('solid', 'solid-zstd'):
            scene = legacy / (stem + '.blend')
            for route in ('preflight', 'video'):
                output = [] if route == 'preflight' else ['-o', 'excluded.mp4']
                result = sp.run([BIN, 'stage', route, scene, '--lit-color', '--backend',
                                 'vulkan-software', '--time', '.25', '--end', '1', *output],
                                cwd=self.cwd, env=self.env, text=True, capture_output=True, timeout=30)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('requires a Blender 5.2 save', result.stdout + result.stderr)
                self.assertNotIn('no eligible Vulkan', result.stdout + result.stderr)
                if route == 'video':
                    self.assertEqual(result.stdout, '')
                self.assertFalse((self.cwd / 'excluded.mp4').exists())
            for mode in (['--color'], ['--lit-color', '--backend', 'egl-software']):
                movie = f'{stem}-{mode[0][2:]}.mp4'
                result = sp.run([BIN, 'stage', 'video', scene, *mode, '--time', '.25', '--end', '1', '-o', movie],
                                cwd=self.cwd, env=self.env, text=True, capture_output=True, timeout=60)
                self.assertEqual((result.returncode, result.stdout), (0, movie + '\n'), result.stderr)

    def test_trim_is_exact_full_run_slice_and_no_clobber(self):
        trimmed = self.rgb('solid', 'trim.mp4', 'vulkan-software')
        result = sp.run([BIN, 'stage', 'video', self.root / 'solid.blend', '--lit-color',
                         '--backend', 'vulkan-software', '-o', 'full.mp4'], cwd=self.cwd,
                        env=self.env, text=True, capture_output=True, timeout=60)
        self.assertEqual((result.returncode, result.stdout), (0, 'full.mp4\n'), result.stderr)
        full = (self.cwd / 'raw.rgb').read_bytes()
        self.assertEqual(len(full), 4 * STRIDE)
        self.assertEqual(full[STRIDE:], trimmed)
        for name in ('trim.mp4', 'dangling.mp4'):
            dst = self.cwd / name
            if name == 'dangling.mp4':
                dst.symlink_to('must-not-create')
            before = dst.lstat()
            result = self.run_cli('solid', name)
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            after = dst.lstat()
            self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'raw.rgb', 'trim.mp4', 'full.mp4', 'dangling.mp4'})

    def test_hardware_readback_when_requested(self):
        icd = os.getenv('BLOODFORGE_TEST_BLEND_LIT_HARDWARE_ICD')
        model = os.getenv('BLOODFORGE_TEST_BLEND_LIT_HARDWARE_MODEL')
        if not icd or not model:
            self.skipTest('requires an explicitly verified idle hardware ICD and model')
        # The NVIDIA ICD can use the vendor EGL dispatch while opening Vulkan.
        del self.env['__EGL_VENDOR_LIBRARY_FILENAMES'], self.env['LIBGL_ALWAYS_SOFTWARE']
        self.env.update(VK_ICD_FILENAMES=icd, VK_DRIVER_FILES=icd, __GL_SHADER_DISK_CACHE='0')
        for name in ('MESA_VK_DEVICE_SELECT', 'MESA_VK_DEVICE_SELECT_FORCE_DEFAULT_DEVICE'):
            if name in os.environ:
                self.env[name] = os.environ[name]
        captures = []
        for stem in ('solid', 'solid-zstd'):
            scene = self.root / (stem + '.blend')
            before = sha256(scene.read_bytes()).digest()
            movie = stem + '.mp4'
            result = self.run_cli(stem, movie, 'vulkan')
            self.assertEqual((result.returncode, result.stdout), (0, movie + '\n'), result.stderr)
            self.assertIn('Vulkan hardware: ' + model, result.stderr)
            records = timing_records(result)
            for stage in ('vulkan_render', 'encoder_write'):
                self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == stage],
                                 [(i, True) for i in range(3)])
            raw = (self.cwd / 'raw.rgb').read_bytes()
            self.check_colors(raw, 2)
            self.assertNotEqual(raw[:STRIDE], raw[STRIDE:2*STRIDE])
            self.assertEqual(raw[STRIDE:2*STRIDE], raw[2*STRIDE:])
            captures.append(raw)
            video = self.cwd / movie
            report = json.loads(sp.check_output([FFPROBE, '-v', 'error', '-show_streams', '-show_frames', '-of', 'json', video]))
            stream, = report['streams']
            self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height']),
                             ('h264', 'yuv420p', W, H))
            self.assertEqual([x.get('pts', x.get('pkt_pts'))*Fraction(stream['time_base']) for x in report['frames']],
                             [Fraction(i, 4) for i in range(3)])
            decoded = sp.check_output([FFMPEG, '-v', 'error', '-xerror', '-threads', '1', '-i', video,
                                       '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
            self.check_colors(decoded, 8)
            self.assertEqual(sha256(scene.read_bytes()).digest(), before)
        self.assertEqual(*captures)

    def test_strict_hardware_and_encoder_failure_leave_no_artifacts(self):
        for backend, settings, diagnostic in (('vulkan', {}, 'no eligible Vulkan hardware device'),
                ('vulkan-software', {'PATH': '/nonexistent'}, 'ffmpeg is required')):
            result = self.run_cli('solid', backend=backend, **settings)
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            self.assertIn(diagnostic, result.stderr)
            self.assertFalse(list(self.cwd.iterdir()))

    def test_completed_rgb_is_not_published_when_encoder_exits_nonzero(self):
        # Real FFmpeg consumes all frames and creates the staging MP4. The
        # wrapper then reports failure to exercise publication cleanup.
        self.encoder.write_text(f'#!/bin/sh\n{shlex.quote(FFMPEG)} "$@" || exit $?\nexit 9\n')
        result = self.run_cli('solid')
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
                         'stage', 'preflight', self.root / 'solid.blend', '--lit-color',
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

    def wait_proxy(self):
        cc = shutil.which('cc')
        sdk = shlex.split(os.getenv('VULKAN_CPPFLAGS', ''))
        if not cc or sp.run([cc, *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                            text=True, capture_output=True).returncode:
            self.skipTest('requires a C compiler and Vulkan headers (VULKAN_CPPFLAGS)')
        shim = self.root / 'wait.so'
        flags, env = wait_shim_flags(self)
        sp.run([cc, *sdk, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                *flags, Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        self.encoder.unlink()
        self.encoder.symlink_to(FFMPEG)
        return shim, env

    @unittest.skipUnless(hasattr(os, 'pidfd_open') and hasattr(signal, 'pidfd_send_signal'),
                         'requires Linux pidfd support')
    def test_signal_cleans_stage_and_reaps_encoder_with_real_pending_work(self):
        shim, env = self.wait_proxy()
        earlier = self.cwd / 'earlier.mp4'
        earlier.write_bytes(b'previous output')
        prior = earlier.stat()
        for target, gate in ((1, {'BF_TEST_VULKAN_WAIT_FIRST': '1'}),
                             (3, {'BF_TEST_VULKAN_WAIT_SUBMIT': '3'})):
            for sig in (signal.SIGINT, signal.SIGTERM):
                with self.subTest(submit=target, signal=sig.name):
                    self.check_pending_signal(shim, dict(env, **gate), target, sig, earlier, prior)

    def check_pending_signal(self, shim, gate_env, target, sig, earlier, prior):
        d = Path(tempfile.mkdtemp(dir=self.cwd))
        args = [BIN, 'stage', 'video', self.root/'solid.blend', '--lit-color', '--backend',
                'vulkan-software', '--time', '.25', '--end', '1', '--timings', '-o', 'result.mp4']
        env = dict(self.env, **gate_env, LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_MODE='external-cancel')
        stderr = d/'stderr'
        encoder = None
        with stderr.open('wb') as log, sp.Popen(args, cwd=d, env=env, stderr=log,
                                                 stdout=sp.PIPE, start_new_session=True) as p:
            pfd = os.pidfd_open(p.pid)
            try:
                deadline = time.monotonic()+15
                while 'VK_NOT_READY before external cancellation' not in stderr.read_text():
                    self.assertTrue(p.poll() is None and time.monotonic() < deadline, stderr.read_text())
                    time.sleep(.005)
                self.assertEqual(Path(f'/proc/{p.pid}/exe').resolve(strict=True), Path(BIN).resolve())
                children = Path(f'/proc/{p.pid}/task/{p.pid}/children').read_text().split()
                self.assertEqual(len(children), 1 if target == 3 else 0)
                if children:
                    encoder = Path('/proc')/children[0]
                    self.assertEqual((encoder/'exe').resolve(strict=True), Path(FFMPEG).resolve())
                self.assertIn(f'submit {target} (1 nonempty draws)', stderr.read_text())
                signal.pidfd_send_signal(pfd, sig)
                stdout, _ = p.communicate(timeout=5)
            finally:
                os.close(pfd)
                if p.poll() is None:
                    p.kill()
        log = stderr.read_text()
        residue = sorted(str(f.relative_to(d)) for f in d.rglob('*') if f != stderr)
        self.assertEqual((p.returncode, stdout, residue), (128+sig, b'', []), log)
        if encoder is not None:
            self.assertFalse(encoder.exists(), 'encoder not reaped before renderer exit')
        self.assertIn('VK_NOT_READY at immediate exit', log)
        self.assertIn('pending at process exit, module resident=1', log)
        self.assertIn(f'immediate exit status={128+sig}', log)
        self.assertNotRegex(log, rf'EARLY|UNSAFE|destroy device|wait inject: submit {target + 1}')
        self.assertEqual(sum('"stage":"encoder_write"' in line and '"ok":true' in line
                             for line in log.splitlines()), int(target == 3))
        now = earlier.stat()
        self.assertEqual((prior.st_ino, prior.st_mtime_ns, prior.st_ctime_ns),
                         (now.st_ino, now.st_mtime_ns, now.st_ctime_ns))
        self.assertEqual(earlier.read_bytes(), b'previous output')

    def test_pending_shadow_and_late_camera_submissions_are_quarantined(self):
        shim, env = self.wait_proxy()
        for target, gate in ((1, {'BF_TEST_VULKAN_WAIT_FIRST': '1'}),
                             (3, {'BF_TEST_VULKAN_WAIT_SUBMIT': '3'})):
            with self.subTest(submit=target):
                result = self.run_cli('solid', LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_MODE='pending', **env, **gate)
                self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                for i in range(1, target + 1):
                    self.assertIn(f'wait inject: submit {i} (1 nonempty draws)', result.stderr)
                self.assertIn('wait inject: fence VK_NOT_READY before wait 2', result.stderr)
                self.assertIn('recovery fence timeout 100000000 ns', result.stderr)
                self.assertIn('lit Color session quarantined', result.stderr)
                self.assertIn('pending at process exit, module resident=1', result.stderr)
                self.assertIn('wait inject: immediate exit status=1', result.stderr)
                self.assertNotRegex(result.stderr, rf'EARLY|UNSAFE|destroy device|wait inject: submit {target + 1}')
                records = timing_records(result)
                self.assertEqual([r['ok'] for r in records if r['stage'] == 'encoder_start'], [True] if target == 3 else [])
                self.assertEqual([(r['frame'], r['ok']) for r in records if r['stage'] == 'encoder_write'],
                                 [(0, True)] if target == 3 else [])
                self.assertFalse(list(self.cwd.iterdir()))


def timing_records(result):
    return [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
            if line.startswith('bloodforge timing: ')]
