"""Native executable accepts a saved camera bound to a timeline marker."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_blend_inspect import BIN

FIXTURE = Path(__file__).with_name('fixtures') / 'camera-video-cut.blend'
FFMPEG = shutil.which('ffmpeg')
FFPROBE = shutil.which('ffprobe')


class BlendCameraCutsBasicTests(unittest.TestCase):
    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires MP4 encoder and independent probe')
    def test_bound_marker_with_one_camera_preserves_full_clip(self):
        with tempfile.TemporaryDirectory() as directory:
            cwd = Path(directory)
            (cwd / 'ffmpeg').symlink_to(FFMPEG)
            output = cwd / 'cut.mp4'
            run = subprocess.run([BIN, 'stage', 'video', FIXTURE.resolve(), '--clay', '-o', output],
                                 cwd=cwd, env={'PATH': os.fspath(cwd)}, capture_output=True,
                                 text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout, f'{output}\n')
            frames = subprocess.check_output([FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                                              '-count_frames', '-show_entries', 'stream=nb_read_frames',
                                              '-of', 'csv=p=0', output], text=True, timeout=30)
            self.assertEqual(frames.strip(), '5')
