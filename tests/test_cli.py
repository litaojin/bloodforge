import json
import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = ROOT / 'bloodforge.py'


class CLITest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.work = pathlib.Path(self.directory.name)
        self.core = self.work / 'core'
        payload = {'objects': [{'name': 'plate', 'vertices': [[0, 0, 0], [1, 0, 0], [0, 2, 0]], 'faces': [[0, 1, 2]], 'color': [0.5, 0.5, 0.5]}]}
        self.core.write_text('#!' + sys.executable + '\nprint(' + repr(json.dumps(payload)) + ')\n')
        self.core.chmod(self.core.stat().st_mode | stat.S_IXUSR)
        self.source = self.work / 'sample.bf'
        self.source.write_text('box plate 1 2 3\n')

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(CLI), '--core', str(self.core), *map(str, args)], capture_output=True, text=True)

    def test_build_exports_obj(self):
        target = self.work / 'mesh.obj'
        result = self.run_cli('build', self.source, '-o', target)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('f 1 2 3\n', target.read_text())
        self.assertIn('v 0 2 0\n', target.read_text())

    def test_export_binary_stl_has_triangle_and_unit_normal(self):
        import struct
        target = self.work / 'mesh.stl'
        result = self.run_cli('build', self.source, '-o', target)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = target.read_bytes()
        self.assertEqual(len(data), 134)
        self.assertEqual(struct.unpack_from('<I', data, 80), (1,))
        self.assertEqual(struct.unpack_from('<3f', data, 84), (0, 0, 1))
        self.assertEqual(struct.unpack_from('<3f', data, 120), (0, 2, 0))

    def test_export_refuses_existing_target_unless_forced(self):
        target = self.work / 'mesh.obj'
        target.write_text('saved')
        result = self.run_cli('build', self.source, '-o', target)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_text(), 'saved')
        result = self.run_cli('build', self.source, '-o', target, '--force')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('o plate\n', target.read_text())

    def test_inspect_reports_world_space_bounds(self):
        result = self.run_cli('inspect', self.source)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['bounds'], {'min': [0, 0, 0], 'max': [1, 2, 0]})
        self.assertEqual(report['triangle_count'], 1)

    def test_failed_build_preserves_existing_file_even_with_force(self):
        target = self.work / 'mesh.obj'
        target.write_text('saved')
        self.core.write_text('#!' + sys.executable + '\nimport sys\nprint("line 1: failed", file=sys.stderr)\nsys.exit(1)\n')
        result = self.run_cli('build', self.source, '-o', target, '--force')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('line 1: failed', result.stderr)
        self.assertEqual(target.read_text(), 'saved')

    def test_blend_inspection_points_to_independent_stage(self):
        source = self.work / 'scene.blend'
        source.touch()
        result = self.run_cli('inspect', source)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('stage inspect', result.stderr)
        self.assertEqual(result.stdout, '')

    def test_build_does_not_write_a_blend(self):
        target = self.work / 'retired.blend'
        result = self.run_cli('build', self.source, '-o', target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('read-only', result.stderr)
        self.assertFalse(target.exists())

    def test_glb_build_points_to_stage_export(self):
        target = self.work / 'mesh.glb'
        result = self.run_cli('build', self.source, '-o', target)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('stage export', result.stderr)
        self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
