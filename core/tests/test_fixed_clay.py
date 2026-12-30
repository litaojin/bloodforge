"""Native camera-less framing against a reopened Blender fixture."""
import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zlib

from test_blend_preview import saved_scene
from test_blender45_inspect import BIN, FIXTURES
from test_preview import png_rgb

SOURCE = FIXTURES / 'fixed-clay.blend'
ORACLE = FIXTURES / 'fixed-clay-oracle.json'
SAVED = FIXTURES / 'blender45-still.blend'
# Bytes frozen at b29f86b, not generated from the candidate renderer.
SAVED_PNG_SHA256 = '6ea7cce99de4d43f15f8ed5e59116d4957759378f1a4a724e5418ecb46af6b41'
BACKGROUND = bytes((28, 31, 38))


def run_cli(directory, command, source, *args, output='still.png'):
    return subprocess.run([BIN, 'stage', command, source, *args, '-o', output],
                          cwd=directory, env={'PATH': '/nonexistent'},
                          capture_output=True, text=True, timeout=20)


def bounds(mask, width):
    points = [(i % width, i // width) for i, value in enumerate(mask) if value]
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def decode(blob):
    return zlib.decompress(base64.b64decode(blob))


class FixedClayTests(unittest.TestCase):
    def test_default_still_requires_saved_camera(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_cli(directory, 'snapshot', SOURCE, '--clay')
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertIn('Blender scene has no saved active camera; specify --camera NAME', result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_saved_camera_bytes_match_frozen_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_cli(directory, 'snapshot', SAVED, '--clay')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(hashlib.sha256((Path(directory) / 'still.png').read_bytes()).hexdigest(),
                             SAVED_PNG_SHA256)

    def test_fixed_camera_never_replaces_saved_active_camera(self):
        value = json.loads(ORACLE.read_text())['camera']
        with tempfile.TemporaryDirectory() as directory:
            result = run_cli(directory, 'snapshot', SAVED, '--clay', '--fixed-camera', value)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('saved active camera', result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_fixed_camera_refuses_inactive_scene_camera_and_camera_marker(self):
        cases = (('inactive', 'saved camera object'), ('hidden', 'saved camera object'),
                 ('marker', 'saved camera marker'))
        for mode, error in cases:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                source = Path(directory) / 'scene.blend'
                source.write_bytes(saved_scene(camera_mode=mode))
                result = run_cli(directory, 'snapshot', source, '--clay', '--fixed-camera', '1,0,5,0,0,-4,40')
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(error, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual({entry.name for entry in Path(directory).iterdir()}, {'scene.blend'})

    def test_fixed_camera_refuses_indeterminate_linked_scene_membership(self):
        value = json.loads(ORACLE.read_text())['camera']
        for kind in ('object', 'collection'):
            for library in ('present', 'detached', 'sentinel'):
                with self.subTest(kind=kind, library=library), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    source = root / 'scene.blend'
                    shutil.copyfile(FIXTURES / f'fixed-clay-linked-{kind}.blend', source)
                    lib = root / 'fixed-clay-library.blend'
                    if library == 'present':
                        shutil.copyfile(FIXTURES / lib.name, lib)
                    elif library == 'sentinel':
                        lib.write_bytes(b'Not a Blender library')
                    names = {p.name for p in root.iterdir()}
                    result = run_cli(directory, 'snapshot', source, '--clay', '--fixed-camera', value)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(f'cannot verify scene membership: linked Blender {kind}', result.stderr)
                    self.assertEqual(result.stdout, '')
                    default = run_cli(directory, 'snapshot', source, '--clay')
                    self.assertEqual(default.returncode, 1, default.stderr)
                    self.assertIn('Blender scene has no saved active camera; specify --camera NAME', default.stderr)
                    self.assertEqual(default.stdout, '')
                    self.assertEqual({p.name for p in root.iterdir()}, names)

    def test_fixed_camera_clips_at_near_and_far_on_52(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'scene.blend'
            source.write_bytes(saved_scene(camera_mode='none'))
            # Both meshes are at z=-4. Point almost straight down with a wide
            # lens near them, and a narrow lens near the far plane. Each
            # clipped frame must be empty while its nearby control is not.
            cases = (
                ('0,-.00001,-3.995,0,0,-5,178', False),
                ('0,-.00001,-3.98,0,0,-5,178', True),
                ('0,-1,9997,0,0,-4,.04', False),
                ('0,-1,9995,0,0,-4,.04', True),
            )
            for i, (camera, visible) in enumerate(cases):
                with self.subTest(camera=camera):
                    filename = f'clip-{i}.png'
                    result = run_cli(directory, 'snapshot', source, '--clay', '--fixed-camera', camera, output=filename)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    w, h, pixels = png_rgb(Path(directory) / filename)
                    self.assertEqual(pixels != BACKGROUND * (w*h), visible)

    def test_fixed_camera_rejects_bad_values(self):
        cases = (
            ('1,2,3,4,5,6', 'seven comma-separated'),
            ('1,2,3,4,5,6,40,', 'seven comma-separated'),
            ('2,,3,0,0,0,40', 'finite numbers'),
            ('nan,-8,3,0,0,0,40', 'finite numbers'),
            ('1e309,-8,3,0,0,0,40', 'finite numbers'),
            ('1e308,0,0,-1e308,0,0,40', 'direction'),
            ('1,2,3,1,2,3,40', 'eye and target must differ'),
            ('1,2,3,1,2,0,40', 'parallel to world Z'),
            ('1,2,3,0,0,0,0', 'vertical FOV'),
            ('1,2,3,0,0,0,180', 'vertical FOV'),
        )
        with tempfile.TemporaryDirectory() as directory:
            for value, error in cases:
                with self.subTest(value=value):
                    result = run_cli(directory, 'snapshot', SOURCE, '--clay', '--fixed-camera', value)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(error, result.stderr)
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(list(Path(directory).iterdir()), [])

    def test_fixed_camera_is_only_for_explicit_native_blend_clay_stills(self):
        value = json.loads(ORACLE.read_text())['camera']
        fixed = ('--fixed-camera', value)
        cases = (
            ('snapshot', SOURCE, fixed, 'requires explicit --clay'),
            ('snapshot', SOURCE, ('--color', *fixed), 'requires explicit --clay'),
            ('snapshot', SOURCE, ('--clay', '--camera', 'Other', *fixed), 'exclusive with --camera'),
            ('snapshot', SOURCE, ('--clay', *fixed, *fixed), 'duplicate option: --fixed-camera'),
            ('snapshot', SOURCE, ('--clay', *fixed, '--time', '.5'), 'only --time 0'),
            ('video', SOURCE, ('--clay', *fixed), 'unsupported native preview option: --fixed-camera'),
            ('snapshot', FIXTURES / 'nested.bfs.json', ('--clay', *fixed),
             'unsupported native preview option: --fixed-camera'),
            ('beauty', SOURCE, fixed, 'unsupported'),
            ('finals', SOURCE, fixed, 'unsupported'),
        )
        with tempfile.TemporaryDirectory() as directory:
            for command, source, args, error in cases:
                with self.subTest(command=command, args=args):
                    result = run_cli(directory, command, source, *args)
                    self.assertNotEqual(result.returncode, 0, result.stderr)
                    self.assertIn(error, result.stderr)
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(list(Path(directory).iterdir()), [])

    def test_large_faces_spend_one_tessellation_budget_per_fixed_snapshot_on_52(self):
        camera = '0,-1,1,0,0,-4,45'
        # A convex 1024-corner face charges sum(4..1024). 57 fit in 30M;
        # 58 do not. Submitting them as separate faces exercises aggregation.
        self.assertLess(57 * sum(range(4, 1025)), 30_000_000)
        self.assertGreater(58 * sum(range(4, 1025)), 30_000_000)
        for count, fails in ((58, True), (57, False)):
            with self.subTest(count=count), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / 'scene.blend'
                source.write_bytes(saved_scene(camera_mode='none', ngon_faces=count))
                result = run_cli(directory, 'snapshot', source, '--clay', '--fixed-camera', camera,
                                 '--width', '16', '--height', '12')
                self.assertEqual(result.returncode, int(fails), result.stderr)
                if fails:
                    self.assertIn('mesh tessellation work limit exceeded', result.stderr)
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(list(root.iterdir()), [source])
                else:
                    self.assertIn(f'2 mesh objects, {count*1022+1} triangles', result.stderr)

    def test_saved_camera_retains_original_face_corner_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'scene.blend'
            source.write_bytes(saved_scene(ngon_faces=1))
            result = run_cli(directory, 'snapshot', source, '--clay')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('1 mesh objects, 1 triangles', result.stderr)
            self.assertIn('1 degenerate/untessellated polygons', result.stderr)

    def test_fixed_camera_tessellates_bounded_concave_ngon(self):
        source = FIXTURES / 'fixed-clay-ngon.blend'
        expected = json.loads((FIXTURES / 'fixed-clay-ngon-oracle.json').read_text())
        with tempfile.TemporaryDirectory() as directory:
            for output in ('still.png', 'repeat.png'):
                result = run_cli(directory, 'snapshot', source, '--clay', '--fixed-camera',
                                 expected['camera'], output=output)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('1 mesh objects, 767 triangles', result.stderr)
                self.assertIn('1 degenerate/untessellated polygons', result.stderr)
            still = Path(directory) / 'still.png'
            self.assertEqual(still.read_bytes(), (Path(directory) / 'repeat.png').read_bytes())
            w, h, rgb = png_rgb(still)
            self.assertEqual((w, h), (expected['width'], expected['height']))
            mask = bytes(rgb[i:i+3] != BACKGROUND for i in range(0, len(rgb), 3))
            self.assertEqual(mask, decode(expected['mask']), 'large concave face silhouette differs')

    def test_fixed_camera_matches_blender_bounds_silhouette_and_self_occlusion(self):
        expected = json.loads(ORACLE.read_text())
        camera = expected['camera']
        before = SOURCE.read_bytes(), SOURCE.stat()
        with tempfile.TemporaryDirectory() as directory:
            result = run_cli(directory, 'snapshot', SOURCE, '--clay', '--fixed-camera', camera)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('fixed camera', result.stderr)
            self.assertIn('1 mesh objects, 6 triangles', result.stderr)
            output = Path(directory) / 'still.png'
            w, h, rgb = png_rgb(output)
            self.assertEqual((w, h), (expected['width'], expected['height']))
            pixels = [rgb[i:i+3] for i in range(0, len(rgb), 3)]
            mask = bytes(pixel != BACKGROUND for pixel in pixels)

            # Compare the measured extents with the projected Blender vertices
            # (allow for pixel centers and a pointed silhouette extremum).
            actual = bounds(mask, w)
            for i, projected in enumerate(expected['bounds']):
                self.assertAlmostEqual(actual[i] + .5, projected, delta=2.0)
            self.assertEqual(mask, decode(expected['mask']), 'silhouette differs')
            shades = decode(expected['overlap_shades'])
            self.assertEqual(len(shades), len(pixels))
            self.assertGreater(sum(bool(s) for s in shades), 300)
            self.assertEqual([pixels[i] for i, s in enumerate(shades) if s],
                             [bytes((s,)*3) for s in shades if s], 'wrong self-occlusion winner')

            repeated = run_cli(directory, 'snapshot', SOURCE, '--clay', '--fixed-camera', camera,
                               output='repeat.png')
            self.assertEqual(repeated.returncode, 0, repeated.stderr)
            self.assertEqual(output.read_bytes(), (Path(directory) / 'repeat.png').read_bytes())
        after = SOURCE.stat()
        self.assertEqual(SOURCE.read_bytes(), before[0])
        for field in ('st_ino', 'st_mtime_ns', 'st_ctime_ns'):
            self.assertEqual(getattr(before[1], field), getattr(after, field))
