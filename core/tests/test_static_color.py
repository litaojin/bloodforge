"""Check saved Color assignment, projection and depth against reopened Blender saves."""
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


class StaticColorTests(unittest.TestCase):
    def test_cross_version_saved_material_regions(self):
        oracle = json.loads((FIXTURES / 'static-color-oracle.json').read_text())
        winners = zlib.decompress(base64.b64decode(oracle['winners']))
        palette = [bytes(c) for c in oracle['palette']]
        expected = b''.join(palette[i] for i in winners)
        binary = Path(os.environ.get('BLOODFORGE_STATIC_COLOR_BIN', BIN)).resolve()
        for tag in ('52', '45', '45-zstd'):
            with self.subTest(fixture=tag), tempfile.TemporaryDirectory() as directory:
                source = FIXTURES / f'static-color-{tag}.blend'
                checksum = hashlib.sha256(source.read_bytes()).digest()
                result = subprocess.run([binary, 'stage', 'snapshot', source, '--color', '-o', 'color.png'],
                                        cwd=directory, env={'PATH': '/nonexistent'},
                                        capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('Unsupported enamel emission: unsupported surface; using saved diffuse color', result.stderr)
                self.assertIn(f"{oracle['scene']}, view layer {oracle['layer']}", result.stderr)
                self.assertIn(f"{oracle['camera']}; saved frame {oracle['frame']}", result.stderr)
                self.assertIn('2 mesh objects, 8 triangles', result.stderr)
                self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), checksum)
                w, h, rgb = png_rgb(Path(directory) / 'color.png')
                self.assertEqual((w, h), (oracle['width'], oracle['height']))
                self.assertEqual(rgb, expected)
