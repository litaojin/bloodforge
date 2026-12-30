"""Generate one version's synthetic Color fixture, reopening every save.

Run with bpy 4.5.3 and 5.2.3 (plus zstandard) from a neutral working directory,
using Python -I, env -i HOME=/ PATH=/usr/bin:/bin LANG=C.UTF-8, and distinct
empty XDG_CONFIG_HOME, XDG_CACHE_HOME and XDG_DATA_HOME directories. Use
--check-paths without bpy to audit all three already-generated payloads.
"""
import base64
import json
import math
import os
from pathlib import Path
import re
import sys
import zlib

import zstandard

ROOT = Path(__file__).resolve().parent
DIR_SIZE = 1090
HEADERS = {'45': b'BLENDER-v405', '52': b'BLENDER17-01v0502'}


def audit(version):
    plain = (ROOT / f'static-color-{version}.blend').read_bytes()
    payloads = [plain]
    if version == '45':
        with (ROOT / 'static-color-45-zstd.blend').open('rb') as src:
            assert src.read(4) == bytes.fromhex('28b52ffd')
            src.seek(0)
            with zstandard.ZstdDecompressor().stream_reader(src, read_across_frames=True) as reader:
                payloads.append(reader.read(len(plain) * 2))
    for data in payloads:
        assert data.startswith(HEADERS[version])
        # Inspect all bytes, not only NUL-terminated strings or used DNA fields.
        assert not re.search(rb'(?i)/(?:home|users|root|workspaces?|tmp)/|[a-z]:[\\/](?:users|workspaces?)[\\/]|(?:\.\./)+Desktop/', data)
        assert os.fsencode(ROOT) not in data
        assert data.count(b'/\0' + b' ' * (DIR_SIZE - 3) + b'\0') == 1


if sys.argv[1:] == ['--check-paths']:
    for tag in HEADERS:
        audit(tag)
    sys.exit()
if sys.argv[1:] or os.environ.get('HOME') != '/':
    sys.exit('Use the clean authoring environment documented above.')
