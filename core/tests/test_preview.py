"""Run the compiled native preview in a PATH with no Python or Blender."""
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

CORE = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get('BLOODFORGE_CORE', CORE / 'bloodforge-core')).resolve()
ROOM = CORE.parent / 'examples' / 'room' / 'room.bfs.json'


def png_rgb(path):
    data = path.read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    offset = 8
    compressed = bytearray()
    while offset < len(data):
        size, kind = struct.unpack_from('>I4s', data, offset)
        payload = data[offset + 8:offset + 8 + size]
        assert zlib.crc32(kind + payload) == struct.unpack_from('>I', data, offset + 8 + size)[0]
        offset += size + 12
        if kind == b'IHDR':
            w, h, depth, color, compression, filters, interlace = struct.unpack('>IIBBBBB', payload)
            assert (depth, color, compression, filters, interlace) == (8, 2, 0, 0, 0)
        elif kind == b'IDAT':
            compressed.extend(payload)
        elif kind == b'IEND':
            break
    assert offset == len(data)
    raw = zlib.decompress(compressed)
    stride = w * 3 + 1
    assert len(raw) == h * stride
    assert not any(raw[::stride]), 'expected filter-free scanlines'
    return w, h, b''.join(raw[i + 1:i + stride] for i in range(0, len(raw), stride))


class PreviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)

    def run_preview(self, cmd, scene, *args, path='/nonexistent'):
        return subprocess.run([BIN, 'stage', cmd, scene, *args], cwd=self.base,
                              env={'PATH': str(path)}, capture_output=True, text=True, timeout=30)

    def success(self, result, output):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{output}\n')
        self.assertFalse(result.stderr)

    def failure(self, result, diagnostic):
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        self.assertIn(diagnostic, result.stderr)

    def scene(self, geometry, camera, **options):
        path = self.base / 'shot.BFS.JSON'
        (self.base / 'geometry.bf').write_text(geometry, encoding='utf-8')
        path.write_text(json.dumps({'version': 1, 'geometry': 'geometry.bf',
                                    'nodes': [{'name': 'Cam', 'camera': camera}],
                                    **options}), encoding='utf-8')
        return path

    def shot(self, name, geometry, camera):
        output = self.base / f'{name}.png'
        self.success(self.run_preview('snapshot', self.scene(geometry, camera),
                                      '--camera', 'Cam', '--clay', '-o', output,
                                      '--width', '96', '--height', '64'), output)
        return png_rgb(output)[2]

    def test_snapshot_renders_room_without_external_tools(self):
        output = self.base / 'room.PNG'
        result = self.run_preview('snapshot', ROOM, '--height', '108', '--output', output,
                                  '--clay', '--time', '1.5', '--camera', 'Wide', '--width', '192')
        self.success(result, output)
        w, h, rgb = png_rgb(output)
        self.assertEqual((w, h), (192, 108))
        self.assertGreater(len(set(zip(rgb[::3], rgb[1::3], rgb[2::3]))), 8)

    def test_nearer_geometry_occludes_the_farther_mesh_in_either_order(self):
        far = 'box Far 3 3 0.15\nmove Far 0 0 -5\n'
        near = 'box Near 0.85 0.85 0.1\nrotate Near 0 50 0\nmove Near 0 0 -2\n'
        camera = {'yfov_degrees': 50}
        a = self.shot('near', near, camera)
        b = self.shot('far', far, camera)
        ab = self.shot('near-then-far', near + far, camera)
        ba = self.shot('far-then-near', far + near, camera)
        center = (32 * 96 + 48) * 3
        self.assertNotEqual(a[center:center + 3], b[center:center + 3])
        self.assertEqual(ab[center:center + 3], a[center:center + 3])
        self.assertEqual(ab, ba)

    def test_triangle_crossing_near_plane_is_clipped_not_discarded(self):
        slab = 'box Slab 1.6 0.7 0.03\nrotate Slab 0 54 0\nmove Slab 0 0 -1.4\n'
        def area(rgb):
            return sum(rgb[i:i + 3] != b'\x1c\x1f\x26' for i in range(0, len(rgb), 3))

        visible = self.shot('unclipped', slab, {'znear': 0.1})
        clipped = self.shot('clipped', slab, {'znear': 1.4})
        hidden = self.shot('hidden', slab, {'znear': 3})
        self.assertEqual(area(hidden), 0)
        self.assertGreater(area(clipped), 50)
        self.assertLess(area(clipped), area(visible) * .8)

    def test_snapshot_without_clay_or_with_unknown_camera_creates_nothing(self):
        output = self.base / 'room.PNG'
        self.failure(self.run_preview('snapshot', ROOM, '-o', output, '--camera', 'Wide'), '--clay')
        self.failure(self.run_preview('snapshot', ROOM, '-o', output, '--camera', 'Missing', '--clay'),
                     'unknown camera')
        self.assertFalse(list(self.base.iterdir()))

    def test_existing_output_is_not_replaced_even_when_it_is_a_dangling_symlink(self):
        for cmd, ext in (('snapshot', 'PNG'), ('video', 'MP4')):
            output = self.base / f'room.{ext}'
            missing = self.base / 'missing'
            output.symlink_to(missing)
            result = self.run_preview(cmd, ROOM, '-o', output, '--camera', 'Wide', '--clay')
            self.failure(result, 'output already exists')
            self.assertTrue(output.is_symlink())
            self.assertFalse(missing.exists())
            output.unlink()
            output.write_bytes(b'leave this intact')
            result = self.run_preview(cmd, ROOM, '-o', output, '--camera', 'Wide', '--clay')
            self.failure(result, 'output already exists')
            self.assertEqual(output.read_bytes(), b'leave this intact')
            output.unlink()
        self.assertFalse(list(self.base.iterdir()))

    def test_video_validates_range_and_dimensions_and_cleans_up_missing_encoder(self):
        output = self.base / 'room.MP4'
        common = ('--camera', 'Wide', '--clay', '-o', output)
        self.failure(self.run_preview('video', ROOM, *common, '--width', '65'), 'even width and height')
        self.failure(self.run_preview('video', ROOM, *common, '--time', '1', '--end', '1'),
                     'end must be greater than start')
        self.failure(self.run_preview('video', ROOM, *common, '--end', '0.1'), 'ffmpeg is required')
        self.assertFalse(list(self.base.iterdir()))

    def test_video_encodes_animated_room_at_scene_fps(self):
        ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
        if not ffmpeg or not ffprobe:
            self.skipTest('ffmpeg and ffprobe are required for video verification')
        tools = self.base / 'tools'
        tools.mkdir()
        # Assert the encoder's pathname stays private while it is open for writing.
        encoder = tools / 'ffmpeg'
        encoder.write_text(f'#!{sys.executable}\n'
                           'import pathlib, os, stat, sys\n'
                           'path = pathlib.Path(sys.argv[-1].removeprefix("file:"))\n'
                           'assert path.parent.parent == pathlib.Path.cwd(), "stage on output filesystem"\n'
                           'assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700, "private stage"\n'
                           f'os.execv({ffmpeg!r}, [{ffmpeg!r}, *sys.argv[1:]])\n')
        encoder.chmod(0o700)
        output = self.base / 'room.MP4'
        result = self.run_preview('video', ROOM, '--end', '0.25', '-o', output,
                                  '--clay', '--camera', 'Follow', '--width', '160', '--height', '90', path=tools)
        self.success(result, output)
        self.assertCountEqual(self.base.iterdir(), [tools, output])
        probe = subprocess.check_output([ffprobe, '-v', 'error', '-select_streams', 'v:0',
                                         '-count_frames', '-show_streams', '-of', 'json', output])
        stream, = json.loads(probe)['streams']
        with ROOM.open() as authored:
            fps = json.load(authored)['fps']
        self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height']),
                         ('h264', 'yuv420p', 160, 90))
        self.assertEqual(stream['r_frame_rate'], f'{fps}/1')
        self.assertEqual(int(stream['nb_read_frames']), (fps + 3) // 4)
        hashes = subprocess.check_output([ffmpeg, '-v', 'error', '-i', output, '-f', 'framemd5', '-'])
        frames = [line.split(b',')[-1].strip() for line in hashes.splitlines() if not line.startswith(b'#')]
        self.assertGreater(len(set(frames)), 1)


if __name__ == '__main__':
    unittest.main()
