"""Blender-independent project inspection, interchange and preview commands."""
import argparse
import contextlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from stage.scene import load_project, world_matrices

ROOT = Path(__file__).resolve().parents[1]


def input_scene(path, core, *, legacy_blend_only=False):
    if path.suffix.lower() == '.blend':
        # Check compression/header before attempting SDNA access.
        with path.open('rb') as stream:
            magic = stream.read(7)
        if magic != b'BLENDER' and not magic.startswith((b'\x28\xb5\x2f\xfd', b'\x1f\x8b')):
            raise ValueError('invalid Blender file header')
        from stage.blend_scene import read_blend
        return read_blend(path, legacy_only=legacy_blend_only)
    if path.suffix.lower() == '.glb':
        from stage.glb import read_glb
        return read_glb(path)
    if path.name.lower().endswith('.bfs.json'):
        return load_project(path, core)
    raise ValueError('input must be a .bfs.json scene project, .blend native file or .glb exchange file')


@contextlib.contextmanager
def stage_output(path):
    if os.path.lexists(path):
        raise ValueError(f'output already exists: {path}')
    with tempfile.TemporaryDirectory(dir=path.parent, prefix='.bloodforge-stage-') as temp:
        staging = Path(temp).resolve() / path.name
        yield staging
        if not staging.is_file() or not staging.stat().st_size:
            raise ValueError('no output was generated')
        os.link(staging, path)


def inspect(scene, time):
    return {'axis_up': 'Z', 'unit': 'm', 'fps': scene['fps'], 'duration': scene['duration'], 'time': time,
            'nodes': len(scene['nodes']), 'meshes': sum('mesh' in n for n in scene['nodes']),
            'cameras': [n['name'] for n in scene['nodes'] if 'camera' in n],
            'lights': [n['name'] for n in scene['nodes'] if 'light' in n],
            'textures': sorted(scene['textures']), 'tracks': len(scene['tracks']),
            'positions': {name: [matrix[i][3] for i in range(3)] for name, matrix in world_matrices(scene, time).items()}}


def beauty_frame(scene, args, time, world, seed=0):
    try:
        from stage.beauty import render_beauty
        return render_beauty(scene, args.camera, time, args.width, args.height,
                             spp=args.spp, exposure=args.exposure, max_depth=args.depth, seed=seed, world=world,
                             denoise=args.denoise)
    except ModuleNotFoundError as exc:
        if exc.name in ('mitsuba', 'drjit'):
            raise ValueError('beauty rendering requires Mitsuba; run make beauty-setup') from exc
        raise


def video(scene, args, path, world=None):
    from stage.render import render_frame
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise ValueError('ffmpeg is required for MP4 encoding (not for snapshots)')
    fps = scene['fps']
    end = scene['duration'] if args.end is None else args.end
    if not math.isfinite(end) or not 0 <= args.time < end <= scene['duration']:
        raise ValueError('video end must be greater than start and within the scene duration')
    frames = math.ceil((end - args.time) * fps - 1e-9)
    if frames < 1:
        raise ValueError('video span is shorter than the minimum frame interval')
    if args.width % 2 or args.height % 2:
        raise ValueError('MP4 requires even width and height')
    command = [ffmpeg, '-nostdin', '-v', 'error', '-f', 'rawvideo', '-pixel_format', 'rgb24',
               '-video_size', f'{args.width}x{args.height}', '-framerate', str(fps), '-i', 'pipe:0',
               '-threads', '4', '-an', '-c:v', 'libx264', '-preset', 'fast', '-crf', '19', '-pix_fmt', 'yuv420p',
               '-movflags', '+faststart', str(path)]
    with tempfile.TemporaryFile() as stderr, subprocess.Popen(command, stdin=subprocess.PIPE, stderr=stderr) as child:
        try:
            for i in range(frames):
                time = args.time+i/fps
                if args.beauty:
                    image = beauty_frame(scene, args, time, world, seed=i)
                else:
                    image = render_frame(scene, args.camera, time, args.width, args.height, clay=args.clay)
                child.stdin.write(image.convert('RGB').tobytes())
            child.stdin.close()
        except BrokenPipeError:
            pass
        except BaseException:
            child.kill()
            raise
        if child.wait():
            stderr.seek(0)
            raise ValueError(stderr.read().decode('utf-8', 'replace').strip() or 'MP4 encoder failed')


