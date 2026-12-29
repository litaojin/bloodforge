"""Process-level parity contract for the native Stage inspection migration."""
import json
import math
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'bin' / 'bloodforge'
ROOM = ROOT / 'examples' / 'room' / 'room.bfs.json'


class NativeInspectTest(unittest.TestCase):
    def run_native(self, *args):
        return subprocess.run([str(CORE), 'stage', 'inspect', *map(str,args)], cwd='/',
                              env={'PATH':'/nonexistent','LC_ALL':'C'}, capture_output=True, text=True)

    def reference(self, source, time):
        # Call the Python implementation directly so the shell's native routing cannot mask differences.
        cmd = ['python3', '-E', str(ROOT/'bloodforge.py'), 'stage','inspect',str(source),'--time',str(time)]
        return json.loads(subprocess.check_output(cmd, cwd='/', text=True))

    def assert_report(self, source, time):
        actual = self.run_native(source, '--time',time)
        self.assertEqual(actual.returncode, 0, actual.stderr)
        self.assertEqual(actual.stderr, '')
        got, expected = json.loads(actual.stdout), self.reference(source,time)
        self.assertEqual(got.keys(), expected.keys())
        for key in got.keys() - {'positions','time','duration'}:
            self.assertEqual(got[key], expected[key], key)
        for key in ('time','duration'):
            self.assertTrue(math.isclose(got[key],expected[key],abs_tol=1e-9),key)
        self.assertEqual(got['positions'].keys(),expected['positions'].keys())
        for name,v in got['positions'].items():
            for actual,wanted in zip(v,expected['positions'][name],strict=True):
                self.assertTrue(math.isclose(actual,wanted,abs_tol=1e-8),(name,v,expected['positions'][name]))

    def test_room_matches_python_at_start_inside_key_interval_and_end(self):
        for time in (0, 1.21, 1.5, 3):
            with self.subTest(time=time):
                self.assert_report(ROOM,time)

    def test_hierarchy_rotation_slerp_and_step_scale(self):
        with tempfile.TemporaryDirectory() as directory:
            scene = Path(directory)/'hierarchy.bfs.json'
            scene.write_text(json.dumps({'version':1,'duration':2,'nodes':[{'name':'parent','translation':[1,2,3]}, {'name':'child','parent':'parent','translation':[2,0,0]}, {'name':'leaf','parent':'child','translation':[0,0.5,1]}], 'tracks':[{'node':'parent','path':'rotation','times':[0,2],'values':[[0,0,0,1],[0,0,1,0]]},{'node':'child','path':'scale','interpolation':'STEP','times':[0,1],'values':[[1,1,1],[1,3,2]]}]}))
            for time in (0, .5, 1, 2):
                self.assert_report(scene,time)

    def test_invalid_time_produces_no_stdout(self):
        actual=self.run_native(ROOM,'--time','999')
        self.assertNotEqual(actual.returncode,0)
        self.assertIn('time',actual.stderr.lower())
        self.assertEqual(actual.stdout,'')

    def test_shell_uses_native_inspect_without_python_on_path(self):
        with tempfile.TemporaryDirectory() as directory:
            # The shell launcher uses dirname but Python should not be needed.
            parent = Path(directory)
            tools = parent/'tools'
            tools.mkdir()
            (tools/'dirname').symlink_to('/usr/bin/dirname')
            binary_dir = parent/'bin'
            binary_dir.mkdir()
            (binary_dir/'bloodforge').symlink_to(CORE)
            launcher = parent/'bloodforge'
            launcher.write_bytes((ROOT/'bloodforge').read_bytes())
            scene = parent/'TEST.BFS.JSON'
            scene.write_text('{"version":1,"nodes":[{"name":"native"}]}')
            for source, cameras in ((ROOM, ['Wide','Follow']), (scene, [])):
                with self.subTest(source=source):
                    command=['/bin/sh',str(launcher),'stage','inspect',str(source),'--time','1.5']
                    result=subprocess.run(command,cwd='/',env={'PATH':str(tools),'LC_ALL':'C'},capture_output=True,text=True)
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertEqual(json.loads(result.stdout)['cameras'],cameras)
