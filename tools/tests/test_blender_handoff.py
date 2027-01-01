"""Run with explicit --blender and --bloodforge executable paths."""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / 'tools/blender_handoff.py'
SOURCE = ROOT / 'examples/night-shift/night.bfs.json'
CHECK = Path(__file__).with_name('check_blender_handoff.py')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(args, cwd):
    return subprocess.run(args, cwd=cwd, text=True, capture_output=True, timeout=240)


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='bf-handoff-test-')
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        self.input = self.cwd / 'source project'
        geometry = self.input / 'models' / 'room.bf'
        geometry.parent.mkdir(parents=True)
        geometry.write_bytes(SOURCE.with_name('night.bf').read_bytes())
        self.geometry = geometry
        self.project = json.loads(SOURCE.read_text())
        self.project['geometry'] = 'models/room.bf'
        self.source = self.input / 'night scene.bfs.json'
        self.save_input()
        self.output = self.cwd / 'editable night.blend'

    def save_input(self):
        self.source.write_text(json.dumps(self.project), encoding='utf-8')

    def convert(self, width='320', height='180'):
        return run([sys.executable, str(TOOL), '--blender', ARGS.blender,
                    '--bloodforge', ARGS.bloodforge, '--input', str(self.source.relative_to(self.cwd)),
                    '--output', self.output.name, '--width', width, '--height', height], self.cwd)

    def blender(self, blend, mode):
        result = run([ARGS.blender, '--background', '--factory-startup', '--disable-autoexec',
                      str(blend), '--python-exit-code', '71', '--python', str(CHECK), '--',
                      mode, str(self.source), ARGS.bloodforge, str(self.cwd)], self.cwd)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f'{mode} verified', result.stdout)

    def test_night_shift_reopens_with_camera_cuts_and_editable_motion(self):
        before = digest(self.source), digest(self.geometry)
        result = self.convert()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.output.is_file())
        first = digest(self.output)
        self.blender(self.output, 'original')
        self.blender(self.cwd / 'retake.blend', 'retake')
        self.assertEqual((digest(self.source), digest(self.geometry)), before)
        self.assertEqual(digest(self.output), first)

    def test_refuses_resolution_below_blender_minimum(self):
        for width, height in (('3', '180'), ('320', '3')):
            with self.subTest(width=width, height=height):
                result = self.convert(width, height)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('resolution limit 4..4096', result.stderr)
                self.assertFalse(self.output.exists())

    def test_no_clobber_regular_file_or_dangling_symlink(self):
        self.output.write_bytes(b'keep')
        result = self.convert()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('already exists', result.stderr)
        self.assertEqual(self.output.read_bytes(), b'keep')
        self.output.unlink()
        target = self.cwd / 'missing.blend'
        self.output.symlink_to(target)
        result = self.convert()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('already exists', result.stderr)
        self.assertTrue(self.output.is_symlink())
        self.assertFalse(target.exists())

    def test_nested_geometry_path_cannot_collide_with_staged_project(self):
        relative = Path('bridge.bfs.json') / 'room.bf'
        nested = self.input / relative
        nested.parent.mkdir()
        nested.write_bytes(self.geometry.read_bytes())
        self.project['geometry'] = relative.as_posix()
        self.save_input()
        result = self.convert()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.output.is_file())

    def test_unused_authored_material_is_reopened_with_its_pbr_factors(self):
        self.project['materials']['RetakeSwatch'] = {
            'base_color': [.8, .3, .2, 1], 'metallic': .3, 'roughness': .2,
        }
        self.save_input()
        result = self.convert()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = run([ARGS.blender, '--background', '--factory-startup', '--disable-autoexec',
                      str(self.output), '--python-exit-code', '71', '--python-expr',
                      "import bpy; m = bpy.data.materials['RetakeSwatch']; "
                      "s = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); "
                      "assert m.use_fake_user and abs(m.diffuse_color[0] - .8) < 1e-6; "
                      "assert abs(s.inputs['Metallic'].default_value - .3) < 1e-6; "
                      "assert abs(s.inputs['Roughness'].default_value - .2) < 1e-6"], self.cwd)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_refuses_unmapped_features_and_excess_frames(self):
        for key, value, expected in [('attachments', [], 'unsupported project field'),
                                     ('duration', 1000, 'frame limit'),
                                     ('geometry', '../escape.bf', 'relative geometry'),
                                     ('materials', {'Slate': {'texture': 'foo'}}, 'unsupported material'),
                                     ('shots', self.project['shots'][1:], 'contiguous'),
                                     ('nodes', self.project['nodes'] + [{'name': 'Missing', 'material': 'Slate'}],
                                      'non-mesh')]:
            with self.subTest(key=key):
                original = self.project[key] if key in self.project else None
                self.project[key] = value
                self.save_input()
                result = self.convert()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)
                self.assertFalse(self.output.exists())
                if original is None:
                    del self.project[key]
                else:
                    self.project[key] = original
                self.assertEqual(set(self.cwd.iterdir()), {self.input})


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--blender', required=True, type=lambda p: str(Path(p).absolute()))
    parser.add_argument('--bloodforge', required=True, type=lambda p: str(Path(p).absolute()))
    ARGS, rest = parser.parse_known_args()
    unittest.main(argv=[sys.argv[0], *rest])
