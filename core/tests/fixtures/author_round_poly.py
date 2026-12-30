"""Generate synthetic Blender 5.2 fixtures; bpy is only an authoring dependency.

Run: python -E author_round_poly.py OUTPUT_DIRECTORY
"""
import json
from pathlib import Path
import sys
import tempfile

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def scene_setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    scene = bpy.context.scene
    scene.render.resolution_x, scene.render.resolution_y = 240, 160
    scene.render.resolution_percentage = 100
    camera = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    camera.location.z = 6
    scene.collection.objects.link(camera)
    scene.camera = camera
    return scene


def poly(data, coords, cyclic=False):
    spline = data.splines.new('POLY')
    spline.use_cyclic_u = cyclic
    spline.points.add(len(coords) - 1)
    for point, co in zip(spline.points, coords):
        point.co = (*co, 1)
        point.radius = 1
    return spline


def curve(scene, name, coords, res, cyclic=False):
    data = bpy.data.curves.new(name, 'CURVE')
    data.dimensions = '3D'
    data.bevel_mode = 'ROUND'
    data.bevel_resolution = res
    data.bevel_depth = .17
    data.use_fill_caps = not cyclic
    poly(data, coords, cyclic)
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    return obj


def save(dest, name):
    bpy.ops.wm.save_as_mainfile(filepath=str(dest / f'round-poly-{name}.blend'), compress=True)


def fixture(dest):
    scene = scene_setup()
    curve(scene, 'Looking into the cap', [(-1.42, .52, -.38), (-1.15, .53, .73)], 3)
    bent = curve(scene, 'Open bend', [(-.94, -.7, -.14), (-.38, -.41, .44),
                                     (.06, -.76, .08), (.52, -.52, -.27)], 4)
    bent.rotation_euler.z = .17
    bent.scale = (.88, 1.13, .96)
    loop = curve(scene, 'Closed loop', [(.55, .46, .10), (.74, .92, .08), (1.37, .70, -.11),
                                       (1.25, .16, .33), (.71, .11, -.07)], 5, cyclic=True)
    loop.data.use_fill_caps = True  # ignored for the cyclic spline
    poly(loop.data, [(-.42, .94, -.22), (-.08, .95, .13)])
    # Slanted in depth: the quad crosses the bend twice, in front and behind.
    mesh = bpy.data.meshes.new('Crossing quad')
    mesh.from_pydata([(-.7, -.70, .82), (.48, -.71, -.38), (.48, -.56, -.38),
                     (-.7, -.55, .82)], [], [(0, 1, 2, 3)])
    scene.collection.objects.link(bpy.data.objects.new(mesh.name, mesh))
    save(dest, 'clay')

    bpy.ops.wm.open_mainfile(filepath=str(dest / 'round-poly-clay.blend'), use_scripts=False)
    scene = bpy.context.scene
    deps = bpy.context.evaluated_depsgraph_get()
    width, height = scene.render.resolution_x, scene.render.resolution_y
    counts, baked, trees = {}, [], {}
    cap_planes = []
    for obj in scene.objects:
        if obj.type not in {'CURVE', 'MESH'}:
            continue
        evaluated = obj.evaluated_get(deps)
        m = bpy.data.meshes.new_from_object(evaluated, depsgraph=deps)
        m.transform(evaluated.matrix_world)
        m.calc_loop_triangles()
        counts[obj.name] = len(m.loop_triangles)
        trees[obj.name] = BVHTree.FromPolygons([v.co for v in m.vertices],
                                               [t.vertices for t in m.loop_triangles], all_triangles=True)
        if obj.type == 'CURVE':
            if obj.name == 'Looking into the cap':
                a, b = [evaluated.matrix_world @ p.co.xyz for p in obj.data.splines[0].points]
                cap_planes = [b, (b - a).normalized()]
            baked.append((obj, m))
        else:
            bpy.data.meshes.remove(m)

    # Independent per-pixel ray hits against evaluated triangles, not native geometry.
    origin = scene.camera.location
    corners = scene.camera.data.view_frame(scene=scene)
    xmin, xmax = min(p.x for p in corners), max(p.x for p in corners)
    ymin, ymax = min(p.y for p in corners), max(p.y for p in corners)
    cap_b, cap_dir = cap_planes
    seam = scene.objects['Closed loop'].data.splines[0].points[-1].co.xyz.lerp(
        scene.objects['Closed loop'].data.splines[0].points[0].co.xyz, .5)
    seam_ndc = world_to_camera_view(scene, scene.camera, seam)
    seam_px = (int(seam_ndc.x * width), int((1 - seam_ndc.y) * height))
    masks = []
    samples = {'cap': [], 'loop_seam': [], 'quad_in_front': [], 'curve_in_front': []}
    for y in range(height):
        row = []
        for x in range(width):
            ray = Vector((xmin + (x + .5) * (xmax - xmin) / width,
                          ymax - (y + .5) * (ymax - ymin) / height, corners[0].z)).normalized()
            hits = sorted((dist, name, p) for name, tree in trees.items()
                          for p, _, _, dist in [tree.ray_cast(origin, ray)] if dist is not None)
            row.append('1' if hits else '0')
            if not hits:
                continue
            d, name, p = hits[0]
            if name == 'Looking into the cap' and abs((p - cap_b).dot(cap_dir)) < 1e-5:
                samples['cap'].append(((p - cap_b).length, x, y))
            if name == 'Closed loop' and abs(x - seam_px[0]) <= 1 and abs(y - seam_px[1]) <= 1:
                samples['loop_seam'].append(((p - seam).length, x, y))
            if len(hits) > 1 and {name, hits[1][1]} == {'Crossing quad', 'Open bend'}:
                key = 'quad_in_front' if name == 'Crossing quad' else 'curve_in_front'
                samples[key].append((d - hits[1][0], x, y))
        masks.append(''.join(row))
    report = {'blender': bpy.app.version_string, 'build': bpy.app.build_hash.decode(),
              'triangles': counts, 'mask': masks,
              'sample_pixels': {key: list(min(pixels)[1:]) for key, pixels in samples.items()}}
    (dest / 'round-poly-oracle.json').write_text(json.dumps(report, indent=2) + '\n')

    for obj, m in baked:
        name = obj.name
        bpy.data.objects.remove(obj, do_unlink=True)
        scene.collection.objects.link(bpy.data.objects.new(name, m))
    save(dest, 'reference')


