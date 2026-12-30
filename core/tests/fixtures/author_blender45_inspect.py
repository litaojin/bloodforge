"""Author public 4.5 LTS inspect fixtures and an independent reopen oracle.

Use an isolated Python 3.11 environment with the official bpy==4.5.3 wheel.
Run with a neutral home and fresh Blender user directories (PYTHON is the
absolute path to the isolated interpreter):

    sandbox=$(mktemp -d)
    mkdir "$sandbox/config" "$sandbox/cache" "$sandbox/data"
    env -i HOME=/ PATH=/usr/bin:/bin LANG=C.UTF-8 \
        XDG_CONFIG_HOME="$sandbox/config" XDG_CACHE_HOME="$sandbox/cache" \
        XDG_DATA_HOME="$sandbox/data" \
        "$PYTHON" -I core/tests/fixtures/author_blender45_inspect.py

Run with --check-paths to check existing saves without Blender. The CLI tests
that consume the fixtures need neither bpy nor Python Zstandard bindings.
"""
import json
import os
from pathlib import Path
import re
import sys

import zstandard


ROOT = Path(__file__).resolve().parent
RAW = ROOT / 'blender45-inspect.blend'
COMPRESSED = ROOT / 'blender45-inspect-zstd.blend'
# Blender 4.5.3 serializes this entire FileSelectParams.dir byte array,
# including the bytes after the NUL. Fill the tail before setting '/' below.
FILE_BROWSER_DIR_SIZE = 1090
NEUTRAL_DIR = b'/\0' + b' ' * (FILE_BROWSER_DIR_SIZE - 3) + b'\0'
PRIVATE_PATH = re.compile(rb'(?i)/(?:home|users|root|workspaces?)/|[a-z]:[\\/](?:users|workspaces?)[\\/]|(?:\.\./)+Desktop/')


def check_paths():
    raw = RAW.read_bytes()
    with COMPRESSED.open('rb') as src:
        with zstandard.ZstdDecompressor().stream_reader(src, read_across_frames=True) as reader:
            decoded = reader.read(len(raw) + 1)
    assert len(decoded) == len(raw), 'unexpected decompressed fixture size'
    for label, payload in (('raw', raw), ('Zstandard', decoded)):
        assert payload.startswith(b'BLENDER-v405'), f'{label}: unexpected save header'
        assert not PRIVATE_PATH.search(payload) and os.fsencode(ROOT) not in payload, f'{label}: private path'
        assert payload.count(NEUTRAL_DIR) == 1, f'{label}: File Browser directory was not fully sanitized'


if sys.argv[1:] == ['--check-paths']:
    check_paths()
    sys.exit()
if sys.argv[1:] or os.environ.get('HOME') != '/':
    sys.exit('Use the clean authoring environment documented above.')
