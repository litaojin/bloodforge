"""Generate a Blender 5.2 fixture that exceeds aggregate packed-image work.

Run with Blender 5.2 bpy and zstd: python author_beauty_decode_exhausted.py OUTPUT_DIRECTORY
"""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

import bpy

from author_beauty import material, plane, png, save


def generate(dest):
    bpy.context.preferences.filepaths.save_version = 0
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        save(tmp, 'POINT')
        scene = bpy.context.scene
        original = png()
        for i in range(9):
            filename = tmp / f'tile-{i}.png'
            filename.write_bytes(original)
            image = bpy.data.images.load(str(filename))
            image.pack()
            mat, bsdf = material(f'Packed tile {i}', (.8, .025, .015))
            node = mat.node_tree.nodes.new('ShaderNodeTexImage')
            node.image = image
            mat.node_tree.links.new(node.outputs['Color'], bsdf.inputs['Base Color'])
            plane(f'Tile {i}', 3+i, mat)
        assert scene.camera is not None
        raw = tmp / 'raw.blend'
        bpy.ops.wm.save_as_mainfile(filepath=str(raw), compress=False)
        data = raw.read_bytes()

    # Give each packed PNG a valid 4096×4096 RGB8 IHDR, but leave its
    # original tiny IDAT intact so it fails *after* reserving pixel work.
    # Eight attempts spend exactly 128 Mi pixel-work; the ninth cannot fit.
    ihdr = original[12:16] + struct.pack('>II', 4096, 4096) + original[24:29]
    modified = original[:12] + ihdr + struct.pack('>I', zlib.crc32(ihdr)) + original[33:]
    assert len(original) == len(modified) and data.count(original) == 9
    target = dest / 'beauty-decode-exhausted.blend'
    target.write_bytes(subprocess.run(['zstd', '-q', '-c'], input=data.replace(original, modified),
                                      capture_output=True, check=True).stdout)


if __name__ == '__main__':
    generate(Path(sys.argv[-1]).resolve())