"""Author a camera-less mesh and reopen it for the Blender framing oracle.

Use a Python 3.11 environment with bpy==4.5.3 installed:
    sandbox=$(mktemp -d)
    mkdir "$sandbox/config" "$sandbox/cache" "$sandbox/data"
    env -i HOME=/ PATH=/usr/bin:/bin LANG=C.UTF-8 \
        XDG_CONFIG_HOME="$sandbox/config" XDG_CACHE_HOME="$sandbox/cache" \
        XDG_DATA_HOME="$sandbox/data" \
        "$PYTHON" -I core/tests/fixtures/author_fixed_clay.py

--audit checks the saved payload without importing Blender.
"""
import base64
import json
from math import radians, tan
import os
from pathlib import Path
import runpy
import sys
import zlib

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'fixed-clay.blend'
EYE, TARGET, VFOV = (2, -8, 3), (0, 0, 1.5), 43
WIDTH, HEIGHT = 144, 96
NEAR, FAR = 0.01, 10000.0


def audit():
    audit_blend = runpy.run_path(str(ROOT / 'author_packed_color.py'))['audit']
    audit_blend('45', SOURCE)


def encode(data):
    return base64.b64encode(zlib.compress(data, level=9)).decode('ascii')


def author():
    if sys.argv[1:] or os.environ.get('HOME') != '/':
        sys.exit('Use the clean authoring environment documented above.')
    dirs = [Path(os.environ.get(key, '')) for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME')]
    if (any(not d.is_absolute() or not d.is_dir() or any(d.iterdir()) for d in dirs)
            or len({d.resolve() for d in dirs}) != len(dirs)
            or any(key.startswith('BLENDER_USER_') for key in os.environ)):
        sys.exit('Use separate, empty Blender user directories as documented above.')

    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    assert bpy.app.version == (4, 5, 3), bpy.app.version_string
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
    scene.name = 'Folded Card'
    scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = 1.25
    scene.render.filepath = '/'
    scene.frame_set(9)

    # One connected mesh: front and rear panels overlap from the requested
    # view; the top fold joins them and the slanted edges break symmetry.
    mesh = bpy.data.meshes.new('Folded card')
    mesh.from_pydata([(-2.2, 1.5, 0), (2, 1.5, 0.15), (1.7, 1.5, 3.35), (-2.0, 1.5, 3.35),
                      (-1.30, -0.8, 2.45), (1.40, -0.8, 2.45), (0.95, 0.0, 0.55), (-0.95, 0, 0.55)],
                     [], [(0, 1, 2, 3), (3, 2, 5, 4), (4, 5, 6, 7)])
    card = bpy.data.objects.new('Folded card', mesh)
    scene.collection.objects.link(card)
    card.rotation_euler.z = 0.12
    card.location = (0.16, 0.1, -0.2)
    bpy.ops.wm.save_as_mainfile(filepath=str(SOURCE), compress=False)
    audit()

    bpy.ops.wm.open_mainfile(filepath=str(SOURCE), use_scripts=False)
    scene = bpy.context.scene
    assert scene.camera is None and len(scene.objects) == 1 and not bpy.data.cameras
    (card,) = scene.objects
    assert card.type == 'MESH' and scene.frame_current == 9

    # The oracle camera and aim point exist only in this reopened session.
    camera = bpy.data.objects.new('Oracle camera', bpy.data.cameras.new('Oracle optics'))
    aim = bpy.data.objects.new('Oracle aim', None)
    scene.collection.objects.link(camera)
    scene.collection.objects.link(aim)
    camera.location, aim.location = EYE, TARGET
    tracker = camera.constraints.new('TRACK_TO')
    tracker.track_axis, tracker.up_axis, tracker.target = 'TRACK_NEGATIVE_Z', 'UP_Y', aim
    camera.data.sensor_fit = 'VERTICAL'
    camera.data.lens = camera.data.sensor_height / (2 * tan(radians(VFOV) / 2))
    camera.data.clip_start, camera.data.clip_end = NEAR, FAR
    depsgraph = bpy.context.evaluated_depsgraph_get()
    camera = camera.evaluated_get(depsgraph)
    matrix = camera.matrix_world
    rotation = matrix.to_3x3()
    inverse = rotation.inverted()
    corners = camera.data.view_frame(scene=scene)
    left, right = min(v.x/-v.z for v in corners), max(v.x/-v.z for v in corners)
    bottom, top = min(v.y/-v.z for v in corners), max(v.y/-v.z for v in corners)

    card = card.evaluated_get(depsgraph)
    vertices = [card.matrix_world @ v.co for v in card.data.vertices]
    projected = [world_to_camera_view(scene, camera, v) for v in vertices]
    bounds = [min(v.x for v in projected)*WIDTH, (1-max(v.y for v in projected))*HEIGHT,
              max(v.x for v in projected)*WIDTH, (1-min(v.y for v in projected))*HEIGHT]
    assert all(v.z > NEAR for v in projected)
    assert 0 < bounds[0] < bounds[2] < WIDTH and 0 < bounds[1] < bounds[3] < HEIGHT
    card.data.calc_loop_triangles()
    trees = [BVHTree.FromPolygons(vertices, [tuple(t.vertices) for t in card.data.loop_triangles
                                           if t.polygon_index == polygon.index], all_triangles=True)
             for polygon in card.data.polygons]

    def shade(normal):
        light = (inverse @ normal).dot(Vector((-.334, .459, .835)))
        return int(105 + 125*max(0, min(1, light)))

    mask, overlaps = bytearray(), bytearray()
    for y in range(HEIGHT):
        for x in range(WIDTH):
            ray = rotation @ Vector((left+(x+.5)*(right-left)/WIDTH, top-(y+.5)*(top-bottom)/HEIGHT, -1))
            origin = matrix.translation + NEAR * ray
            hits = []
            for tree in trees:
                _, normal, face, distance = tree.ray_cast(origin, ray.normalized(), (FAR-NEAR)*ray.length)
                if face is not None:
                    hits.append((distance, shade(normal)))
            hits.sort()
            mask.append(bool(hits))
            # Keep only rays whose second-nearest face in the same mesh has
            # a different clay shade, so a wrong winner cannot pass.
            overlaps.append(hits[0][1] if len(hits) > 1 and hits[0][1] != hits[1][1] else 0)
    checked = sum(bool(s) for s in overlaps)
    assert sum(mask) > 1200 and checked > 300, (sum(mask), checked, bounds)
    expected = dict(camera=','.join(map(str, (*EYE, *TARGET, VFOV))), width=WIDTH, height=HEIGHT,
                    bounds=bounds, mask=encode(mask), overlap_shades=encode(overlaps))
    (ROOT / 'fixed-clay-oracle.json').write_text(json.dumps(expected, indent=2) + '\n')


if __name__ == '__main__':
    if sys.argv[1:] == ['--audit']:
        audit()
    else:
        author()
