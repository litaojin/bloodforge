"""Saved-camera Blender 4.5 uncapped POLY Clay, with an independent ray oracle."""
import base64
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zlib

from test_blender45_inspect import BIN, FIXTURES, blocks
from test_preview import png_rgb

RAW = FIXTURES / 'open-poly-45.blend'
ZSTD = FIXTURES / 'open-poly-45-zstd.blend'
ORACLE = json.loads((FIXTURES / 'open-poly-45-oracle.json').read_text())
BG = bytes((28, 31, 38))


def run(root, command, source, *args, output='still.png'):
    return subprocess.run([BIN, 'stage', command, source, *args, '-o', output], cwd=root,
                          env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=30)


def decode(key):
    return zlib.decompress(base64.b64decode(ORACLE[key]))


def expected_pixel(gray):
    return bytes((gray,))*3 if gray else BG


class Blender45OpenPolyTests(unittest.TestCase):
    def test_open_poly_silhouette_and_occlusion_in_raw_and_zstd(self):
        shades = decode('shades')
        outputs = []
        for fixture in (RAW, ZSTD):
            with self.subTest(fixture=fixture.name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / 'original.blend'
                source.write_bytes(fixture.read_bytes())
                source.chmod(0o444)
                fingerprint = (hashlib.sha256(source.read_bytes()).digest(), source.stat().st_mtime_ns)
                result = run(root, 'snapshot', source, '--clay')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, 'still.png\n')
                output = root / 'still.png'
                self.assertEqual(set(root.iterdir()), {source, output})
                self.assertEqual((hashlib.sha256(source.read_bytes()).digest(), source.stat().st_mtime_ns), fingerprint)
                w, h, rgb = png_rgb(output)
                self.assertEqual((w, h), (ORACLE['width'], ORACLE['height']))
                self.assertEqual(len(rgb), len(shades)*3)
                pixels = [rgb[i:i+3] for i in range(0, len(rgb), 3)]
                mask_errors = sum((p == BG) != (s == 0) for p, s in zip(pixels, shades))
                self.assertLessEqual(mask_errors, 2, 'missing or reshaped uncapped POLY silhouette')
                wrong_shade = [i for i, (p, s) in enumerate(zip(pixels, shades))
                               if p != expected_pixel(s) and (not s or p == BG or abs(p[0]-s) > 1)]
                self.assertLessEqual(len(wrong_shade), 4, 'wrong nearest surface across the saved-camera image')
                for name, indices in ORACLE['witnesses'].items():
                    with self.subTest(witness=name):
                        self.assertGreaterEqual(len(indices), 20)
                        self.assertTrue(all(i not in wrong_shade for i in indices), name)
                self.assertIn(f"2 mesh objects, {sum(ORACLE['triangles'].values())} triangles", result.stderr)
                self.assertIn('1 round POLY curve objects rendered', result.stderr)
                self.assertIn('saved frame 12, subframe 0.25', result.stderr)
                outputs.append(output.read_bytes())
        self.assertEqual(len(outputs), 2)
        self.assertEqual(*outputs)

    def test_out_of_profile_curves_are_named_and_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run(directory, 'snapshot', RAW, '--clay')
        self.assertEqual(result.returncode, 0, result.stderr)
        for name, reason in (('Capped', 'uncapped'), ('Cyclic', 'open'), ('Profile', 'round bevel'),
                             ('Tilt', 'tilt'), ('Radius', 'radius'), ('Parent', 'parented'),
                             ('Animated', 'animation'), ('Modified', 'modifiers'), ('Mixed', 'POLY')):
            with self.subTest(curve=name):
                self.assertRegex(result.stderr, rf'{name}: unsupported Blender curve[^\n]*{reason}')
        self.assertNotIn('Hidden:', result.stderr)
        self.assertIn('9 unsupported objects skipped', result.stderr)

    def test_color_and_beauty_stay_mesh_only(self):
        mesh_only = decode('mesh_only')
        for mode, command, args in (('color', 'snapshot', ('--color',)),
                                    ('beauty', 'beauty', ('--spp', '1', '--depth', '2', '--threads', '1'))):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                result = run(directory, command, RAW, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('Open tube: unsupported Blender object type 2', result.stderr)
                self.assertIn('2 mesh objects, 4 triangles', result.stderr)
                self.assertNotIn('round POLY curve objects rendered', result.stderr)
                w, h, pixels = png_rgb(Path(directory) / 'still.png')
                self.assertEqual((w, h), (ORACLE['width'], ORACLE['height']))
                if mode == 'color':
                    background = pixels[:3]
                    self.assertEqual([pixels[i*3:i*3+3] != background for i in range(w*h)],
                                     [bool(s) for s in mesh_only])

    def test_layout_refuses_legacy_header_and_finals_refuse_curves(self):
        for command, args, suffix, reason in (
                ('video', ('--layout',), 'mp4', 'unsupported .blend header'),
                ('finals', (), 'frames', 'only static mesh geometry is supported')):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as directory:
                result = run(directory, command, RAW, *args, output=f'out.{suffix}')
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertIn(reason, result.stderr)
                self.assertEqual(list(Path(directory).iterdir()), [])

    def test_fixed_camera_stays_mesh_only_on_a_camera_less_curve_scene(self):
        with tempfile.TemporaryDirectory() as directory:
            source = FIXTURES / 'open-poly-45-fixed-zstd.blend'
            result = run(directory, 'snapshot', source, '--clay', '--fixed-camera', '1,0,8,-1,0,-8,32')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Open tube: unsupported Blender object type 2', result.stderr)
            self.assertIn('2 mesh objects, 4 triangles', result.stderr)
            self.assertNotIn('round POLY curve objects rendered', result.stderr)

    def test_a_missing_owner_local_bpoint_block_fails_without_publishing(self):
        raw = bytearray(RAW.read_bytes())
        (curve,) = [row for row in blocks(raw) if row[2] == b'CU\0\0' and b'CUOpen tube\0' in row[5]]
        (points,) = [row for row in blocks(raw) if row[1] == curve[1] and row[2] == b'DATA'
                     and row[5].startswith(struct.pack('<4f', -1.0, .34, 2.3, 1))]
        new_address = 0x7fff12345678
        self.assertNotIn(new_address, {row[3] for row in blocks(raw)})
        struct.pack_into('<Q', raw, points[0]+8, new_address)
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'bad.blend'
            source.write_bytes(raw)
            result = run(directory, 'snapshot', source, '--clay')
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('curve points in its owning block', result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertEqual(list(Path(directory).iterdir()), [source])
