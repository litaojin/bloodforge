"""Author a synthetic large-face fixture with bpy 4.5.3 (see author_fixed_clay.py).

Use the same isolated directories and HOME=/, with Python -I. --audit
checks the uncompressed save without importing Blender.
"""
import base64
import json
from math import cos, exp, pi, radians, sin, tan
import os
from pathlib import Path
import runpy
import sys
import zlib

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'fixed-clay-ngon.blend'
WIDTH, HEIGHT = 192, 144
EYE, TARGET, FOV = (0, -5, 9), (0, 0, 0), 42


def audit():
    runpy.run_path(str(ROOT / 'author_packed_color.py'))['audit']('45', SOURCE)


def author():
    assert not sys.argv[1:] and os.environ.get('HOME') == '/'
    dirs = [Path(os.environ[key]) for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME')]
    assert all(d.is_absolute() and d.is_dir() and not any(d.iterdir()) for d in dirs)
    assert len({d.resolve() for d in dirs}) == len(dirs)
    assert not any(key.startswith('BLENDER_USER_') for key in os.environ)
    import bpy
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
    scene.render.filepath = '/'
    scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
    scene.render.resolution_percentage = 100

    # The first face's open concave notch detects filling by a naive fan.
    # The second is a disjoint over-limit face; the tiny triangle survives
    # even on a renderer that skips both n-gons.
    verts = []
    for i in range(768):
        t = 2*pi*i/768 - pi
        r = 2.25 - 1.8*exp(-20*t*t)
        verts.append((r*cos(t)-1.2, r*sin(t), 0))
    verts += [(2.6+.7*cos(2*pi*i/1025), .7*sin(2*pi*i/1025), 0) for i in range(1025)]
    verts += [(2, -2, 0), (3, -2, 0), (3, -1.2, 0)]
    faces = [list(range(768)), list(range(768, 1793)), [1793, 1794, 1795]]
    mesh = bpy.data.meshes.new('Concave outline and over-limit control')
    mesh.from_pydata(verts, [], faces)
    scene.collection.objects.link(bpy.data.objects.new('Cutout', mesh))
    bpy.ops.wm.save_as_mainfile(filepath=str(SOURCE), compress=False)
    audit()

    bpy.ops.wm.open_mainfile(filepath=str(SOURCE), use_scripts=False)
    scene = bpy.context.scene
    assert scene.camera is None and not bpy.data.cameras
    obj, = scene.objects
    mesh = obj.data
    assert [len(p.vertices) for p in mesh.polygons] == [768, 1025, 3]
    mesh.calc_loop_triangles()
    verts = [obj.matrix_world @ v.co for v in mesh.vertices]
    trees = [BVHTree.FromPolygons(verts, [tuple(t.vertices) for t in mesh.loop_triangles
                                        if t.polygon_index in owners], all_triangles=True)
             for owners in ((0, 2), (1,))]
    camera = bpy.data.objects.new('Unwritten oracle camera', bpy.data.cameras.new('Oracle optics'))
    scene.collection.objects.link(camera)
    camera.location = EYE
    camera.rotation_euler = (Vector(TARGET)-Vector(EYE)).to_track_quat('-Z', 'Y').to_euler()
    camera.data.sensor_fit = 'VERTICAL'
    camera.data.lens = camera.data.sensor_height / (2*tan(radians(FOV)/2))
    bpy.context.view_layer.update()
    corners = camera.data.view_frame(scene=scene)
    left, right = min(v.x/-v.z for v in corners), max(v.x/-v.z for v in corners)
    bottom, top = min(v.y/-v.z for v in corners), max(v.y/-v.z for v in corners)
    rot = camera.matrix_world.to_3x3()
    mask, omitted = bytearray(), bytearray()
    for y in range(HEIGHT):
        for x in range(WIDTH):
            v = Vector((left+(x+.5)*(right-left)/WIDTH, top-(y+.5)*(top-bottom)/HEIGHT, -1))
            ray = (rot @ v).normalized()
            mask.append(trees[0].ray_cast(camera.location, ray)[2] is not None)
            omitted.append(trees[1].ray_cast(camera.location, ray)[2] is not None)
    assert sum(mask) > 4000 and sum(omitted) > 300 and not any(a and b for a,b in zip(mask, omitted))
    expected = dict(camera=','.join(map(str, (*EYE, *TARGET, FOV))), width=WIDTH, height=HEIGHT,
                    mask=base64.b64encode(zlib.compress(mask, 9)).decode('ascii'))
    (ROOT / 'fixed-clay-ngon-oracle.json').write_text(json.dumps(expected, indent=2) + '\n')


if __name__ == '__main__':
    if sys.argv[1:] == ['--audit']:
        audit()
    else:
        author()
