"""Scene-free environment reporting through the native executable."""
from contextlib import ExitStack, contextmanager
import ctypes
import json
import os
from pathlib import Path
import select
import shlex
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest

from test_blender45_inspect import BIN
from test_vulkan_single import EMBEDDED

NEW_VULKAN_MODES = ('layout-video', 'linear-depth', 'object-ids')


class CapabilitiesTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.env = {'PATH': '', 'HOME': directory.name, 'XDG_CACHE_HOME': directory.name,
                    'VK_DRIVER_FILES': '/nonexistent/icd.json', 'VK_ICD_FILENAMES': '/nonexistent/icd.json'}

    def run_cli(self, *flags, binary=BIN, code=0):
        before = sorted(self.root.rglob('*'))
        p = subprocess.run([binary, 'capabilities', *flags], env=self.env, cwd=self.root,
                           text=True, capture_output=True, timeout=85)
        self.assertEqual(p.returncode, code, p.stderr)
        self.assertEqual(sorted(self.root.rglob('*')), before, 'probe wrote files')
        return p

    def report(self, binary=BIN):
        p = self.run_cli('--json', binary=binary)
        self.assertEqual(p.stderr, '')
        report = json.loads(p.stdout)
        self.assertEqual(set(report), {'schema_version', 'backends', 'encoder', 'modes'})
        self.assertEqual(report['schema_version'], 1)
        backends = {b['id']: b for b in report['backends']}
        self.assertEqual(len(backends), len(report['backends']))
        self.assertEqual(set(backends), {'cpu', 'egl', 'egl-software', 'vulkan-raster',
                                        'vulkan-raster-software', 'vulkan-compute',
                                        'vulkan-compute-software', 'cuda'})
        modes = {(m['id'], m['backend']): m for m in report['modes']}
        self.assertEqual(len(modes), len(report['modes']))
        for suffix in ('', '-software'):
            key = ('finals-sequence', 'vulkan-compute' + suffix)
            self.assertIn(key, modes)
            mode = modes[key]
            self.assertEqual((mode['route'], mode['inputs'], mode['output']),
                             ('stage finals --backend vulkan' + suffix, ['project-shots'], 'exr-sequence'))
            self.assertEqual((mode['status'], mode['reason']), ('unverified', 'not_probed'))
            self.assertIn('Single-frame', mode['detail'])
        for suffix in ('', '-software'):
            key = ('color-video', 'vulkan-raster' + suffix)
            self.assertIn(key, modes)
            mode = modes[key]
            self.assertEqual((mode['route'], mode['inputs'], mode['output']),
                             ('stage video --color --backend vulkan' + suffix, ['blend'], 'mp4'))
        self.assert_added_modes(modes)
        self.assertEqual(len(modes), 31)
        for check in list(backends.values()) + [report['encoder']]:
            self.assertEqual(set(check), {'id', 'kind', 'status', 'reason', 'detail'})
            self.assertIn(check['status'], {'ready', 'unsupported', 'unverified'})
        for mode in modes.values():
            self.assertEqual(set(mode), {'id', 'route', 'inputs', 'output', 'backend', 'status',
                                        'reason', 'detail', 'input_admission'})
        self.assertTrue(all(m['input_admission'] == 'input-dependent' for m in modes.values()))
        return backends, modes, report['encoder']

    def assert_added_modes(self, modes):
        for suffix in ('', '-software'):
            for name, inputs, output, flags in (
                ('layout-video', ['blend', 'project'], 'mp4', '--layout'),
                ('linear-depth', ['project-shots'], 'bdepth', '--shots --linear-depth'),
                ('object-ids', ['project-shots'], 'bids', '--shots --object-ids'),
            ):
                key = (name, 'vulkan-raster' + suffix)
                with self.subTest(mode=key):
                    self.assertIn(key, modes, f'missing {key} readiness row')
                    mode = modes[key]
                    self.assertEqual((mode['route'], mode['inputs'], mode['output']),
                                     (f'stage video {flags} --backend vulkan{suffix}', inputs, output))

    def test_standalone_cpu_routes_with_empty_path_and_no_vulkan(self):
        isolated = self.root / 'bloodforge'
        shutil.copy2(BIN, isolated)
        backends, modes, encoder = self.report(isolated)
        self.assertEqual(encoder['status'], 'unsupported')
        self.assertEqual(encoder['reason'], 'ffmpeg_not_found')
        self.assertEqual(backends['cpu'], dict(id='cpu', kind='cpu', status='ready',
                                             reason='built_in', detail='Native CPU paths are built in.'))
        self.assertEqual(backends['cuda']['status'], 'unverified')
        absent_reason = ('device_unavailable' if EMBEDDED else
                         'backend_unavailable' if sys.platform.startswith('linux') else 'platform_unsupported')
        for key in ('vulkan-raster', 'vulkan-raster-software', 'vulkan-compute', 'vulkan-compute-software'):
            self.assertEqual((backends[key]['status'], backends[key]['reason']),
                             ('unsupported', absent_reason), key)
        for key in ('vulkan-raster', 'vulkan-raster-software'):
            for route in ('color-video', *NEW_VULKAN_MODES):
                mode = modes[route, key]
                self.assertEqual((mode['status'], mode['reason']), ('unsupported', absent_reason), mode)
        for key in ('clay-still', 'color-still', 'beauty-still', 'linear-depth', 'camera-normals',
                    'object-ids', 'finals-sequence'):
            self.assertEqual((modes[key, 'cpu']['status'], modes[key, 'cpu']['reason']),
                             ('ready', 'built_in'), key)
        for key in ('clay-video', 'color-video', 'layout-video'):
            self.assertEqual((modes[key, 'cpu']['status'], modes[key, 'cpu']['reason']),
                             ('unsupported', 'ffmpeg_not_found'), key)
        report = self.run_cli(binary=isolated)
        self.assertEqual(report.stderr, '')
        self.assertIn('stage preflight', report.stdout)
        self.assertIn('ffmpeg_not_found', report.stdout)
        self.assertIn('linear-depth', report.stdout)
        self.assertIn('stage video --color --backend vulkan-software', report.stdout)
        for suffix in ('', '-software'):
            for name in NEW_VULKAN_MODES:
                row = modes[name, 'vulkan-raster' + suffix]
                self.assertIn(f"{name} [{row['backend']}; {', '.join(row['inputs'])} → {row['output']}]: "
                              f"{row['status']} ({row['reason']}) — {row['route']}", report.stdout)

    def test_usage_does_not_emit_report(self):
        p = self.run_cli('--json', '--json', code=2)
        self.assertEqual(p.stdout, '')
        self.assertEqual(p.stderr, 'usage: bloodforge capabilities [--json]\n')

    def test_ffmpeg_that_exits_without_encoding_is_not_ready(self):
        shim = self.root / 'ffmpeg'
        shim.write_text('#!/bin/sh\nexit 0\n')
        shim.chmod(0o755)
        self.env['PATH'] = str(self.root)
        _, modes, encoder = self.report()
        self.assertEqual((encoder['status'], encoder['reason']), ('unsupported', 'ffmpeg_encode_failed'))
        self.assertEqual(modes['color-still', 'cpu']['status'], 'ready')
        self.assertEqual(modes['color-video', 'cpu']['reason'], 'ffmpeg_encode_failed')

    def test_ffmpeg_marker_only_mp4_is_not_ready(self):
        def box(tag, payload):
            return struct.pack('>I4s', 8 + len(payload), tag) + payload

        fake = box(b'ftyp', b'') + box(b'moov', b'avcC') + box(b'mdat', b'x')
        (self.root / 'invalid.mp4').write_bytes(fake)
        ffmpeg = shutil.which('ffmpeg')
        shim = self.root / 'ffmpeg'
        shim.write_text(f'#!{sys.executable}\nimport os, sys\nfrom pathlib import Path\n'
                        f'ffmpeg = {ffmpeg!r}\n'
                        'if ffmpeg is not None and "libx264" not in sys.argv[1:]:\n'
                        '    os.execv(ffmpeg, [ffmpeg, *sys.argv[1:]])\n'
                        'sys.stdout.buffer.write(Path("invalid.mp4").read_bytes())\n')
        shim.chmod(0o755)
        self.env['PATH'] = str(self.root)
        _, modes, encoder = self.report()
        self.assertEqual((encoder['status'], encoder['reason']), ('unsupported', 'ffmpeg_encode_failed'))
        self.assertEqual(modes['color-video', 'cpu']['reason'], 'ffmpeg_encode_failed')

    @unittest.skipUnless(os.supports_bytes_environ and shutil.which('ffmpeg'), 'requires POSIX and FFmpeg')
    def test_ffreport_removal_preserves_raw_ffmpeg_environment(self):
        ffmpeg = shutil.which('ffmpeg')
        shim = self.root / 'ffmpeg'
        shim.write_text(f'#!{sys.executable}\nimport os, sys\n'
                        'assert os.environb[b"PROBE_\\xff"] == b"\\xfe=\\xff"\n'
                        'assert b"FFREPORT" not in os.environb\n'
                        f'os.execv({ffmpeg!r}, [{ffmpeg!r}, *sys.argv[1:]])\n')
        shim.chmod(0o755)
        self.env['PATH'] = str(self.root)
        self.env[b'PROBE_\xff'] = b'\xfe=\xff'
        self.assertEqual(self.report()[2]['reason'], 'encode_verified')
        self.env['FFREPORT'] = 'file=must-not-write.log:level=32'
        self.assertEqual(self.report()[2]['reason'], 'encode_verified')

    @unittest.skipUnless(shutil.which('ffmpeg'), 'requires ffmpeg with libx264')
    def test_real_ffmpeg_gates_only_video(self):
        (self.root / 'ffmpeg').symlink_to(shutil.which('ffmpeg'))
        self.env['PATH'] = str(self.root)
        # FFREPORT normally writes a logfile even when the MP4 goes to a pipe.
        self.env['FFREPORT'] = 'file=must-not-write.log:level=32'
        sentinel = self.root / 'must-not-write.log'
        sentinel.write_bytes(b'untouched\n')
        before = sentinel.stat()
        _, modes, encoder = self.report()
        after = sentinel.stat()
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
        self.assertEqual(sentinel.read_bytes(), b'untouched\n')
        self.assertEqual((encoder['status'], encoder['reason']), ('ready', 'encode_verified'), encoder)
        self.assertEqual(modes['color-video', 'cpu']['status'], 'ready')
        self.assertEqual(modes['linear-depth', 'cpu']['reason'], 'built_in')

    @unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('ffmpeg'),
                         'requires Linux child subreaping and FFmpeg/libx264')
    def test_ffmpeg_reaps_same_group_helpers(self):
        ffmpeg = shutil.which('ffmpeg')
        shim = self.root / 'ffmpeg'
        shim.write_text(f'#!{sys.executable}\n' + textwrap.dedent(f'''\
            import os, socket, sys

            with socket.socket(fileno=int(os.environ['HELPER_CHANNEL'])) as control:
                phase = 'encode' if 'libx264' in sys.argv[1:] else 'decode'
                if phase == os.environ['HELPER_PHASE']:
                    outcome = os.environ['HELPER_OUTCOME']
                    assert os.getpid() == os.getpgrp(), 'FFmpeg must lead its own group'
                    ready_read, ready_write = os.pipe()
                    if os.fork() == 0:
                        os.close(ready_read)
                        if outcome != 'timeout':
                            for fd in (0, 1, 2):
                                os.close(fd)
                        control.sendall(str(os.getpid()).encode())
                        os.write(ready_write, b'1')
                        os.close(ready_write)
                        # The test owns the only peer; EOF is the fallback cleanup.
                        control.recv(1)
                        os._exit(0)
                    os.close(ready_write)
                    assert os.read(ready_read, 1) == b'1'
                    os.close(ready_read)
                    if outcome != 'success':
                        sys.exit(9)
            os.execv({ffmpeg!r}, [{ffmpeg!r}, *sys.argv[1:]])
            '''))
        shim.chmod(0o700)
        env = dict(self.env, PATH=str(self.root), __EGL_VENDOR_LIBRARY_FILENAMES='/nonexistent')
        with self.adopt_ffmpeg_children():
            for phase, outcome, reason in (
                ('encode', 'success', 'encode_verified'),
                ('encode', 'nonzero', 'ffmpeg_encode_failed'),
                ('decode', 'success', 'encode_verified'),
                ('decode', 'nonzero', 'ffmpeg_encode_failed'),
                ('decode', 'timeout', 'ffmpeg_timed_out'),
            ):
                with self.subTest(phase=phase, outcome=outcome):
                    self.assert_ffmpeg_helper_reaped(env, phase, outcome, reason)

    @contextmanager
    def adopt_ffmpeg_children(self):
        # Take ownership before reaping. Never signal a PID learned from a shim.
        libc = ctypes.CDLL(None, use_errno=True)
        old = ctypes.c_int()
        self.assertEqual(libc.prctl(37, ctypes.byref(old), 0, 0, 0), 0)  # PR_GET_CHILD_SUBREAPER
        self.assertEqual(libc.prctl(36, 1, 0, 0, 0), 0)  # PR_SET_CHILD_SUBREAPER
        try:
            yield
        finally:
            self.assertEqual(libc.prctl(36, old.value, 0, 0, 0), 0)

    @staticmethod
    def ffmpeg_child_exit(child, kind=None):
        if kind is None:
            kind = os.P_PID
        # An owned child may finish dying just after the renderer exits.
        deadline = time.monotonic() + 1
        while True:
            state = os.waitid(kind, child, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if state is not None or time.monotonic() >= deadline:
                return state
            time.sleep(.01)

    def assert_ffmpeg_helper_reaped(self, env, phase, outcome, reason):
        control, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
        with control, peer:
            before = sorted(self.root.rglob('*'))
            try:
                p = subprocess.run([BIN, 'capabilities', '--json'], cwd=self.root, text=True,
                                   env=dict(env, HELPER_CHANNEL=str(peer.fileno()),
                                            HELPER_PHASE=phase, HELPER_OUTCOME=outcome),
                                   pass_fds=(peer.fileno(),), capture_output=True, timeout=15)
            finally:
                peer.close()
                control.settimeout(1)
                marker = control.recv(32)
                if marker:
                    pid = int(marker)
                    try:
                        state = self.ffmpeg_child_exit(pid)
                    finally:
                        control.close()  # also frees a leaked helper on RED
                        os.waitpid(pid, 0)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stderr, '')
            self.assertEqual(json.loads(p.stdout)['encoder']['reason'], reason)
            self.assertEqual(sorted(self.root.rglob('*')), before, 'probe wrote files')
            self.assertTrue(marker, 'FFmpeg shim never started the helper')
            self.assertIsNotNone(state, 'same-group helper survived capability report')
            self.assertEqual((state.si_code, state.si_status), (os.CLD_KILLED, signal.SIGKILL))

    @unittest.skipUnless(sys.platform.startswith('linux') and hasattr(os, 'pidfd_open')
                         and hasattr(os, 'P_PIDFD') and shutil.which('ffmpeg'),
                         'requires Linux pidfd/subreaping and FFmpeg/libx264')
    def test_ffmpeg_cancellation_cleans_up_owned_group(self):
        ffmpeg = shutil.which('ffmpeg')
        shim = self.root / 'ffmpeg'
        shim.write_text(f'#!{sys.executable}\n' + textwrap.dedent(f'''\
            import os, socket, sys

            with socket.socket(fileno=int(os.environ['HELPER_CHANNEL'])) as control:
                phase = 'encode' if 'libx264' in sys.argv[1:] else 'decode'
                if phase == os.environ['HELPER_PHASE']:
                    leader = os.getpid()
                    assert leader == os.getpgrp()
                    helper = os.fork()
                    if helper == 0:
                        assert os.getpgrp() == leader
                        control.recv(1)  # EOF releases the fixture on RED or test error.
                        os._exit(0)
                    control.sendall(f'{{leader}} {{helper}}'.encode())
                    os.waitpid(helper, 0)
                    sys.exit(9)
            os.execv({ffmpeg!r}, [{ffmpeg!r}, *sys.argv[1:]])
            '''))
        shim.chmod(0o700)
        with self.adopt_ffmpeg_children():
            for phase in ('encode', 'decode'):
                for signum in (signal.SIGINT, signal.SIGTERM):
                    with self.subTest(phase=phase, signal=signum.name):
                        self.assert_ffmpeg_group_cancelled(phase, signum)

    def assert_ffmpeg_group_cancelled(self, phase, signum):
        control, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
        with control, peer, ExitStack() as handles:
            before = sorted(self.root.rglob('*'))
            env = dict(self.env, PATH=str(self.root), __EGL_VENDOR_LIBRARY_FILENAMES='/nonexistent',
                       HELPER_CHANNEL=str(peer.fileno()), HELPER_PHASE=phase)
            p = subprocess.Popen([BIN, 'capabilities', '--json'], cwd=self.root, env=env,
                                 pass_fds=(peer.fileno(),), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            peer.close()
            owned = []
            try:
                control.settimeout(5)
                leader, helper = map(int, control.recv(64).split())
                self.assertEqual(os.getpgid(helper), leader)
                self.assertIsNone(p.poll(), 'renderer exited before cancellation')
                for pid in (leader, helper):
                    fd = os.pidfd_open(pid)
                    handles.callback(os.close, fd)
                    owned.append(fd)
                leader_fd, helper_fd = owned
                p.send_signal(signum)  # The only PID signaled by the test is its own Popen child.
                out, err = p.communicate(timeout=5)
                # BloodForge reaps its own leader. The pidfd still identifies
                # that exact process even after waitid would return ECHILD.
                leader_exit = select.poll()
                leader_exit.register(leader_fd, select.POLLIN)
                leader_exited = bool(leader_exit.poll(1000))
                if leader_exited:
                    helper_state = self.ffmpeg_child_exit(helper_fd, os.P_PIDFD)
            finally:
                control.close()
                if p.poll() is None:
                    p.kill()
                p.communicate(timeout=5)
                for fd in owned:
                    try:
                        os.waitid(os.P_PIDFD, fd, os.WEXITED)
                    except ChildProcessError:
                        pass  # Already reaped by the renderer, or leader on RED.
            self.assertEqual(p.returncode, -signum, err)
            self.assertEqual(out, b'')
            self.assertEqual(sorted(self.root.rglob('*')), before, 'cancelled probe wrote files')
            self.assertTrue(leader_exited, 'FFmpeg group leader survived cancellation')
            self.assertIsNotNone(helper_state, 'FFmpeg helper survived cancellation')
            self.assertEqual((helper_state.si_code, helper_state.si_status), (os.CLD_KILLED, signal.SIGKILL))

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD'), 'requires Vulkan-enabled build and a named Mesa ICD')
    def test_installed_vulkan_backends_without_an_icd(self):
        backends, modes, _ = self.report()
        for lane in ('vulkan-raster', 'vulkan-raster-software', 'vulkan-compute', 'vulkan-compute-software'):
            self.assertEqual((backends[lane]['status'], backends[lane]['reason']),
                             ('unsupported', 'device_unavailable'), backends[lane])
        self.assertEqual(modes['clay-video', 'vulkan-raster']['reason'], 'device_unavailable')
        for key in ('vulkan-raster', 'vulkan-raster-software'):
            self.assertEqual(modes['color-video', key]['reason'], 'device_unavailable')
        self.assertEqual(modes['clay-still', 'cpu']['reason'], 'built_in')

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD'), 'requires Vulkan-enabled build and a named Mesa ICD')
    def test_cpu_icd_verifies_software_and_refuses_hardware(self):
        icd = os.environ['BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD']
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)
        backends, modes, _ = self.report()
        for lane in ('vulkan-raster', 'vulkan-compute'):
            self.assertEqual(backends[lane]['kind'], 'hardware')
            self.assertEqual((backends[lane]['status'], backends[lane]['reason']),
                             ('unsupported', 'device_unavailable'), backends[lane])
            software = backends[lane + '-software']
            self.assertEqual((software['kind'], software['status']), ('software', 'ready'), software)
            self.assertIn('llvmpipe', software['detail'].lower())
        self.assertEqual(modes['clay-still', 'vulkan-raster-software']['status'], 'ready')
        self.assertEqual(modes['color-still', 'vulkan-raster-software']['status'], 'ready')
        self.assertEqual(modes['clay-video', 'vulkan-raster-software']['reason'], 'ffmpeg_not_found')
        self.assertEqual(modes['color-video', 'vulkan-raster-software']['reason'], 'ffmpeg_not_found')
        self.assertEqual(modes['color-video', 'vulkan-raster']['reason'], 'device_unavailable')
        self.assertEqual(modes['finals-frame', 'vulkan-compute-software']['status'], 'ready')
        for route in NEW_VULKAN_MODES:
            self.assertEqual(modes[route, 'vulkan-raster']['reason'], 'device_unavailable')
        self.assertEqual(modes['layout-video', 'vulkan-raster-software']['reason'], 'ffmpeg_not_found')
        for route in ('linear-depth', 'object-ids'):
            mode = modes[route, 'vulkan-raster-software']
            self.assertEqual((mode['status'], mode['reason']), ('ready', 'probe_verified'), mode)
            self.assertIn('llvmpipe', mode['detail'].lower())

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD') and shutil.which('ffmpeg'),
                         'requires a named Mesa ICD and FFmpeg/libx264')
    def test_software_color_and_layout_require_session_readback_and_ffmpeg(self):
        icd = os.environ['BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD']
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd, PATH=str(self.root))
        encoder_path = self.root / 'ffmpeg'
        encoder_path.symlink_to(shutil.which('ffmpeg'))
        _, modes, encoder = self.report()
        self.assertEqual(encoder['reason'], 'encode_verified')
        for route in ('color-video', 'layout-video'):
            mode = modes[route, 'vulkan-raster-software']
            self.assertEqual((mode['status'], mode['reason']), ('ready', 'encode_verified'), mode)
            self.assertIn('llvmpipe', mode['detail'].lower())
        self.assertEqual(modes['color-video', 'vulkan-raster']['reason'], 'device_unavailable')

        encoder_path.unlink()
        encoder_path.write_text('#!/bin/sh\nexit 0\n')
        encoder_path.chmod(0o700)
        _, failed_modes, encoder = self.report()
        self.assertEqual(encoder['reason'], 'ffmpeg_encode_failed')
        for route in ('color-video', 'layout-video'):
            self.assertEqual(failed_modes[route, 'vulkan-raster-software']['reason'], 'ffmpeg_encode_failed')
        for key, mode in modes.items():
            if mode['output'] != 'mp4':
                self.assertEqual(failed_modes[key], mode)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD') and
                         os.getenv('BLOODFORGE_TEST_VULKAN_COLOR_PRIOR') and shutil.which('ffmpeg'),
                         'requires a named Mesa ICD, a pre-Color-video module and FFmpeg/libx264')
    @unittest.skipIf(EMBEDDED, 'legacy adjacent module ABI')
    def test_older_module_can_draw_clay_video_and_color_still_but_not_color_video(self):
        icd = os.environ['BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD']
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd, PATH=str(self.root))
        prior = Path(os.environ['BLOODFORGE_TEST_VULKAN_COLOR_PRIOR']).resolve(strict=True)
        isolated = self.root / 'bloodforge'
        shutil.copy2(BIN, isolated)
        old_module = prior.with_name('bloodforge-vulkan-v1.so')
        shutil.copy2(old_module, self.root / old_module.name)
        (self.root / 'ffmpeg').symlink_to(shutil.which('ffmpeg'))
        _, modes, encoder = self.report(isolated)
        self.assertEqual(encoder['reason'], 'encode_verified')
        for route in ('clay-video', 'color-still'):
            self.assertEqual(modes[route, 'vulkan-raster-software']['status'], 'ready')
        mode = modes['color-video', 'vulkan-raster-software']
        self.assertEqual((mode['status'], mode['reason']), ('unsupported', 'backend_unavailable'), mode)
        self.assertIn('Color video session ABI', mode['detail'])

    @unittest.skipUnless(sys.platform.startswith('linux') and os.getenv('BLOODFORGE_TEST_CAPABILITIES_EGL'),
                         'opt in on a Mesa software-only EGL host')
    def test_real_software_egl_context_is_not_hardware(self):
        self.env['LIBGL_ALWAYS_SOFTWARE'] = '1'
        backends, modes, _ = self.report()
        self.assertEqual((backends['egl']['status'], backends['egl']['reason']),
                         ('unsupported', 'device_unavailable'), backends['egl'])
        software = backends['egl-software']
        self.assertEqual((software['status'], software['reason']), ('ready', 'probe_verified'), software)
        self.assertIn('llvmpipe', software['detail'].lower())
        self.assertEqual(modes['lit-color-video', 'egl-software']['reason'], 'ffmpeg_not_found')

    @unittest.skipUnless(sys.platform.startswith('linux'), 'requires Linux EGL')
    def test_incompatible_egl_loader_is_backend_unavailable(self):
        # A loadable soname with no EGL symbols stops before device discovery.
        cc = shlex.split(os.environ.get('CC', 'cc'))
        if not shutil.which(cc[0]):
            self.skipTest('requires a C compiler for the incomplete EGL loader')
        subprocess.run([*cc, '-shared', '-fPIC', '-x', 'c', '-', '-o', self.root / 'libEGL.so.1'],
                       input='int no_egl_api;\n', text=True, check=True)
        self.env['LD_LIBRARY_PATH'] = str(self.root)
        backends, modes, _ = self.report()
        for lane in ('egl', 'egl-software'):
            self.assertEqual((backends[lane]['status'], backends[lane]['reason']),
                             ('unsupported', 'backend_unavailable'), backends[lane])
            self.assertEqual(modes['lit-color-video', lane]['reason'], 'backend_unavailable')
        self.assertEqual(modes['clay-still', 'cpu']['reason'], 'built_in')
