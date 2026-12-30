"""Native Color must sample the saved render UV layer, not editor UVs or defaults."""
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zlib

from test_blender45_inspect import BIN, FIXTURES
from test_preview import png_rgb


class PackedColorTests(unittest.TestCase):
    def snapshot(self, tag):
        source = FIXTURES / f'packed-color-{tag}.blend'
        before = hashlib.sha256(source.read_bytes()).digest()
        with tempfile.TemporaryDirectory() as directory:
            # Keep only the authored blend beside the output. In particular,
            # external texture fallback cannot accidentally find a sidecar.
            isolated = Path(directory) / source.name
            isolated.write_bytes(source.read_bytes())
            binary = Path(os.environ.get('BLOODFORGE_PACKED_COLOR_BIN', BIN)).resolve()
            result = subprocess.run([binary, 'stage', 'snapshot', isolated.name, '--color', '-o', 'actual.png'],
                                    cwd=directory, env={'PATH': '/nonexistent'},
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(hashlib.sha256(isolated.read_bytes()).digest(), before)
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), before)
            path = Path(directory) / 'actual.png'
            return png_rgb(path), path.read_bytes(), result.stderr

    def test_cross_version_pixels_and_packed_binding_lifetime(self):
        reference = json.loads((FIXTURES / 'packed-color-oracle.json').read_text())
        expected, owners = (zlib.decompress(base64.b64decode(reference[k])) for k in ('rgb', 'owners'))
        labels = reference['labels']
        for tag in ('52', '45', '45-zstd'):
            with self.subTest(fixture=tag):
                (w, h, actual), _, diagnostics = self.snapshot(tag)
                self.assertEqual((w, h), (reference['width'], reference['height']))
                for i, name in enumerate(labels):
                    interior = [p*3 for p in range(w+1, w*(h-1)-1) if p%w not in (0,w-1) and
                                all(owners[p+dy*w+dx] == i for dx in (-1,0,1) for dy in (-1,0,1))]
                    self.assertGreater(len(interior), 100, name)
                    self.assertLessEqual(max(abs(actual[p+k]-expected[p+k]) for p in interior for k in range(3)),
                                         1, f'{tag}: {name}')
                self.assertIn('2 distinct packed textures bound', diagnostics)

    def test_legacy_raw_zstd_and_named_socket_defaults(self):
        _, raw, raw_diagnostics = self.snapshot('45')
        _, zstd, zstd_diagnostics = self.snapshot('45-zstd')
        self.assertEqual(raw, zstd)
        self.assertEqual(raw_diagnostics, zstd_diagnostics)
        for name in ('Generated coordinates', 'Non-color binding', 'Missing named layer',
                     'Unpacked file binding', 'Alpha binding'):
            self.assertIn(f'{name}: unsupported Base Color input; using socket default', raw_diagnostics)
        self.assertIn('Implicit UV chart: unsupported Base Color UV layer; using socket default', raw_diagnostics)
        self.assertNotIn('Explicit UV chart: unsupported Base Color', raw_diagnostics)
