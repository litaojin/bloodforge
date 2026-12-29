import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(importlib.util.find_spec('pyoidn'), 'requires make denoise-setup')
class DenoiseTests(unittest.TestCase):
    def test_hdr_noise_is_lower_without_removing_the_edge_or_clipping_light(self):
        from stage.denoise import denoise_hdr
        reference = np.full((128, 144, 3), [0.13, 0.31, 0.52], dtype=np.float32)
        reference[:, 72:] = [2.8, 1.65, 1.2]
        rng = np.random.default_rng(9)
        noisy = np.maximum(0, reference + rng.normal(0, 0.13, reference.shape) * (0.25 + reference)).astype(np.float32)
        frozen = noisy.copy()
        result = denoise_hdr(noisy)
        np.testing.assert_array_equal(noisy, frozen)
        self.assertEqual(result.shape, reference.shape)
        self.assertEqual(result.dtype, np.float32)
        self.assertTrue(np.all(np.isfinite(result)))
        self.assertLess(np.mean((result-reference)**2), 0.35 * np.mean((noisy-reference)**2))
        self.assertGreater(float(result[:, 85:, 0].mean()), 2.4)
        self.assertLess(float(result[:, :60, 0].mean()), 0.28)

    def test_beauty_cli_denoises_the_actual_linear_render(self):
        from PIL import Image
        base = ['sh', str(ROOT/'bloodforge'), 'stage', 'beauty', str(ROOT/'examples/room/room.bfs.json'), '--camera','Wide','--width','128','--height','96','--spp','4']
        with tempfile.TemporaryDirectory() as directory:
            raw,clean = (Path(directory)/name for name in ('raw.png','clean.png'))
            for path, args in [(raw, []), (clean, ['--denoise'])]:
                result = subprocess.run([*base, *args, '-o', str(path)], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
            with Image.open(raw) as a, Image.open(clean) as b:
                self.assertEqual(a.size, b.size)
                self.assertGreater(np.mean(np.abs(np.asarray(a, dtype=float) - np.asarray(b, dtype=float))), 1)


class DenoiseOptionsTests(unittest.TestCase):
    def test_fast_video_does_not_silently_ignore_denoising(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)/'video.mp4'
            result = subprocess.run(['sh',str(ROOT/'bloodforge'),'stage','video',str(ROOT/'examples/room/room.bfs.json'),'--camera','Wide','--denoise','-o',str(output)], cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('--denoise requires --beauty',result.stderr)
            self.assertFalse(output.exists())