def main(argv=None):
    parser = argparse.ArgumentParser(prog='bloodforge stage', description=__doc__)
    parser.add_argument('--version', action='version', version='BloodForge Stage 0.4.0')
    parser.add_argument('--core', type=Path, default=ROOT / 'bin' / 'bloodforge', help=argparse.SUPPRESS)
    modes = parser.add_subparsers(dest='verb', required=True)
    color_compat = os.environ.get('BLOODFORGE_LEGACY_COLOR_SNAPSHOT') == '1'
    for name in ('inspect', 'export', 'snapshot', 'video', 'beauty'):
        cmd = modes.add_parser(name)
        cmd.add_argument('source', type=Path)
        if name != 'export':
            cmd.add_argument('--time', type=float, default=0, help='snapshot/inspection time or video start in seconds')
        if name != 'inspect':
            cmd.add_argument('-o', '--output', required=True, type=Path)
        if name in ('snapshot', 'video', 'beauty'):
            cmd.add_argument('--camera', help='camera name; defaults to the active camera for .blend')
            cmd.add_argument('--width', type=int, help='output width, default 640')
            cmd.add_argument('--height', type=int, help='output height; preserves .blend aspect unless overridden')
            if name != 'beauty':
                cmd.add_argument('--clay', action='store_true', help='replace all materials by a single clay shade')
            if name == 'snapshot' and color_compat:
                # The native launcher requests this only on a compatibility exit.
                cmd.add_argument('--color', action='store_true', help=argparse.SUPPRESS)
        if name in ('inspect','beauty','video'):
            cmd.add_argument('--look', type=Path, help='JSON beauty-render overrides and assets')
        if name in ('beauty', 'video'):
            cmd.add_argument('--spp', type=int, default=32, help='path-traced samples per pixel')
            cmd.add_argument('--denoise', action='store_true', help='apply CPU OIDN to the linear HDR render')
            cmd.add_argument('--exposure', type=float, default=0., help='path-traced exposure in stops')
            cmd.add_argument('--depth', type=int, default=8, help='maximum path depth')
        if name == 'video':
            cmd.add_argument('--end', type=float, help='exclusive end time in seconds')
            cmd.add_argument('--beauty', action='store_true', help='use path tracing instead of fast preview')
    args = parser.parse_args(argv)
    try:
        if args.verb == 'video' and args.denoise and not args.beauty:
            raise ValueError('--denoise requires --beauty for video')
        if args.verb == 'export' and (args.source.suffix.lower() == '.blend' or args.output.suffix.lower() == '.blend'):
            raise ValueError('native .blend support is read-only: inspect or render; native export is not implemented')
        legacy_blend_only = (args.verb == 'beauty' and
                             os.environ.get('BLOODFORGE_LEGACY_BEAUTY_ONLY') == '1' and
                             not (math.isfinite(args.time) and args.time > 0))
        scene = input_scene(args.source, args.core, legacy_blend_only=legacy_blend_only)
        world = scene.get('world')
        native = scene.get('blend_report')
        if getattr(args, 'look', None) is not None:
            if args.verb == 'video' and not args.beauty:
                raise ValueError('video --look requires --beauty')
            from stage.look import apply_look
            scene, look_world = apply_look(scene, args.look)
            world = {**(world or {}), **look_world}
        if args.verb != 'export' and (not math.isfinite(args.time) or not 0 <= args.time <= scene['duration']):
            raise ValueError('time must be finite and within the scene duration')
        if args.verb == 'inspect':
            report = inspect(scene, args.time)
            if native is not None:
                report['native_blend'] = native
                report['native_blend']['world'] = world
            if getattr(args, 'look', None) is not None:
                report['look'] = {'world':world}
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        expected = {'export': '.glb', 'snapshot': '.png', 'video': '.mp4', 'beauty': '.png'}[args.verb]
        if args.output.suffix.lower() != expected:
            raise ValueError(f'output must end in {expected}')
        if args.verb in ('snapshot', 'video', 'beauty'):
            if args.camera is None and native is not None:
                args.camera = native.get('camera')
            if args.camera is None:
                raise ValueError('no active camera; specify --camera')
            w0, h0 = ((native.get('width') or 640, native.get('height') or 360) if native is not None else (640, 360))
            even = 2 if args.verb == 'video' else 1
            if args.width is None:
                args.width = round(args.height * w0 / h0 / even) * even if args.height is not None else 640
            if args.height is None:
                args.height = round(args.width * h0 / w0 / even) * even
            if not (32 <= args.width <= 1920 and 32 <= args.height <= 1920):
                raise ValueError('resolution dimensions must be from 32 to 1920')
            if not any(node['name'] == args.camera and 'camera' in node for node in scene['nodes']):
                raise ValueError(f'unknown camera {args.camera!r}')
        if native is not None:
            print('bloodforge stage: direct .blend import, compatibility report: ' + json.dumps(native, ensure_ascii=False), file=sys.stderr)
        if args.verb == 'beauty' or (args.verb == 'video' and args.beauty):
            if not (1 <= args.spp <= 2048 and 2 <= args.depth <= 32 and -12 <= args.exposure <= 12):
                raise ValueError('beauty requires samples 1–2048, depth 2–32 and exposure ±12 stops')
            if getattr(args, 'clay', False):
                raise ValueError('--clay and --beauty are mutually exclusive')
        with stage_output(args.output) as path:
            if args.verb == 'export':
                from stage.glb import write_glb
                write_glb(scene, path)
            elif args.verb == 'snapshot':
                from stage.render import render_frame
                if getattr(args, 'color', False):
                    print('bloodforge stage: native saved-frame color unavailable; using the independent lit preview',
                          file=sys.stderr)
                render_frame(scene, args.camera, args.time, args.width, args.height, clay=args.clay).save(path)
            elif args.verb == 'beauty':
                beauty_frame(scene, args, args.time, world).save(path)
            else:
                video(scene, args, path, world)
        print(args.output)
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError, OverflowError, RecursionError, ImportError) as exc:
        print(f'bloodforge stage: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
