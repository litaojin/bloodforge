"""Package gate preflight and interruption cleanup controls."""
import argparse
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest import mock


SCRIPT = Path(__file__).with_name('verify-candidate-shot.py')
LINUX = {'x86_64': ('linux-x86_64', 183), 'aarch64': ('linux-arm64', 62)}


@unittest.skipUnless(platform.system() == 'Linux' and platform.machine() in LINUX,
                     'Linux archive refusal controls')
class ArchiveGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.archive = Path(tmp.name) / 'candidate.tar.gz'
        self.target, foreign = LINUX[platform.machine()]
        header = bytearray(64)
        header[:7] = b'\x7fELF\x02\x01\x01'
        header[18:20] = foreign.to_bytes(2, 'little')
        with tarfile.open(self.archive, 'w:gz') as package:
            entry = tarfile.TarInfo('bloodforge')
            entry.mode, entry.size = 0o755, len(header)
            package.addfile(entry, io.BytesIO(header))
        self.sha = hashlib.sha256(self.archive.read_bytes()).hexdigest()

    def check_gate(self, code, message, target=None):
        result = subprocess.run([sys.executable, SCRIPT, '--target', target or self.target,
                                 '--archive', self.archive, '--sha256', self.sha],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertIn(message, result.stdout + result.stderr)
        self.assertNotIn('PASS', result.stdout)

    def test_absent_archive_is_not_run(self):
        self.archive.unlink()
        self.check_gate(2, 'NOT RUN: archive unavailable')

    def test_wrong_digest_fails_before_runtime_setup(self):
        self.sha = '0' * 64
        self.check_gate(1, 'FAIL: archive SHA-256 mismatch')

    def test_matching_digest_does_not_authorize_foreign_elf(self):
        self.check_gate(1, 'FAIL: archive architecture mismatch')

    def test_non_native_target_is_not_run(self):
        self.check_gate(2, 'NOT RUN: native host required', 'macos-arm64')


class InterruptionCleanup(unittest.TestCase):
    def test_rejected_pidfd_is_closed_without_signalling_it(self):
        spec = importlib.util.spec_from_file_location('verify_candidate_shot', SCRIPT)
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        job = Path('/home/mock-package-job')
        product = job / 'bloodforge'
        for error in (None, FileNotFoundError('exe disappeared')):
            with self.subTest(identity_error=error):
                # All process handles, signals and /proc checks in this test are mocked.
                supervisor = mock.Mock(**{'poll.return_value': None})
                info = mock.Mock(wraps=io.StringIO('{"child-pid": 12345}'),
                                 **{'fileno.return_value': 8})
                fake_os = mock.Mock(environ=os.environ, pidfd_open=mock.Mock(return_value=9))
                fake_signal = mock.Mock(SIGSTOP=signal.SIGSTOP, SIGKILL=signal.SIGKILL)
                supervisor.kill.side_effect = lambda: fake_os.close.assert_called_once_with(9)

                def exercise_interruption(suite):
                    shot, = suite
                    shot.cwd, shot.sandbox = job, ['bwrap']
                    try:
                        child = shot.start_cli([product])
                        expected = FileNotFoundError if error else AssertionError
                        with self.assertRaisesRegex(expected, str(error) if error else 'not the unpacked renderer'):
                            try:
                                shot.stop_cli(child, 0)
                            finally:
                                shot.kill_cli(child)
                    finally:
                        shot.doCleanups()
                    result = unittest.TestResult()
                    result.testsRun = 1
                    return result

                with (mock.patch.object(gate, 'os', fake_os),
                      mock.patch.object(gate, 'signal', fake_signal),
                      mock.patch.object(gate.tempfile, 'TemporaryFile', return_value=info),
                      mock.patch.object(gate.sp, 'Popen', return_value=supervisor),
                      mock.patch.object(Path, 'samefile', autospec=True, return_value=False, side_effect=error) as samefile,
                      mock.patch.object(unittest.TextTestRunner, 'run', side_effect=exercise_interruption),
                      mock.patch.dict(os.environ), mock.patch.dict(sys.modules), mock.patch.object(sys, 'path', sys.path[:])):
                    gate.run_shot(argparse.Namespace(blender='unused'), job, product, job / 'ffmpeg', ['bwrap'])

                samefile.assert_called_once_with(Path('/proc/12345/exe'), product)
                fake_os.pidfd_open.assert_called_once_with(12345)
                fake_signal.pidfd_send_signal.assert_not_called()
                fake_os.close.assert_called_once_with(9)
                supervisor.kill.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
