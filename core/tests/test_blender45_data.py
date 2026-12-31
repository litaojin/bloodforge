"""Independent numerical readback for the narrow Blender 4.5 CPU data routes."""
from collections import Counter
import json
from math import dist, hypot, isclose
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest

from test_blend_inspect import BIN
from test_blender_lts import digest, run
from test_blender52_moving_passes import PASSES, ray_hits

AUTHOR = Path(__file__).with_name('fixtures') / 'author_blender45_data.py'


class Blender45Data(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        blender = os.environ.get('BLENDER45_LTS')
        if not blender:
            raise unittest.SkipTest('set BLENDER45_LTS to Blender 4.5.18')
        temp = tempfile.TemporaryDirectory(prefix='bloodforge-45-data-')
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        env = {k:v for k,v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        env.update(HOME=temp.name, LC_ALL='C', **{
            'XDG_'+key+'_HOME':str(cls.folder/key.lower()) for key in ('CONFIG','CACHE','DATA')})
        run(Path(blender).resolve(), '--background', '--factory-startup', '--disable-autoexec', '--threads', '2',
            '--python-exit-code', '71', '--python', AUTHOR, '--', cls.folder, env=env)
        cls.oracle = json.loads((cls.folder/'oracle.json').read_text())

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.folder, prefix='unrelated-')
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)

    def source(self, stem):
        path = self.folder/f'{stem}.blend'
        self.addCleanup(lambda h=digest(path): self.assertEqual(digest(path),h))
        return path

    def invoke(self, src, *args):
        return sp.run([BIN, 'stage', *[src if a is None else a for a in args]], cwd=self.cwd,
                      env={'PATH':'/nonexistent','LC_ALL':'C'}, capture_output=True, text=True, timeout=60)

    def test_motion_cut_visibility_glass_and_all_numeric_winners(self):
        output = {}
        for enc in ('raw','zstd'):
            src = self.source(f'cut-{enc}')
            if enc == 'zstd':
                self.assertEqual(src.read_bytes()[:4], b'\x28\xb5\x2f\xfd')
                self.assertEqual(run('zstd','-dc',src)[:12], b'BLENDER-v405')
            else:
                self.assertEqual(src.read_bytes()[:12], b'BLENDER-v405')
            samples = self.oracle[enc][1:5]
            self.assertEqual([s['frame'] for s in samples], [12,13,14,15])
            self.assertEqual([s['camera'] for s in samples], ['A','A','B','B'])
            self.assertNotEqual(samples[0]['slopes'], samples[1]['slopes'])
            values = []
            blobs = []
            for mode, ext, decode in PASSES:
                with self.subTest(encoding=enc, mode=mode):
                    dst = self.cwd/f'cut-{enc}.{ext}'
                    result = self.invoke(src, 'video', None, '--'+mode, '--time', str(1/24), '--end', str(5/24), '-o', dst)
                    self.assertEqual((result.returncode,result.stdout,result.stderr),(0,f'{dst}\n',''))
                    m, frame_values = decode(dst)
                    self.assertEqual((m['width'],m['height'],m['fps']),(160,96,24))
                    self.assertEqual(m['format'],f'bloodforge-{mode}-v1')
                    self.assertEqual([(f['index'],f['source_frame'],f['camera']) for f in m['frames']],
                                     [(i,s['frame'],s['camera']) for i,s in enumerate(samples)])
                    if mode=='object-ids':
                        ids = {x['name']:x['id'] for x in m['objects']}
                        self.assertEqual(set(ids), {'Mover','Stationary','Shutter','Glass'})
                        self.assertEqual(sorted(ids.values()), [1,2,3,4])
                    elif mode=='linear-depth':
                        self.assertEqual(m['meters_per_blender_unit'],.375)
                        self.assertEqual([(f['near_m'],f['far_m']) for f in m['frames']],
                                         [(s['near']*.375,s['far']*.375) for s in samples])
                    values.append(frame_values)
                    blobs.append(dst.read_bytes())
            if len(values) != 3:
                continue  # Subtests already show each baseline refusal.
            output[enc] = blobs
            depth,normals,objects = values
            counts = Counter()
            for i,s in enumerate(samples):
                for at,hits in enumerate(ray_hits(160,96,s)):
                    y,x = divmod(at,160)
                    d,n,o = depth[i][y][x],normals[i][y][x],objects[i][y][x]
                    self.assertTrue((d>0)==any(n)==(o>0), (i,x,y,d,n,o))
                    if hits is None:
                        continue
                    solid = [q for q in hits if q[1]!='Glass']
                    z,name,normal = solid[0] if solid else (0,'background',(0,0,0))
                    self.assertTrue(o == ids.get(name,0) and isclose(d,z*.375,rel_tol=2e-6)
                                    and dist(n,normal) <= 2e-6 and isclose(hypot(*n),bool(z),abs_tol=1e-6),
                                    (enc,s['frame'],x,y,(d,n,o),(z*.375,normal,name)))
                    if len(solid)>1:
                        counts[name]+=1
                    if hits and hits[0][1]=='Glass' and solid:
                        counts['glass-reveals-solid']+=1
                    if name=='Shutter':
                        counts[('shutter',i)]+=1
            self.assertGreater(counts['Mover'],100)
            self.assertGreater(counts['Stationary'],100)
            self.assertGreater(counts['glass-reveals-solid'],100)
            self.assertEqual([bool(counts['shutter',i]) for i in range(4)], [False,True,True,False])
        if len(output) == 2:
            self.assertEqual(output['raw'],output['zstd'])

    def test_out_of_scope_admission_does_not_publish(self):
        for kind, diagnostic in [('rotation','only location and render visibility keys'),
                                 ('modifier','unparented and have no modifiers')]:
            src = self.source(f'{kind}-raw')
            for mode,ext,_ in PASSES:
                with self.subTest(kind=kind,mode=mode):
                    r = self.invoke(src, 'video', None, '--'+mode, '-o', self.cwd/f'test.{ext}')
                    self.assertEqual((r.returncode,r.stdout,list(self.cwd.iterdir())),(1,'',[]))
                    self.assertIn(diagnostic,r.stderr)

    def test_base_data_refuses_preview_only_fold(self):
        src = self.source('folded-raw')
        for mode,ext,_ in PASSES:
            with self.subTest(mode=mode):
                result = self.invoke(src,'video',None,'--'+mode,'-o',self.cwd/f'test.{ext}')
                self.assertEqual((result.returncode,result.stdout,list(self.cwd.iterdir())),(1,'',[]))
                self.assertIn('object "Folded Quad", face 0: folded quad requires preview-only tessellation',result.stderr)
            for path in self.cwd.iterdir():
                path.unlink()

    def test_pose_and_output_budgets(self):
        src = self.source('pose-zstd')
        output = self.cwd/'test.bids'
        dims = ('--width','16','--height','16')
        r=self.invoke(src,'video',None,'--object-ids',*dims,'--end',str(1024/24),'-o',output)
        self.assertEqual(r.returncode,0,r.stderr)
        manifest, frames=PASSES[2][2](output)
        self.assertEqual((len(frames),len(manifest['objects'])),(1024,66))
        output.unlink()
        for extra,mode,dst,diagnostic in (
                (dims,'--object-ids',output,'mesh location sampling work limit exceeded'),
                (('--width','512','--height','96','--end',str(1024/24)), '--camera-normals',self.cwd/'cap.bnormals',
                 'camera normals output exceeds 512 MiB')):
            r=self.invoke(src,'video',None,mode,*extra,'-o',dst)
            self.assertEqual((r.returncode,r.stdout,list(self.cwd.iterdir())),(1,'',[]))
            self.assertIn(diagnostic,r.stderr)
