import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


class ShotCache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / 'cache'
        self.cache.mkdir()
        src = Path(__file__).resolve().parents[2] / 'examples/night-shift'
        shutil.copy(src / 'night.bf', self.root)
        self.scene = self.root / 'night.bfs.json'
        self.doc = json.loads((src / self.scene.name).read_text())

    def render(self, tag, *, backend='egl', width=96, fresh=False):
        self.scene.write_text(json.dumps(self.doc))
        dst = self.root / (tag + '.mp4')
        args = [os.environ['BLOODFORGE_CORE'], 'stage', 'video', self.scene, '--shots',
                '--timings', '--lit-color', '--backend', backend, '--width', str(width),
                '--height', '54', '-o', dst]
        if not fresh:
            args += ['--shot-cache', self.cache]
        p = subprocess.run(args, capture_output=True, text=True, cwd=self.root)
        if backend != 'egl':
            self.assertNotEqual(p.returncode, 0)
            self.assertIn('--shot-cache requires', p.stderr)
            self.assertFalse(dst.exists())
            return
        self.assertEqual(p.returncode, 0, p.stderr[-1000:])
        self.assertIn('EGL hardware', p.stderr)
        timing = [json.loads(s.split(': ', 1)[1]) for s in p.stderr.splitlines()
                  if s.startswith('bloodforge timing: ')]
        events = [t for t in timing if t['stage'] in ('egl_render', 'cache_hit')]
        self.assertEqual([t['frame'] for t in events], list(range(144)))
        self.assertTrue(all(t['ok'] for t in events))
        draws = [t['frame'] for t in events if t['stage'] == 'egl_render']
        if not fresh:
            results = [json.loads(s.split(': ', 1)[1]) for s in p.stderr.splitlines()
                       if s.startswith('bloodforge shot: ')]
            self.assertEqual([x['id'] for x in results], ['wide', 'medium', 'close'])
            for shot in results:
                count = sum(shot['start'] <= i < shot['end'] for i in draws)
                self.assertEqual((shot.get('rendered'), shot.get('reused')), (count, 48-count))
        return dst.read_bytes(), draws

    @unittest.skipUnless(os.getenv('BF_TEST_HW_CACHE') == '1', 'requires hardware EGL')
    def test_integrity_and_dependencies(self):
        original, _ = self.render('start')
        files = sorted(self.cache.glob('*.rgb'), key=lambda p: int(p.stem.split('-')[-1]))
        self.assertEqual(len(files), 144)
        files[0].write_bytes(files[1].read_bytes())  # valid bytes, wrong frame
        files[20].write_bytes(b'truncated')
        files[90].unlink()
        data = bytearray(files[143].read_bytes())
        data[0] ^= 1
        files[143].write_bytes(data)
        self.assertEqual(self.render('repair'), (original, [0, 20, 90, 143]))
        self.assertEqual(self.render('warm'), (original, []))
        self.assertEqual(self.render('resize', width=98)[1], list(range(144)))
        asset = self.root / 'night.bf'
        asset.write_text(asset.read_text() + '\nscale Band 1.08 1.08 2.5\n')
        changed, draws = self.render('asset')
        self.assertEqual(draws, list(range(144)))
        self.assertEqual(changed, self.render('asset-ref', fresh=True)[0])

    def test_backend(self):
        self.render('software', backend='egl-software')

    def rgb(self, tag, expected, *, fresh=False, binary=None):
        # Capture RGB24 before lossy encoding, still driving the real encoder.
        encoder = self.root / 'ffmpeg'
        encoder.write_text('#!/bin/sh\ntee "$CAPTURE" | "$ENCODER" "$@"\n')
        encoder.chmod(0o700)
        capture = self.root / (tag + '.rgb')
        with patch.dict(os.environ, ENCODER=shutil.which('ffmpeg'), CAPTURE=str(capture),
                        PATH=str(self.root) + os.pathsep + os.environ['PATH'],
                        BLOODFORGE_CORE=binary or os.environ['BLOODFORGE_CORE']):
            _, draws = self.render(tag, fresh=fresh)
        self.assertEqual(draws, expected, tag)
        data = capture.read_bytes()
        self.assertEqual(len(data), 144 * 96 * 54 * 3)
        return data

    @unittest.skipUnless(os.getenv('BF_TEST_HW_CACHE') == '1' and os.getenv('BF_CACHE_V1_CORE'),
                         'set BF_CACHE_V1_CORE to the absolute afefc81 executable for hardware EGL')
    def test_v1_cache_is_cold(self):
        frames = list(range(144))
        old = os.environ['BF_CACHE_V1_CORE']
        original = self.rgb('v1', frames, binary=old)
        self.assertEqual(self.rgb('v1-warm', [], binary=old), original)
        cold = self.rgb('upgrade', frames)
        self.assertEqual(self.rgb('warm', []), cold)
        self.assertEqual(self.rgb('reference', frames, fresh=True), cold)

    @unittest.skipUnless(os.getenv('BF_TEST_HW_CACHE') == '1', 'requires hardware EGL')
    def test_light_and_spline_dependencies(self):
        self.doc['nodes'].append(dict(name='Lamp', translation=[0, -2, 3], light=dict(type='point')))
        light = dict(node='Lamp', path='light.intensity', frames=[0, 72], values=[0, 2])
        self.doc['tracks'].append(light)
        camera = next(t for t in self.doc['tracks'] if t['node'] == 'Medium')
        camera['interpolation'] = 'SPLINE'
        frames = list(range(144))
        original = self.rgb('initial', frames)
        self.assertEqual(self.rgb('initial-warm', []), original)
        light['values'][1] = 20
        lit = self.rgb('relight', frames)
        self.assertNotEqual(lit, original)
        self.assertEqual(self.rgb('relight-ref', frames, fresh=True), lit)
        camera['values'][1][0] += .5
        moved = self.rgb('move', frames)
        self.assertNotEqual(moved, lit)
        self.assertEqual(self.rgb('move-ref', frames, fresh=True), moved)

    @unittest.skipUnless(os.getenv('BF_TEST_HW_CACHE') == '1', 'requires hardware EGL')
    def test_optics(self):
        original, cold = self.render('cold')
        self.assertEqual(cold, list(range(144)))
        next(n for n in self.doc['nodes'] if n['name'] == 'Close')['camera']['yfov_degrees'] = 16
        changed, draws = self.render('edit')
        self.assertEqual(draws, list(range(96, 144)))
        self.assertNotEqual(changed, original)
        self.assertEqual(changed, self.render('ref', fresh=True)[0])