user_dirs = [Path(os.environ.get(key, '')) for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME')]
if (any(not d.is_absolute() or not d.is_dir() or any(d.iterdir()) for d in user_dirs)
        or len({d.resolve() for d in user_dirs}) != len(user_dirs)
        or any(key.startswith('BLENDER_USER_') for key in os.environ)):
    sys.exit('Use separate, empty Blender user directories as documented above.')

import bpy

assert bpy.app.version == (4, 5, 3), bpy.app.version_string
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
# The built-in startup blend can retain another author's directory after
# the NUL even when a clean environment sets the displayed directory to '/'.
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == 'FILE_BROWSER' and space.params:
                space.params.directory = b' ' * (FILE_BROWSER_DIR_SIZE - 1)
                space.params.directory = b'/'
scene = bpy.context.scene
# This fixture has no sequencer content. Drop its factory Desktop browse path.
scene.sequence_editor_clear()
scene.name = 'Observatory'
scene.view_layers[0].name = 'Full Set'
selected = scene.view_layers.new('Survey')


def collection(name, parent):
    coll = bpy.data.collections.new(name)
    parent.children.link(coll)
    return coll


def object_in(name, data, coll):
    obj = bpy.data.objects.new(name, data)
    coll.objects.link(obj)
    return obj


def mesh(name, vertices, faces):
    data = bpy.data.meshes.new(name)
    data.from_pydata(vertices, [], faces)
    return data


set_collection = collection('Set', scene.collection)
nested = collection('Nested', set_collection)
excluded = collection('Not in Survey', set_collection)
render_hidden = collection('Hidden Only in Render', set_collection)
render_hidden.hide_render = True
tri = mesh('Tri panel', [(-2, -1, 0), (0, -1, 0), (-1, 1, 0)], [(0, 1, 2)])
quad = mesh('Quad panel', [(0, -1, 0), (2, -1, 0), (2, 1, 0), (0, 1, 0)], [(0, 1, 2, 3)])
pivot = object_in('Mount', None, set_collection)
pivot.location = (0.25, 0.5, 0)
object_in('Left Panel', tri, set_collection).parent = pivot
right = object_in('Right Panel', quad, nested)
right.parent = pivot
right.location.z = 0.5
spare = object_in('Spare Panel', tri, render_hidden)
spare.hide_render = True
object_in('Excluded Panel', quad, excluded)
cam = object_in('Survey Camera', bpy.data.cameras.new('Survey Optics'), set_collection)
cam.location.z = 8
cam.data.lens = 42
scene.camera = cam
object_in('Alternate Camera', bpy.data.cameras.new('Alternate Optics'), excluded)
object_in('Survey Key', bpy.data.lights.new('Survey Light', 'SUN'), nested)
other = bpy.data.scenes.new('Other Observatory')
object_in('Other Scene Panel', quad, other.collection)
selected.layer_collection.children['Set'].children['Not in Survey'].exclude = True
bpy.context.window.view_layer = selected
scene.frame_start, scene.frame_end = 3, 57
scene.frame_set(19)
scene.render.resolution_x, scene.render.resolution_y = 800, 600
scene.render.resolution_percentage = 50
scene.render.fps, scene.render.fps_base = 30, 1.25


def inventory():
    saved = bpy.context.scene
    layer = bpy.context.view_layer
    meshes = [obj for obj in layer.objects if obj.type == 'MESH']
    return {
        'saved_version': list(bpy.data.version),
        'scene': saved.name,
        'view_layer': layer.name,
        'active_camera': saved.camera.name,
        'frame': dict(current=saved.frame_current, start=saved.frame_start, end=saved.frame_end,
                      fps=saved.render.fps / saved.render.fps_base),
        'render': dict(width=saved.render.resolution_x * saved.render.resolution_percentage // 100,
                       height=saved.render.resolution_y * saved.render.resolution_percentage // 100,
                       resolution_x=saved.render.resolution_x, resolution_y=saved.render.resolution_y,
                       resolution_percent=saved.render.resolution_percentage),
        'counts': dict(objects=len(layer.objects), mesh_objects=len(meshes),
                       mesh_data=len({obj.data for obj in meshes}),
                       lights=sum(obj.type == 'LIGHT' for obj in layer.objects),
                       cameras=sum(obj.type == 'CAMERA' for obj in layer.objects)),
        'objects': {obj.name: dict(type=obj.type.lower(), data=obj.data.name if obj.data else None,
                                   hide_render=obj.hide_render) for obj in layer.objects},
    }


bpy.ops.wm.save_as_mainfile(filepath=str(RAW), compress=False)
bpy.ops.wm.save_as_mainfile(filepath=str(COMPRESSED), compress=True)
assert COMPRESSED.read_bytes()[:4] == bytes.fromhex('28b52ffd')
check_paths()
bpy.ops.wm.open_mainfile(filepath=str(RAW), use_scripts=False)
expected = inventory()
assert expected['scene'] == 'Observatory' and expected['view_layer'] == 'Survey', expected
assert expected['counts'] == dict(objects=6, mesh_objects=3, mesh_data=2, lights=1, cameras=1)
bpy.ops.wm.open_mainfile(filepath=str(COMPRESSED), use_scripts=False)
assert inventory() == expected
(ROOT / 'blender45-inspect-oracle.json').write_text(json.dumps(expected, indent=2, sort_keys=True) + '\n')
