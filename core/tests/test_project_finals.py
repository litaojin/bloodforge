"""Read linear project finals from the compiled CLI with no runtime tools."""
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import struct
import subprocess
import time
import tempfile
import unittest

from test_blend_finals import BIN, read_exr


class ProjectFinals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.geom = self.root / 'set.bf'
        self.geom.write_text('box Bar 1.6 .4 .2\nmove Bar .5 0 0\nbox Back 7 7 .2\nmove Back 0 0 -5\ncolor Back 0 0 1\n')
        self.scene = self.root / 'set.bfs.json'
        self.project = dict(version=1, geometry='set.bf', fps=8, duration=1,
                            materials={'red': dict(base_color=[1, 0, 0, 1])},
                            nodes=[dict(name='A', camera=dict(yfov_degrees=90)),
                                   dict(name='B', camera=dict(yfov_degrees=90), translation=[1, 0, 0]),
                                   dict(name='Rig'), dict(name='Bar', parent='Rig', material='red')],
                            events=[dict(id='turn', frame=3)],
                            tracks=[dict(node='Rig', path='translation', interpolation='STEP',
                                         frames=[0, dict(event='turn', offset=0), 6],
                                         values=[[-1.5, 0, -3], [0, 0, -3], [0, 0, -7]])],
                            shots=[dict(id='one', camera='A', start=0, end=4),
                                   dict(id='two', camera='B', start=4, end=8)])
        q = math.sqrt(.5)
        self.project['tracks'].extend([
            dict(node='Rig', path='rotation', interpolation='STEP', frames=[0, 3],
                 values=[[0, 0, 0, 1], [0, 0, q, q]]),
            dict(node='Bar', path='scale', interpolation='STEP', frames=[0, 3],
                 values=[[1, 1, 1], [1.5, 1, 1]]),
            dict(node='B', path='translation', frames=[4, 6], values=[[1, 0, 0], [0, 0, 0]])])
        self.scene.write_text(json.dumps(self.project))
        self.args = [BIN, 'stage', 'finals', self.scene, '--shots', '--width', '64', '--height', '64',
                     '--spp', '4', '--depth', '2']
        self.out = self.root / 'job'

    def cli(self, *args, code=0):
        p = subprocess.run([*self.args, *args], cwd=self.root, env={'PATH': '/nonexistent'},
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, code, p.stderr)
        if code:
            self.assertEqual(p.stdout, '')
        return p

    def test_shots(self):
        self.assertEqual(self.cli('-o', self.out).stdout, f'{self.out}\n')
        frames = sorted(self.out.glob('*.exr'))
        self.assertEqual(len(frames), 8)
        self.assertEqual(read_exr(frames[0])[:2], (64, 64))
        trim = self.root / 'trim'
        self.cli('--time=.25', '--end', '.875', '--threads', '1', '-o', trim)
        # At z=-3 the focal length is 32 px. After the event the bar spans
        # world Y [-.45,1.95], not [-.3,1.3]; at 4 the eye jumps one metre.
        centers = [(16, 32)]*3 + [(32, 12), (21, 12), (26, 12), None, None]
        for i, path in enumerate(frames):
            w, h, rgb, tags = read_exr(path)
            self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', i)))
            self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i)))
            for x, y in set(centers[:-2]):
                r, g, b = rgb[y*w+x]
                if (x, y) == centers[i]:
                    self.assertGreater(r, max(.2, 3*b), (i, x, y, r, g, b))
                else:
                    self.assertGreater(b, max(.2, 3*r), (i, x, y, r, g, b))
            if 2 <= i < 7:
                partial = trim / f'frame-{i-2:06}.exr'
                attrs = read_exr(partial)[3]
                self.assertEqual(attrs['bfSavedFrame'], tags['bfSavedFrame'])
                self.assertEqual(attrs['bfClipIndex'], ('int', struct.pack('<i', i-2)))
                size = (12*w+8)*h
                self.assertEqual(path.read_bytes()[-size:], partial.read_bytes()[-size:])

    def test_probe_and_usage(self):
        probe = json.loads(self.cli('--probe').stdout)
        self.assertEqual([probe[k] for k in ('width', 'height', 'frames', 'fps')], [64, 64, 8, 8])
        self.assertEqual([(r['index'], r['saved_frame']) for r in probe['probes']], [(0, 0), (3, 3), (7, 7)])
        self.assertGreater(probe['prepare_ns'], 0)
        self.assertGreater(probe['estimated_trace_ns'], 0)
        for flags in [('--resume',), ('-o', self.out), ('--shots',), ('--camera', 'A'),
                      ('--fps', '24'), ('--backend', 'egl'), ('--exposure', '1')]:
            self.cli('--probe', *flags, code=2)
        self.args.remove('--shots')
        self.cli('--probe', code=2)
        self.cli('--probe', '--shots=yes', code=2)
        self.assertFalse(self.out.exists())

    def refused(self, reason, *args):
        for flags in [('--probe',), ('-o', self.out), ('--resume', '-o', self.out)]:
            self.assertIn(reason, self.cli(*args, *flags, code=1).stderr)
            self.assertFalse(self.out.exists())

    def test_intermediate_pose_before_job_access(self):
        # Frame 1 is not timed by --probe. Both ends and frame 3 are valid.
        scale = dict(node='A', path='scale', frames=[0, 1, 2],
                     values=[[1, 1, 1], [2, 1, 1], [1, 1, 1]])
        self.project['tracks'].append(scale)
        self.scene.write_text(json.dumps(self.project))
        self.refused('frame 1 requires a rigid camera')
        self.cli('--time', '.25', '--probe')
        scale.update(node='Rig', values=[[1, 1, 1], [1, 1, 1e-12], [1, 1, 1]])
        self.scene.write_text(json.dumps(self.project))
        self.refused('frame 1: degenerate triangle')
        self.cli('--time', '.25', '--probe')
        scale.update(node='A', frames=[0, 4, 5], interpolation='STEP')
        self.scene.write_text(json.dumps(self.project))
        self.cli('--probe')  # outgoing camera ceases to be rigid at the cut

    def test_rejections(self):
        self.refused('integer scene frames', '--time', '.1')
        self.refused('nonempty trim', '--end', '0')
        (self.root / 'map.png').touch()
        for update, reason in [({'materials': {'red': {'base_color': [1, 0, 0, .9]}}}, 'opaque'),
                               ({'textures': {'paint': 'map.png'}}, 'textures'),
                               ({'nodes': self.project['nodes'] + [dict(name='sun', light={'type': 'directional'})]},
                                'authored lights')]:
            self.scene.write_text(json.dumps({**self.project, **update}))
            self.refused(reason)
        del self.project['shots']
        self.scene.write_text(json.dumps(self.project))
        self.refused('shot list')
        self.scene.write_text('{')
        self.refused('invalid project JSON')

    def test_budget(self):
        # 125 * 50 * 50 * 100 * 32 = exactly one billion. The next
        # frame exceeds the limit even if only three samples would trace.
        self.project['duration'] = 126/8
        self.project['shots'][-1]['end'] = 126
        self.scene.write_text(json.dumps(self.project))
        for name, value in [('width', 50), ('height', 50), ('spp', 100), ('depth', 32)]:
            self.args[self.args.index('--'+name)+1] = str(value)
        self.refused('work limit exceeded')
        self.assertEqual(json.loads(self.cli('--end', str(125/8), '--probe').stdout)['frames'], 125)

    def fingerprints(self):
        return {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).digest())
                for p in self.out.iterdir()}

    def test_resume_identity_and_late_corruption(self):
        self.cli('-o', self.out)
        missing = self.out / 'frame-000000.exr'
        missing.unlink()
        before = self.fingerprints()
        for path, new in [(self.geom, self.geom.read_text()+'\n'),
                          (self.scene, json.dumps({**self.project, 'events': [dict(id='turn', frame=2)]})),
                          (self.scene, self.scene.read_text()+' ')]:
            original = path.read_bytes()
            path.write_text(new)
            self.assertIn('job mismatch', self.cli('--resume', '-o', self.out, code=1).stderr)
            self.assertEqual(self.fingerprints(), before)
            path.write_bytes(original)
        self.assertIn('job mismatch', self.cli('--resume', '--time', '.125', '-o', self.out, code=1).stderr)
        for flag in ('--spp', '--depth'):
            index = self.args.index(flag)+1
            original, self.args[index] = self.args[index], '3'
            self.assertIn('job mismatch', self.cli('--resume', '-o', self.out, code=1).stderr)
            self.args[index] = original
        self.assertEqual(self.fingerprints(), before)
        last = self.out / 'frame-000007.exr'
        last.write_bytes(last.read_bytes()[:-1])
        self.assertIn('invalid completed frame', self.cli('--resume', '-o', self.out, code=1).stderr)
        self.assertFalse(missing.exists())

    @unittest.skipUnless(hasattr(signal, 'SIGSTOP') and hasattr(os, 'WUNTRACED'), 'needs POSIX job control')
    def test_kill_and_resume(self):
        self.args[self.args.index('--spp')+1] = '64'
        with subprocess.Popen([*self.args, '--threads', '1', '-o', self.out], cwd=self.root,
                              env={'PATH': '/nonexistent'}, stdout=subprocess.PIPE) as p:
            try:
                deadline = time.monotonic()+15
                while not (self.out / 'frame-000000.exr').exists():
                    self.assertIsNone(p.poll())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.001)
                p.send_signal(signal.SIGSTOP)
                self.assertTrue(os.WIFSTOPPED(os.waitpid(p.pid, os.WUNTRACED)[1]))
                files = list(self.out.glob('*.exr'))
                self.assertTrue(0 < len(files) < 8)
                for path in files:
                    read_exr(path)
                before = self.fingerprints()
                self.assertIn('busy', self.cli('--resume', '-o', self.out, code=1).stderr)
                self.assertEqual(self.fingerprints(), before)
            finally:
                p.kill()
                p.wait(timeout=10)
            self.assertEqual(p.returncode, -signal.SIGKILL)
            self.assertEqual(p.stdout.read(), b'')
        self.cli('--resume', '--threads', '2', '-o', self.out)
        after = self.fingerprints()
        for path in [*files, self.out / 'job.txt']:
            self.assertEqual(after[path.name], before[path.name])
        full = self.root / 'full'
        self.cli('--threads', '1', '-o', full)
        for name in ['job.txt', *(f'frame-{i:06}.exr' for i in range(8))]:
            self.assertEqual((self.out / name).read_bytes(), (full / name).read_bytes())
