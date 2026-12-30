"""Author linked-membership fixtures with bpy 4.5.3 (see author_fixed_clay.py).

Use the same isolated directories and HOME=/, with Python -I. --audit
checks the uncompressed saves without importing Blender.
"""
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parent
LIB = ROOT / 'fixed-clay-library.blend'
OBJECT = ROOT / 'fixed-clay-linked-object.blend'
COLLECTION = ROOT / 'fixed-clay-linked-collection.blend'


def audit():
    audit_blend = runpy.run_path(str(ROOT / 'author_packed_color.py'))['audit']
    for path in (LIB, OBJECT, COLLECTION):
        audit_blend('45', path)
    for path in (OBJECT, COLLECTION):
        data = path.read_bytes()
        relative = b'//fixed-clay-library.blend\0'
        assert data.count(relative) == 1
        at = data.index(relative)
        assert set(data[at+len(relative):at+1024]) <= {0, 32}


def author():
    assert not sys.argv[1:] and os.environ.get('HOME') == '/'
    dirs = [Path(os.environ[key]) for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME')]
    assert all(d.is_absolute() and d.is_dir() and not any(d.iterdir()) for d in dirs)
    assert len({d.resolve() for d in dirs}) == len(dirs)
    assert not any(key.startswith('BLENDER_USER_') for key in os.environ)
    import bpy

    assert bpy.app.version == (4, 5, 3), bpy.app.version_string

    def clean_scene():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.context.preferences.filepaths.save_version = 0
        for screen in bpy.data.screens:
            for area in screen.areas:
                for space in area.spaces:
                    if space.type == 'FILE_BROWSER' and space.params:
                        space.params.directory = b' ' * 1089
                        space.params.directory = b'/'
        scene = bpy.context.scene
        scene.sequence_editor_clear()
        scene.render.filepath = '/'
        scene.render.resolution_x = scene.render.resolution_y = 64
        return scene

    def save(path):
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=False, relative_remap=False)

    scene = clean_scene()
    cameras = bpy.data.collections.new('Library collection')
    scene.collection.children.link(cameras)
    cameras.objects.link(bpy.data.objects.new('Library camera', bpy.data.cameras.new('Library optics')))
    save(LIB)
    for path, kind in ((OBJECT, 'objects'), (COLLECTION, 'collections')):
        scene = clean_scene()
        mesh = bpy.data.meshes.new('Local card')
        mesh.from_pydata([(-1, 0, 0), (1, 0, 0), (1, 0, 2), (-1, 0, 2)], [], [(0, 1, 2, 3)])
        scene.collection.objects.link(bpy.data.objects.new('Local card', mesh))
        # Establish the main file's base path before linking so the saved
        # Library filepath never contains an absolute authoring path.
        save(path)
        with bpy.data.libraries.load(str(LIB), link=True, relative=True) as (_, dst):
            setattr(dst, kind, ['Library camera' if kind == 'objects' else 'Library collection'])
        linked, = getattr(dst, kind)
        getattr(scene.collection, 'objects' if kind == 'objects' else 'children').link(linked)
        # The RNA path setter can leave previous bytes after the terminator.
        linked.library.filepath = '//' + ' ' * 1021
        linked.library.filepath = '//' + LIB.name
        scene.camera = None
        save(path)

    audit()
    for path in (OBJECT, COLLECTION):
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
        scene = bpy.context.scene
        assert scene.camera is None and not scene.timeline_markers
        assert [(o.name, o.type, bool(o.library)) for o in sorted(scene.objects, key=lambda o: o.name)] == [
            ('Library camera', 'CAMERA', True), ('Local card', 'MESH', False)]
        assert 'Library camera' in scene.collection.objects if path == OBJECT else scene.collection.children[0].library


if __name__ == '__main__':
    if sys.argv[1:] == ['--audit']:
        audit()
    else:
        author()
