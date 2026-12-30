"""Opt-in authoring oracle. The tested binary itself only needs FFmpeg."""
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest

from test_blend_inspect import BIN


@unittest.skipUnless(os.getenv('BLENDER53'), 'set BLENDER53 to a Blender 5.3 executable')
class Motion53(unittest.TestCase):
    def test_parented_mesh_and_trimmed_cut(self):
        author = Path(__file__).with_name('fixtures') / 'author_motion53.py'
        with tempfile.TemporaryDirectory(dir=Path.home()) as folder:
            sp.run([os.environ['BLENDER53'], '-b', '--factory-startup', '--disable-autoexec',
                    '--python-exit-code', '1', '-P', author, '--', folder], check=True)
            cases = [('motion', 0, 1), ('motion-z', 1, 2)]
            if os.getenv('BLOODFORGE_TEST_STRICT_EGL') == '1':
                cases += [('motion', 0, 0), ('motion-z', 1, 0)]
            for name, start, workers in cases:
                path = Path(folder) / (name + '.blend')
                info = json.loads(sp.check_output([BIN, 'stage', 'inspect', path]))
                self.assertEqual(info['blender_version'], '5.3')
                self.assertEqual(info['active_camera'], 'Camera')
                expected = json.loads(path.with_suffix('.json').read_text())[start:]
                output = path.with_suffix(f'.{workers}.mp4')
                flags = (['--color', '--cpu-frame-workers', str(workers)] if workers else
                         ['--lit-color', '--backend', 'egl', '--timings'])
                result = sp.run([BIN, 'stage', 'video', path, *flags, '--time', str(start/24),
                                 '-o', output], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                if not workers:
                    self.assertIn('EGL hardware', result.stderr)
                    self.assertNotIn('llvmpipe', result.stderr.lower())
                    self.assertEqual(result.stderr.count('"stage":"egl_render"'), len(expected))
                rgb = sp.check_output(['ffmpeg', '-v', 'error', '-xerror', '-i', output,
                                       '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
                size = 320*180*3
                self.assertEqual(len(rgb), size*len(expected))
                for i, (x, y) in enumerate(expected):
                    frame = rgb[i*size:(i+1)*size]
                    red = [k for k, r in enumerate(frame[::3]) if r > (170 if workers else 100) and frame[k*3+1] < 70]
                    self.assertGreater(len(red), 150)
                    self.assertAlmostEqual(sum(k%320+.5 for k in red)/len(red), x, delta=1.5)
                    self.assertAlmostEqual(sum(k//320+.5 for k in red)/len(red), y, delta=1.5)
