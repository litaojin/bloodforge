"""Read native shot-pass files directly, without encoders or renderer helpers."""
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

BIN = Path(os.environ.get('BLOODFORGE_CORE', Path(__file__).resolve().parents[1] / 'bloodforge-core')).resolve()
PASSES = [('linear-depth', 'bdepth', b'BFDEPTH'), ('camera-normals', 'bnormals', b'BFNORM3'),
          ('object-ids', 'bids', b'BFOBJID')]


class ProjectPasses(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'set.bf').write_text('box Tilt 1 1 0.2\nrotate Tilt 0 30 0\n'
                                          'box Back 4 4 0.2\nmove Back 0 0 -5.1\n')
        q = math.sqrt(.5)
        self.scene = self.root / 'set.bfs.json'
        self.project = dict(version=1, geometry='set.bf', fps=8, duration=1,
                            nodes=[dict(name='A', camera=dict(yfov_degrees=90, znear=.25)),
                                   dict(name='B', camera=dict(yfov_degrees=90, znear=.5), rotation=[0, 0, q, q]),
                                   dict(name='Rig'), dict(name='Tilt', parent='Rig')],
                            events=[dict(id='cross', frame=3)],
                            tracks=[dict(node='Rig', path='translation', interpolation='STEP',
                                         frames=[0, dict(event='cross', offset=0), 5],
                                         values=[[0, 0, -7], [0, 0, -3], [0, 0, -7]])],
                            shots=[dict(id='one', camera='A', start=0, end=4),
                                   dict(id='two', camera='B', start=4, end=8)])
        self.scene.write_text(json.dumps(self.project))

    def run_cli(self, *args, **kwargs):
        return subprocess.run([BIN, 'stage', 'video', self.scene, *args], env={'PATH': '/nonexistent'},
                              cwd=self.root, capture_output=True, text=True, timeout=20, **kwargs)

    def read_pass(self, spec, first, stop):
        mode, ext, magic = spec
        output = self.root / f'{first}.{ext}'
        result = self.run_cli('--shots', '--' + mode, '--time', str(first/8), '--end', str(stop/8),
                              '--width', '64', '--height', '64', '-o', output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((result.stdout, result.stderr), (f'{output}\n', ''))
        frames = []
        with output.open('rb') as f:
            self.assertEqual(f.readline(), magic + b'\n')
            meta = json.loads(f.read(struct.unpack('<I', f.read(4))[0]))
            self.assertEqual(meta['format'], f'bloodforge-{mode}-v1')
            self.assertEqual((meta['width'], meta['height'], meta['fps']), (64, 64, 8))
            self.assertEqual(len(meta['frames']), stop-first)
            for i, row in enumerate(meta['frames']):
                frame = first+i
                self.assertEqual((row['index'], row['source_frame'], row['shot'], row['camera']),
                                 (i, frame, 'one' if frame < 4 else 'two', 'A' if frame < 4 else 'B'))
                at = f.tell()
                if ext == 'bids':
                    self.assertEqual(meta['objects'], [dict(id=1, name='Tilt'), dict(id=2, name='Back')])
                    frames.append(struct.unpack('<4096I', f.read(4096*4)))
                else:
                    depth = ext == 'bdepth'
                    if depth:
                        self.assertEqual((meta['units'], meta['axis']), ('m', 'camera_-Z'))
                        self.assertEqual(row['near_m'], self.project['nodes'][int(frame >= 4)]['camera']['znear'])
                    else:
                        self.assertEqual(meta['axes'], ['right', 'up', 'backward'])
                    self.assertEqual(f.readline(), b'Pf\n' if depth else b'PF\n')
                    self.assertEqual(f.readline(), b'64 64\n')
                    self.assertEqual(f.readline(), b'-1.0\n')
                    fmt = struct.Struct('<f' if depth else '<fff')
                    rows = [list(fmt.iter_unpack(f.read(64*fmt.size))) for _ in range(64)]
                    frames.append([v[0] if depth else v for line in reversed(rows) for v in line])
                self.assertEqual(f.tell()-at, meta['frame_bytes'])
            self.assertFalse(f.read())
        return frames

    def test_winners(self):
        depth, normals, ids = [self.read_pass(spec, 2, 6) for spec in PASSES]
        self.assertEqual(ids, self.read_pass(PASSES[2], 0, 8)[2:6])
        for i in range(4):
            self.assertEqual(set(ids[i]), {0, 1, 2} if i in (1, 2) else {0, 2})
            for d, n, obj in zip(depth[i], normals[i], ids[i]):
                self.assertEqual(d > 0, bool(obj))
                self.assertAlmostEqual(math.hypot(*n), float(bool(obj)), places=6)
                if not obj:
                    self.assertEqual(d, 0)
            # Intersect an off-axis pixel-centre ray with the rotated front face.
            pixel = 30*64 + 34
            tilted = i in (1, 2)
            self.assertEqual(ids[i][pixel], 1 if tilted else 2)
            c = math.sqrt(.75)
            n = [(0, 0, 1), (.5, 0, c), (0, -.5, c), (0, 0, 1)][i]
            for got, expected in zip(normals[i][pixel], n):
                self.assertAlmostEqual(got, expected, places=6)
            denom = n[2] - n[0]*2.5/32 - n[1]*1.5/32
            self.assertAlmostEqual(depth[i][pixel], (3*c-.1)/denom if tilted else 5, places=5)

    def test_near_clip_reveals_back_face(self):
        # Clip away the front at the centre without creating a cap. The
        # surviving back face must not be flipped to face the viewer.
        self.project['nodes'][0]['camera']['znear'] = 3
        self.scene.write_text(json.dumps(self.project))
        depth, normals, ids = [self.read_pass(spec, 3, 4)[0] for spec in PASSES]
        k = 32*64+32
        self.assertEqual(ids[k], 1)
        c = math.sqrt(.75)
        self.assertAlmostEqual(depth[k], (3*c+.1)/(c-.5*.5/32), places=5)
        for got, expected in zip(normals[k], (-.5, 0, -c)):
            self.assertAlmostEqual(got, expected, places=6)

    def test_nonrigid_camera_after_cut(self):
        self.project['nodes'].append(dict(name='Scaled', scale=[1, 1, 2]))
        self.project['nodes'][1]['parent'] = 'Scaled'
        self.scene.write_text(json.dumps(self.project))
        for mode, ext, _ in PASSES:
            result = self.run_cli('--shots', '--' + mode, '--width', '64', '--height', '64', '-o', 'bad.' + ext)
            self.assertEqual((result.returncode, result.stdout), (1, ''))
            self.assertIn('rigid camera', result.stderr)
            self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['set.bf', 'set.bfs.json'])

    def test_pose_work_limit(self):
        self.project.update(duration=120)
        self.project['shots'][1]['end'] = 960
        self.project['nodes'].extend(dict(name=f'Node{i}') for i in range(5300))
        self.scene.write_text(json.dumps(self.project))
        result = self.run_cli('--shots', '--object-ids', '--width', '32', '--height', '32', '-o', 'bad.bids')
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn('sampling limit', result.stderr)
        self.assertFalse((self.root / 'bad.bids').exists())

    def test_scene_sampling_budget(self):
        self.project.update(duration=120)
        self.project['shots'][1]['end'] = 960
        self.scene.write_text(json.dumps(self.project) + ' '*600000)
        result = self.run_cli('--shots', '--object-ids', '--width', '32', '--height', '32', '-o', 'bad.bids')
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn('scene bytes times frames', result.stderr)
        self.assertFalse((self.root / 'bad.bids').exists())

    @unittest.skipUnless(os.name == 'posix', 'requires file size limits')
    def test_late_write(self):
        import resource
        import signal

        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (24000, 24000))  # second frame

        result = self.run_cli('--shots', '--linear-depth', '--width', '64', '--height', '64',
                              '-o', 'late.bdepth', preexec_fn=limit)
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn('write preview', result.stderr)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['set.bf', 'set.bfs.json'])

    def test_refusal(self):
        output = self.root / 'bad.bdepth'
        for extra in [('--clay',), ('--layout',), ('--color',), ('--lit-color',), ('--timings',),
                      ('--camera', 'A'), ('--cpu-frame-workers', '1'), ('--extended-work',),
                      ('--backend', 'egl'), ('--camera-normals',), ('--object-ids',), ('--linear-depth',),
                      ('--time', '.01'), ('--end', '.12'), ('--end', '0'), ('--end', '2')]:
            with self.subTest(extra=extra):
                result = self.run_cli('--linear-depth', '--shots', *extra, '-o', output)
                self.assertIn(result.returncode, (1, 2))
                self.assertFalse(result.stdout)
                self.assertTrue(result.stderr)
                self.assertFalse(output.exists())
        self.assertEqual(self.run_cli('--camera', 'A', '--linear-depth', '-o', output).returncode, 2)
        self.assertEqual(self.run_cli('--shots', '--object-ids', '-o', output).returncode, 2)
        self.project.update(duration=2)
        self.project['shots'][1]['end'] = 16
        self.scene.write_text(json.dumps(self.project))
        result = self.run_cli('--shots', '--camera-normals', '--width', '1920', '--height', '1920', '-o', 'big.bnormals')
        self.assertIn('512 MiB', result.stderr)
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['set.bf', 'set.bfs.json'])
        output.write_bytes(b'keep')
        self.assertEqual(self.run_cli('--shots', '--linear-depth', '-o', output).returncode, 1)
        self.assertEqual(output.read_bytes(), b'keep')
