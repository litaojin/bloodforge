"""Run the native video admission CLI without Blender, graphics or an encoder."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import unittest

from test_blend_inspect import BIN
from test_blend_video_poly import sdna_member
from test_blender_lts import run

FIXTURES = Path(__file__).with_name('fixtures').resolve()
FFMPEG = shutil.which('ffmpeg')
FFPROBE = shutil.which('ffprobe')
STRACE = shutil.which('strace')
ZSTD = shutil.which('zstd')


class BlendVideoPreflight(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)

    def run_cli(self, verb, src, *args, env=None):
        return sp.run([BIN, 'stage', verb, src, *args], cwd=self.cwd, env=env,
                      capture_output=True, text=True, timeout=30)

    def preflight(self, src, *args, status=0, env=None):
        before = hashlib.sha256(src.read_bytes()).digest() if src.exists() else None
        files = sorted(self.cwd.iterdir())
        result = self.run_cli('preflight', src, *args, env=env or {'PATH': '/nonexistent'})
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(sorted(self.cwd.iterdir()), files)
        if before is not None:
            self.assertEqual(hashlib.sha256(src.read_bytes()).digest(), before)
        self.assertEqual(len(result.stdout.splitlines()), 1, result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report['schema_version'], 1)
        self.assertEqual(report['mode'], args[0][2:])
        self.assertEqual(report['admitted'], status == 0)
        return report

    def test_static_without_encoder_or_output(self):
        src = FIXTURES / 'video-folded-quad.blend'
        report = self.preflight(src, '--color', '--width', '160', '--height', '96')
        self.assertEqual(report['clip']['width'], 160)
        self.assertEqual(report['clip']['height'], 96)
        self.assertIsNone(report['diagnostic'])
        self.assertIsNone(report['context'])

    @unittest.skipUnless(ZSTD, 'requires zstd to edit a saved label in a temporary raw copy')
    def test_reports_saved_object_and_modifier_safely(self):
        src = self.cwd / 'control-names.blend'
        raw = run(ZSTD, '-dc', FIXTURES / 'video-bevel-unsupported.blend')
        self.assertGreater(raw.count(b'OBFold\0'), 0)
        src.write_bytes(raw.replace(b'OBFold\0', b'OBF\n\x1bd\0'))
        report = self.preflight(src, '--color', status=1)
        self.assertIn('unsupported Bevel configuration', report['diagnostic'])
        self.assertEqual(report['context']['object'], r'F\n\x1bd')
        self.assertEqual(report['context']['modifier'], 'Saved roundover')
        self.assertIsNone(report['context']['action'])
        self.assertIsNone(report['clip'])
        self.compare_refusal(src, ('--color',), report)

    def compare_refusal(self, src, args, report):
        output = self.cwd / 'refused.mp4'
        before = sorted(self.cwd.iterdir())
        result = self.run_cli('video', src, *args, '--timings', '-o', output)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertIn(report['diagnostic'], result.stderr)
        self.assertNotIn('encoder_start', result.stderr)
        self.assertNotIn('egl_init', result.stderr)
        self.assertEqual(sorted(self.cwd.iterdir()), before)
        return result

    def test_camera_object_action_is_reported_for_fractional_keys(self):
        src = FIXTURES / 'camera-video-fractional.blend'
        report = self.preflight(src, '--color', status=1)
        self.assertIn('only whole-frame camera keys are supported', report['diagnostic'])
        self.assertEqual(report['context'], dict(object='Animated perspective',
                                                 action='Animated perspectiveAction', modifier=None))
        self.compare_refusal(src, ('--color',), report)

    def test_camera_data_action_is_reported_when_both_owners_are_animated(self):
        src = FIXTURES / 'camera-video-lens.blend'
        report = self.preflight(src, '--color', status=1)
        self.assertIn('Camera data animation and drivers are not supported', report['diagnostic'])
        self.assertEqual(report['context'], dict(object='Animated perspective',
                                                 action='Lens-only action', modifier=None))
        self.compare_refusal(src, ('--color',), report)

    def test_unrelated_camera_refusal_does_not_report_saved_action(self):
        src = FIXTURES / 'camera-video-parent.blend'
        report = self.preflight(src, '--color', status=1)
        self.assertIn('camera must be unparented and unconstrained', report['diagnostic'])
        self.assertEqual(report['context'], dict(object='Animated perspective', action=None, modifier=None))
        self.compare_refusal(src, ('--color',), report)

    @unittest.skipUnless(ZSTD, 'requires zstd to edit a mesh count in a temporary raw copy')
    def test_geometry_cache_failure_is_scene_refusal(self):
        src = self.cwd / 'bad-face-count.blend'
        raw = bytearray(run(ZSTD, '-dc', FIXTURES / 'video-folded-quad.blend'))
        count_fields = sdna_member(raw, b'Mesh', b'totpoly')
        mesh_ids = sdna_member(raw, b'Mesh', b'id')
        (at, size), = [(at, size) for (at, size), (id_at, id_size) in zip(count_fields, mesh_ids)
                       if b'MEFolded Quad\0' in raw[id_at:id_at+id_size]]
        self.assertEqual((size, struct.unpack_from('<i', raw, at)[0]), (4, 1))
        struct.pack_into('<i', raw, at, -1)
        src.write_bytes(raw)
        report = self.preflight(src, '--color', status=1)
        self.assertEqual(report['diagnostic'], 'invalid Blender mesh geometry counts')
        self.assertEqual(report['context']['object'], 'Folded Quad')
        result = self.compare_refusal(src, ('--color',), report)
        timings = [json.loads(line.removeprefix('bloodforge timing: '))
                   for line in result.stderr.splitlines() if line.startswith('bloodforge timing: ')]
        self.assertIn(('geometry_cache', False), [(item['stage'], item['ok']) for item in timings])

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires MP4 encoder and independent probe')
    def test_trim_excludes_unsupported_saved_cut(self):
        src = FIXTURES / 'camera-cuts-orthographic.blend'
        args = ('--clay', '--width', '160', '--height', '96')
        rejected = self.preflight(src, *args, status=1)
        self.assertEqual(rejected['context']['object'], 'Fixed tight')
        self.assertIn('requires a perspective camera', rejected['diagnostic'])
        self.compare_refusal(src, args, rejected)
        trimmed = (*args, '--time', '.5', '--end', '2')
        report = self.preflight(src, *trimmed)
        self.assertEqual(report['clip'], dict(first_frame=23, last_frame=28, frames=6,
                                              fps=4, width=160, height=96, cameras=2))
        self.compare_video(src, trimmed, report, self.cwd / 'trim.mp4')

    def test_shared_dimensions_range_and_camera_validation(self):
        src = FIXTURES / 'video-folded-quad.blend'
        for flags, reason in ((('--width', '161', '--height', '96'), 'even width and height'),
                              (('--time', '.01'), '--time must align'),
                              (('--end', '2'), 'within the saved scene duration'),
                              (('--camera', 'any'), 'omit --camera')):
            with self.subTest(flags=flags):
                args = ('--color', *flags)
                report = self.preflight(src, *args, status=1)
                self.assertIn(reason, report['diagnostic'])
                self.assertIsNone(report['context'])
                self.compare_refusal(src, args, report)

    def test_argument_errors_and_unreadable_input(self):
        src = self.cwd / 'missing.blend'
        for args in ((), ('--lit-color',), ('--layout',), ('--color', '-o', 'unused.mp4'), ('--clay', '--color'),
                     ('--color', '--backend', 'egl'), ('--color', '--width', 'no')):
            with self.subTest(args=args):
                result = self.run_cli('preflight', src, *args)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, '')
        result = self.run_cli('preflight', src.with_suffix('.bfs.json'), '--color')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, '')
        report = self.preflight(src, '--color', status=1)
        self.assertIn('unable to read', report['diagnostic'])
        src.write_bytes(b'not a Blender container')
        self.assertIsNone(self.preflight(src, '--color', status=1)['context'])

    def test_data_modes_are_still_not_preflight_options(self):
        src = FIXTURES / 'camera-cuts-three-shot.blend'
        for flag in ('--linear-depth', '--camera-normals', '--object-ids'):
            with self.subTest(flag=flag):
                result = self.run_cli('preflight', src, flag)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(f'{flag} does not apply to video preflight', result.stderr)
                self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.cwd.iterdir()), [])

    def test_argv_diagnostic_escapes_controls_only_in_preflight(self):
        src = FIXTURES / 'video-folded-quad.blend'
        flag = '--unknown\n\x1bé\u2028'
        preflight = self.run_cli('preflight', src, '--color', flag)
        self.assertEqual(preflight.returncode, 2)
        self.assertEqual(preflight.stdout, '')
        self.assertEqual(preflight.stderr,
                         'bloodforge stage preflight: unsupported native preview option: '
                         '--unknown\\n\\x1bé\\u{2028}\n')
        video = self.run_cli('video', src, '--color', flag)
        self.assertEqual(video.returncode, 2)
        self.assertEqual(video.stdout, '')
        self.assertEqual(video.stderr, f'bloodforge stage: unsupported native preview option: {flag}\n')

    @unittest.skipUnless(STRACE and sys.platform.startswith('linux'), 'requires Linux strace')
    def test_lit_preflight_does_not_load_graphics_or_start_processes(self):
        src = FIXTURES / 'video-folded-quad.blend'
        args = ('--lit-color', '--backend', 'egl')
        result = sp.run([STRACE, '-f', '-e', 'trace=%process,%file', BIN, 'stage', 'preflight', src, *args],
                        cwd=self.cwd, env={'PATH': '/nonexistent'}, capture_output=True,
                        text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['admitted'])
        self.assertEqual(result.stderr.count('execve('), 1, result.stderr)
        self.assertNotRegex(result.stderr, r'execveat\(|(?:v?fork|clone3?)\(|ffmpeg|libEGL|libGL|/dev/dri|mkdir|O_WRONLY|O_RDWR')
        self.assertEqual(list(self.cwd.iterdir()), [])

    def compare_video(self, src, args, report, output):
        self.assertTrue(FFMPEG and FFPROBE, 'requires FFmpeg and ffprobe')
        result = self.run_cli('video', src, *args, '-o', output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{output}\n')
        self.assertEqual(list(self.cwd.glob('.bloodforge-preview*')), [])
        info = json.loads(run(FFPROBE, '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                              '-show_entries', 'stream=codec_name,width,height,nb_read_frames,r_frame_rate',
                              '-of', 'json', output))
        clip = report['clip']
        self.assertEqual(info['streams'], [dict(codec_name='h264', width=clip['width'], height=clip['height'],
                                                nb_read_frames=str(clip['frames']), r_frame_rate=f"{clip['fps']}/1")])
        return result

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'set BLENDER52_LTS to author 5.2.6 video cases')
    def test_blender52_raw_and_zstd_admission(self):
        inputs = self.cwd / 'inputs'
        inputs.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        env.update(HOME=str(self.cwd), LC_ALL='C', **{
            f'XDG_{key}_HOME': str(self.cwd / key.lower()) for key in ('CONFIG', 'CACHE', 'DATA')
        })
        run(Path(os.environ['BLENDER52_LTS']).resolve(), '--background', '--factory-startup',
            '--disable-autoexec', '--threads', '2', '--python-exit-code', '71', '--python',
            FIXTURES / 'author_blender52_egl.py', '--', inputs, env=env)
        color = ('--color',)
        lit = ('--lit-color', '--backend', 'egl-software')
        clay = ('--clay',)
        trim = ('--time', str(1/24), '--end', str(5/24), '--width', '160', '--height', '96')
        scene_cases = (
            ('static', clay, (), None, None),
            ('cut', color, trim, None, None),
            ('cut', lit, trim, None, None),
            ('cut', clay, trim, None, None),
            ('rotation', clay, trim, 'supports only location keys', ('Caster', 'Caster Position', None)),
            ('rotation', color, trim, 'supports only location keys', ('Caster', 'Caster Position', None)),
            ('rotation', lit, trim, 'supports only location keys', ('Caster', 'Caster Position', None)),
            ('modifier', color, trim, 'unsupported modifier stack', ('Receiver', None, 'Saved Subdivision')),
            ('modifier', lit, trim, 'unsupported modifier stack', ('Receiver', None, 'Saved Subdivision')),
            ('animated-modifier', color, trim, 'animated meshes must have no modifiers',
             ('Caster', 'Caster Position', 'Animated Subdivision')),
            ('animated-modifier', clay, trim, 'animated meshes must have no modifiers',
             ('Caster', 'Caster Position', 'Animated Subdivision')),
        )
        for kind, mode, window, diagnostic, context in scene_cases:
            reports = []
            for encoding, magic in (('raw', b'BLENDER17-01v0502'), ('zstd', b'\x28\xb5\x2f\xfd')):
                src = inputs / f'{kind}-{encoding}.blend'
                with self.subTest(kind=kind, mode=mode, encoding=encoding):
                    self.assertTrue(src.read_bytes().startswith(magic))
                    args = (*mode, *window)
                    report = self.preflight(src, *args, status=int(diagnostic is not None))
                    self.assertEqual(report['backend'], 'egl-software' if mode == lit else 'cpu')
                    reports.append(report)
                    if diagnostic:
                        self.assertIn(diagnostic, report['diagnostic'])
                        self.assertEqual(report['context'], dict(zip(('object', 'action', 'modifier'), context)))
                        self.compare_refusal(src, args, report)
                        continue
                    self.assertIsNone(report['context'])
                    self.assertEqual(report['clip'], dict(first_frame=12 if window else 11,
                                                          last_frame=15 if window else 16, frames=4 if window else 6,
                                                          fps=24, width=160, height=96, cameras=2 if window else 1))
                    if FFMPEG and FFPROBE and (mode != lit or os.getenv('BLOODFORGE_TEST_EGL') == '1'):
                        output = self.cwd / f'{kind}-{mode[0][2:]}-{encoding}.mp4'
                        result = self.compare_video(src, args, report, output)
                        self.assertEqual('EGL software' in result.stderr, mode == lit)
            if len(reports) == 2:
                self.assertEqual(*reports, 'encoding must not change admission')
