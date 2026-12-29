"""Verify direct rendering with only the original .blend in an isolated input folder."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main(source, output):
    assert importlib.util.find_spec('bpy') is None
    env = {**os.environ, 'PATH': '/usr/bin:/bin', 'PYTHONPATH': ''}
    assert shutil.which('blender', path=env['PATH']) is None
    sha = digest(source)
    with tempfile.TemporaryDirectory(prefix='native-blend-accept-') as temp:
        temp = Path(temp)
        isolated = temp / source.name
        shutil.copyfile(source, isolated)
        launcher = ['/bin/sh',str(ROOT/'bloodforge'),'stage']
        metadata = subprocess.run([*launcher,'inspect',str(isolated)], cwd='/', env=env, check=True, text=True, capture_output=True)
        info = json.loads(metadata.stdout)
        native = info['native_blend']
        assert native['camera'] == 'Camera 01 | reference composition', native
        assert (native['width'],native['height']) == (1600,896), native
        assert info['meshes'] >= 800 and len(info['cameras']) == 2 and len(info['lights']) >= 17, info
        subprocess.run([*launcher,'beauty',str(isolated),'--width','800','--spp','24','--depth','8','-o',str(output.resolve())], cwd='/', env=env, check=True)
        assert set(temp.iterdir()) == {isolated}
        assert digest(isolated) == sha == digest(source)
        with Image.open(output) as rendered:
            rendered.load()
            assert rendered.size == (800,448) and rendered.mode == 'RGB'
            assert max(hi-lo for lo,hi in rendered.getextrema()) > 30
    print(json.dumps({'source_sha256':sha,'camera':native['camera'],'image':str(output),'meshes':info['meshes'],'lights':len(info['lights']),'report':native},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main(*map(Path,sys.argv[1:]))
