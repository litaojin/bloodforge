"""Developer-only Linux evidence run on public checked-in fixtures.

Run: python3 core/tests/verify_finals.py bin/bloodforge /absolute/new/evidence-directory
Needs FFmpeg (EXR decoder) and strace; outputs EXRs, review-source PPMs, and receipts.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import signal
import struct
import subprocess
import sys
import time

from test_blend_finals import CUT, FIXTURES, read_exr


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def display(value):
    value = max(0., value)
    value /= 1. + value  # display-only Reinhard
    srgb = 12.92 * value if value <= .0031308 else 1.055 * value**(1 / 2.4) - .055
    return round(255 * srgb)


def verify(binary, root):
    root.mkdir(mode=0o700)
    env = {'PATH': '/nonexistent'}
    commands = []

    def save_command(label, command, child_env=None, **details):
        commands.append({'label': label, 'argv': list(map(str, command)), 'env': child_env, **details})
        (root / 'commands.json').write_text(json.dumps(commands, indent=2) + '\n')

    def run(label, command, *, native=False):
        child_env = env if native else None
        save_command(label, command, child_env)
        run = subprocess.run(command, cwd=root, env=child_env, capture_output=True, timeout=120)
        (root / f'{label}.stdout').write_bytes(run.stdout)
        (root / f'{label}.stderr').write_bytes(run.stderr)
        run.check_returncode()
        return run.stdout

    width, height, fps, count = 512, 384, 4, 7
    args = [binary, 'stage', 'finals', CUT, '--time', '.5', '--end', '2.25', '--width', str(width),
            '--height', str(height), '--spp', '128', '--depth', '2']
    first_config = args + ['--threads', '1']
    resume_config = args + ['--threads', '2']  # scheduling alone must not change bytes
    input_before = digest(CUT)
    probe = json.loads(run('probe', first_config + ['--probe'], native=True))
    assert [p['saved_frame'] for p in probe['probes']] == [23, 26, 29]
    assert all(p['trace_ns'] > 0 for p in probe['probes'])

    resumed = root / 'resumed'
    uninterrupted = root / 'uninterrupted'
    kill_command = first_config + ['-o', resumed]
    save_command('interrupt', kill_command, env)
    start = time.monotonic()
    with subprocess.Popen(kill_command, cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
        try:
            while not (resumed / 'frame-000000.exr').is_file():
                assert child.poll() is None, 'renderer exited before first frame'
                assert time.monotonic() - start < 60, 'first frame timed out'
                time.sleep(.005)
            child.send_signal(signal.SIGSTOP)
            _, status = os.waitpid(child.pid, os.WUNTRACED)
            assert os.WIFSTOPPED(status), 'renderer completed before the interrupt'
            retained = {p.name: (p.stat().st_ino, p.stat().st_mtime_ns, digest(p)) for p in resumed.glob('*.exr')}
            assert 0 < len(retained) < count
            competing_args = resume_config + ['--resume', '-o', resumed]
            save_command('competing resume during SIGSTOP', competing_args, env, stopped_pid=child.pid,
                         interrupt_signals=['SIGSTOP', 'SIGKILL'])
            competing = subprocess.run(competing_args, cwd=root, env=env,
                                       capture_output=True, timeout=10)
            (root / 'competing.stderr').write_bytes(competing.stderr)
            assert competing.returncode == 1 and not competing.stdout and b'job directory is busy' in competing.stderr
        finally:
            child.kill()
            stdout, stderr = child.communicate(timeout=10)
            (root / 'interrupt.stdout').write_bytes(stdout)
            (root / 'interrupt.stderr').write_bytes(stderr)
    assert child.returncode == -signal.SIGKILL and not stdout
    run('resume', resume_config + ['--resume', '-o', resumed], native=True)
    start_full = time.monotonic_ns()
    run('uninterrupted', first_config + ['-o', uninterrupted], native=True)
    full_ns = time.monotonic_ns() - start_full
    assert (uninterrupted / 'job.txt').read_bytes() == (resumed / 'job.txt').read_bytes()
    assert retained == {name: ((resumed / name).stat().st_ino, (resumed / name).stat().st_mtime_ns,
                               digest(resumed / name)) for name in retained}
    frames = sorted(resumed.glob('*.exr'))
    assert len(frames) == len(list(uninterrupted.glob('*.exr'))) == count
    oracle = json.loads((FIXTURES / 'camera-cuts-oracle.json').read_text())
    poses = {s['frame']: s for s in oracle['samples']}
    review = root / 'review-source'
    review.mkdir()
    receipts = []
    gb_plane = width * height
    for i, path in enumerate(frames):
        assert path.name == f'frame-{i:06d}.exr'
        assert digest(path) == digest(uninterrupted / path.name)
        w, h, rgb, tags = read_exr(path)
        assert (w, h) == (width, height)
        assert tags['bfSavedFrame'] == ('int', struct.pack('<i', 23+i))
        assert tags['bfClipIndex'] == ('int', struct.pack('<i', i))
        decoded = run(f'ffmpeg-exr-{i}', ['ffmpeg', '-v', 'error', '-i', path, '-frames:v', '1',
                      '-pix_fmt', 'gbrpf32le', '-c:v', 'rawvideo', '-threads', '1', '-f', 'rawvideo', '-'])
        planes = struct.unpack(f'<{3*gb_plane}f', decoded)
        assert all((r, g, b) == (planes[j+2*gb_plane], planes[j], planes[j+gb_plane])
                   for j, (r, g, b) in enumerate(rgb))
        red = [(j%w+.5, j//w+.5) for j, (r, g, b) in enumerate(rgb) if r > .8 and r > max(g, b)*8]
        center = tuple(sum(v)/len(red) for v in zip(*red))
        pose = poses[23+i]
        u, v, _ = pose['landmarks'][0]['center']
        expected = (u*w, (1-v)*h)
        assert math.dist(center, expected) < 2, (i, center, expected)
        (review / f'frame-{i:06d}.ppm').write_bytes(f'P6\n{w} {h}\n255\n'.encode() +
                                                     bytes(display(c) for pixel in rgb for c in pixel))
        receipts.append({'index': i, 'saved_frame': 23+i, 'camera': pose['camera'], 'sha256': digest(path),
                         'red_center': center, 'oracle_center': expected})
    assert len({row['sha256'] for row in receipts}) == count

    hdr_source = FIXTURES / 'beauty-target-exact.blend'
    hdr_output = root / 'hdr'
    # Run a real native render under a restricted PATH with exec/file tracing.
    # Do not compare traced latencies to the untraced probe.
    trace = shutil.which('strace')
    if trace is None:
        raise SystemExit('strace is required')
    run('native-trace', [trace, '-f', '-e', 'trace=%process,%file', '-o', root / 'native.trace', binary,
                         'stage', 'finals', hdr_source, '--threads', '1', '--spp', '4', '--depth', '2',
                         '--end', '.04', '-o', hdr_output], native=True)
    trace_text = (root / 'native.trace').read_text()
    assert trace_text.count('execve(') == 1 and 'execveat(' not in trace_text
    assert not any(word in trace_text.lower() for word in ('python', 'libavcodec', 'ffmpeg', 'bpy'))
    w, h, hdr, _ = read_exr(hdr_output / 'frame-000000.exr')
    pixel = hdr[32*w+26]
    assert (w, h) == (96, 64) and abs(pixel[1]-4) < .15 and max(pixel[0], pixel[2]) < .05
    assert digest(CUT) == input_before
    result = {'binary_sha256': digest(binary), 'source_sha256': input_before, 'probe': probe,
              'interrupt_exit': child.returncode, 'competing_exit': competing.returncode,
              'preserved_inode_mtime_sha256': retained, 'uninterrupted_wall_ns': full_ns,
              'width': width, 'height': height, 'fps': fps, 'frames': receipts,
              'hdr_pixel_linear_rgb': pixel, 'display_map': 'Reinhard then sRGB (review PPMs only)'}
    (root / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(root / 'result.json')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    verify(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve())