user_dirs = [Path(os.environ.get(key, '')) for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME')]
if (any(not d.is_absolute() or not d.is_dir() or any(d.iterdir()) for d in user_dirs)
        or len({d.resolve() for d in user_dirs}) != len(user_dirs)
        or any(key.startswith('BLENDER_USER_') for key in os.environ)):
    sys.exit('Use distinct empty Blender user directories.')

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

version = {(4, 5, 3): '45', (5, 2, 3): '52'}[bpy.app.version]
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
scene.name = 'Color Plates'
layer = scene.view_layers.new('Saved Plates')
bpy.context.window.view_layer = layer


def obj(name, data=None, collection=scene.collection):
    value = bpy.data.objects.new(name, data)
    collection.objects.link(value)
    return value


def mesh(name, vertices, faces, collection=scene.collection):
    value = bpy.data.meshes.new(name)
    value.from_pydata(vertices, [], faces)
    return obj(name, value, collection)


def material(name, base, unsupported=False):
    value = bpy.data.materials.new(name)
    value.diffuse_color = (*base, 1.0) if unsupported else (0.8, 0.8, 0.8, 1.0)
    value.use_nodes = True
    tree = value.node_tree
    if unsupported:
        emission = tree.nodes.new('ShaderNodeEmission')
        emission.inputs['Color'].default_value = (1, 1, 1, 1)
        tree.links.new(emission.outputs['Emission'], tree.get_output_node('ALL').inputs['Surface'])
    else:
        tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (*base, 1.0)
    return value


red = material('Ceramic red', (0.64, 0.021, 0.05))
green = material('Ceramic green override', (0.025, 0.52, 0.08))
blue = material('Ceramic blue', (0.035, 0.12, 0.82))
fallback = material('Unsupported enamel emission', (0.75, 0.38, 0.018), unsupported=True)
back = mesh('Rear plate', [(-2.15,-1.25,0), (2,-1.25,0), (2,1.25,0), (-2.15,1.25,0)], [(0,1,2,3)])
back.data.materials.append(blue)
front = mesh('Tri-color plate', [(-1.55,-.8,0), (-.48,-.8,0), (.55,-.8,0), (1.55,-.8,0),
                                 (-1.55,.8,0), (-.48,.8,0), (.55,.8,0), (1.55,.8,0)],
             [(0,1,5,4), (1,2,6,5), (2,3,7,6)])
for value in (red, blue, fallback):
    front.data.materials.append(value)
for i, polygon in enumerate(front.data.polygons):
    polygon.material_index = i
front.material_slots[1].link = 'OBJECT'
front.material_slots[1].material = green
arm = obj('Mount')
arm.location = (.15, .06, .95)
arm.rotation_euler = (.12, -.11, .13)
arm.scale = (1.04, .89, 1.0)
front.parent = arm
front.matrix_parent_inverse = Matrix.Translation(Vector((.1, -.1, 0)))
front.rotation_euler.y = -.17
hidden = bpy.data.collections.new('Excluded scenery')
scene.collection.children.link(hidden)
mesh('Excluded plate', [(-3,-3,3), (3,-3,3), (0,3,3)], [(0,1,2)], hidden)
layer.layer_collection.children[hidden.name].exclude = True
other = bpy.data.scenes.new('Other Scene')
obj('Other plate', front.data, other.collection)
cam = obj('Saved Camera', bpy.data.cameras.new('Perspective'))
cam.location = (.16, -.12, 6.9)
cam.rotation_euler = (.03, -.02, -.06)
cam.data.lens = 41
cam.data.shift_x, cam.data.shift_y = .045, -.025
cam.data.clip_start, cam.data.clip_end = .5, 12
scene.camera = cam
scene.render.resolution_x, scene.render.resolution_y = 128, 96
scene.render.pixel_aspect_x = 1.1
scene.frame_set(23, subframe=.25)
for saved_scene in bpy.data.scenes:
    saved_scene.render.filepath = '/'


def rounded(values):
    return [round(float(x), 6) for x in values]


def srgb(x):
    return math.floor(255 * (12.92*x if x <= .0031308 else 1.055*x**(1/2.4)-.055) + .5)


def oracle():
    ctx = bpy.context
    s, view = ctx.scene, ctx.view_layer
    camera = s.camera
    w, h = s.render.resolution_x, s.render.resolution_y
    slopes = [(v.x/-v.z, v.y/-v.z) for v in camera.data.view_frame(scene=s)]
    left, right = min(x for x,y in slopes), max(x for x,y in slopes)
    bottom, top = min(y for x,y in slopes), max(y for x,y in slopes)
    rotation = camera.matrix_world.normalized().to_3x3()
    origin = camera.matrix_world.translation
    data, trees, palette = [], [], [(28,31,38)]
    for o in sorted((o for o in view.objects if o.type == 'MESH'), key=lambda o: o.name):
        positions = [o.matrix_world @ v.co for v in o.data.vertices]
        faces = [tuple(p.vertices) for p in o.data.polygons]
        slots = []
        for slot in o.material_slots:
            m = slot.material
            surface = m.node_tree.get_output_node('ALL').inputs['Surface'].links[0].from_node
            base = (surface.inputs['Base Color'].default_value if surface.type == 'BSDF_PRINCIPLED'
                    else m.diffuse_color)
            slots.append(dict(name=m.name, link=slot.link, base=rounded(base[:3]), surface=surface.type))
        indices = []
        for p in o.data.polygons:
            rgb = tuple(srgb(c) for c in slots[p.material_index]['base'])
            assert rgb not in palette
            indices.append(len(palette))
            palette.append(rgb)
        trees.append((BVHTree.FromPolygons(positions, faces), indices))
        data.append(dict(name=o.name, matrix=[rounded(row) for row in o.matrix_world],
                         local=[rounded(v.co) for v in o.data.vertices], faces=faces,
                         indices=[p.material_index for p in o.data.polygons], slots=slots))
    winners = bytearray()
    overlaps = 0
    for y in range(h):
        for x in range(w):
            step = rotation @ Vector((left + (x+.5)*(right-left)/w, top - (y+.5)*(top-bottom)/h, -1))
            hits = []
            for tree, indices in trees:
                _, _, index, distance = tree.ray_cast(origin + step*camera.data.clip_start, step.normalized(),
                                                       step.length * (camera.data.clip_end-camera.data.clip_start))
                if index is not None:
                    hits.append((distance, indices[index]))
            overlaps += len(hits) > 1
            winners.append(min(hits)[1] if hits else 0)
    assert overlaps > 500 and len(palette) == 5 and all(winners.count(i) > 100 for i in range(5))
    return dict(scene=s.name, layer=view.name, camera=camera.name, frame=s.frame_current,
                subframe=s.frame_subframe, camera_matrix=[rounded(row) for row in camera.matrix_world],
                slopes=rounded((left,right,bottom,top)), clip=rounded((camera.data.clip_start,camera.data.clip_end)),
                width=w, height=h, objects=data, overlaps=overlaps, palette=palette,
                winners=base64.b64encode(zlib.compress(winners)).decode('ascii'))


raw = ROOT / f'static-color-{version}.blend'
saves = [raw]
bpy.ops.wm.save_as_mainfile(filepath=str(raw), compress=False)
if version == '45':
    saves.append(ROOT / 'static-color-45-zstd.blend')
    bpy.ops.wm.save_as_mainfile(filepath=str(saves[-1]), compress=True)
audit(version)
results = []
for path in saves:
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    results.append(oracle())
assert all(report == results[0] for report in results)
expected = json.dumps(results[0], indent=2, sort_keys=True) + '\n'
reference = ROOT / 'static-color-oracle.json'
if reference.exists():
    assert json.loads(reference.read_text()) == json.loads(expected), 'independent reopened version mismatch'
else:
    reference.write_text(expected)