def unsupported(dest):
    scene = scene_setup()
    cases = [curve(scene, name, [(-1, .2, 0), (1, .2, 0)], 3) for name in
             ('No caps', 'Tilted point', 'Nonunit radius', 'Bevel trim', 'Modified curve', 'Hidden curve')]
    cases[0].data.use_fill_caps = False
    # A valid first spline must not partially render when the second is unsupported.
    poly(cases[1].data, [(-.8, .67, 0), (.9, .65, .3)]).points[0].tilt = .5
    cases[2].data.splines[0].points[0].radius = .5
    cases[3].data.bevel_factor_end = .7
    cases[4].modifiers.new('Not evaluated', 'SMOOTH')
    cases[5].hide_render = True
    cases[5].data.use_fill_caps = False
    instancer = curve(scene, 'Instanced curve', [(-1, .2, 0), (1, .2, 0)], 3)
    instancer.instance_type = 'VERTS'
    bezier = bpy.data.curves.new('Bezier', 'CURVE')
    bezier.dimensions = '3D'
    bezier.bevel_depth = .1
    bezier.use_fill_caps = True
    bezier.splines.new('BEZIER').bezier_points.add(1)
    scene.collection.objects.link(bpy.data.objects.new('Bezier', bezier))
    save(dest, 'unsupported')


def hairpins(dest):
    cases = (
        ('hairpin-a', 0, [(-1, 0, 0), (1, 0, 0), (-.95, .03, .02)]),
        ('hairpin-b', 9, [(-1, 0, 0), (1, 0, 0), (-.95, .003, .002)]),
        ('hairpin-c', 1, [(0, 0, -.5), (0, 0, .5), (.001, .001, -.45)]),
    )
    for name, resolution, points in cases:
        scene = scene_setup()
        scene.render.resolution_x, scene.render.resolution_y = 900, 600
        obj = curve(scene, name, points, resolution)
        obj.data.bevel_depth = .24
        save(dest, name)

        # Reopen the authored Curve, and persist Blender's triangle indices, not
        # the evaluated quads (which the native mesh renderer would triangulate).
        bpy.ops.wm.open_mainfile(filepath=str(dest / f'round-poly-{name}.blend'), use_scripts=False)
        scene = bpy.context.scene
        obj = scene.objects[name]
        deps = bpy.context.evaluated_depsgraph_get()
        mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(deps), depsgraph=deps)
        mesh.calc_loop_triangles()
        assert any(len(p.vertices) == 4 for p in mesh.polygons)
        triangles = bpy.data.meshes.new('Blender evaluated loop triangles')
        triangles.from_pydata([v.co[:] for v in mesh.vertices], [], [t.vertices[:] for t in mesh.loop_triangles])
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)
        scene.collection.objects.link(bpy.data.objects.new(name, triangles))
        save(dest, f'{name}-triangles')


def linked(dest):
    with tempfile.TemporaryDirectory(dir=dest) as temporary:
        library = Path(temporary) / 'round-poly-detached-library.blend'
        scene = scene_setup()
        curve(scene, 'Remote data', [(-1, .5, 0), (1, .5, 0)], 3)
        bpy.ops.wm.save_as_mainfile(filepath=str(library), compress=True)
        scene = scene_setup()
        with bpy.data.libraries.load(str(library), link=True) as (available, chosen):
            assert 'Remote data' in available.curves
            chosen.curves = ['Remote data']
        obj = bpy.data.objects.new('Local curve with linked data', chosen.curves[0])
        scene.collection.objects.link(obj)
        curve(scene, 'Local supported curve', [(-1, -.5, 0), (1, -.5, 0)], 3)
        save(dest, 'linked')


if __name__ == '__main__':
    assert bpy.app.version[:2] == (5, 2), bpy.app.version_string
    dest = Path(sys.argv[-1]).resolve()
    fixture(dest)
    unsupported(dest)
    hairpins(dest)
    linked(dest)
