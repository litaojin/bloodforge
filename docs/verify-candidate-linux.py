#!/usr/bin/env python3
"""Verify the unpacked #49 archive in a fresh, verified Ubuntu Base root.

Python, the fixture authoring tools, and the decoders run outside the sandbox.
Pass a static FFmpeg with libx264; for QEMU user mode pass a host-native encoder
because the kernel handles execve from QEMU without a guest binfmt handler.
"""
import argparse
import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path
import re
import shutil
import subprocess as sp
import tarfile

if not __debug__:
    raise RuntimeError('this verifier must run without Python optimization')


def run(*args, expected=0):
    p = sp.run(args, capture_output=True, timeout=120)
    if p.returncode != expected:
        raise RuntimeError(f'{args}: exit {p.returncode}; stderr={p.stderr.decode(errors="replace")}')
    return p


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def elf_arch(stream, name):
    header = stream.read(64)
    # ELF64, little endian, current version; e_machine is at byte 18.
    machines = {62: 'x86_64', 183: 'aarch64'}
    if len(header) == 64 and header.startswith(b'\x7fELF\x02\x01\x01'):
        arch = machines.get(int.from_bytes(header[18:20], 'little'))
        if arch:
            return arch
    raise SystemExit(f'{name}: expected an x86-64 or AArch64 ELF64 executable')


def audit_root(root):
    forbidden = re.compile(r'^(?:python(?:[0-9].*)?|pypy(?:[0-9].*)?|libpython.*\.so.*|'
                           r'blender.*|blood|blood-dev|bloodforge(?:-core)?|sysroot\.k2|ffmpeg.*)$')
    assert not [p for p in root.rglob('*') if (p.is_symlink() or p.is_file()) and forbidden.fullmatch(p.name)], \
        'unexpected development runtime or encoder in clean root'
    status = root / 'var/lib/dpkg/status'
    package_prefixes = ('python', 'libpython', 'pypy', 'blender', 'blood', 'ffmpeg')
    assert status.is_file() and not any(name.startswith(package_prefixes) for name in
                                       re.findall(r'^Package: (\S+)$', status.read_text(), re.M)), \
        'missing clean-root inventory or unexpected packages'


