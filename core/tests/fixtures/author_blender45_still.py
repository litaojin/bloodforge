"""Author a synthetic Blender 4.5 saved still and reopen it for the ray oracle.

Use bpy==4.5.3 and zstandard in an isolated Python 3.11 environment:
    sandbox=$(mktemp -d)
    mkdir "$sandbox/config" "$sandbox/cache" "$sandbox/data"
    env -i HOME=/ PATH=/usr/bin:/bin LANG=C.UTF-8 \
        XDG_CONFIG_HOME="$sandbox/config" XDG_CACHE_HOME="$sandbox/cache" \
        XDG_DATA_HOME="$sandbox/data" \
        "$PYTHON" -I core/tests/fixtures/author_blender45_still.py

--check-paths audits both saved payloads without bpy.
"""
import base64
import json
import os
from pathlib import Path
import re
import sys
import zlib

import zstandard

ROOT = Path(__file__).resolve().parent
RAW = ROOT / 'blender45-still.blend'
ZSTD = ROOT / 'blender45-still-zstd.blend'
DIR_SIZE = 1090


def audit():
    raw = RAW.read_bytes()
    with ZSTD.open('rb') as src:
        with zstandard.ZstdDecompressor().stream_reader(src, read_across_frames=True) as reader:
            decoded = reader.read(len(raw) + 1)
    assert len(raw) == len(decoded)
    for data in (raw, decoded):
        assert data.startswith(b'BLENDER-v405')
        assert not re.search(rb'(?i)/(?:home|users|root|workspaces?)/|[a-z]:[\\/](?:users|workspaces?)[\\/]|(?:\.\./)+Desktop/', data)
        assert os.fsencode(ROOT) not in data
        assert data.count(b'/\0' + b' ' * (DIR_SIZE - 3) + b'\0') == 1


if sys.argv[1:] == ['--check-paths']:
    audit()
    sys.exit()
if sys.argv[1:] or os.environ.get('HOME') != '/':
    sys.exit('Use the clean authoring environment documented above.')
