"""Verify native Blender 4.5 clay against independent Blender ray casts."""
import base64
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zlib

from test_blender45_inspect import BHEAD, BIN, FIXTURES, blocks
from test_preview import png_rgb


def render(source, directory, output='still.png'):
    return subprocess.run([BIN, 'stage', 'snapshot', source, '--clay', '-o', output],
                          cwd=directory, env={'PATH': '/nonexistent'},
                          capture_output=True, text=True, timeout=20)


class Blender45StillTests(unittest.TestCase):
    def test_saved_camera_base_meshes_match_blender_on_raw_and_zstd(self):
        expected = json.loads((FIXTURES / 'blender45-still-oracle.json').read_text())
        shades = zlib.decompress(base64.b64decode(expected['shades']))
        pngs = []
        for key in ('blender45-still', 'blender45-still-zstd'):
            with self.subTest(fixture=key), tempfile.TemporaryDirectory() as directory:
                source = FIXTURES / f'{key}.blend'
                checksum = hashlib.sha256(source.read_bytes()).digest()
                result = render(source, directory)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(expected['scene'], result.stderr)
                self.assertIn(expected['layer'], result.stderr)
                self.assertIn(expected['camera'], result.stderr)
                self.assertIn('saved frame 23', result.stderr)
                self.assertIn('subframe 0.25', result.stderr)
                self.assertIn('4 mesh objects, 7 triangles', result.stderr)
                self.assertIn('Wire', result.stderr)
                self.assertIn('2 unsupported objects skipped', result.stderr)
                self.assertIn('not evaluated', result.stderr)
                self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), checksum)
                output = Path(directory) / 'still.png'
                pngs.append(output.read_bytes())
                w, h, rgb = png_rgb(output)
                self.assertEqual((w, h), (expected['width'], expected['height']))
                self.assertEqual(len(rgb), len(shades) * 3)
                pixels = [tuple(rgb[i:i+3]) for i in range(0, len(rgb), 3)]
                # The two surfaces have distinct flat shades. Matching the
                # ray oracle tests the overlap winner as well as the outlines.
                self.assertEqual(pixels, [(g,g,g) if g else (28,31,38) for g in shades])
        if len(pngs) == 2:
            self.assertEqual(*pngs)

    def test_diagnostics_distinguish_base_pose_from_omissions(self):
        source = FIXTURES / 'blender45-still.blend'
        with tempfile.TemporaryDirectory() as directory:
            result = render(source, directory)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Matinee Camera: saved animation/drivers not evaluated', result.stderr)
        self.assertIn('Vertex attachment: unsupported non-object parenting', result.stderr)
        self.assertIn('Empty mesh: no base mesh faces', result.stderr)
        for hidden in ('Hidden flat', 'Stored flat', 'Excluded flat', 'Other flat'):
            self.assertNotIn(hidden, result.stderr)

    def test_legacy_position_addresses_are_owner_local(self):
        source = FIXTURES / 'blender45-still.blend'
        raw = bytearray(source.read_bytes())

        def locate(name, values):
            (mesh,) = [b for b in blocks(raw) if b[2] == b'ME\0\0' and b'ME' + name + b'\0' in b[5]]
            local = [b for b in blocks(raw) if b[1] == mesh[1] and b[2] == b'DATA']
            (positions,) = [b for b in local if b[5] == struct.pack(f'<{len(values)}f', *values)]
            return positions, local

        rear, _ = locate(b'Rear notch', (-2,-1,0, 1.6,-1,0, 1.6,1.2,0, .1,.3,0, -2,1.2,0))
        near, near_blocks = locate(b'Near sail', (-1,-.7,0, 1.15,-.65,0, .85,1.05,0, -.8,.8,0))
        # Reuse the rear mesh's positions address in the near mesh owner.
        original = struct.pack('<Q', near[3])
        self.assertNotIn(rear[3], {b[3] for b in near_blocks})
        (layers,) = [b for b in near_blocks if b'position\0' in b[5] and original in b[5]]
        self.assertEqual(layers[5].count(original), 1)
        struct.pack_into('<Q', raw, layers[0] + BHEAD.size + layers[5].index(original), rear[3])
        struct.pack_into('<Q', raw, near[0] + 8, rear[3])
        with tempfile.TemporaryDirectory() as directory:
            dest = Path(directory)
            changed = dest / 'changed.blend'
            changed.write_bytes(raw)
            plain = render(source, directory)
            self.assertEqual(plain.returncode, 0, plain.stderr)
            reuse = render(changed, directory, 'reuse.png')
            self.assertEqual(reuse.returncode, 0, reuse.stderr)
            self.assertEqual((dest / 'still.png').read_bytes(), (dest / 'reuse.png').read_bytes())
            # Now only the rear owner has that address. No global fallback.
            struct.pack_into('<Q', raw, near[0] + 8, near[3])
            changed.write_bytes(raw)
            broken = render(changed, directory, 'broken.png')
            self.assertEqual(broken.returncode, 1)
            self.assertIn('geometry layer position in its owning block', broken.stderr)
            self.assertEqual(broken.stdout, '')
            self.assertEqual({p.name for p in dest.iterdir()}, {'still.png', 'reuse.png', 'changed.blend'})
