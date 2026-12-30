"""Independent decoded video checks against evaluated Blender loop triangles."""
import json
import os
import struct
import subprocess
import unittest

import test_blend_video
from test_blend_video import BIN, FIXTURES, FFMPEG, FFPROBE

# Use the existing native CLI harness without inheriting or recollecting its tests.


def sdna_member(data, typename, member):
    """Return member offsets for the tracked raw 4.5 and 5.2 fixtures."""
    legacy = data.startswith(b'BLENDER-v405')
    assert legacy or data.startswith(b'BLENDER17-01v0502')
    at, blocks = (12 if legacy else 17), []
    while at < len(data):
        if legacy:
            code, size, _, schema, count = struct.unpack_from('<4siQii', data, at)
            at += 24
        else:
            code, schema, _, size, count = struct.unpack_from('<4siQqq', data, at)
            at += 32
        if code == b'DNA1':
            dna = data[at:at+size]
        else:
            blocks.append((at, schema, count))
        at += size
    at = 4
    tables = []
    for tag in (b'NAME', b'TYPE'):
        assert dna[at:at+4] == tag
        count, = struct.unpack_from('<I', dna, at+4)
        table = dna[at+8:].split(b'\0', count)[:count]
        tables.append(table)
        at = (at + 8 + sum(len(s)+1 for s in table) + 3) & ~3
    names, types = tables
    assert dna[at:at+4] == b'TLEN'
    widths = struct.unpack_from(f'<{len(types)}H', dna, at+4)
    at = (at + 4 + 2*len(types) + 3) & ~3
    assert dna[at:at+4] == b'STRC'
    count, = struct.unpack_from('<I', dna, at+4)
    at += 8
    for schema in range(count):
        t, n = struct.unpack_from('<HH', dna, at)
        at += 4
        if types[t] == typename:
            off = 0
            for field, name in struct.iter_unpack('<HH', dna[at:at+4*n]):
                field_name = names[name]
                if field_name == member:
                    return [(start + j*widths[t] + off, widths[field])
                            for start, i, rows in blocks if i == schema for j in range(rows)]
                stem, *shape = field_name.split(b'[')
                size = 8 if b'*' in stem else widths[field]
                for dim in shape:
                    size *= int(dim.rstrip(b']'))
                off += size
            break
        at += 4*n
    raise AssertionError((typename, member))