def media(path, codec, width, samples=None, clay=False):
    probe = json.loads(run('ffprobe', '-v', 'error', '-count_frames', '-show_entries',
                           'stream=codec_name,width,height,nb_read_frames,r_frame_rate,time_base:'
                           'frame=best_effort_timestamp', '-of', 'json', path).stdout)
    stream, = probe['streams']
    w, h = stream['width'], stream['height']
    n = 6 if codec == 'h264' else 1
    assert (stream['codec_name'], w, int(stream['nb_read_frames'])) == (codec, width, n)
    if samples is not None:
        assert h == 96 and len(samples) == n
    else:
        assert h == 107  # saved Beauty aspect at width 160
    if codec == 'h264':
        assert stream['r_frame_rate'] == '24/1'
        assert [f['best_effort_timestamp'] * Fraction(stream['time_base']) for f in probe['frames']] == [
            Fraction(i, 24) for i in range(n)]
    data = run('ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', path,
               '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-threads', '1', '-').stdout
    assert len(data) == w * h * 3 * n
    for i in range(n):
        f = data[i*w*h*3:(i+1)*w*h*3]
        pixels = list(zip(f[::3], f[1::3], f[2::3]))
        assert len(set(pixels)) > 1, (path, i, 'uniform frame')
        if samples is None:
            continue
        background = pixels[0]
        hits = {(j % w + .5, j // w + .5) for j, (r, g, b) in enumerate(pixels)
                if (max(abs(v - c) for v, c in zip((r, g, b), background)) > 25 if clay
                    else r > 170 and g < 90 and b < 90)}
        assert len(hits) > 150, (path, i, 'missing marker')
        xs, ys = zip(*hits)
        left, top, right, bottom = samples[i]['bounds']
        edge = 2 if n > 1 else 1
        assert all(abs(a - b) <= edge for a, b in zip(
            (min(xs), min(ys), max(xs), max(ys)), (left, top, right, bottom))), (path, i, 'bounds')
        inset = {(x+.5, y+.5) for y in range(h) for x in range(w)
                 if left+edge <= x+.5 <= right-edge and top+edge <= y+.5 <= bottom-edge}
        assert inset and inset <= hits, (path, i, 'marker inset')
    print(path.name, w, h, codec, n, hashlib.sha256(data).hexdigest(), flush=True)
    return data


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ('archive', 'root', 'authored', 'beauty', 'encoder'):
        ap.add_argument(arg, type=lambda s: Path(s).resolve())
    ap.add_argument('sha256')
    ap.add_argument('--qemu', type=lambda s: Path(s).resolve())
    a = ap.parse_args()
    root = a.root
    host = os.uname()
    if host.sysname != 'Linux' or host.machine not in ('x86_64', 'aarch64'):
        raise SystemExit(f'unsupported verifier host: {host.sysname} {host.machine}')
    assert sha(a.archive) == a.sha256
    for d in ('work', 'fixtures', 'out', 'product', 'encoder'):
        (root / d).mkdir(exist_ok=True)
        assert not any((root / d).iterdir()), f'not fresh: {d}'
    audit_root(root)
    # Inspect the binaries as data: binfmt_misc can make a foreign uname runnable.
    root_arches = []
    for tool in ('uname', 'getconf'):
        path = (root / 'usr/bin' / tool).resolve()
        if not path.is_relative_to(root):
            raise SystemExit(f'clean-root probe resolves outside root: {tool}')
        with path.open('rb') as src:
            root_arches.append(elf_arch(src, f'clean-root {tool}'))
    root_arch, getconf_arch = root_arches
    if root_arch != getconf_arch:
        raise SystemExit(f'inconsistent clean-root architectures: uname {root_arch}, getconf {getconf_arch}')
    product = root / 'product/bloodforge'
    with tarfile.open(a.archive, 'r:gz') as archive:
        entry, = archive.getmembers()
        assert entry.isreg() and (entry.name, entry.mode, entry.uid, entry.gid) == ('bloodforge', 0o755, 0, 0)
        with archive.extractfile(entry) as src:
            candidate_arch = elf_arch(src, 'candidate')
            if a.qemu:
                if root_arch != 'aarch64' or candidate_arch != 'aarch64':
                    raise SystemExit(f'--qemu requires an AArch64 root and candidate: '
                                     f'root {root_arch}, candidate {candidate_arch}')
            elif (root_arch, candidate_arch) != (host.machine, host.machine):
                raise SystemExit(f'native architecture mismatch: host {host.machine}, '
                                 f'root {root_arch}, candidate {candidate_arch}; --qemu is required for emulation')
            src.seek(0)
            with product.open('xb') as dst:
                shutil.copyfileobj(src, dst)
    product.chmod(0o755)
    executable = '/product/bloodforge'
    print(f'architecture: host {host.machine}, root {root_arch}, candidate {candidate_arch}')
    base = ['bwrap', '--unshare-all', '--die-with-parent', '--ro-bind', root, '/', '--dev', '/dev',
            '--bind', root / 'out', '/out', '--chdir', '/work', '--clearenv', '--setenv', 'LC_ALL', 'C']
    guest = []
    if a.qemu:
        (root / 'encoder/qemu').touch()
        base += ['--ro-bind', a.qemu, '/encoder/qemu']
        guest = ['/encoder/qemu']

    def isolated(path, *args, expected=0, guest_cmd=True):
        return run(*base, '--setenv', 'PATH', path, '--', *(guest if guest_cmd else []), *args,
                   expected=expected)

    for tool in ('uname', 'getconf'):
        args = ('-sm',) if tool == 'uname' else ('GNU_LIBC_VERSION',)
        actual = isolated('/usr/bin:/bin', f'/usr/bin/{tool}', *args).stdout.decode().strip()
        if tool == 'uname':
            assert actual == f'Linux {root_arch}', actual
        print(actual)
    print((root / 'usr/lib/os-release').read_text().split('PRETTY_NAME=')[1].splitlines()[0])
    print('archive', a.sha256, 'unpacked executable', sha(product))
    authored = a.authored
    oracle = json.loads((authored / 'oracle.json').read_text())
    assert oracle['version'] == '5.2.6'
    inputs = {p.name: p for p in (authored / 'still-raw.blend', authored / 'still-zstd.blend',
                                  authored / 'motion-raw.blend', authored / 'motion-zstd.blend', a.beauty)}
    before = {name: sha(src) for name, src in inputs.items()}
    for name, src in inputs.items():
        shutil.copyfile(src, root / 'fixtures' / name)
    for kind in ('still', 'motion'):
        reports = []
        for enc in ('raw', 'zstd'):
            name = f'{kind}-{enc}.blend'
            assert inputs[name].read_bytes().startswith(
                b'BLENDER17-01v0502' if enc == 'raw' else b'\x28\xb5\x2f\xfd')
            p = isolated('/nonexistent', executable, 'stage', 'inspect', f'/fixtures/{name}')
            report = json.loads(p.stdout)
            assert (report['blender_version'], report['scene'], report['active_camera']) == ('5.2', 'LTS parity', 'Camera A')
            assert report['counts']['mesh_objects'] == 1 and report['counts']['cameras'] == (1 if kind == 'still' else 2)
            assert report['frame'] == {'current': 1, 'start': 1, 'end': 6, 'fps': 24}
            reports.append(report)
        assert reports[0] == reports[1]

    def render(path, verb, fixture, name, *args):
        p = isolated(path, executable, 'stage', verb, f'/fixtures/{fixture}', *args, '-o', f'/out/{name}')
        assert p.stdout == f'/out/{name}\n'.encode() and (root / 'out' / name).stat().st_size
        return root / 'out' / name

    for mode in ('clay', 'color'):
        results = []
        for enc in ('raw', 'zstd'):
            src = f'still-{enc}.blend'
            dst = render('/nonexistent', 'snapshot', src, f'{mode}-{enc}.png', f'--{mode}', '--width', '160', '--height', '96')
            results.append(media(dst, 'png', 160, oracle['samples'][src], mode == 'clay'))
        assert results[0] == results[1]
    media(render('/nonexistent', 'beauty', a.beauty.name, 'beauty.png', '--width', '160', '--spp', '2'), 'png', 160)
    names = {p.name for p in (root / 'out').iterdir()}
    for mode in ('clay', 'color'):
        p = isolated('/nonexistent', executable, 'stage', 'video', '/fixtures/motion-raw.blend',
                     f'--{mode}', '-o', '/out/missing.mp4', expected=1)
        expected = [b'ffmpeg is required for MP4 encoding']
        if guest:
            expected.append(b'ffmpeg stopped accepting preview frames')
        assert not p.stdout and any(message in p.stderr for message in expected), p.stderr
        assert {p.name for p in (root / 'out').iterdir()} == names
        print(mode, 'missing encoder, exit 1, no output:', p.stderr.decode().strip())
    (root / 'encoder/ffmpeg').touch()
    base += ['--ro-bind', a.encoder, '/encoder/ffmpeg']
    version = isolated('/encoder', '/encoder/ffmpeg', '-version', guest_cmd=False).stdout.splitlines()[0]
    print(version.decode())
    encoders = isolated('/encoder', '/encoder/ffmpeg', '-hide_banner', '-encoders', guest_cmd=False).stdout
    assert re.search(rb'^\s*V\S*\s+libx264\s', encoders, re.M)
    for mode in ('clay', 'color'):
        results = []
        for enc in ('raw', 'zstd'):
            src = f'motion-{enc}.blend'
            samples = oracle['samples'][src]
            assert [s['frame'] for s in samples] == list(range(1, 7))
            assert [s['camera'] for s in samples] == ['Camera A'] * 3 + ['Camera B'] * 3
            left = [s['bounds'][0] for s in samples]
            assert min(left[2]-left[0], left[5]-left[3], left[2]-left[3]) > 4
            dst = render('/encoder', 'video', src, f'{mode}-{enc}.mp4', f'--{mode}', '--width', '160', '--height', '96')
            results.append(media(dst, 'h264', 160, samples, mode == 'clay'))
            names.add(dst.name)
        assert results[0] == results[1]
    assert {p.name for p in (root / 'out').iterdir()} == names
    assert {name: sha(root / 'fixtures' / name) for name in inputs} == before
    print('unchanged inputs', json.dumps(before, sort_keys=True))
    print('PASS (QEMU user-mode; host-native FFmpeg)' if guest else 'PASS (native CPU)')


if __name__ == '__main__':
    main()
