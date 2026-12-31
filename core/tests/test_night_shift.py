"""Developer acceptance for the native Night Shift fixture. No product runtime."""
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.environ.get('BLOODFORGE_CORE', ROOT / 'bin/bloodforge')).resolve()
FILM = ROOT / 'examples/night-shift'
PROJECT = FILM / 'night.bfs.json'


class NightShift(unittest.TestCase):
    def test_director_contract(self):
        self.assertTrue(PROJECT.is_file(), 'missing original Night Shift project')
        data = json.loads(subprocess.check_output([
            BIN, 'stage', 'review', PROJECT, '--notes', FILM / 'notes.json', '--format', 'json']))
        self.assertTrue(data['passed'])
        self.assertEqual(data['actual_frame'], 108)
        self.assertEqual([x['camera'] for x in data['frames']],
                         ['Wide'] * 48 + ['Medium'] * 48 + ['Close'] * 48)

    def test_retake_inputs(self):
        base = json.loads(PROJECT.read_text())
        mesh = (FILM / 'night.bf').read_bytes()

        def keys(scene, asset=mesh, settings='A'):
            return [identity(scene, shot, asset, settings) for shot in scene['shots']]

        original = keys(base)
        for version, expected in [('tight', [1]), ('late', [1, 2])]:
            other = keys(revise(base, version))
            self.assertEqual([i for i in range(3) if original[i] != other[i]], expected)
        self.assertEqual(keys(base), original)
        for invalidated in (keys(base, mesh + b'# changed'), keys(base, settings='B')):
            self.assertTrue(set(original).isdisjoint(invalidated))
        # The first key after the cut still drives interpolation before the cut.
        changed = copy.deepcopy(base)
        cup = next(t for t in changed['tracks'] if t['node'] == 'Cup')
        cup['values'][2][0] += .1
        cup['frames'][2] = {'event': 'cup_lands', 'offset': -60}
        self.assertNotEqual(keys(changed)[0], keys(revise(changed, 'late'))[0])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'requires video tools')
    def test_retake_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            accept(Path(tmp), 'clay', 160, 90)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def revise(base, version):
    scene = copy.deepcopy(base)
    if version == 'tight':
        medium = next(n for n in scene['nodes'] if n['name'] == 'Medium')
        medium['camera']['yfov_degrees'] = 22.8
    elif version == 'late':
        next(e for e in scene['events'] if e['id'] == 'cup_lands')['frame'] = 120
    return scene


def identity(scene, shot, mesh, settings):
    # Only for this validated, single-asset fixture. Never discard transforms:
    # even an inactive camera could be the parent of a visible object.
    require(scene['geometry'] == 'night.bf' and 'textures' not in scene, 'unexpected asset')
    inputs = copy.deepcopy(scene)
    for node in inputs['nodes']:
        if node['name'] != shot['camera']:
            node.pop('camera', None)
    events = {e['id']: e['frame'] for e in inputs.pop('events')}
    for track in inputs['tracks']:
        if 'frames' not in track:
            continue  # include legacy seconds tracks in full
        # Keep the whole prefix through the first key at/after the exclusive
        # end. It brackets every sampled time, including across a hard cut.
        for n, key in enumerate(track['frames']):
            at = key if isinstance(key, int) else events[key['event']] + key['offset']
            track['frames'][n] = at
            if at >= shot['end']:
                del track['frames'][n+1:]
                del track['values'][n+1:]
                break
    return digest(json.dumps([settings, digest(mesh), shot, inputs], sort_keys=True).encode())


def decode(path, count):
    stream = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-count_frames', '-show_entries',
        'stream=time_base,nb_read_frames,r_frame_rate,duration:packet=pts', '-of', 'json', path]))
    info = stream['streams'][0]
    require(info['r_frame_rate'] == '24/1' and int(info['nb_read_frames']) == count
            and Fraction(info['duration']) == Fraction(count, 24), f'duration: {path}')
    pts = sorted(p['pts'] * Fraction(info['time_base']) for p in stream['packets'])
    require(pts == [Fraction(i, 24) for i in range(count)], f'PTS: {path}')


def render(folder, name, flags, bounds, width, height, tools):
    start, end = bounds
    output = folder / (name + '.mp4')
    raw = folder / (name + '.rgb')
    env = dict(os.environ, PATH=str(tools), CAPTURE=str(raw), ENCODER=shutil.which('ffmpeg'))
    cmd = [BIN, 'stage', 'video', folder / PROJECT.name, '--shots', *flags,
           '--width', str(width), '--height', str(height), '--timings',
           '--time', str(start / 24), '--end', str(end / 24), '-o', output]
    log = folder / (name + '.log')
    with log.open('w') as err:
        subprocess.run(cmd, env=env, check=True, stderr=err, stdout=subprocess.DEVNULL)
    lines = log.read_text().splitlines()
    stage = 'egl_render' if 'egl' in flags else 'raster'
    renderer = 'cpu-clay'
    if 'egl' in flags:
        renderer = next(line for line in lines if 'EGL hardware' in line and '; renderer ' in line)
    times = [json.loads(line.split(': ', 1)[1]) for line in lines if line.startswith('bloodforge timing:')]
    require([x['frame'] for x in times if x['stage'] == stage and x['ok'] and x['ns'] > 0]
            == list(range(end - start)), f'incomplete render: {log}')
    require(raw.stat().st_size == (end - start) * width * height * 3, 'short RGB stream')
    decode(output, end - start)
    return raw, output, renderer


