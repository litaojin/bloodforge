import json
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class StageCliTests(unittest.TestCase):
    def test_stage_inspect_from_unrelated_cwd_reports_two_named_cameras(self):
        result = subprocess.run(['sh', str(ROOT / 'bloodforge'), 'stage', 'inspect', str(ROOT / 'examples' / 'room' / 'room.bfs.json'), '--time', '1.5'], cwd='/', text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['cameras'], ['Wide', 'Follow'])
        self.assertEqual(report['time'], 1.5)
        self.assertIn('Walker', report['positions'])
        self.assertEqual(report['positions']['Walker'], [-0.6, 0, 0])

    def test_stage_rejects_missing_camera_without_output(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            target = pathlib.Path(directory) / 'no.png'
            result = subprocess.run(['sh', str(ROOT / 'bloodforge'), 'stage', 'snapshot', str(ROOT / 'examples/room/room.bfs.json'), '--camera', 'missing', '-o', str(target)], text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('unknown camera', result.stderr)
            self.assertFalse(target.exists())
