"""Executable-level contract on raw and native-Zstd Blender 4.5 LTS saves."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.environ.get('BLOODFORGE_CORE', ROOT / 'bin' / 'bloodforge')).resolve()
FIXTURES = Path(__file__).parent / 'fixtures'
RAW = FIXTURES / 'blender45-inspect.blend'
ZSTD = FIXTURES / 'blender45-inspect-zstd.blend'
HEADER = b'BLENDER-v405'
BHEAD = struct.Struct('<4siQii')


def blocks(raw):
    at = len(HEADER)
    owner = None
    while at < len(raw):
        code, length, address, schema, _ = BHEAD.unpack_from(raw, at)
        if code != b'DATA':
            owner = (code, at)
        yield at, owner, code, address, schema, raw[at + BHEAD.size:at + BHEAD.size + length]
        at += BHEAD.size + length


class Blender45InspectTests(unittest.TestCase):
    def run_cli(self, data, command='inspect', args=()):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.blend'
            path.write_bytes(data)
            result = subprocess.run([BIN, 'stage', command, path, *args], cwd=directory,
                                    env={'PATH': '/nonexistent'}, capture_output=True,
                                    text=True, timeout=20)
            self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), hashlib.sha256(data).digest())
            self.assertEqual(list(Path(directory).iterdir()), [path])
            return result

    def rejected(self, data, message, command='inspect', args=()):
        result = self.run_cli(data, command, args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertIn(message, result.stderr)

    def test_saved_layer_inventory_matches_blender_on_raw_and_native_zstd(self):
        raw, compressed = RAW.read_bytes(), ZSTD.read_bytes()
        self.assertEqual(raw[:12], HEADER)
        self.assertEqual(compressed[:4], bytes.fromhex('28b52ffd'))
        reports = []
        for data in (raw, compressed):
            result = self.run_cli(data, args=('--time', '0'))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, '')
            reports.append(json.loads(result.stdout, parse_constant=self.fail))
        self.assertEqual(*reports)
        expected = json.loads((FIXTURES / 'blender45-inspect-oracle.json').read_text())
        report = reports[0]
        self.assertEqual(expected['saved_version'][:2], [4, 5])
        self.assertEqual(report['blender_version'], '4.5')
        self.assertEqual(report['scope'], 'saved_scene_inventory')
        self.assertEqual(report['inventory_source'], 'view_layer_bases')
        self.assertEqual(report['unresolved_linked_ids'], [])
        for key in ('scene', 'view_layer', 'active_camera', 'frame', 'render', 'counts'):
            self.assertEqual(report[key], expected[key], key)
        objects = {obj['name']: {k: obj[k] for k in ('type', 'data', 'hide_render')}
                   for obj in report['objects']}
        self.assertEqual(objects, expected['objects'])

    def test_unknown_legacy_variants_are_rejected(self):
        raw = RAW.read_bytes()
        for header in (b'BLENDER_v405', b'BLENDER-V405', b'BLENDER-v404', b'BLENDER-v999'):
            with self.subTest(header=header):
                self.rejected(header + raw[12:], 'unsupported .blend header')

    def test_corrupt_and_truncated_small_bheads_are_rejected(self):
        raw = RAW.read_bytes()
        for data, message in (
            (raw[:-1], 'ENDB'),
            (raw + b'\x00', 'ENDB'),
            (raw[:16] + struct.pack('<i', -1) + raw[20:], 'block length'),
            (raw[:16] + struct.pack('<i', 2**31 - 1) + raw[20:], 'block length'),
            (raw[:32] + struct.pack('<i', -1) + raw[36:], 'schema/count'),
            (ZSTD.read_bytes()[:-1], 'Zstd'),
        ):
            with self.subTest(message=message, size=len(data)):
                self.rejected(data, message)

    def test_typed_legacy_block_with_wrong_size_is_rejected(self):
        raw = bytearray(RAW.read_bytes())
        at, _, _, _, schema, _ = next(b for b in blocks(raw) if b[2] == b'GLOB')
        struct.pack_into('<i', raw, at + 20, 2)
        self.rejected(bytes(raw), 'typed record count')
        struct.pack_into('<ii', raw, at + 16, 0, 1)
        self.rejected(bytes(raw), 'raw Blender block')
        struct.pack_into('<ii', raw, at + 16, schema + 65536, 1)
        self.rejected(bytes(raw), 'unknown struct')

    def test_405_schema_declares_zero_sized_raw_data(self):
        raw = RAW.read_bytes()
        self.assertEqual(raw.count(b'\x00raw_data\x00'), 1)
        self.rejected(raw.replace(b'\x00raw_data\x00', b'\x00not_data\x00'),
                      'SDNA index 0 must be zero-sized raw_data')

    def test_view_layer_data_address_is_resolved_only_in_its_own_scene(self):
        raw = bytearray(RAW.read_bytes())
        scene_data = [b for b in blocks(raw) if b[1][0] == b'SC\0\0' and b[2] == b'DATA']
        (selected,) = [b for b in scene_data if b'Survey\x00' in b[5]]
        at, owner, _, address, schema, _ = selected
        competing = next(b for b in scene_data if b[1] != owner and b[4] == schema)
        # Reuse the chosen ViewLayer's old address in the other scene. No
        # pointers in the active scene refer to any of that other owner's DATA.
        struct.pack_into('<Q', raw, competing[0] + 8, address)
        result = self.run_cli(bytes(raw))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['view_layer'], 'Survey')
        # Leave the address only in the other scene; global fallback is invalid.
        self.assertTrue(all(b[3] != 1 for b in scene_data))
        struct.pack_into('<Q', raw, at + 8, 1)
        self.rejected(bytes(raw), 'unresolved Blender ViewLayer in its owning block')

    def test_render_commands_still_refuse_blender45_without_output(self):
        raw = RAW.read_bytes()
        for command, args in (
            ('snapshot', ('--color', '-o', 'color.png')),
            ('beauty', ('-o', 'beauty.png')),
            ('video', ('--clay', '-o', 'video.mp4')),
            ('finals', ('-o', 'finals')),
        ):
            with self.subTest(command=command, args=args):
                self.rejected(raw, 'expected little-endian 64-bit Blender 5.2', command, args)
