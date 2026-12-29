"""Verify the source launcher's native saved-frame beauty dispatch."""
import gzip
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
NATIVE = Path(os.environ.get('BLOODFORGE_CORE', ROOT / 'bin' / 'bloodforge')).resolve()
FIXTURE = ROOT / 'core' / 'tests' / 'fixtures' / 'beauty-point.blend'


class NativeBeautyLauncherTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        layout = self.base / 'source-tree'
        (layout / 'bin').mkdir(parents=True)
        (layout / 'bin' / 'bloodforge').symlink_to(NATIVE)
        self.launcher = layout / 'bloodforge'
        shutil.copy2(ROOT / 'bloodforge', self.launcher)
        tools = self.base / 'tools'
        tools.mkdir()
        (tools / 'dirname').symlink_to(shutil.which('dirname'))
        self.env = {'PATH': str(tools), 'LC_ALL': 'C'}
        self.source = self.base / 'file.BLEND'
        self.output = self.base / 'out.PNG'

    def run_beauty(self, *args, binary=None, compatibility=False):
        env = {**self.env, 'BLOODFORGE_LAUNCHER_BLEND_COMPAT': '1'} if compatibility else self.env
        return subprocess.run([binary or self.launcher, 'stage', 'beauty', self.source, *args],
                              cwd='/', env=env, capture_output=True, text=True, timeout=30)

    def test_saved_frame_without_virtualenv_matches_direct_native_png(self):
        shutil.copyfile(FIXTURE, self.source)
        settings = ('--width', '48', '--height', '32', '--spp', '2')
        expected = self.base / 'expected.png'
        direct = self.run_beauty(*settings, '-o', expected, binary=NATIVE)
        self.assertEqual(direct.returncode, 0, direct.stderr)
        launched = self.run_beauty(*settings, '-o', self.output)
        self.assertEqual(launched.returncode, 0, launched.stderr)
        self.assertEqual(launched.stdout, f'{self.output}\n')
        self.assertEqual(launched.stderr, direct.stderr)
        self.assertEqual(self.output.read_bytes(), expected.read_bytes())

    def add_legacy_reader(self, environment='.native-venv', *, positive_time_probe=False):
        reader = self.launcher.parent / environment / 'bin' / 'python'
        reader.parent.mkdir(parents=True)
        label = 'legacy' if environment == '.native-venv' else 'stage-legacy'
        probe = '[ "$2" != -c ] || exit 0\n' if positive_time_probe else ''
        reader.write_text(f'#!/bin/sh\nprintf "%s\\n" {label} >&2\n{probe}exit 23\n')
        reader.chmod(0o700)

    def use_real_legacy_reader(self):
        if not (ROOT / '.native-venv' / 'bin' / 'python').is_file():
            self.skipTest('requires make native-setup')
        self.env['HOME'] = str(self.base)
        for path in ('.native-venv', 'bloodforge.py', 'stage'):
            source = ROOT / path
            (self.launcher.parent / path).symlink_to(source, target_is_directory=source.is_dir())

    def assert_legacy_render(self, *args):
        run = self.run_beauty('--height=32', '--spp=1', *args, '-o', self.output)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('direct .blend import, compatibility report:', run.stderr)
        self.assertEqual(run.stdout, f'{self.output}\n')
        header = self.output.read_bytes()[:24]
        self.assertEqual(header[:8], b'\x89PNG\r\n\x1a\n')
        self.assertEqual(int.from_bytes(header[16:20], 'big'), 48)
        self.output.unlink()

    def test_legacy_beauty_without_native_binary(self):
        self.use_real_legacy_reader()
        (self.launcher.parent / 'bin' / 'bloodforge').unlink()
        shutil.copyfile(FIXTURE, self.source)
        self.assert_legacy_render('--time=0.5', '--width=48')
        raw = subprocess.check_output([ROOT / '.native-venv/bin/python', '-c',
                                       'import sys,zstandard; zstandard.ZstdDecompressor().copy_stream('
                                       'open(sys.argv[1], "rb"), sys.stdout.buffer)', FIXTURE])
        self.source.write_bytes(gzip.compress(raw))
        self.assert_legacy_render('--width=48')
        self.source.write_bytes(raw.replace(b'BLENDER17-01v0502', b'BLENDER17-01v0501', 1))
        self.assert_legacy_render('--width=48')
        shutil.copyfile(FIXTURE, self.source)
        saved = self.run_beauty('--width=48', '--height=32', '--spp=1', '-o', self.output)
        self.assertEqual((saved.returncode, saved.stdout), (1, ''))
        self.assertIn('bloodforge is not built; run make', saved.stderr)
        self.assertFalse(self.output.exists())

    def test_positive_time_uses_legacy_numeric_parsing(self):
        self.use_real_legacy_reader()
        shutil.copyfile(FIXTURE, self.source)
        for options in (('--time= 0.5 ', '--width=48'), ('--time=0_0.5', '--width=48'),
                        ('--time=0.5', '--width=4_8'), ('--width=4_8', '--time=0.5'),
                        ('--time', '０.５', '--width=48')):
            with self.subTest(options=options):
                self.assert_legacy_render(*options)

    def test_python_only_time_that_is_not_positive_keeps_native_error(self):
        self.use_real_legacy_reader()
        shutil.copyfile(FIXTURE, self.source)
        for value in (' 0 ', '0__0.5', ' -0.5 ', ' 1e999 ', ' 1e-999 '):
            with self.subTest(value=value):
                args = ('--time=' + value, '--width=48', '--height=32', '--spp=1', '-o', self.output)
                direct = self.run_beauty(*args, binary=NATIVE)
                launched = self.run_beauty(*args)
                self.assertEqual((launched.returncode, launched.stdout, launched.stderr),
                                 (direct.returncode, direct.stdout, direct.stderr))
                self.output.unlink(missing_ok=True)

    def test_legacy_options_and_python_only_syntax(self):
        shutil.copyfile(FIXTURE, self.source)
        self.add_legacy_reader()
        for args in (('--look', 'look.json'), ('--look=look.json',), ('--denoise',),
                     ('--loo=look.json',), ('--help',), ('--time', '1', '--time=0'),
                     ('-o', 'ignored.png')):
            with self.subTest(args=args):
                run = self.run_beauty(*args, '--output', self.output)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (23, '', 'legacy\n'))
        self.assertFalse(self.output.exists())

    def test_option_values_are_not_mistaken_for_legacy_flags(self):
        shutil.copyfile(FIXTURE, self.source)
        self.add_legacy_reader()
        for camera in (('--camera', '--denoise'), ('--camera=--look',),
                       ('--camera', '--time=0.5'), ('--camera', '--time= 0.5 ')):
            with self.subTest(camera=camera):
                run = self.run_beauty(*camera, '-o', self.output)
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertIn('unknown camera:', run.stderr)
                self.assertEqual(run.stdout, '')
        self.assertFalse(self.output.exists())

    def test_attached_options_use_native_and_allow_negative_exposure(self):
        shutil.copyfile(FIXTURE, self.source)
        expected = self.base / 'expected.png'
        settings = ('--width', '48', '--height', '32', '--spp', '2', '--exposure', '-1.25', '--threads', '1')
        direct = self.run_beauty(*settings, '-o', expected, binary=NATIVE)
        self.assertEqual(direct.returncode, 0, direct.stderr)
        launched = self.run_beauty('--width=48', '--height=32', '--spp=2', '--exposure', '-1.25',
                                   '--threads=1', '--time=-0.0', f'-o{self.output}')
        self.assertEqual(launched.returncode, 0, launched.stderr)
        self.assertEqual(launched.stdout, f'{self.output}\n')
        self.assertEqual(self.output.read_bytes(), expected.read_bytes())

    def test_native_only_duplicate_option_is_rejected_without_python(self):
        shutil.copyfile(FIXTURE, self.source)
        self.add_legacy_reader()
        run = self.run_beauty('--threads=1', '--threads', '2', '-o', self.output)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn('duplicate option: --threads', run.stderr)
        self.assertEqual(run.stdout, '')
        self.assertFalse(self.output.exists())

    def test_positive_beauty_time_does_not_bypass_native_threads_validation(self):
        self.add_legacy_reader(positive_time_probe=True)
        shutil.copyfile(FIXTURE, self.source)
        for time in (('--time=0.5',), ('--time= 0.5 ',), ('--time=0_0.5',), ('--time', '０.５')):
            for threads, error in ((('--threads=0',), '--threads must be from 1 to 64'),
                                   (('--threads=1', '--threads', '2'), 'duplicate option: --threads')):
                # Check that a native-only flag found after an ordinary time still wins.
                options = (*time, *threads) if time == ('--time=0.5',) else (*threads, *time)
                args = (*options, '-o', self.output)
                for binary in (self.launcher, NATIVE):
                    with self.subTest(time=time, threads=threads, binary=binary):
                        run = self.run_beauty(*args, binary=binary, compatibility=binary == NATIVE)
                        self.assertEqual(run.returncode, 2, run.stderr)
                        self.assertEqual(run.stdout, '')
                        self.assertIn(error, run.stderr)
                        self.assertNotIn('legacy', run.stderr)
                        self.assertFalse(self.output.exists())

    def test_native_only_beauty_without_binary_reports_build_hint(self):
        self.add_legacy_reader(positive_time_probe=True)
        (self.launcher.parent / 'bin' / 'bloodforge').unlink()
        for options in (('--time=0.5', '--threads=0'), ('--time= 0.5 ', '--threads=1', '--threads', '2'),
                        ('--denoise', '--time=0.5', '--threads=0')):
            with self.subTest(options=options):
                run = self.run_beauty(*options, '-o', self.output)
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (1, '', 'bloodforge is not built; run make\n'))
                self.assertFalse(self.output.exists())

    def test_legacy_format_or_positive_time_requests_compatibility(self):
        self.add_legacy_reader()
        old = b'BLENDER-v402'
        # Valid single raw-block Zstd frame containing an older Blender header.
        zstd_old = (b'\x28\xb5\x2f\xfd\x20' + bytes([len(old)])
                    + (1 | len(old) << 3).to_bytes(3, 'little') + old)
        for data, time, direct_error in (
                (old, (), 'unsupported .blend header'),
                (b'BLENDER17-01v0501', (), 'unsupported .blend header'),
                (gzip.compress(b'BLENDER17-01v0502'), (), 'unsupported .blend header'),
                (zstd_old, (), 'unsupported .blend header'),
                (FIXTURE.read_bytes(), ('--time', '1.25'), 'saved frame'),
                (FIXTURE.read_bytes(), ('--time=1.25',), 'saved frame')):
            with self.subTest(header=data[:17], time=time):
                self.source.write_bytes(data)
                args = (*time, '-o', self.output)
                launched = self.run_beauty(*args)
                self.assertEqual((launched.returncode, launched.stdout, launched.stderr), (23, '', 'legacy\n'))
                compatible = self.run_beauty(*args, binary=NATIVE, compatibility=True)
                self.assertEqual((compatible.returncode, compatible.stdout, compatible.stderr), (78, '', ''))
                direct = self.run_beauty(*args, binary=NATIVE)
                self.assertIn(direct_error, direct.stderr)
                self.assertEqual(direct.returncode, 2 if time else 1)
                self.assertEqual(direct.stdout, '')
        self.assertFalse(self.output.exists())

    def test_native_errors_are_not_retried_with_python(self):
        self.add_legacy_reader()
        for data, options, error in (
                (b'BLENDER17-01v0502', (), 'missing or truncated Blender ENDB'),
                (b'not a blend file', (), 'unsupported .blend header'),
                (b'\x28\xb5\x2f\xfd', (), 'Zstd'),
                (None, (), 'unable to read .blend'),
                (FIXTURE.read_bytes(), ('--time=no',), 'expects seconds'),
                (FIXTURE.read_bytes(), ('--time=-1',), 'finite and nonnegative'),
                (FIXTURE.read_bytes(), ('--camera', 'missing'), 'unknown camera'),
                (FIXTURE.read_bytes(), ('--width=2048', '--height=2048'), 'work limit')):
            with self.subTest(data=data[:17] if data else data, options=options):
                if data is None:
                    self.source.unlink(missing_ok=True)
                else:
                    self.source.write_bytes(data)
                args = (*options, '-o', self.output)
                launched = self.run_beauty(*args)
                direct = self.run_beauty(*args, binary=NATIVE)
                self.assertIn(error, launched.stderr)
                self.assertIn(launched.returncode, (1, 2))
                self.assertEqual((launched.returncode, launched.stdout, launched.stderr),
                                 (direct.returncode, '', direct.stderr))
        self.assertFalse(self.output.exists())

    def test_existing_output_is_not_clobbered_or_retried(self):
        shutil.copyfile(FIXTURE, self.source)
        self.add_legacy_reader()
        self.output.write_bytes(b'keep')
        run = self.run_beauty('--output=' + str(self.output))
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stdout, '')
        self.assertIn('output already exists', run.stderr)
        self.assertEqual(self.output.read_bytes(), b'keep')

    def test_publish_io_failure_is_not_retried(self):
        shutil.copyfile(FIXTURE, self.source)
        self.add_legacy_reader()
        output = self.base / 'missing-directory' / 'out.png'
        run = self.run_beauty('--width=48', '--height=32', '--spp=1', '-o', output)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(run.stdout, '')
        self.assertIn('unable to read .blend or publish beauty', run.stderr)
        self.assertFalse(output.parent.exists())

    def test_other_routes_keep_their_legacy_interpreters(self):
        self.add_legacy_reader()
        self.add_legacy_reader('.stage-venv')
        for verb, source, options in (('beauty', self.base / 'file.bfs.json', ('-o', self.output)),
                                      ('inspect', self.source, ()),
                                      ('snapshot', self.source, ('-o', self.output)),
                                      ('video', self.source, ('--beauty', '-o', self.base / 'out.mp4'))):
            with self.subTest(verb=verb, source=source):
                run = subprocess.run([self.launcher, 'stage', verb, source, *options], cwd='/', env=self.env,
                                     capture_output=True, text=True, timeout=30)
                stderr = 'legacy\n' if source == self.source else 'stage-legacy\n'
                self.assertEqual((run.returncode, run.stdout, run.stderr), (23, '', stderr))
