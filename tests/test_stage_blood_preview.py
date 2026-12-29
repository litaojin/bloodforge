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
NATIVE = Path(os.environ.get('BLOODFORGE_CORE', ROOT / 'bin' / 'bloodforge')).resolve()
FFMPEG = shutil.which('ffmpeg')
FFPROBE = shutil.which('ffprobe')


class NativePreviewTests(unittest.TestCase):
    def run_preview(self, command, *args, video=False, legacy=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tools = root / 'tools'
            tools.mkdir()
            (tools / 'dirname').symlink_to('/usr/bin/dirname')
            if video:
                (tools / 'ffmpeg').symlink_to(FFMPEG)
            if command == 'launcher':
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
            args = ('snapshot', source, '--clay', '-o', output)
            for data, time in ((old, ()), (gzip.compress(native), ()), (zstd_old, ()),
                               (native, ('--time', '1.25'))):
                with self.subTest(data=data, time=time):
                    source.write_bytes(data)
                    run = self.run_preview('launcher', *args, *time, legacy=True)
                    self.assertEqual((run.returncode, run.stdout, run.stderr), (23, '', 'legacy\n'))
            # A corrupt supported file is a real native error, not a reason to use Python.
            for data, time, err in ((native, (), 'truncated'), (native, ('--time', 'no'), 'expects seconds'),
                                    (b'not a blend file', (), 'unsupported .blend header'),
                                    (b'\x28\xb5\x2f\xfdinvalid', (), 'Zstd')):
                with self.subTest(data=data, time=time):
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