def assemble(folder, parts, width, height):
    movie = folder / 'film.mp4'
    cmd = ['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pixel_format', 'rgb24',
           '-video_size', f'{width}x{height}', '-framerate', '24', '-i', 'pipe:0',
           '-threads', '4', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '16', movie]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        for raw in parts:
            with raw.open('rb') as data:
                shutil.copyfileobj(data, encoder.stdin)
        encoder.stdin.close()
        require(encoder.wait() == 0, 'encode failed')
    decode(movie, 144)
    select = '+'.join(f'eq(n,{i})' for i in [0, 47, 48, 72, 95, 96, 107, 108, 109, 119, 120, 143])
    subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', movie, '-vf',
                    f"select='{select}',scale=320:180,tile=3x4", '-frames:v', '1',
                    folder / 'sheet.png'], check=True)


def accept(root, backend, width, height):
    # Run-local cache only. All work uses a fixed renderer and a single host.
    # Capture the exact RGB pipe and pass the same bytes to the real encoder.
    tools = root / 'tools'
    tools.mkdir()
    tap = tools / 'ffmpeg'
    tap.write_text('#!/bin/sh\n/bin/cat >"$CAPTURE" || exit 1\nexec "$ENCODER" "$@" <"$CAPTURE"\n')
    tap.chmod(0o700)
    flags = ['--lit-color', '--backend', 'egl'] if backend == 'egl' else ['--clay']
    settings = dict(binary=digest(BIN.read_bytes()), flags=flags, width=width, height=height,
                    encoder=digest(Path(shutil.which('ffmpeg')).read_bytes()))
    base = json.loads(PROJECT.read_text())
    original = (FILM / 'night.bf').read_bytes()
    cache = {}
    expected = {'base': [], 'tight': ['wide', 'close'], 'late': ['wide'], 'asset': []}
    renderer = None
    for version, hits in expected.items():
        folder = root / version
        folder.mkdir()
        scene = revise(base, version)
        asset = original
        if version == 'asset':
            asset = original.replace(b'scale Ear0 0.094', b'scale Ear0 0.19')
            require(asset != original, 'missing geometry witness')
        (folder / 'night.bf').write_bytes(asset)
        project = folder / PROJECT.name
        project.write_text(json.dumps(scene, indent=2))
        review = subprocess.check_output([BIN, 'stage', 'review', project, '--notes', FILM / 'notes.json',
                                          '--format', 'json', '--debug'])
        (folder / 'review.json').write_bytes(review)
        report = json.loads(review)
        require(report['passed'] and report['actual_frame'] == (120 if version == 'late' else 108), 'landing')
        require([row['camera'] for row in report['frames']] == ['Wide']*48 + ['Medium']*48 + ['Close']*48,
                'camera sequence')
        plan, parts = [], []
        for shot in scene['shots']:
            name = shot['id']
            require(name in ('wide', 'medium', 'close'), 'unexpected shot id')
            key = identity(scene, shot, asset, settings)
            reused = key in cache
            if reused:
                raw, clip, rgb_hash, mp4_hash = cache[key]
                require(digest(raw.read_bytes()) == rgb_hash and digest(clip.read_bytes()) == mp4_hash,
                        'changed cache entry')
                shutil.copyfile(clip, folder / (name + '.mp4'))
            else:
                raw, clip, device = render(folder, name, flags, (shot['start'], shot['end']), width, height, tools)
                if renderer is None:
                    renderer = device
                require(device == renderer, 'renderer changed within run')
                rgb_hash, mp4_hash = digest(raw.read_bytes()), digest(clip.read_bytes())
                cache[key] = raw, clip, rgb_hash, mp4_hash
            parts.append(raw)
            plan.append(dict(**shot, key=key, reused=reused, source=raw.parent.name,
                             rgb_sha256=rgb_hash, mp4_sha256=mp4_hash))
        require([s['id'] for s in plan if s['reused']] == hits, f'unexpected cache use: {version}')
        record = dict(settings=settings, renderer=renderer, asset=digest(asset), shots=plan)
        (folder / 'plan.json').write_text(json.dumps(record, indent=2) + '\n')
        if version == 'base':
            baseline = [s['rgb_sha256'] for s in plan]
        else:
            changed = [s['id'] for old, s in zip(baseline, plan) if old != s['rgb_sha256']]
            if version == 'asset':
                require(changed, 'asset mutation did not affect pixels')
                continue
            require(changed == (['medium'] if version == 'tight' else ['medium', 'close']), 'RGB changes')
        assemble(folder, parts, width, height)
        # Separate verification pass, never a cache source or an edit input.
        reference, _, device = render(folder, 'reference', flags, (0, 144), width, height, tools)
        require(renderer == device, 'reference renderer mismatch')
        with reference.open('rb') as whole:
            for part in parts:
                require(digest(whole.read(part.stat().st_size)) == digest(part.read_bytes()), 'RGB mismatch')
        reference.unlink()


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in ('egl', 'clay'):
        sys.exit('usage: test_night_shift.py egl|clay NEW_OUTPUT_DIRECTORY')
    root = Path(sys.argv[2]).resolve()
    root.mkdir(mode=0o700)
    accept(root, sys.argv[1], 1280, 720)
