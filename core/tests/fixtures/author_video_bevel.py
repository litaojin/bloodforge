"""Author a neutral Blender 5.2.3 three-segment video-bevel/depth control."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

assert bpy.app.version == (5, 2, 3)
out = Path(sys.argv[-1]).resolve(strict=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == 'FILE_BROWSER' and space.params:
                space.params.directory = b' ' * 1281
                space.params.directory = b'/'
s = bpy.context.scene
s.sequence_editor_clear()
s.render.filepath = ' ' * 1023
s.render.filepath = '/'
W, H = 320, 200
s.render.resolution_x, s.render.resolution_y = W, H
s.render.resolution_percentage = 100
s.render.fps = 4
s.frame_start, s.frame_end = 10, 11


def add(name, data):
    obj = bpy.data.objects.new(name, data)
    s.collection.objects.link(obj)
    return obj


def mesh(name, verts, faces, swatches):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    for i, rgb in enumerate(swatches):
        mat = bpy.data.materials.new(f'{name} swatch {i}')
        mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (*rgb, 1)
        data.materials.append(mat)
    return add(name, data)


cam = add('Fixed Camera', bpy.data.cameras.new('Fixed Lens'))
cam.location.z = 5
cam.data.lens = 48
s.camera = cam
ridge = mesh('Fold', [(-1.25, -.78, -.24), (0, -.78, .72), (0, .78, .72), (-1.25, .78, -.24),
                      (1.25, -.78, -.24), (1.25, .78, -.24)], [(0,1,2,3), (1,4,5,2)],
             [(.95,.02,.02), (.02,.95,.02), (.02,.02,.95)])
ridge.data.polygons[1].material_index = 1
bevel = ridge.modifiers.new('Saved roundover', 'BEVEL')
bevel.segments = 3
bevel.width = .42
bevel.limit_method = 'ANGLE'
bevel.angle_limit = .5235987755982988
bevel.material = 2
ridge.modifiers.new('Shading only', 'WEIGHTED_NORMAL')
mesh('Depth Witness', [(-.36,-.39,.63), (.36,-.39,.63), (.36,.38,.63), (-.36,.38,.63)], [(0,1,2,3)],
     [(.95,.95,.02)])


def save(name):
    path = out / f'video-bevel-{name}.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True, relative_remap=False)
    return path


s.frame_set(10)
supported = save('three')
bevel.offset_type = 'WIDTH'
save('unsupported')
bpy.ops.wm.open_mainfile(filepath=str(supported), use_scripts=False)
s = bpy.context.scene
cam = s.camera
q = cam.matrix_world.to_quaternion()
o = cam.matrix_world.translation
corners = cam.data.view_frame(scene=s)
x0, x1 = min(c.x for c in corners), max(c.x for c in corners)
y0, y1 = min(c.y for c in corners), max(c.y for c in corners)


def prepare(evaluated):
    deps = bpy.context.evaluated_depsgraph_get()
    result = []
    for name in ('Fold', 'Depth Witness'):
        baseline = bpy.context.scene.objects[name]
        ob = baseline.evaluated_get(deps) if evaluated else baseline
        mesh = ob.data
        mesh.calc_loop_triangles()
        vertices = [ob.matrix_world @ v.co for v in mesh.vertices]
        triangles = [t.vertices[:] for t in mesh.loop_triangles]
        slots = [t.material_index for t in mesh.loop_triangles]
        colors = []
        for slot in ob.material_slots:
            principled = slot.material.node_tree.get_output_node('EEVEE').inputs['Surface'].links[0].from_node
            rgb = principled.inputs['Base Color'].default_value[:3]
            colors.append(tuple(round(255*(12.92*c if c < .0031308 else 1.055*c**(1/2.4)-.055)) for c in rgb))
        result.append((name, BVHTree.FromPolygons(vertices, triangles, all_triangles=True), slots, colors))
    return result


def winner(trees, ray):
    hits = []
    for name, tree, slots, colors in trees:
        p, normal, tri, distance = tree.ray_cast(o, ray)
        if tri is not None:
            local = q.inverted() @ normal
            shade = int(105 + 125*max(0, min(1, -.334*local.x + .459*local.y + .835*local.z)))
            hits.append((distance, name, slots[tri], colors[slots[tri]], shade))
    return min(hits)[1:] if hits else None


rounded, sharp = prepare(True), prepare(False)
pixels = {}
for y in range(H):
    for x in range(W):
        ray = q @ Vector((x0+(x+.5)*(x1-x0)/W, y1-(y+.5)*(y1-y0)/H, corners[0].z)).normalized()
        a, b = winner(rounded, ray), winner(sharp, ray)
        if a is None: continue
        name, slot, rgb, shade = a
        key = ('Exposed depth witness' if name == 'Depth Witness' and b and b[0] == 'Fold' else
               'Bevel strip' if slot == 2 else
               'Base left' if name == 'Fold' and slot == 0 else
               'Base right' if name == 'Fold' and slot == 1 else 'Witness control')
        pixels[x,y] = (key, rgb, shade)
selected = {}
for (x,y), value in pixels.items():
    if all(pixels.get((x+dx,y+dy)) == value for dx in (-2,-1,0,1,2) for dy in (-2,-1,0,1,2)):
        key, rgb, shade = value
        selected.setdefault(key, []).append([x,y,shade,rgb])
for key in ('Exposed depth witness', 'Bevel strip', 'Base left', 'Base right'):
    points = selected[key]
    assert len(points) > 12, (key, len(points))
    selected[key] = [points[len(points)*i//8] for i in range(1,8)]
selected.pop('Witness control', None)
(out / 'video-bevel-oracle.json').write_text(json.dumps(dict(width=W,height=H,witnesses=selected),separators=(',',':'))+'\n')
