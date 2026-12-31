#!/usr/bin/env python3
"""Run the public P0-02 whole-shot oracle against a checksummed native archive."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import signal
import subprocess as sp
import sys
import tarfile
import tempfile
import time
import unittest


TARGETS = {('Linux', 'x86_64'): 'linux-x86_64', ('Linux', 'aarch64'): 'linux-arm64',
           ('Darwin', 'arm64'): 'macos-arm64'}
LINUX = runpy.run_path(str(Path(__file__).with_name('verify-candidate-linux.py')))


class NotRun(Exception):
    pass


def require_file(path, label):
    if path is None or not path.is_file():
        raise NotRun(f'{label} unavailable: {path}')
    return path


def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def arch(stream, label, mac):
    if mac:
        if stream.read(8) == bytes.fromhex('cffaedfe0c000001'):
            return 'arm64'  # 64-bit little-endian Mach-O, CPU_TYPE_ARM64
        raise ValueError(f'{label}: expected a thin ARM64 Mach-O')
    try:
        return LINUX['elf_arch'](stream, label)
    except SystemExit as exc:
        raise ValueError(str(exc)) from exc


def unpack(args, dest, machine, mac):
    src = require_file(args.archive, 'archive')
    verified = dest.with_name('input.tar.gz')
    shutil.copyfile(src, verified)
    digest = sha(verified)
    if digest != args.sha256:
        raise ValueError(f'archive SHA-256 mismatch: expected {args.sha256}, got {digest}')
    with tarfile.open(verified, 'r:gz') as package:
        entries = package.getmembers()
        if len(entries) != 1:
            raise ValueError('archive must contain exactly one bloodforge executable')
        entry = entries[0]
        if (not entry.isreg() or (entry.name, entry.mode, entry.uid, entry.gid)
                != ('bloodforge', 0o755, 0, 0)):
            raise ValueError('unexpected archive payload or executable metadata')
        with package.extractfile(entry) as stream:
            try:
                actual = arch(stream, 'archive executable', mac)
            except ValueError as exc:
                raise ValueError(f'archive architecture mismatch: {exc}') from exc
            if actual != machine:
                raise ValueError(f'archive architecture mismatch: expected {machine}, got {actual}')
            stream.seek(0)
            with dest.open('xb') as output:
                shutil.copyfileobj(stream, output)
    dest.chmod(0o755)
    verified.unlink()
    print(f'archive {src.name} sha256={digest}; executable sha256={sha(dest)}; arch={machine}', flush=True)


def linux_root(root, machine):
    bwrap = shutil.which('bwrap')
    if root is None or not root.is_dir() or not bwrap:
        raise NotRun('fresh Ubuntu Base --root and Bubblewrap are required')
    if not hasattr(os, 'pidfd_open') or not hasattr(signal, 'pidfd_send_signal'):
        raise NotRun('Linux interruption requires Python pidfd support')
    LINUX['audit_root'](root)
    loader = {'x86_64': 'ld-linux-x86-64.so.2', 'aarch64': 'ld-linux-aarch64.so.1'}[machine]
    for name in ('usr/bin/sh', 'usr/bin/getconf', f'usr/lib/{machine}-linux-gnu/{loader}'):
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError(f'clean-root executable resolves outside root: {name}')
        with path.open('rb') as stream:
            if arch(stream, name, False) != machine:
                raise ValueError(f'clean-root architecture mismatch: {name}')
    if (root / 'nonexistent').exists() or (root / 'nonexistent').is_symlink():
        raise ValueError('clean root must not contain /nonexistent')
    base = [str(Path(bwrap).resolve()), '--unshare-all', '--as-pid-1', '--die-with-parent', '--clearenv',
            '--ro-bind', root, '/', '--dev', '/dev']
    probe = sp.run([*base, '--', '/usr/bin/getconf', 'GNU_LIBC_VERSION'],
                   capture_output=True, text=True, timeout=15)
    if probe.returncode:
        raise NotRun(f'clean Bubblewrap runtime unavailable: {probe.stderr.strip()}')
    print(f'runtime: Bubblewrap native, {probe.stdout.strip()}; '
          f'{(root / "usr/lib/os-release").read_text().split("PRETTY_NAME=")[1].splitlines()[0]}', flush=True)
    return base


def run_shot(args, job, product, encoder, base):
    # The reviewed oracle and its decoders stay in the developer process.
    scratch = next((p for p in map(Path, ('/tmp', '/var/tmp', '/home')) if job.is_relative_to(p)), None)
    if base and scratch is None:
        raise NotRun('on Linux place TMPDIR under /tmp, /var/tmp or /home')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core/tests'))
    os.environ.update(BLOODFORGE_CORE=str(product), BLENDER52_LTS=str(args.blender))
    import test_blender52_moving_finals as finals

    class PackagedShot(finals.Blender52MovingFinals):
        @classmethod
        def setUpClass(cls):
            super().setUpClass()
            cls.tools = encoder.parent

        def setUp(self):
            work = tempfile.TemporaryDirectory(dir=job, prefix='unrelated-')
            self.addCleanup(work.cleanup)
            self.cwd = Path(work.name).resolve()
            self.sandbox = []
            if base:
                self.killed_exit = 128 + signal.SIGKILL  # Bubblewrap forwards 128+signal.
                self.sandbox = [*base, '--tmpfs', scratch,
                                '--ro-bind', product, product, '--bind', self.cwd, self.cwd,
                                '--chdir', self.cwd]
                for name in ('finals-raw.blend', 'finals-zstd.blend'):
                    source = (self.folder / name).resolve()
                    self.sandbox += ['--ro-bind', source, source]
                probe = self.run_cli([
                    '/usr/bin/sh', '-c', 'test "$PWD" = "$1" && test -w "$1" && '
                    'test ! -w "${1%/*}" && test -r "$2" && test ! -w "$2" && '
                    'test ! -e "$3" && test ! -e "$4"',
                    'probe', self.cwd, source, Path(__file__).resolve(), encoder,
                ], timeout=15)
                self.assertEqual(probe.returncode, 0, f'clean runtime mount probe: {probe.stderr}')
                print('mounts: unrelated writable cwd, read-only parent and fixture, '
                      'checkout and unstaged encoder absent', flush=True)
            # Negative encoder control runs on the same saved shot without the encoder mount.
            missing = self.invoke_video(self.folder.resolve() / 'finals-raw.blend', 'color',
                                        self.cwd / 'missing.mp4', '--time', str(1/24), '--end', str(6/24))
            self.assertEqual((missing.returncode, missing.stdout), (1, ''), missing.stderr)
            self.assertIn('ffmpeg is required for MP4 encoding', missing.stderr)
            self.assertEqual(list(self.cwd.iterdir()), [], 'missing encoder left output or staging files')
            print('missing encoder: exit 1, empty stdout, no output or staging file', flush=True)
            ff = self.run_cli([encoder, '-hide_banner', '-encoders'], video=True, timeout=15)
            self.assertEqual(ff.returncode, 0, ff.stderr)
            self.assertTrue(any(line.split()[1:2] == ['libx264'] for line in ff.stdout.splitlines()),
                            'native runtime encoder is missing libx264')
            print('native runtime FFmpeg: libx264 available', flush=True)

        def runtime_command(self, command, video, info=None):
            if not base:
                return command
            options = [] if info is None else ['--info-fd', str(info.fileno())]
            if video:
                options += ['--ro-bind', encoder, encoder]
            path = str(encoder.parent) if video else '/nonexistent'
            return [*self.sandbox, *options, '--remount-ro', scratch,
                    '--setenv', 'PATH', path, '--', *command]

        def run_cli(self, command, *, video=False, timeout):
            return super().run_cli(self.runtime_command(command, video), video=video, timeout=timeout)

        def start_cli(self, command):
            if not base:
                return super().start_cli(command)
            self.info = tempfile.TemporaryFile(dir=job)
            self.addCleanup(self.info.close)
            self.pidfd = None
            return sp.Popen(self.runtime_command(command, False, self.info), env={}, cwd=self.cwd,
                            pass_fds=(self.info.fileno(),), stdout=sp.PIPE, stderr=sp.PIPE, text=True)

        def stop_cli(self, child, start):
            if not base:
                return super().stop_cli(child, start)
            self.info.seek(0)
            pid = json.load(self.info)['child-pid']
            proc = Path(f'/proc/{pid}')
            pidfd = os.pidfd_open(pid)
            try:
                self.assertTrue((proc / 'exe').samefile(product), 'Bubblewrap child is not the unpacked renderer')
            except BaseException:
                os.close(pidfd)
                raise
            self.addCleanup(os.close, pidfd)
            self.pidfd = pidfd
            signal.pidfd_send_signal(pidfd, signal.SIGSTOP)
            while not any(line.startswith('State:\tT') for line in (proc / 'status').read_text().splitlines()):
                self.assertIsNone(child.poll(), 'renderer exited before it could be stopped')
                self.assertLess(time.monotonic() - start, 60, 'renderer did not stop')
                time.sleep(.002)
            print(f'interruption: stopped unpacked renderer pid={pid}', flush=True)

        def kill_cli(self, child):
            if not base or self.pidfd is None:
                # On Linux this Popen is our supervisor, not the unverified PID from --info-fd.
                return super().kill_cli(child)
            try:
                signal.pidfd_send_signal(self.pidfd, signal.SIGKILL)
            except ProcessLookupError:
                pass  # The oracle still rejects any exit other than the expected signal exit.

    result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite([PackagedShot('test_whole_shot')]))
    if not result.wasSuccessful():
        raise ValueError('whole-shot oracle failed')
    if result.skipped or result.testsRun != 1:
        raise NotRun(f'whole-shot oracle did not run: {result.skipped}')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--target', required=True, choices=TARGETS.values())
    for name in ('archive', 'blender', 'encoder', 'root'):
        ap.add_argument('--' + name, type=lambda s: Path(s).resolve())
    ap.add_argument('--sha256', required=True, help='expected digest from the trusted package manifest')
    ap.add_argument('--encoder-sha256', help='expected digest of the separately verified native encoder')
    args = ap.parse_args()
    host = os.uname()
    mac = host.sysname == 'Darwin'
    try:
        if TARGETS.get((host.sysname, host.machine)) != args.target:
            raise NotRun(f'native host required for {args.target}; got {host.sysname} {host.machine}')
        with tempfile.TemporaryDirectory(prefix='bf-package-shot-') as tmp:
            job = Path(tmp).resolve()
            product = job / 'bloodforge'
            unpack(args, product, host.machine, mac)
            require_file(args.blender, 'developer Blender 5.2.6')
            source = require_file(args.encoder, 'native encoder')
            if not args.encoder_sha256:
                raise NotRun('native encoder SHA-256 required')
            if any(not shutil.which(tool) for tool in ('ffmpeg', 'ffprobe', 'zstd')):
                raise NotRun('developer ffmpeg, ffprobe and zstd are required')
            encoder = job / 'encoder/ffmpeg'
            encoder.parent.mkdir()
            shutil.copyfile(source, encoder)
            if sha(encoder) != args.encoder_sha256:
                raise ValueError('native encoder SHA-256 mismatch')
            encoder.chmod(0o755)
            with encoder.open('rb') as stream:
                if arch(stream, 'runtime encoder', mac) != host.machine:
                    raise ValueError('native encoder architecture mismatch')
            print(f'encoder sha256={args.encoder_sha256}', flush=True)
            if mac:
                sp.run(['/usr/bin/codesign', '--verify', '--strict', '--verbose', product], check=True)
                print(f'runtime: {os.uname().release} native macOS; architecture and strict signature '
                      'checked, cleared environment; no Seatbelt or filesystem isolation', flush=True)
                base = None
                if Path('/nonexistent').exists() or Path('/nonexistent').is_symlink():
                    raise ValueError('negative encoder PATH /nonexistent must not exist')
            else:
                base = linux_root(args.root, host.machine)
            run_shot(args, job, product, encoder, base)
        print(f'PASS: {args.target} native CPU whole-shot package gate')
        return 0
    except NotRun as exc:
        print(f'NOT RUN: {exc}', file=sys.stderr)
        return 2
    except (AssertionError, ImportError, OSError, ValueError, tarfile.TarError, sp.SubprocessError) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
