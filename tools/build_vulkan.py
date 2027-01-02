"""Build the Linux Vulkan variant without changing the normal Blood manifest."""
import hashlib
import os
from pathlib import Path
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile


def command(key):
    return shlex.split(os.environ[key])


def run(argv, cwd, env=None):
    subprocess.run(argv, cwd=cwd, env=env, check=True)


def field(digest, data):
    digest.update(len(data).to_bytes(8, 'little'))
    digest.update(data)


def write_revision(native, revision):
    values = ', '.join(str(b) for b in revision)
    (native / 'vulkan_embed_revision.h').write_text(
        f'static const uint8_t bf_vk_embed_revision[32] = {{ {values} }};\n')


def build(source, output):
    if platform.system() != 'Linux':
        raise SystemExit('embedded Vulkan source builds currently require Linux')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.vulkan-build-', dir=output.parent) as scratch:
        scratch = Path(scratch)
        core = scratch / 'core'
        native = core / 'native'
        shutil.copytree(source / 'native', native)
        for path in source.glob('*.blood'):
            shutil.copyfile(path, core / path.name)
        if (source / 'package.lock').is_file():
            shutil.copyfile(source / 'package.lock', core / 'package.lock')

        # Include all current host preparation, native transitive headers and
        # shaders. Conservative invalidation is preferable to mixing pixels.
        digest = hashlib.sha256(b'BloodForge embedded Vulkan finals build v2\0')
        for path in sorted(core.rglob('*')):
            if path.is_file() and path.suffix != '.md':
                field(digest, path.relative_to(core).as_posix().encode())
                field(digest, path.read_bytes())

        prefix_map = f'-ffile-prefix-map={scratch}=/bloodforge-build'
        blood_cc = shlex.split(os.environ.get('BLOOD_CC') or 'clang')
        compiler = scratch / 'blood-cc'
        compiler.write_text('#!/bin/sh\nexec ' + shlex.join([*blood_cc, prefix_map, '-g0']) + ' "$@"\n')
        compiler.chmod(0o700)
        temp = scratch / 'tmp'
        temp.mkdir()
        env = {**os.environ, 'BLOOD_CC': str(compiler), 'TMPDIR': str(temp)}
        for tool in (command('BLOOD'), blood_cc, command('VULKAN_CC'), command('GLSLANG'), command('AR')):
            version = subprocess.check_output([*tool, '--version'])
            field(digest, b'\n'.join(line for line in version.splitlines() if not line.startswith(b'InstalledDir:')))

        shaders = [('clay.vert', 'clay_vert'), ('clay.frag', 'clay_frag'),
                   ('color.vert', 'color_vert'), ('color.frag', 'color_frag'),
                   ('linear_depth.frag', 'linear_depth_frag'),
                   ('object_ids.vert', 'object_ids_vert'), ('object_ids.frag', 'object_ids_frag'),
                   ('camera_normals.vert', 'camera_normals_vert'),
                   ('camera_normals.frag', 'camera_normals_frag'),
                   ('lit.vert', 'lit_vert'), ('lit.frag', 'lit_frag'), ('lit_shadow.vert', 'lit_shadow_vert'),
                   ('finals.comp', 'finals_comp')]
        for filename, name in shaders:
            target = 'vulkan1.1' if name == 'finals_comp' else 'vulkan1.0'
            run([*command('GLSLANG'), '--target-env', target, '--vn', f'bf_{name}',
                 '-o', f'{name}.h', f'shaders/{filename}'], native)

        vendor = core / 'vendor' / 'lib'
        vendor.mkdir(parents=True)
        objects = []
        for name in ('preview_vulkan', 'vulkan_finals', 'vulkan_runtime'):
            obj = f'{name}.o'
            run([*command('VULKAN_CC'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                 '-fPIC', '-fvisibility=hidden', *command('VULKAN_CPPFLAGS'),
                 '-DBF_VULKAN_EMBEDDED=1', '-fno-lto', '-fno-ident', '-g0', prefix_map, '-I.',
                 '-c', f'{name}.c', '-o', obj], native)
            objects.append(obj)
        run([*command('AR'), 'rcsD', str(vendor / 'libbfvulkan.a'), *objects], native)

        manifest = core / 'package.blood'
        text = manifest.read_text()
        old = 'linux: Link { libs: ["m", "dl"], c_flags: ["-pthread"],'
        new = ('linux: Link { libs: ["bfvulkan", "m", "dl"], lib_dirs: ["vendor/lib"], '
               'c_flags: ["-pthread", "-DBF_VULKAN_EMBEDDED=1"],')
        if text.count(old) != 1:
            raise SystemExit('cannot configure the embedded Vulkan variant: review the Linux FFI manifest')
        manifest.write_text(text.replace(old, new))
        binary = scratch / 'bloodforge'
        # Hash the linked product with a zero revision before stamping it. This
        # also captures actual codegen, std, SPIR-V, SDK and linker input effects
        # without a fragile, hand-maintained transitive dependency list.
        build_argv = [*command('BLOOD'), 'build', '-o', str(binary)]
        write_revision(native, bytes(32))
        run(build_argv, core, env)
        field(digest, binary.read_bytes())
        write_revision(native, digest.digest())
        run(build_argv, core, env)
        binary.replace(output)


if __name__ == '__main__':
    os.environ['LC_ALL'] = 'C'
    os.environ.setdefault('SOURCE_DATE_EPOCH', '0')
    build(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).absolute())
