"""Compare the first uncompressed 4.5 preview frame with the tested still path."""
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from test_blender45_inspect import BHEAD, BIN, FIXTURES, blocks
from test_blend_video_poly import sdna_member
from test_preview import png_rgb


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('tee'), 'requires ffmpeg and tee')
class Blender45VideoGeometryTests(unittest.TestCase):
    def member(self, raw, name, typename, field):
        (start, size), = [(at + BHEAD.size, len(p)) for at, _, code, _, _, p in blocks(raw)
                          if code[:2] == name[:2] and name in p]
        (offset, width), = [(pos, w) for pos, w in sdna_member(raw, typename, field) if start <= pos < start + size]
        self.assertEqual(width, 2)
        return offset

    def check_frame(self, fixture, mode, *size, data=None):
        source = FIXTURES / (fixture + '.blend')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            if data is not None:
                source = root / 'mutated.blend'
                source.write_bytes(data)
            if fixture.startswith('open-poly-45'):
                # Static oracle has no cyclic/capped profile. Isolate those
                # two in the full-scene admission test below.
                data = bytearray(data if data is not None else (FIXTURES / 'open-poly-45.blend').read_bytes())
                for name in (b'OBCapped\0', b'OBCyclic\0'):
                    if struct.unpack_from('<h',data,self.member(data,name,b'Object',b'type'))[0] == 2:
                        struct.pack_into('<h',data,self.member(data,name,b'Object',b'type'),0)
                source = root / 'isolated.blend'
                source.write_bytes(data)
            tools = root / 'tools'
            tools.mkdir()
            encoder = tools / 'ffmpeg'
            encoder.write_text('#!/bin/sh\ntee frame.rgb | "$ENCODER" "$@"\n')
            encoder.chmod(0o755)
            env = dict(os.environ, ENCODER=shutil.which('ffmpeg'), PATH=str(tools) + os.pathsep + os.environ['PATH'])
            result = subprocess.run([BIN, 'stage', 'video', source, mode, *size, '--end', '0.001', '-o', 'out.mp4'],
                                    cwd=root, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            if fixture.startswith('open-poly-45'):
                # The parent is an identity Empty and the lone translation key
                # is zero. Flatten these two controls only for the still oracle,
                # which otherwise omits both supported video curves.
                raw = bytearray(data if data is not None else (FIXTURES / 'open-poly-45.blend').read_bytes())
                for name, field in ((b'OBParent\0', b'*parent'), (b'OBAnimated\0', b'*adt')):
                    start, length = next((at+BHEAD.size, len(p)) for at, _, code, _, _, p in blocks(raw)
                                       if code[:2] == b'OB' and name in p)
                    (pos,) = [a for a, _ in sdna_member(raw, b'Object', field) if start <= a < start+length]
                    self.assertNotEqual(struct.unpack_from('<Q', raw, pos)[0], 0)
                    struct.pack_into('<Q', raw, pos, 0)
                source = root / 'flat.blend'
                source.write_bytes(raw)
            subprocess.run([BIN, 'stage', 'snapshot', source, mode, *size, '-o', 'still.png'], cwd=root,
                           capture_output=True, check=True, timeout=30)
            _, _, pixels = png_rgb(root / 'still.png')
            self.assertTrue((root / 'frame.rgb').read_bytes() == pixels, 'video geometry differs from still')
            return result.stderr

    def test_bevel_profiles_and_unsupported_stack(self):
        log = self.check_frame('static-bevel-45', '--color')
        self.assertIn('Unsupported Stack: unsupported modifier stack (Upstream Solidify) not evaluated; using base mesh', log)
        self.assertIn('Unsupported Width: unsupported Bevel configuration not evaluated; using base mesh', log)
        self.assertIn('Clamped Five: downstream Weighted Normal not evaluated', log)

    def test_round_profiles_and_parent_tracks(self):
        with tempfile.TemporaryDirectory() as directory:
            outputs = []
            for suffix in ('', '-zstd'):
                out = Path(directory) / ('preview' + suffix + '.mp4')
                run = subprocess.run([BIN, 'stage', 'video', FIXTURES / ('open-poly-45'+suffix+'.blend'),
                                      '--clay', '--end', '0.1', '-o', out], capture_output=True, text=True)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertIn('5 curve objects (1 sampled transforms)', run.stderr)
                outputs.append(out.read_bytes())
            self.assertEqual(*outputs)

    def test_open_poly_and_only_unsupported_curves_omitted(self):
        log = self.check_frame('open-poly-45-zstd', '--clay')
        self.assertIn('2 static mesh objects, 3 static curve objects', log)
        self.assertEqual(log.count('unsupported Blender curve'), 5)
        self.assertIn('Mixed: unsupported Blender curve (expected a 3D POLY spline)', log)
        self.assertNotIn('Hidden:', log)

    def test_disconnected_fans_use_complete_base_mesh(self):
        raw = bytearray((FIXTURES / 'static-bevel-45.blend').read_bytes())
        cube, = [owner for _, owner, code, _, _, p in blocks(raw) if code == b'ME\0\0' and b'MECube\0' in p]
        start, = [at + BHEAD.size for at, owner, _, _, _, p in blocks(raw)
                  if owner == cube and len(p) == 96 and p.startswith(struct.pack('<4i', 0, 1, 3, 2))]
        # Reverse just one face. Its corners now form isolated fans.
        struct.pack_into('<4i', raw, start, 2, 3, 1, 0)
        log = self.check_frame('static-bevel-45', '--color', data=raw)
        self.assertIn('Clamped Five: Bevel with unsupported mesh topology not evaluated; using base mesh', log)

    def test_font_and_surface_are_diagnosed_without_hiding_the_tube(self):
        raw = bytearray((FIXTURES / 'open-poly-45.blend').read_bytes())
        # Change only the Object.type tags of two already unsupported curves
        # in this frozen 4.5 save. Neither data block should be evaluated.
        for name, kind in ((b'OBCapped\0', 4), (b'OBCyclic\0', 3)):
            offset = self.member(raw, name, b'Object', b'type')
            self.assertEqual(struct.unpack_from('<h', raw, offset), (2,))
            struct.pack_into('<h', raw, offset, kind)
        log = self.check_frame('open-poly-45', '--clay', data=raw)
        self.assertIn('1 text objects omitted; font outlines not evaluated', log)
        self.assertIn('Cyclic: unsupported Blender object type 3; omitted from video preview', log)
        self.assertIn('3 static curve objects', log)

    def test_two_segment_bevel_and_render_uv(self):
        self.check_frame('two-segment-bevel-45-zstd', '--color', '--width', '528')
        self.check_frame('packed-color-45', '--color')

    def test_unsupported_resolution_does_not_drop_other_objects(self):
        raw = bytearray((FIXTURES / 'open-poly-45.blend').read_bytes())
        offset = self.member(raw, b'CUOpen tube\0', b'Curve', b'bevresol')
        struct.pack_into('<h', raw, offset, 33)
        log = self.check_frame('open-poly-45', '--clay', data=raw)
        self.assertIn('Open tube: unsupported Blender curve (bevel resolution outside 0–32)', log)
        self.assertIn('2 static mesh objects, 2 static curve objects', log)

    def test_collapsed_generated_faces_do_not_leave_partial_geometry(self):
        raw = bytearray((FIXTURES / 'static-bevel-45.blend').read_bytes())
        # A sub-float32 offset collapses generated edge strips while the
        # original cube remains intact. The complete sharp cube must win.
        offset, width = sdna_member(raw, b'BevelModifierData', b'value')[0]
        self.assertEqual(width, 4)
        self.assertAlmostEqual(struct.unpack_from('<f', raw, offset)[0], 0.48)
        struct.pack_into('<f', raw, offset, 1e-10)
        log = self.check_frame('static-bevel-45', '--color', data=raw)
        self.assertIn('Clamped Five: generated Bevel face could not be tessellated; using base mesh', log)
