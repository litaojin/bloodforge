"""Verify interoperability across the native and reference Stage CLIs."""
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ROOM = ROOT / 'examples' / 'room' / 'room.bfs.json'
NATIVE = (str(ROOT / 'bin' / 'bloodforge'),)
REFERENCE = (sys.executable, '-E', str(ROOT / 'bloodforge.py'))


def stage(command, *args):
    result = subprocess.run(
        [*command, 'stage', *map(str, args)], cwd='/',
        env={'PATH': '/nonexistent', 'LC_ALL': 'C'},
        capture_output=True, text=True, check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f'{result.args!r}: exit {result.returncode}: {result.stderr}')
    return result.stdout


class NativeGlbInteropTests(unittest.TestCase):
    def assert_inspection_matches(self, path, time):
        wanted = json.loads(stage(REFERENCE, 'inspect', path, '--time', time))
        got = json.loads(stage(NATIVE, 'inspect', path, '--time', time))
        self.assertEqual(got.keys(), wanted.keys())
        for key in got.keys() - {'positions', 'duration', 'time'}:
            self.assertEqual(got[key], wanted[key], key)
        for key in ('duration', 'time'):
            self.assertTrue(math.isclose(got[key], wanted[key], abs_tol=1e-6), key)
        self.assertEqual(got['positions'].keys(), wanted['positions'].keys())
        for name, xyz in wanted['positions'].items():
            for have, want in zip(got['positions'][name], xyz, strict=True):
                self.assertTrue(math.isclose(have, want, abs_tol=1e-6), name)

    def test_native_reads_reference_room_export(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'reference.glb'
            stage(REFERENCE, 'export', ROOM, '-o', path)
            for time in (0, 1.21, 3):
                with self.subTest(time=time):
                    self.assert_inspection_matches(path, time)

    def test_reference_reads_native_room_export(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'native.glb'
            stage(NATIVE, 'export', ROOM, '-o', path)
            with path.open('rb') as glb:
                self.assertEqual(glb.read(4), b'glTF')
            report = json.loads(stage(REFERENCE, 'inspect', path, '--time', 1.21))
            self.assertEqual(report['cameras'], ['Wide', 'Follow'])
            self.assertEqual(report['lights'], ['Key', 'Fill'])
            self.assertEqual(report['tracks'], 4)
            self.assert_inspection_matches(path, 1.21)

    def test_repository_launcher_exports_and_inspects_without_a_venv(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'bin').mkdir()
            (root / 'bin' / 'bloodforge').symlink_to(NATIVE[0])
            launcher = root / 'bloodforge'
            launcher.write_bytes((ROOT / 'bloodforge').read_bytes())
            tools = root / 'tools'
            tools.mkdir()
            (tools / 'dirname').symlink_to('/usr/bin/dirname')
            path = root / 'room.GLB'
            for args in (('export', ROOM, '--output', path), ('inspect', path, '--time', '1.21')):
                result = subprocess.run(
                    ['/bin/sh', str(launcher), 'stage', *map(str, args)], cwd='/',
                    env={'PATH': str(tools), 'LC_ALL': 'C'}, capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)['cameras'], ['Wide', 'Follow'])