class StaticPolyVideoTests(unittest.TestCase):
    setUp = test_blend_video.BlendVideoTests.setUp
    run_video = test_blend_video.BlendVideoTests.run_video

    def run_poly(self, fixture, *args, **kwargs):
        return self.run_video(fixture, *args, prefix='video-poly', **kwargs)

    def oracle(self, label):
        return json.loads((FIXTURES / 'video-poly-oracle.json').read_text())[label]

    def check_clip(self, rows, clay, mesh_only=False, lit_material=False):
        width, height = 240, 160
        ffprobe = subprocess.check_output([FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                                           '-count_frames', '-show_frames', '-show_entries',
                                           'stream=codec_name,width,height,avg_frame_rate,nb_read_frames:frame=best_effort_timestamp_time',
                                           '-of', 'json', self.output])
        probe = json.loads(ffprobe)
        self.assertEqual(probe['streams'], [dict(codec_name='h264', width=width, height=height,
                                                 avg_frame_rate='4/1', nb_read_frames=str(len(rows)))])
        self.assertEqual([float(f['best_effort_timestamp_time']) for f in probe['frames']],
                         [i/4 for i in range(len(rows))])
        rgb = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.output,
                                       '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        stride = width*height*3
        self.assertEqual(len(rgb), stride*len(rows))
        for i, row in enumerate(rows):
            frame = rgb[i*stride:(i+1)*stride]
            bg = frame[:3]
            mask = {y*width+x for y, a, b in row['mask_runs'] for x in range(a, b)}
            actual = {j for j in range(width*height)
                      if sum(abs(frame[3*j+k]-bg[k]) for k in range(3)) > 52}
            if mesh_only or any(len(p) == 4 for samples in row['witnesses'].values() for p in samples):
                # Chroma subsampling shifts the RGB threshold near narrow
                # silhouettes and saturated swatches. Allow only a one-pixel halo.
                neighbors = [y*width+x for y in (-1, 0, 1) for x in (-1, 0, 1)]
                interior = {p for p in mask if all(p+d in mask for d in neighbors)}
                halo = {p+d for p in mask for d in neighbors}
                self.assertGreaterEqual(len(interior & actual)/len(interior), .99, (i, row['camera']))
                self.assertGreaterEqual(len(actual & halo)/len(actual), .99, (i, row['camera']))
            else:
                self.assertGreater(len(actual & mask)/len(actual | mask), .96, (i, row['camera']))
            for key, pixels in row['witnesses'].items():
                for x, y, shade, *swatch in pixels:
                    j = 3*(y*width+x)
                    red, green, blue = frame[j:j+3]
                    if clay:
                        self.assertLessEqual(max(abs(c-shade) for c in (red, green, blue)), 12, (i, key, x, y))
                    elif swatch:
                        if lit_material:
                            pixel = (red, green, blue)
                            high = [c for c, expected in zip(pixel, swatch[0]) if expected >= 200]
                            low = [c for c, expected in zip(pixel, swatch[0]) if expected < 200]
                            self.assertGreater(min(high) - max(low), 25, (i, key, pixel, swatch))
                        else:
                            self.assertLessEqual(max(abs(c-expected) for c, expected in
                                                     zip((red, green, blue), swatch[0])), 17, (i, key, swatch))
                    elif key.startswith('Quad'):
                        self.assertGreater(red - max(green, blue), 32, (i, key, x, y))
                    else:
                        self.assertLess(max(red, blue, green) - min(red, blue, green), 22, (i, key, x, y))
                        self.assertGreater(sum(abs(c-b) for c, b in zip((red, green, blue), bg)), 52, (i, key, x, y))

    def assert_preview(self, fixture, mode, *flags, rows):
        result = self.run_poly(fixture, *flags, '--timings', mode=mode)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(self.output))
        self.assertIn('3 static curve objects', result.stderr)
        phase = 'bloodforge timing: '
        timings = [json.loads(l[len(phase):]) for l in result.stderr.splitlines() if l.startswith(phase)]
        self.assertEqual(sum(r['stage'] == 'geometry_cache' for r in timings), 1)
        self.assertTrue(all(r['ok'] for r in timings))
        if mode == '--lit-color':
            self.assertEqual([r['frame'] for r in timings if r['stage'] == 'egl_render'], list(range(len(rows))))
        self.check_clip(rows, mode == '--clay', lit_material=mode == '--lit-color')
        return result

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_round_poly_cpu_preview_at_moving_cameras_and_cut(self):
        for mode in ('--clay', '--color'):
            with self.subTest(mode=mode):
                self.assert_preview('raw', mode, rows=self.oracle('visible'))
                raw_mp4 = self.output.read_bytes()
                self.output.unlink()
                self.assert_preview('zstd', mode, rows=self.oracle('visible'))
                self.assertEqual(self.output.read_bytes(), raw_mp4)
                self.output.unlink()
                self.assert_preview('zstd', mode, '--time', '.5', '--end', '1.01', rows=self.oracle('visible')[2:5])
                self.output.unlink()

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and FFMPEG and FFPROBE, 'opt in to software EGL')
    def test_round_poly_software_egl_preview(self):
        result = self.assert_preview('zstd', '--lit-color', '--backend', 'egl-software', rows=self.oracle('visible'))
        self.assertIn('EGL software', result.stderr)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and FFMPEG, 'opt in to software EGL')
    def test_curve_triangles_charge_existing_egl_clip_limit(self):
        short = self.run_poly('clip-limit', '--end', '.25', '--backend', 'egl-software', mode='--lit-color')
        self.assertEqual(short.returncode, 0, short.stderr)
        self.output.unlink()
        long = self.run_poly('clip-limit', '--timings', '--backend', 'egl-software', mode='--lit-color')
        self.assert_refused(long, 'EGL video triangle work limit exceeded')
        self.assertNotIn('"stage":"encoder_start"', long.stderr)

    def check_reused_draw(self, mode, frames, *flags):
        width, height = 48, 32
        result = self.run_poly('fixed-clip-limit', '--timings', '--width', str(width), '--height', str(height),
                               *flags, mode=mode)
        self.assertEqual(result.returncode, 0, result.stderr)
        phase = 'bloodforge timing: '
        timings = [json.loads(l[len(phase):]) for l in result.stderr.splitlines() if l.startswith(phase)]
        self.assertTrue(all(r['ok'] for r in timings))
        self.assertEqual([r['frame'] for r in timings if r['stage'] in ('raster', 'egl_render')], [0])
        self.assertEqual([r['frame'] for r in timings if r['stage'] == 'encoder_write'], list(range(frames)))
        probe = json.loads(subprocess.check_output([FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                                                    '-count_frames', '-show_frames', '-show_entries',
                                                    'stream=codec_name,width,height,nb_read_frames:frame=best_effort_timestamp_time',
                                                    '-of', 'json', self.output]))
        self.assertEqual(probe['streams'], [dict(codec_name='h264', width=width, height=height,
                                                 nb_read_frames=str(frames))])
        self.assertEqual([float(f['best_effort_timestamp_time']) for f in probe['frames']],
                         [i/4 for i in range(frames)])
        data = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.output,
                                        '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        n = width*height*3
        self.assertEqual(len(data), n*frames)
        reference = data[:n]
        # Encoder inter-frame decisions may introduce small reconstructed RGB
        # variation even though all submitted source RGB frames are identical.
        self.assertGreater(max(reference)-min(reference), 50)
        for i in (frames//2, frames-1):
            self.assertLess(sum(abs(a-b) for a,b in zip(reference, data[i*n:(i+1)*n]))/n, 2)

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_fixed_curve_clip_draws_once_in_cpu_modes(self):
        for mode in ('--clay', '--color'):
            with self.subTest(mode=mode):
                try:
                    self.check_reused_draw(mode, 3, '--end', '.75')
                finally:
                    self.output.unlink(missing_ok=True)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and FFMPEG and FFPROBE, 'opt in to software EGL')
    def test_fixed_curve_clip_charges_only_the_actual_egl_draw(self):
        self.check_reused_draw('--lit-color', 1800, '--backend', 'egl-software')

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_STRICT_EGL') == '1' and FFMPEG and FFPROBE, 'opt in to native EGL')
    def test_round_poly_strict_hardware_egl_preview(self):
        result = self.assert_preview('zstd', '--lit-color', '--backend', 'egl', rows=self.oracle('visible'))
        self.assertIn('EGL hardware', result.stderr)
        self.assertIn('/dev/dri/renderD', result.stderr)
        self.assertNotIn('llvmpipe', result.stderr.lower())

    def assert_refused(self, result, reason):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertIn(reason, result.stderr)
        self.assertEqual(set(self.cwd.iterdir()), {self.source, self.cwd / 'tools'})

    def test_visible_unsupported_curve_refuses_before_encoder_or_egl(self):
        for mode, flags in (('--clay', ()), ('--color', ()), ('--lit-color', ('--backend', 'egl'))):
            with self.subTest(mode=mode):
                result = self.run_poly('unsupported', '--timings', *flags, mode=mode, env={'PATH': '/nonexistent'})
                self.assert_refused(result, 'open splines must have end caps')
                self.assertNotIn('"stage":"egl_init"', result.stderr)
                self.assertNotIn('"stage":"encoder_start"', result.stderr)

    def test_parented_curve_is_outside_the_preview_profile(self):
        self.assert_refused(self.run_poly('parented', mode='--color', env={'PATH': '/nonexistent'}),
                            'parented or tracked curve transforms')

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_curve_saved_material_slots_preserve_depth_and_color(self):
        rows = self.oracle('material')
        for mode in ('--clay', '--color'):
            with self.subTest(mode=mode):
                self.assert_preview('material', mode, rows=rows)
                self.output.unlink()

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and FFMPEG and FFPROBE, 'opt in to software EGL')
    def test_curve_saved_material_slots_in_software_egl_color(self):
        result = self.assert_preview('material', '--lit-color', '--backend', 'egl-software', rows=self.oracle('material'))
        self.assertIn('EGL software', result.stderr)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_STRICT_EGL') == '1' and FFMPEG and FFPROBE, 'opt in to native EGL')
    def test_curve_saved_material_slots_in_strict_egl_color(self):
        result = self.assert_preview('material', '--lit-color', '--backend', 'egl', rows=self.oracle('material'))
        self.assertIn('EGL hardware', result.stderr)
        self.assertIn('/dev/dri/renderD', result.stderr)
        self.assertNotIn('llvmpipe', result.stderr.lower())

    def test_curve_generated_geometry_limit_is_checked_before_reading_points(self):
        data = bytearray((FIXTURES / 'video-poly-raw.blend').read_bytes())
        at, width = sdna_member(data, b'Nurb', b'pntsu')[0]
        self.assertEqual(width, 4)
        struct.pack_into('<i', data, at, 2**31 - 1)
        self.source.write_bytes(data)
        result = subprocess.run([BIN, 'stage', 'video', self.source, '--clay', '-o', self.output],
                                cwd=self.cwd, env={'PATH': '/nonexistent'}, text=True, capture_output=True, timeout=30)
        self.assert_refused(result, 'curve exceeds geometry limits')
        self.assertEqual(self.source.read_bytes(), data)

    def test_visible_curve_remains_unsupported_for_numeric_passes_layout_and_finals(self):
        for mode, suffix in (('--linear-depth', '.bdepth'), ('--camera-normals', '.bnormals'),
                             ('--object-ids', '.bids'), ('--layout', '.mp4')):
            with self.subTest(mode=mode):
                self.output = self.output.with_suffix(suffix)
                self.assert_refused(self.run_poly('raw', mode=mode), 'only static mesh geometry is supported')
        result = subprocess.run([BIN, 'stage', 'finals', self.source, '--probe'],
                                cwd=self.cwd, env={'PATH': '/nonexistent'}, text=True, capture_output=True, timeout=30)
        self.assert_refused(result, 'only static mesh geometry is supported')

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_hidden_curve_keeps_mesh_only_preview_and_timeline(self):
        result = self.run_poly('hidden', mode='--color')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('1 static mesh objects)', result.stderr)
        self.assertNotIn('curve objects', result.stderr)
        self.check_clip(self.oracle('hidden'), False, mesh_only=True)
