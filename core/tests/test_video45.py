import subprocess
import tempfile
import unittest
from pathlib import Path
from test_blender45_inspect import BIN, FIXTURES


class Video45(unittest.TestCase):
    def test_saved_raw_and_compressed(self):
        with tempfile.TemporaryDirectory() as tmp:
            clips = []
            for suffix in ('', '-zstd'):
                out = Path(tmp) / ('clip' + suffix + '.mp4')
                source = FIXTURES / ('packed-color-45' + suffix + '.blend')
                run = subprocess.run([BIN, 'stage', 'video', source, '--color', '--end', '0.1',
                                      '--width', '320', '--height', '180', '-o', out], capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                clips.append(out.read_bytes())
            self.assertTrue(clips[0])
            self.assertEqual(*clips)
