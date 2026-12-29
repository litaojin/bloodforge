#!/usr/bin/env python3
"""BloodForge command line and interchange plumbing; geometry runs in Blood."""
import argparse
import json
import math
import os
import pathlib
import struct
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent
OUTPUT_FORMATS = {'.obj', '.stl', '.json'}


def evaluate(source, core):
    if not core.is_file():
        raise ValueError('Blood core not built; run `make` in the project directory')
    result = subprocess.run([str(core.resolve()), str(source.resolve())], capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip() or result.stdout.strip() or f'Blood core exited {result.returncode}')
    return json.loads(result.stdout)


def number(value):
    return format(value, '.10g')


def write_obj(scene, file):
    print('# BloodForge OBJ, Z up, metres', file=file)
    offset = 1
    for obj in scene['objects']:
        name = ' '.join(obj['name'].splitlines()).replace('#', '_').replace('\0', '_')
        print('o', name, file=file)
        for point in obj['vertices']:
            print('v', *map(number, point), file=file)
        for face in obj['faces']:
            print('f', *(offset + index for index in face), file=file)
        offset += len(obj['vertices'])


def write_stl(scene, file):
    header = b'BloodForge binary STL; coordinates in metres'
    file.write(header.ljust(80, b'\0'))
    file.write(struct.pack('<I', sum(len(obj['faces']) for obj in scene['objects'])))
    for obj in scene['objects']:
        for face in obj['faces']:
            a, b, c = (obj['vertices'][idx] for idx in face)
            ux, uy, uz = (b[i] - a[i] for i in range(3))
            vx, vy, vz = (c[i] - a[i] for i in range(3))
            n = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
            size = math.hypot(*n)
            if not size:
                raise ValueError(f"{obj['name']}: cannot export a degenerate STL triangle")
            file.write(struct.pack('<12fH', *(x / size for x in n), *a, *b, *c, 0))


def triplet(point):
    return isinstance(point, (tuple, list)) and len(point) == 3


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate(scene):
    if not isinstance(scene, dict) or not isinstance(scene.get('objects'), list):
        raise ValueError('invalid scene: missing objects array')
    for obj in scene['objects']:
        name = obj.get('name')
        if not isinstance(name, str) or not name:
            raise ValueError('invalid mesh: missing object name')
        vertices, faces, color = (obj.get(key) for key in ('vertices', 'faces', 'color'))
        if not isinstance(vertices, list) or any(not triplet(p) or not all(finite(v) for v in p) for p in vertices):
            raise ValueError(f'{name}: invalid vertex coordinates')
        if not isinstance(faces, list) or any(not triplet(f) or not all(type(i) is int and 0 <= i < len(vertices) for i in f) for f in faces):
            raise ValueError(f'{name}: invalid triangle indices')
        if not triplet(color) or not all(finite(v) and 0 <= v <= 1 for v in color):
            raise ValueError(f'{name}: invalid RGB color')
    return scene


def read_scene(source, core):
    suffix = source.suffix.lower()
    if suffix in {'.blend', '.glb'}:
        raise ValueError(f'use `bloodforge stage inspect` to inspect {suffix} scenes')
    if suffix != '.bf':
        raise ValueError(f'unsupported mesh input {suffix!r}; expected .bf')
    if not source.is_file():
        raise ValueError(f'input file does not exist: {source}')
    return validate(evaluate(source, core))


def scene_info(scene):
    rows = []
    low, high = None, None
    for obj in scene['objects']:
        rows.append({'name': obj['name'], 'vertex_count': len(obj['vertices']), 'triangle_count': len(obj['faces'])})
        for point in obj['vertices']:
            if low is None:
                low, high = list(point), list(point)
            else:
                for i in range(3):
                    low[i] = min(low[i], point[i])
                    high[i] = max(high[i], point[i])
    return {'axis_up': 'Z', 'unit': 'm', 'objects': rows, 'vertex_count': sum(row['vertex_count'] for row in rows),
            'triangle_count': sum(row['triangle_count'] for row in rows), 'bounds': None if low is None else {'min': low, 'max': high}}


def emit(scene, path, force):
    suffix = path.suffix.lower()
    if suffix == '.blend':
        raise ValueError('native .blend support is read-only')
    if suffix == '.glb':
        raise ValueError('use `bloodforge stage export` with a .bfs.json scene to write GLB')
    if suffix not in OUTPUT_FORMATS:
        raise ValueError(f'unsupported output {suffix!r}; expected ' + ', '.join(sorted(OUTPUT_FORMATS)))
    if not force and os.path.lexists(path):
        raise ValueError(f'{path} already exists; use --force to replace it')
    with tempfile.TemporaryDirectory(prefix='.bloodforge-', dir=path.parent) as tmp:
        stage = pathlib.Path(tmp).resolve() / ('output' + suffix)
        if suffix == '.stl':
            with stage.open('wb') as stream:
                write_stl(scene, stream)
        else:
            with stage.open('w', encoding='utf-8', newline='\n') as stream:
                if suffix == '.json':
                    json.dump(scene, stream, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
                    stream.write('\n')
                else:
                    write_obj(scene, stream)
        if not stage.is_file() or stage.stat().st_size == 0:
            raise ValueError(f'{suffix} writer did not produce a complete file')
        if force:
            os.replace(stage, path)
        else:
            os.link(stage, path)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='bloodforge', description=__doc__)
    parser.add_argument('--version', action='version', version='BloodForge 0.1.0')
    parser.add_argument('--core', type=pathlib.Path, default=ROOT / 'bin' / 'bloodforge-core', help=argparse.SUPPRESS)
    commands = parser.add_subparsers(dest='command', required=True)
    for verb, help_text in [('build', 'evaluate a .bf scene and export OBJ, STL or JSON'), ('inspect', 'report .bf object counts and world-space bounds as JSON')]:
        command = commands.add_parser(verb, help=help_text)
        command.add_argument('source', type=pathlib.Path)
        if verb != 'inspect':
            command.add_argument('-o', '--output', required=True, type=pathlib.Path)
            command.add_argument('--force', action='store_true', help='replace existing output after successful export')
    args = parser.parse_args(argv)
    try:
        if args.command != 'inspect':
            same_file = args.source.resolve() == args.output.resolve()
            if args.source.exists() and args.output.exists():
                same_file |= args.source.samefile(args.output)
            if same_file:
                raise ValueError('input and output must be different files')
        scene = read_scene(args.source, args.core)
        if args.command == 'inspect':
            print(json.dumps(scene_info(scene), ensure_ascii=False, indent=2))
        else:
            emit(scene, args.output, args.force)
            print(args.output)
    except (ValueError, OSError, RuntimeError, OverflowError, TypeError, AttributeError, struct.error) as exc:
        print(f'bloodforge: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    if len(sys.argv) >= 2 and sys.argv[1] == 'stage':
        from stage.cli import main as stage_main
        sys.exit(stage_main(sys.argv[2:]))
    sys.exit(main())