user_dirs = [Path(os.environ.get(key, '')) for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME')]
if (any(not d.is_absolute() or not d.is_dir() or any(d.iterdir()) for d in user_dirs)
        or len({d.resolve() for d in user_dirs}) != len(user_dirs)
        or any(key.startswith('BLENDER_USER_') for key in os.environ)):
    sys.exit('Use separate, empty Blender user directories as documented above.')

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

assert bpy.app.version == (4, 5, 3), bpy.app.version_string
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == 'FILE_BROWSER' and space.params:
                space.params.directory = b' ' * (DIR_SIZE - 1)
                space.params.directory = b'/'
scene = bpy.context.scene
scene.sequence_editor_clear()
scene.render.filepath = '//'
scene.name = 'Paper Theatre'
layer = scene.view_layers.new('Matinee')


def coll(name):
    c = bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c


def obj(name, data=None, collection=scene.collection):
    o = bpy.data.objects.new(name, data)
    collection.objects.link(o)
    return o


def mesh(name, vertices, collection=scene.collection):
    m = bpy.data.meshes.new(name)
    m.from_pydata(vertices, [], [tuple(range(len(vertices)))])
    return obj(name, m, collection)


excluded = coll('Closed scenery')
render_hidden = coll('Storage')
render_hidden.hide_render = True
mesh('Excluded flat', [(-2,-2,5), (2,-2,5), (0,2,5)], excluded)
mesh('Stored flat', [(-2,-2,4), (2,-2,4), (0,2,4)], render_hidden)
mesh('Hidden flat', [(-2,-2,4), (2,-2,4), (0,2,4)]).hide_render = True
layer.layer_collection.children[excluded.name].exclude = True
bpy.context.window.view_layer = layer

back = mesh('Rear notch', [(-2,-1,0), (1.6,-1,0), (1.6,1.2,0), (0.1,0.3,0), (-2,1.2,0)])
back.location.x = -0.35
obj('Empty mesh', bpy.data.meshes.new('Empty mesh'))
vertex_child = mesh('Vertex attachment', [(-2,-1,0), (2,-1,0), (0,2,0)])
vertex_child.parent = back
vertex_child.parent_type = 'VERTEX'
vertex_child.parent_vertices = (0, 0, 0)
mount = obj('Swing arm')
mount.location = (0.25, 0.12, 0.95)
mount.rotation_euler = (0.18, -0.23, 0.26)
mount.scale = (1.18, 0.84, 1.0)
front = mesh('Near sail', [(-1,-0.7,0), (1.15,-0.65,0), (0.85,1.05,0), (-0.8,0.8,0)])
front.parent = mount
front.matrix_parent_inverse = Matrix.Translation(Vector((0.16, -0.12, 0.04)))
front.rotation_euler.y = -0.36
front.location.x = 0.2
mesh('Beyond far clip', [(-2,-2,-8), (2,-2,-8), (0,2,-8)])
mesh('Before near clip', [(-2,-2,6.8), (2,-2,6.8), (0,2,6.8)])
curve = bpy.data.curves.new('Wire', 'CURVE')
curve.dimensions = '3D'
curve.bevel_depth = 0.1
spline = curve.splines.new('POLY')
spline.points.add(1)
spline.points[0].co = (-2, 1, 2, 1)
spline.points[1].co = (1, 2, 2, 1)
# This fixture isolates saved base meshes; keep Wire outside the supported
# round-POLY profile, while still testing that it is named when omitted.
spline.points[1].radius = 0.75
obj('Wire', curve)
other = bpy.data.scenes.new('Other Theatre')
other.render.filepath = '//'
other.collection.objects.link(bpy.data.objects.new('Other flat', back.data))
rig = obj('Camera rig')
rig.location = (0.14, -0.2, 6.9)
rig.rotation_euler.z = -0.08
cam = obj('Matinee Camera', bpy.data.cameras.new('Perspective'))
cam.parent = rig
cam.location = (0.1, 0.1, 0.1)
cam.rotation_euler = (0.03, -0.04, 0.075)
for key in (20, 27):
    cam.keyframe_insert(data_path='location', frame=key)
cam.data.lens = 41
cam.data.shift_x, cam.data.shift_y = 0.0625, -0.0375
cam.data.clip_start, cam.data.clip_end = 0.55, 10.0
scene.camera = cam
scene.render.resolution_x, scene.render.resolution_y = 240, 160
scene.render.resolution_percentage = 50
scene.render.pixel_aspect_x = 1.2
scene.frame_set(23, subframe=0.25)


def ray_oracle():
    s, layer = bpy.context.scene, bpy.context.view_layer
    cam = s.camera
    w, h = 120, 80
    corners = cam.data.view_frame(scene=s)
    left, right = min(v.x/-v.z for v in corners), max(v.x/-v.z for v in corners)
    bottom, top = min(v.y/-v.z for v in corners), max(v.y/-v.z for v in corners)
    world = cam.matrix_world.normalized()
    rotation = world.to_3x3()
    inv_rotation = rotation.inverted()
    eligible = [o for o in layer.objects if o.type == 'MESH' and not o.hide_render
                and len(o.data.polygons) and (o.parent is None or o.parent_type == 'OBJECT')
                and o.name != 'Stored flat']
    names, trees = [], []
    for o in eligible:
        o.data.calc_loop_triangles()
        position = [o.matrix_world @ v.co for v in o.data.vertices]
        faces = [tuple(t.vertices) for t in o.data.loop_triangles]
        trees.append(BVHTree.FromPolygons(position, faces, all_triangles=True))
        names.append(o.name)
    owners, shades = bytearray(), bytearray()
    overlaps = 0
    for y in range(h):
        for x in range(w):
            ray = Vector((left + (x+0.5)*(right-left)/w, top - (y+0.5)*(top-bottom)/h, -1))
            step = rotation @ ray
            origin = world.translation + cam.data.clip_start * step
            direction = step.normalized()
            limit = (cam.data.clip_end - cam.data.clip_start) * step.length
            hits = []
            for i, tree in enumerate(trees):
                _, n, face, distance = tree.ray_cast(origin, direction, limit)
                if face is not None:
                    hits.append((distance, i + 1, n))
            if hits:
                overlaps += len(hits) > 1
                _, i, n = min(hits)
                normal = inv_rotation @ n
                light = -.334*normal.x + .459*normal.y + .835*normal.z
                owners.append(i)
                shades.append(int(105 + 125*max(0, min(1, light))))
            else:
                owners.append(0)
                shades.append(0)
    assert overlaps > 100 and all(names[i-1] in {'Near sail', 'Rear notch'} for i in set(owners) - {0})
    assert len(set(shades)) == 3 and len(set(owners)) == 3
    return dict(scene=s.name, layer=layer.name, camera=cam.name, frame=s.frame_current,
                subframe=s.frame_subframe, width=w, height=h, overlaps=overlaps, names=names,
                shades=base64.b64encode(zlib.compress(shades)).decode('ascii'))


bpy.ops.wm.save_as_mainfile(filepath=str(RAW), compress=False)
bpy.ops.wm.save_as_mainfile(filepath=str(ZSTD), compress=True)
assert ZSTD.read_bytes()[:4] == bytes.fromhex('28b52ffd')
audit()
bpy.ops.wm.open_mainfile(filepath=str(RAW), use_scripts=False)
expected = ray_oracle()
bpy.ops.wm.open_mainfile(filepath=str(ZSTD), use_scripts=False)
assert ray_oracle() == expected
assert expected['frame'] == 23 and expected['subframe'] == 0.25
(ROOT / 'blender45-still-oracle.json').write_text(json.dumps(expected, indent=2, sort_keys=True) + '\n')
