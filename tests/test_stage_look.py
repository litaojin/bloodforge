import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LookTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(['sh', str(ROOT / 'bloodforge'), 'stage', *map(str,args)], cwd=ROOT, capture_output=True, text=True)

    def test_optional_look_updates_stage_summary(self):
        with tempfile.TemporaryDirectory() as folder:
            look = Path(folder) / 'look.json'
            look.write_text(json.dumps({'materials': {'Oak': {'transmission': .78, 'ior': 1.48}}, 'lights': [{'name':'Panel','light': {'type':'area','size':[2,.5],'intensity':1}}], 'world': {'ambient':[.2,.4,.8]}}))
            result = self.run_cli('inspect', ROOT/'examples/room/room.bfs.json', '--look', look)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertIn('Panel', report['lights'])
        self.assertEqual(report['look']['world']['ambient'], [.2,.4,.8])

    def test_unknown_material_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            look = Path(folder) / 'look.json'
            look.write_text('{"materials":{"not-a-material":{"roughness":0.2}}}')
            result = self.run_cli('inspect', ROOT/'examples/room/room.bfs.json', '--look', look)
        self.assertEqual(result.returncode, 1)
        self.assertIn('unknown material', result.stderr)

    def test_beauty_validates_camera_before_allocating_renderer(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'image.png'
            result = self.run_cli('beauty', ROOT/'examples/room/room.bfs.json', '--camera','not-a-camera','-o',output)
            self.assertEqual(result.returncode, 1)
            self.assertIn('unknown camera', result.stderr)
            self.assertFalse(output.exists())

    def test_beauty_video_rejects_unreasonable_sampling_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'video.mp4'
            result = self.run_cli('video', ROOT/'examples/room/room.bfs.json', '--camera','Wide','--beauty','--spp','0','-o',output)
            self.assertEqual(result.returncode, 1)
            self.assertIn('samples', result.stderr)
            self.assertFalse(output.exists())
