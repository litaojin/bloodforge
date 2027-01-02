"""Run the packaged Vulkan CLI with no BloodForge files beside it."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import uuid

from test_blend_finals import read_exr
from test_blender45_inspect import BIN
from test_fixed_clay import BACKGROUND, ORACLE, SOURCE, decode
from test_preview import png_rgb
import test_project_finals

NATIVE_TESTS = Path(__file__).resolve().parent
ICD = os.environ.get('BLOODFORGE_TEST_VULKAN_SINGLE_ICD')


EMBEDDED = os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT') == 'embedded'
MISSING_BACKEND = 'vkCreateInstance' if EMBEDDED else 'optional Vulkan module unavailable'


def wait_shim_flags(test):
    if not EMBEDDED:
        return [], {}
    loader = os.getenv('BLOODFORGE_TEST_REAL_VULKAN_LOADER')
    if not loader:
        test.skipTest('set BLOODFORGE_TEST_REAL_VULKAN_LOADER to an absolute system loader')
    return ['-DBF_TEST_EMBEDDED=1', '-Wl,-soname,libvulkan.so.1'], {'BF_TEST_REAL_VULKAN_LOADER': loader}


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('bash'), 'requires Linux and Bash')
class VulkanGateICD(unittest.TestCase):
    def test_software_icd_selection(self):
        self.check_icd_and_preflight('bwrap')

    def test_docker_preflight_does_not_require_bubblewrap(self):
        self.check_icd_and_preflight('docker')

    def check_icd_and_preflight(self, backend):
        gate = NATIVE_TESTS.parents[1] / 'tools' / 'check_vulkan.sh'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tools = root / 'tools'
            tools.mkdir()
            manifests = root / 'share' / 'vulkan' / 'icd.d'
            manifests.mkdir(parents=True)
            noble, jammy, hardware = [manifests / name for name in (
                'lvp_icd.json', 'lvp_icd.x86_64.json', 'radeon_icd.x86_64.json')]
            override = root / 'custom software.json'
            for path in (noble, jammy, hardware, override):
                path.write_text('{}\n')  # Selection only; the real gate exercises the ICD.
            for cmd, body in {
                'dpkg-query': 'test "$*" = "-L mesa-vulkan-drivers:amd64" || exit 97\nprintf "%s\\n" "$TEST_PACKAGE_FILES"',
                'blood': 'echo "blood 0.0.26"',
                'clang': 'echo "test compiler"',
                'ffmpeg': 'exit 97', 'ffprobe': 'exit 97', 'readelf': 'exit 97', 'strace': 'exit 97', 'ldd': 'exit 97',
                # Stop before building at the selected backend; the other one
                # is deliberately unusable (as on the hosted runner for bwrap).
                'bwrap': 'test "$NO_LOADER_TEST_BACKEND" = bwrap || exit 1\n'
                         'test "$*" = "--unshare-all --ro-bind / / /bin/true" || exit 1\nexit 73',
                'docker': 'test "$NO_LOADER_TEST_BACKEND" = docker || exit 1\n'
                          'test "$*" = "version --format {{.Server.Version}}" || exit 1\nexit 73',
            }.items():
                exe = tools / cmd
                exe.write_text(f'#!/bin/sh\n{body}\n')
                exe.chmod(0o700)
            for i, (listing, custom, selected) in enumerate((
                ([hardware, noble], None, noble),
                ([hardware, jammy], None, jammy),
                ([hardware], None, None),
                ([noble, jammy], None, None),
                ([hardware], override, override),
                ([noble], 'relative.json', None),
                ([noble], '', None),
                ([noble], f'{noble}:{hardware}', None),
                ([noble], root / 'missing.json', None),
            )):
                with self.subTest(listing=listing, override=custom):
                    env = {'PATH': f'{tools}:{os.defpath}', 'TEST_PACKAGE_FILES': '\n'.join(map(str, listing)),
                           'NO_LOADER_TEST_BACKEND': backend, 'BLOODFORGE_TEST_NO_LOADER_SANDBOX': backend,
                           'BLOODFORGE_TEST_REAL_VULKAN_LOADER': str(override),
                           'VK_DRIVER_FILES': str(hardware), 'VK_ICD_FILENAMES': str(hardware)}
                    if custom is not None:
                        env['BLOODFORGE_TEST_VULKAN_SINGLE_ICD'] = str(custom)
                    p = subprocess.run(['bash', gate, root / f'receipt-{i}'], env=env,
                                       capture_output=True, text=True, timeout=10)
                    self.assertEqual(p.returncode, 73 if selected else 1, p.stdout + p.stderr)
                    if selected:
                        self.assertIn(f'Software Vulkan ICD: {selected}\n', p.stdout)
                    else:
                        self.assertIn('Software Vulkan ICD:', p.stderr)


@unittest.skipUnless(ICD, 'opt in with BLOODFORGE_TEST_VULKAN_SINGLE_ICD')
class SingleVulkan(unittest.TestCase):
    def setUp(self):
        test_project_finals.ProjectFinals.setUp(self)
        product = self.root / 'product'
        product.mkdir()
        self.exe = product / 'bloodforge'
        shutil.copy2(BIN, self.exe)
        self.env = {'PATH': '/nonexistent', 'VK_ICD_FILENAMES': ICD, 'VK_DRIVER_FILES': ICD,
                    'MESA_SHADER_CACHE_DISABLE': 'true'}

    def run_cli(self, *args, env=None, prefix=(), code=0):
        try:
            p = subprocess.run([*prefix, self.exe, *args], cwd=self.root,
                               env=self.env if env is None else env, capture_output=True,
                               text=True, timeout=30)
        except subprocess.TimeoutExpired as exc:
            self.fail(f'expected bounded CLI exit: {exc}\nstderr: {exc.stderr!r}')
        self.assertEqual(p.returncode, code, p.stderr)
        if code:
            self.assertEqual(p.stdout, '')
        self.assertEqual(list(self.exe.parent.iterdir()), [self.exe])
        return p

    def snapshot(self, out, *flags):
        oracle = json.loads(ORACLE.read_text())
        return ('stage', 'snapshot', SOURCE, '--clay', '--fixed-camera', oracle['camera'],
                '-o', out, *flags)

    def test_real_clay_draw_from_single_executable(self):
        p = self.run_cli(*self.snapshot('clay.png', '--backend', 'vulkan-software'))
        self.assertIn('llvmpipe', p.stderr)
        oracle = json.loads(ORACLE.read_text())
        w, h, rgb = png_rgb(self.root / 'clay.png')
        self.assertEqual((w, h), (oracle['width'], oracle['height']))
        pixels = [rgb[i:i+3] for i in range(0, len(rgb), 3)]
        self.assertLessEqual(sum((p != BACKGROUND) != bool(ref)
                                 for p, ref in zip(pixels, decode(oracle['mask']), strict=True)), 4)
        self.assertEqual([p[0] for p, s in zip(pixels, decode(oracle['overlap_shades']), strict=True) if s],
                         [s for s in decode(oracle['overlap_shades']) if s])

    def test_cpu_default_has_no_vulkan_load_or_link(self):
        readelf, strace = shutil.which('readelf'), shutil.which('strace')
        if not (readelf and strace):
            self.skipTest('requires readelf and strace')
        dynamic = subprocess.check_output([readelf, '-d', self.exe], text=True)
        self.assertNotIn('vulkan', dynamic.lower())
        trace = self.root / 'cpu.trace'
        self.run_cli(*self.snapshot('cpu.png'), env={'PATH': '/nonexistent'},
                     prefix=(strace, '-f', '-e', 'trace=%process,%file', '-o', trace))
        self.assertNotIn('libvulkan', trace.read_text().lower())
        self.assertNotIn('icd.d', trace.read_text())
        self.assertTrue(png_rgb(self.root / 'cpu.png')[2])

    def test_compute_from_single_executable_and_resume(self):
        args = (*self.args[1:], '--end', '.125', '--backend', 'vulkan-software', '-o', self.out)
        p = self.run_cli(*args)
        self.assertIn('llvmpipe', p.stderr)
        self.assertRegex(p.stderr, r'completed compute/fence/readback tiles=[1-9]\d* samples=16384')
        exr = self.out / 'frame-000000.exr'
        self.assertEqual(read_exr(exr)[:2], (64, 64))
        checkpoint = self.out / 'job.txt'
        self.assertIn('renderer=vulkan-software-stage-embedded-1:', checkpoint.read_text())
        saved = exr.read_bytes()
        stat = checkpoint.stat()
        exr.unlink()
        self.run_cli(*args, '--resume')
        self.assertEqual(exr.read_bytes(), saved)
        rebuild = os.getenv('BLOODFORGE_TEST_VULKAN_SINGLE_REBUILD')
        if rebuild:
            exr.unlink()
            shutil.copy2(rebuild, self.exe)
            self.run_cli(*args, '--resume')
            self.assertEqual(exr.read_bytes(), saved)
        self.assertEqual((checkpoint.stat().st_ino, checkpoint.stat().st_mtime_ns), (stat.st_ino, stat.st_mtime_ns))

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_SINGLE_REBUILD'),
                         'requires a clean independent build of the same inputs')
    def test_independent_rebuild_has_identical_elf_bytes(self):
        def digest(path):
            return hashlib.sha256(Path(path).read_bytes()).hexdigest()
        self.assertEqual(digest(self.exe), digest(os.environ['BLOODFORGE_TEST_VULKAN_SINGLE_REBUILD']))
        self.assertNotIn(b'.vulkan-build-', self.exe.read_bytes())

    def test_resume_rejects_legacy_or_different_embedded_renderer(self):
        other = [(kind, os.getenv(f'BLOODFORGE_TEST_VULKAN_SINGLE_{kind}'))
                 for kind in ('LEGACY', 'RETILE', 'PREPARATION', 'TOOLCHAIN')]
        other = [(kind, binary) for kind, binary in other if binary]
        if not other:
            self.skipTest('requires a frozen legacy pair or a separately built changed executable')
        args = (*self.args[1:], '--end', '.125', '--backend', 'vulkan-software')
        for kind, binary in other:
            with self.subTest(kind=kind, binary=binary):
                out = self.root / f'other-{kind.lower()}'
                p = subprocess.run([binary, *args, '-o', out], cwd=self.root, env=self.env,
                                   capture_output=True, text=True, timeout=30)
                self.assertEqual(p.returncode, 0, p.stderr)
                exr = out / 'frame-000000.exr'
                pixels = read_exr(exr)[2]
                exr.unlink()  # The mismatch must prevent reusing this actual partial job.
                checkpoint = out / 'job.txt'
                before = checkpoint.stat(), checkpoint.read_bytes()
                p = self.run_cli(*args, '-o', out, '--resume', code=1)
                self.assertIn('job mismatch', p.stderr)
                self.assertFalse(exr.exists())
                self.assertEqual(checkpoint.read_bytes(), before[1])
                self.assertEqual((checkpoint.stat().st_ino, checkpoint.stat().st_mtime_ns),
                                 (before[0].st_ino, before[0].st_mtime_ns))
                self.run_cli(*args, '-o', self.out)
                for record in (before[1], (self.out / 'job.txt').read_bytes()):
                    self.assertRegex(record, rb'(?m)^renderer=vulkan-software-stage-[^\n]+$')
                renderer = rb'(?m)^renderer=(.*)$'
                self.assertNotEqual(re.search(renderer, before[1])[1],
                                    re.search(renderer, (self.out / 'job.txt').read_bytes())[1])
                current = read_exr(self.out / exr.name)[2]
                if kind == 'PREPARATION':
                    self.assertNotEqual(pixels, current)
                elif kind in ('LEGACY', 'RETILE'):
                    self.assertEqual(pixels, current)
                shutil.rmtree(self.out)

    def test_no_system_loader_in_minimal_runtime(self):
        backend = os.getenv('BLOODFORGE_TEST_NO_LOADER_SANDBOX', 'bwrap')
        self.assertIn(backend, ('bwrap', 'docker'))
        sandbox, ldd = shutil.which(backend), shutil.which('ldd')
        if not (sandbox and ldd):
            if EMBEDDED or backend == 'docker':
                self.fail(f'the required no-loader gate needs {backend} and ldd')
            self.skipTest('requires bwrap and ldd')
        uid, gid = os.getuid(), os.getgid()
        self.assertNotEqual(uid, 0, 'run this gate from an unprivileged user account')
        if backend == 'bwrap' and not EMBEDDED:
            namespace = subprocess.run([sandbox, '--unshare-all', '--ro-bind', '/', '/', '/bin/true'],
                                       capture_output=True, text=True, timeout=10)
            if namespace.returncode and any(reason in namespace.stderr for reason in
                    ('Operation not permitted', 'No permissions to create a new namespace', 'Permission denied')):
                self.skipTest(f'runner does not permit Bubblewrap namespaces: {namespace.stderr.strip()}')
            self.assertEqual(namespace.returncode, 0, namespace.stderr)
        sysroot = self.root / 'minimal'
        sysroot.mkdir()
        (sysroot / 'bin').mkdir()
        tools = {'sh': '/bin/sh'}
        if backend == 'docker':
            tools['env'] = '/usr/bin/env'
        for elf in (self.exe, *tools.values()):
            for path in re.findall(r'(/\S+) \(0x', subprocess.check_output([ldd, elf], text=True)):
                dst = sysroot / path.removeprefix('/')
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dst)
        for name, source in tools.items():
            shutil.copy2(source, sysroot / 'bin' / name)
        self.assertFalse(any(sysroot.rglob('*vulkan*')))
        for directory in ('dev', 'work'):
            (sysroot / directory).mkdir()
        wdir = self.root / 'sandbox-work'
        wdir.mkdir()
        outside = self.root / 'outside-sentinel'
        outside.touch()
        (sysroot / 'inside-sentinel').touch()
        probe = sysroot / 'root-write-probe'
        probe.touch()
        probe.chmod(0o666)  # Failure must come from the read-only mount, not the mode bits.
        control_script = ('test "$(pwd -P)" = /work && test "$PATH" = /nonexistent && '
                          'test -f /inside-sentinel && test ! -e "$1" && test ! -e /dev/dri && '
                          'test -x /bloodforge && test -r /scene.blend && '
                          'test -f /root-write-probe && ! ( : >> /root-write-probe ) 2>/dev/null')
        if backend == 'docker':
            # Import only our staged root; no registry image, build context, or
            # live host ELF/fixture binds. The sole host bind is the output dir.
            shutil.copy2(self.exe, sysroot / 'bloodforge')
            shutil.copy2(SOURCE, sysroot / 'scene.blend')
            with tempfile.TemporaryFile(dir=self.root) as root_tar:
                with tarfile.open(fileobj=root_tar, mode='w') as archive:
                    archive.add(sysroot, arcname='.')
                root_tar.seek(0)
                image = subprocess.check_output([sandbox, 'import', '-'], stdin=root_tar,
                                                text=True, timeout=60).strip()
            self.assertRegex(image, r'^sha256:[0-9a-f]{64}$')
            self.addCleanup(subprocess.run, [sandbox, 'image', 'rm', image],
                            check=True, capture_output=True, timeout=30)
            cmd = [sandbox, 'run', '--rm', '--pull=never', '--log-driver=none', '--network=none',
                   '--ipc=none', '--init=false', '--read-only', '--cap-drop=ALL',
                   '--security-opt=no-new-privileges', '--user', f'{uid}:{gid}',
                   '--mount', f'type=bind,src={wdir},dst=/work', '--workdir', '/work',
                   '--entrypoint', '/bin/env', image, '-i', 'PATH=/nonexistent']
            # Docker provides private proc/sys mounts; prove PID, UID and the
            # lack of non-loopback interfaces before running the product.
            control_script += (' && test "$$" = 1 && test -d /sys/class/net/lo && '
                               'for dev in /sys/class/net/*; do test "$dev" = /sys/class/net/lo || exit 1; done && '
                               'while read -r key real effective rest; do '
                               'if test "$key" = Uid:; then test "$real" = "$2" && test "$effective" = "$2"; exit; fi; '
                               'done < /proc/self/status && exit 1')
        else:
            for filename in ('bloodforge', 'scene.blend'):
                (sysroot / filename).touch()
            cmd = [sandbox, '--unshare-all', '--ro-bind', sysroot, '/', '--dev', '/dev',
                   '--bind', wdir, '/work', '--chdir', '/work', '--clearenv', '--setenv', 'PATH', '/nonexistent',
                   '--ro-bind', self.exe, '/bloodforge', '--ro-bind', SOURCE, '/scene.blend']
            control_script += ' && test ! -e /proc/self'

        def run(*args, timeout=30):
            name = f'bf-no-loader-{uuid.uuid4().hex}'
            argv = [*cmd, *args] if backend == 'bwrap' else [*cmd[:2], '--name', name, *cmd[2:], *args]
            try:
                return subprocess.run(argv, cwd=self.root, capture_output=True, text=True, timeout=timeout)
            except subprocess.TimeoutExpired:
                if backend == 'docker':
                    subprocess.run([sandbox, 'rm', '-f', name], capture_output=True, timeout=10)
                raise

        control = run('/bin/sh', '-ec', control_script, 'sh', outside, str(uid), timeout=10)
        self.assertEqual(control.returncode, 0, f'no-loader mount control failed: {control.stderr}')
        camera = json.loads(ORACLE.read_text())['camera']
        for name, flags, code in [('cpu.png', (), 0), ('no.png', ('--backend', 'vulkan-software'), 1)]:
            p = run('/bloodforge', 'stage', 'snapshot', '/scene.blend', '--clay', '--fixed-camera', camera,
                    '-o', name, *flags)
            self.assertEqual(p.returncode, code, p.stderr)
            if code:
                self.assertIn('system Vulkan loader libvulkan.so.1 unavailable', p.stderr)
                self.assertEqual(p.stdout, '')
        self.assertEqual(sorted(x.name for x in wdir.iterdir()), ['cpu.png'])
        self.assertTrue(png_rgb(wdir / 'cpu.png')[2])
        p = run('/bloodforge', 'capabilities', '--json')
        self.assertEqual(p.returncode, 0, p.stderr)
        backends = {row['id']: row for row in json.loads(p.stdout)['backends']}
        self.assertEqual(backends['cpu']['status'], 'ready')
        for key in ('vulkan-raster-software', 'vulkan-compute-software'):
            self.assertEqual(backends[key]['reason'], 'backend_unavailable')
            self.assertIn('libvulkan.so.1 unavailable', backends[key]['detail'])
        self.assertEqual(sorted(x.name for x in wdir.iterdir()), ['cpu.png'])

    def injected_loader(self):
        real = os.getenv('BLOODFORGE_TEST_REAL_VULKAN_LOADER')
        if not real:
            self.skipTest('set BLOODFORGE_TEST_REAL_VULKAN_LOADER to an absolute system loader')
        shim = self.root / 'libvulkan.so.1'
        subprocess.run([*shlex.split(os.getenv('CC', 'cc')), '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                        '-Wl,-soname,libvulkan.so.1',
                        '-DBF_TEST_EMBEDDED=1', *shlex.split(os.getenv('VULKAN_CPPFLAGS', '')),
                        NATIVE_TESTS / 'vulkan_wait_inject.c', '-ldl', '-o', shim], check=True)
        return {**self.env, 'LD_LIBRARY_PATH': str(self.root), 'LD_PRELOAD': str(shim),
                'BF_TEST_REAL_VULKAN_LOADER': real}

    @unittest.skipUnless(EMBEDDED, 'requires the embedded Vulkan dispatch')
    def test_capabilities_distinguish_missing_entry_points_from_failed_operations(self):
        base = self.injected_loader()
        snapshot = self.snapshot('no.png', '--backend', 'vulkan-software')
        finals = (*self.args[1:], '--end', '.125', '--backend', 'vulkan-software', '-o', self.out)
        for scope, symbol in [('global', 'vkCreateInstance'), ('instance', 'vkEnumeratePhysicalDevices'),
                              ('device', 'vkCreateFence'), ('operation', 'vkQueueSubmit')]:
            with self.subTest(scope=scope, symbol=symbol):
                failure = scope == 'operation'
                env = {**base, **({'BF_TEST_VULKAN_FAIL_SUBMIT': '1'} if failure else
                                 {'BF_TEST_VULKAN_MISSING_ENTRY': symbol})}
                diagnostic = symbol if failure else f'missing required entry point {symbol}'
                for args in (snapshot, finals):
                    self.assertIn(diagnostic, self.run_cli(*args, env=env, code=1).stderr)
                self.assertFalse((self.root / 'no.png').exists())
                self.assertFalse(list(self.out.glob('*.exr')))
                if self.out.exists():
                    shutil.rmtree(self.out)
                report = json.loads(self.run_cli('capabilities', '--json', env=env).stdout)
                backends = {row['id']: row for row in report['backends']}
                expected = ('unverified', 'probe_failed') if failure else ('unsupported', 'backend_unavailable')
                for lane in ('vulkan-raster-software', 'vulkan-compute-software'):
                    with self.subTest(lane=lane):
                        row = backends[lane]
                        self.assertEqual((row['status'], row['reason']), expected, row)
                        if not failure or lane == 'vulkan-raster-software':
                            self.assertIn(diagnostic, row['detail'])

    def test_pending_raster_and_finals_bypass_driver_destructors(self):
        env = {**self.injected_loader(), 'LD_DEBUG': 'files', 'BF_TEST_VULKAN_WAIT_MODE': 'unknown',
               'BF_TEST_VULKAN_WAIT_FIRST': '1'}
        shim = self.root / 'libvulkan.so.1'
        finals = (*self.args[1:], '--end', '.125', '--backend', 'vulkan-software', '-o', self.out)
        color = ('stage', 'snapshot', SOURCE.with_name('color.blend'), '--color',
                 '--backend', 'vulkan-software', '-o', 'no.png')
        for route, args in [('raster', self.snapshot('no.png', '--backend', 'vulkan-software')),
                            ('color', color),
                            ('finals', finals)]:
            with self.subTest(route=route):
                p = self.run_cli(*args, env=env, code=1)
                self.assertIn('wait inject: submit 1', p.stderr)
                if route == 'color':
                    self.assertIn('wait inject: descriptor sets bound', p.stderr)
                if route == 'finals':
                    self.assertRegex(p.stderr, r'wait inject: [1-9]\d* nonempty compute dispatches')
                self.assertIn('wait inject: recovery fence timeout 100000000 ns', p.stderr)
                self.assertRegex(p.stderr, r'wait inject: submit 1 .*\nwait inject: fence VK_NOT_READY before wait 1\nwait inject: wait 1 => -1')
                self.assertIn('wait inject: fence VK_NOT_READY before wait 2\nwait inject: wait 2 => -2', p.stderr)
                self.assertIn('wait inject: fence VK_NOT_READY at immediate exit', p.stderr)
                self.assertIn('wait inject: pending at process exit, module resident=1', p.stderr)
                self.assertIn('wait inject: immediate exit status=1', p.stderr)
                self.assertIn('quarantined until process exit', p.stderr)
                self.assertNotIn('wait inject: EARLY', p.stderr)
                self.assertNotIn('UNSAFE exit destructor', p.stderr)
                self.assertNotIn('calling fini:', p.stderr)
                self.assertNotIn(f'file={shim} [0];  destroying link map', p.stderr)
                self.assertFalse((self.root / 'no.png').exists())
                self.assertFalse(list(self.out.glob('*.exr')))
        self.run_cli(*finals, '--resume')
        self.assertEqual(read_exr(self.out / 'frame-000000.exr')[:2], (64, 64))

        ffmpeg = shutil.which('ffmpeg')
        if ffmpeg:
            tools = self.root / 'tools'
            tools.mkdir()
            (tools / 'ffmpeg').symlink_to(ffmpeg)
            before = set(self.root.iterdir())
            env = {k: v for k, v in env.items() if k not in ('LD_DEBUG', 'BF_TEST_VULKAN_WAIT_FIRST')}
            p = self.run_cli('stage', 'video', self.scene, '--shots', '--clay', '--timings',
                             '--time', '.25', '--end', '.625', '--width', '64', '--height', '64',
                             '--backend', 'vulkan-software', '-o', 'no.mp4',
                             env={**env, 'PATH': str(tools)}, code=1)
            self.assertRegex(p.stderr, r'wait inject: submit 2 \([1-9]')
            self.assertIn('wait inject: fence VK_NOT_READY before wait 1', p.stderr)
            self.assertIn('wait inject: fence VK_NOT_READY before wait 2', p.stderr)
            self.assertIn('wait inject: fence VK_NOT_READY at immediate exit', p.stderr)
            self.assertIn('quarantined until process exit', p.stderr)
            self.assertIn('encoder_write', p.stderr)
            self.assertNotIn('wait inject: EARLY', p.stderr)
            self.assertNotIn('UNSAFE exit destructor', p.stderr)
            self.assertEqual(set(self.root.iterdir()), before)

    def test_missing_icd_refuses_without_output(self):
        missing = str(self.root / 'missing-icd.json')
        env = {**self.env, 'VK_ICD_FILENAMES': missing, 'VK_DRIVER_FILES': missing}
        p = self.run_cli(*self.snapshot('no.png', '--backend', 'vulkan-software'), env=env, code=1)
        self.assertIn('vkCreateInstance', p.stderr)
        self.assertFalse((self.root / 'no.png').exists())
