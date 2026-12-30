"""Run with Python + bpy 4.5; bpy authors temporary inputs only."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_blender45_inspect import BIN


@unittest.skipUnless(importlib.util.find_spec('bpy') and shutil.which('ffmpeg'), 'requires bpy 4.5 and ffmpeg')
class Video45Motion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import bpy
        if bpy.app.version[:2] != (4, 5):
            raise unittest.SkipTest('requires bpy 4.5')
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.frame_end = 2
        scene.render.fps = 10
        camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
        scene.collection.objects.link(camera)
        scene.camera = camera
        camera.location.z = 10
        camera.data.lens = 36
        disabled = bpy.data.collections.new('Disabled')
        scene.collection.children.link(disabled)
        disabled.hide_render = True
        for x, collection in [(-3, scene.collection), (3, disabled), (0, scene.collection)]:
            mesh = bpy.data.meshes.new('Quad')
            mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
            obj = bpy.data.objects.new('Panel', mesh)
            collection.objects.link(obj)
            obj.location.x = x
            if x:
                for frame in (1, 2):
                    obj.hide_render = frame == 1
                    obj.keyframe_insert('hide_render', frame=frame)
            else:
                basis = obj.shape_key_add(name='Basis')
                key = obj.shape_key_add(name='Collapse')
                for point in key.data:
                    point.co.y = 0
                for frame in (1, 2):
                    key.value = 2 - frame
                    key.keyframe_insert('value', frame=frame)
        scene.frame_set(1)
        bpy.ops.wm.save_as_mainfile(filepath=str(cls.root / 'motion.blend'))
        for point in basis.data:
            point.co.y = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(cls.root / 'invalid.blend'))

    def test_visibility_and_shape(self):
        modes = [('--color',)]
        if os.getenv('BLOODFORGE_TEST_EGL') == '1':
            modes.append(('--lit-color', '--backend', 'egl-software'))
        if os.getenv('BLOODFORGE_TEST_STRICT_EGL') == '1':
            modes.append(('--lit-color', '--backend', 'egl'))
        for args in modes:
            for start in ('0', '0.1'):
                out = self.root / f'{args[-1]}-{start}.mp4'
                result = subprocess.run([BIN, 'stage', 'video', self.root / 'motion.blend', *args,
                                         '--width', '160', '--height', '100', '--time', start, '-o', out],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                frames = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', out, '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'])
                size = 160 * 100 * 3
                self.assertEqual(len(frames), size * (2 if start == '0' else 1))
                for i in range(0, len(frames), size):
                    visible = i + size == len(frames)
                    # Eligible unhide, both sides of the Basis diagonal, disabled unhide.
                    for x, expected in [(32, visible), (72, visible), (88, visible), (128, False)]:
                        with self.subTest(args=args, start=start, frame=i // size, x=x):
                            pos = i + (50 * 160 + x) * 3
                            delta = max(abs(frames[pos + k] - frames[i + k]) for k in range(3))
                            self.assertEqual(delta > 20, expected, delta)

    def test_invalid_basis_rejected(self):
        out = self.root / 'invalid.mp4'
        run = subprocess.run([BIN, 'stage', 'video', self.root / 'invalid.blend', '--color', '-o', out],
                             capture_output=True, text=True)
        self.assertNotEqual(run.returncode, 0)
        self.assertIn('Basis', run.stderr)
        self.assertFalse(out.exists())
