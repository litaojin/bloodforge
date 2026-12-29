"""Verify native clay preview through a launcher with no Python runtime."""
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ROOM = ROOT / 'examples' / 'room' / 'room.bfs.json'
COLOR = ROOT / 'core' / 'tests' / 'fixtures' / 'color.blend'
NATIVE = Path(os.environ.get('BLOODFORGE_CORE', ROOT / 'bin' / 'bloodforge')).resolve()
FFMPEG = shutil.which('ffmpeg')
FFPROBE = shutil.which('ffprobe')


class NativePreviewTests(unittest.TestCase):
    def run_preview(self, command, *args, video=False, legacy=False, built=True):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tools = root / 'tools'
            tools.mkdir()
            (tools / 'dirname').symlink_to('/usr/bin/dirname')
            if video:
                (tools / 'ffmpeg').symlink_to(FFMPEG)
            if command == 'launcher':
                if built:
                    (root / 'bin').mkdir()
                    (root / 'bin' / 'bloodforge').symlink_to(NATIVE)
                launcher = root / 'bloodforge'
                launcher.write_bytes((ROOT / 'bloodforge').read_bytes())
                argv = ['/bin/sh', str(launcher)]
                if legacy:
                    reader = root / '.native-venv' / 'bin' / 'python'
                    reader.parent.mkdir(parents=True)
                    reader.write_text('#!/bin/sh\nprintf "%s\\n" legacy >&2\nexit 23\n')
                    reader.chmod(0o700)
            else:
                argv = [str(NATIVE)]
            return subprocess.run(
                [*argv, 'stage', *map(str, args)], cwd='/',
                env={'PATH': str(tools) if command == 'launcher' or video else '/nonexistent', 'LC_ALL': 'C'},
                capture_output=True, text=True, timeout=30,
            )

    def test_room_snapshot_without_virtualenv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'room.PNG'
            args = ('snapshot', ROOM, '--clay', '--camera', 'Wide', '--width', 192,
                    '--height', 108, '--time', 1.21, '--output', path)
            result = self.run_preview('launcher', *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), str(path))
            with Image.open(path) as image:
                image.load()
                self.assertEqual((image.format, image.size), ('PNG', (192, 108)))
                self.assertGreater(len(image.getcolors(maxcolors=192 * 108)), 3)
            original = path.read_bytes()
            result = self.run_preview('native', *args)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, '')
            self.assertEqual(path.read_bytes(), original)

    def test_blend_launcher_only_falls_back_on_unsupported_format_or_time(self):
        # A legacy-recognizable header is enough to test dispatch. Neither shim renders it.
        old = b'BLENDER-v402'
        native = b'BLENDER17-01v0502'
        zstd_old = (b'\x28\xb5\x2f\xfd\x20' + bytes([len(old)])
                    + (1 | len(old) << 3).to_bytes(3, 'little') + old)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'file.BLEND'
            output = root / 'unused.PNG'
            for mode in ('--clay', '--color'):
                args = ('snapshot', source, mode, '-o', output)
                for data, time in ((old, ()), (gzip.compress(native), ()), (zstd_old, ()),
                                   (native, ('--time', '1.25'))):
                    with self.subTest(mode=mode, data=data, time=time):
                        source.write_bytes(data)
                        run = self.run_preview('launcher', *args, *time, legacy=True)
                        self.assertEqual((run.returncode, run.stdout, run.stderr), (23, '', 'legacy\n'))
                # A corrupt supported file is a real native error, not a reason to use Python.
                for data, time, err in ((native, (), 'truncated'), (native, ('--time', 'no'), 'expects seconds'),
                                        (b'not a blend file', (), 'unsupported .blend header'),
                                        (b'\x28\xb5\x2f\xfdinvalid', (), 'Zstd')):
                    with self.subTest(mode=mode, data=data, time=time):
                        source.write_bytes(data)
                        run = self.run_preview('launcher', *args, *time, legacy=True)
                        self.assertNotIn('legacy', run.stderr)
                        self.assertIn(err, run.stderr)
                        self.assertNotEqual(run.returncode, 0)
                        self.assertEqual(run.stdout, '')
                source.unlink()
                run = self.run_preview('launcher', *args, legacy=True)
                self.assertIn('unable to read', run.stderr)
                self.assertNotIn('legacy', run.stderr)
                self.assertFalse(output.exists())

    def test_blend_color_option_errors_stay_native(self):
        # The legacy interpreter is a sentinel, not a renderer.
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'unused.png'
            for options, error in (
                (('--width=48', '--color'), 'unsupported native preview option: --width=48'),
                (('--color', '--height=48'), 'unsupported native preview option: --height=48'),
                (('--not-a-preview-option', '--time', '1', '--color'), 'unsupported native preview option'),
                (('--camera=--color', '--color'), 'unsupported native preview option: --camera=--color'),
                (('-oignored.png', '--color'), 'unsupported native preview option: -oignored.png'),
                (('--color=yes',), 'unsupported native preview option: --color=yes'),
                (('--color', '--color'), 'duplicate option: --color'),
                (('--clay', '--color'), '--clay and --color are mutually exclusive'),
            ):
                with self.subTest(options=options):
                    args = ('snapshot', COLOR, *options, '-o', output)
                    native = self.run_preview('native', *args)
                    launched = self.run_preview('launcher', *args, legacy=True)
                    self.assertEqual((native.returncode, native.stdout), (2, ''))
                    self.assertIn(error, native.stderr)
                    self.assertEqual((launched.returncode, launched.stdout, launched.stderr),
                                     (2, '', native.stderr))
            self.assertFalse(output.exists())

    def test_blend_color_value_slots_preserve_no_flag_and_clay_dispatch(self):
        for options in (
            (), ('--camera', '--color'), ('--camera=--color',),
            ('--output', '--color'), ('--output=--color',), ('-o--color',),
            ('--', '--color'), ('--clay', '--width=48'),
        ):
            with self.subTest(options=options):
                run = self.run_preview('launcher', 'snapshot', COLOR, *options, legacy=True)
                self.assertEqual((run.returncode, run.stdout, run.stderr), (23, '', 'legacy\n'))

    def test_blend_color_without_core_does_not_use_legacy(self):
        run = self.run_preview('launcher', 'snapshot', COLOR, '--width=48', '--color', legacy=True, built=False)
        self.assertEqual((run.returncode, run.stdout), (1, ''))
        self.assertIn('run make', run.stderr)
        self.assertNotIn('legacy', run.stderr)

    def test_blend_color_launcher_matches_native_png_without_virtualenv(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'Input.BLEND'
            shutil.copyfile(COLOR, source)
            path, reference = root / 'preview.PNG', root / 'native.png'
            settings = ('snapshot', source, '--color', '--camera', 'Front', '--time', '0', '--width', 81)
            direct = self.run_preview('native', *settings, '-o', reference)
            self.assertEqual(direct.returncode, 0, direct.stderr)
            launched = self.run_preview('launcher', *settings, '-o', path)
            self.assertEqual(launched.returncode, 0, launched.stderr)
            self.assertEqual((launched.stdout, launched.stderr), (f'{path}\n', direct.stderr))
            self.assertEqual(path.read_bytes(), reference.read_bytes())
            refused = self.run_preview('launcher', *settings, '-o', path, legacy=True)
            self.assertEqual((refused.returncode, refused.stdout), (1, ''))
            self.assertIn('already exists', refused.stderr)
            self.assertNotIn('legacy', refused.stderr)
            self.assertEqual(path.read_bytes(), reference.read_bytes())
            self.assertEqual(set(root.iterdir()), {source, path, reference})

    def test_blend_color_positive_time_matches_existing_independent_snapshot(self):
        interpreter = ROOT / '.native-venv' / 'bin' / 'python'
        if not interpreter.is_file():
            self.skipTest('requires make native-setup')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'compat.png'
            reference = path.with_name('reference.png')
            source = COLOR.with_name('beauty-point.blend')
            settings = ('stage', 'snapshot', source, '--time', '0.5', '--width', '48')
            direct = subprocess.run([interpreter, '-E', ROOT / 'bloodforge.py', *settings, '-o', reference],
                                    cwd='/', capture_output=True, text=True, timeout=30)
            self.assertEqual(direct.returncode, 0, direct.stderr)
            launched = subprocess.run([ROOT / 'bloodforge', *settings, '--color', '-o', path], cwd='/',
                                      capture_output=True, text=True, timeout=30)
            self.assertEqual(launched.returncode, 0, launched.stderr)
            self.assertIn('using the independent lit preview', launched.stderr)
            self.assertEqual(launched.stdout, f'{path}\n')
            self.assertEqual(path.read_bytes(), reference.read_bytes())

    @unittest.skipUnless(os.getenv('STAGE_AUTUMN_BLEND'), 'set STAGE_AUTUMN_BLEND to the Autumn asset')
    def test_blend_snapshot_launcher_uses_saved_camera_without_virtualenv(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'Autumn.BLEND'
            source.symlink_to(Path(os.environ['STAGE_AUTUMN_BLEND']).resolve())
            path = root / 'autumn.PNG'
            result = self.run_preview('launcher', 'snapshot', source, '--clay',
                                      '--width', 400, '--output', path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), str(path))
            with Image.open(path) as image:
                image.load()
                self.assertEqual((image.format, image.size), ('PNG', (400, 224)))
                self.assertGreater(len(image.getcolors(maxcolors=400 * 224)), 10)
            missing = root / 'missing.png'
            result = self.run_preview('launcher', 'snapshot', source, '--clay',
                                      '--camera', 'missing camera', '-o', missing, legacy=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('unknown camera', result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertFalse(missing.exists())

    @unittest.skipUnless(FFMPEG and FFPROBE, 'FFmpeg and ffprobe required for MP4 test')
    def test_room_video_has_expected_h264_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'clip.MP4'
            result = self.run_preview('launcher', 'video', ROOM, '--camera', 'Follow', '--clay',
                                      '--width', 192, '--height', 108, '--time', 1, '--end', 1.25,
                                      '-o', path, video=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), str(path))
            probe = subprocess.run(
                [FFPROBE, '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                 '-show_entries', 'stream=codec_name,width,height,avg_frame_rate,nb_read_frames',
                 '-of', 'json', str(path)], capture_output=True, text=True, check=True, timeout=20,
            )
            self.assertEqual(json.loads(probe.stdout)['streams'], [{
                'codec_name': 'h264', 'width': 192, 'height': 108,
                'avg_frame_rate': '24/1', 'nb_read_frames': '6',
            }])
