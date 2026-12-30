"""Author and reopen synthetic saves using bpy 5.2.3. See video-poly.md."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from author_round_poly import curve

W, H = 240, 160
START, CUT, END = 10, 13, 14
assert bpy.app.version == (5, 2, 3), bpy.app.version_string
dest = Path(sys.argv[-1]).resolve(strict=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
for screen in bpy.data.screens:
    for area in screen.areas:
        for space in area.spaces:
            if space.type == 'FILE_BROWSER' and space.params:
                space.params.directory = b' ' * 1281
                space.params.directory = b'/'
scene = bpy.context.scene
scene.sequence_editor_clear()
scene.render.filepath = ' ' * 1023
scene.render.filepath = '/'
scene.render.resolution_x, scene.render.resolution_y = W, H
scene.render.resolution_percentage = 100
scene.render.fps = 4
scene.frame_start, scene.frame_end = START, END


def add(label, datablock):
    obj = bpy.data.objects.new(label, datablock)
    scene.collection.objects.link(obj)
    return obj


camera = add('Moving Camera', bpy.data.cameras.new('Moving Lens'))
scene.camera = camera
camera.location = (-.32, 0, 6)
camera.keyframe_insert(data_path='location', index=0, frame=START)
camera.location.x = .33
camera.keyframe_insert(data_path='location', index=0, frame=CUT - 1)
fixed = add('Cut Camera', bpy.data.cameras.new('Cut Lens'))
fixed.location = (-.23, .42, 6.4)
fixed.rotation_euler = (.04, -.04, .11)
scene.timeline_markers.new('Cut', frame=CUT).camera = fixed
# Blender uses the earliest bound marker even before its frame.
scene.timeline_markers.new('Opening', frame=START).camera = camera
cap = curve(scene, 'Cap', [(-1.42, .52, -.38), (-1.15, .53, .73)], 3)
bend = curve(scene, 'Bend', [(-.94, -.7, -.14), (-.38, -.41, .44),
                            (.06, -.76, .08), (.52, -.52, -.27)], 4)
bend.rotation_euler.z = .17
bend.scale = (.88, 1.13, .96)
loop = curve(scene, 'Loop', [(.55, .46, .10), (.74, .92, .08), (1.37, .70, -.11),
                             (1.25, .16, .33), (.71, .11, -.07)], 5, cyclic=True)
mesh = bpy.data.meshes.new('Crossing quad')
mesh.from_pydata([(-.7, -.70, .82), (.48, -.71, -.38), (.48, -.56, -.38),
                 (-.7, -.55, .82)], [], [(0, 1, 2, 3)])
add('Quad', mesh)
red = bpy.data.materials.new('Red')
red.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (.8, .03, .02, 1)
mesh.materials.append(red)
scene.frame_set(START + 1)


def save(suffix, compress=True):
    path = dest / f'video-poly-{suffix}.blend'
    bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=compress, relative_remap=False)
    return path


raw = save('raw', False)
zstd = save('zstd')
cap.data.use_fill_caps = False
save('unsupported')
cap.data.use_fill_caps = True


def swatch(name, base, diffuse):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*diffuse, 1)
    m.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value = (*base, 1)
    return m


green = swatch('Green', (.02, .87, .04), (.9, .02, .03))
blue = swatch('Blue', (.025, .04, .91), (.02, .91, .02))
yellow = swatch('Yellow', (.83, .91, .03), (.02, .03, .92))
cap.data.materials.append(red)
cap.data.materials.append(blue)
cap.data.splines[0].material_index = 1
bend.data.materials.append(green)
loop.data.materials.append(red)
loop.material_slots[0].link = 'OBJECT'
loop.material_slots[0].material = yellow
material_save = save('material')
cap.data.splines[0].material_index = 0
for obj in (cap, bend, loop):
    obj.data.materials.clear()
cap.parent = bend
save('parented')
cap.parent = None
# The illegal curve must not influence the mesh-only control when hidden.
cap.data.use_fill_caps = False
for obj in (cap, bend, loop):
    obj.hide_render = True
save('hidden')
cap.hide_render = False
cap.data.use_fill_caps = True
cap.data.bevel_resolution = 32
points = cap.data.splines[0].points
points.add(128)
for i, point in enumerate(points):
    point.co = (-1.6+i*.008, .35, i*.001, 1)
    point.radius = 1
scene.frame_end = START + 1799
save('clip-limit')
# Change only the sampled camera contract: no motion or cuts.
camera.animation_data_clear()
scene.timeline_markers.clear()
scene.camera = camera
save('fixed-clip-limit')


def evaluated_reference(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    scene = bpy.context.scene
    samples = []
    for f in range(START, END + 1):
        scene.frame_set(f)
        deps = bpy.context.evaluated_depsgraph_get()
        camera = scene.camera.evaluated_get(deps)
        assert camera.name == ('Moving Camera' if f < CUT else 'Cut Camera')
        origin = camera.matrix_world.translation
        rotation = camera.matrix_world.to_quaternion()
        corners = camera.data.view_frame(scene=scene)
        xmin, xmax = min(v.x for v in corners), max(v.x for v in corners)
        ymin, ymax = min(v.y for v in corners), max(v.y for v in corners)
        trees, swatches = {}, {}
        for name in ('Quad', 'Cap', 'Bend', 'Loop'):
            obj = scene.objects[name].evaluated_get(deps)
            if obj.hide_render:
                continue
            mesh = obj.to_mesh()
            mesh.calc_loop_triangles()
            trees[name] = BVHTree.FromPolygons([obj.matrix_world @ v.co for v in mesh.vertices],
                                               [t.vertices[:] for t in mesh.loop_triangles], all_triangles=True)
            def linear_to_srgb(c):
                return round(255*(12.92*c if c < .0031308 else 1.055*c**(1/2.4)-.055))

            def rgb(tri):
                i = mesh.polygons[tri.polygon_index].material_index
                if i < len(obj.material_slots) and obj.material_slots[i].material:
                    m = obj.material_slots[i].material
                    output = m.node_tree.get_output_node('EEVEE')
                    node = output.inputs['Surface'].links[0].from_node
                    return tuple(linear_to_srgb(c) for c in node.inputs['Base Color'].default_value[:3])
                return None

            swatches[name] = [rgb(t) for t in mesh.loop_triangles]
            obj.to_mesh_clear()
        cap_a, cap_b = [p.co.xyz for p in scene.objects['Cap'].data.splines[0].points]
        cap_axis = (cap_b - cap_a).normalized()
        mask, rays = [], {}
        for y in range(H):
            row = []
            for x in range(W):
                direction = rotation @ Vector((xmin + (x+.5)*(xmax-xmin)/W,
                                               ymax - (y+.5)*(ymax-ymin)/H, corners[0].z)).normalized()
                hits = sorted((distance, name, p, normal, tri) for name, tree in trees.items()
                              for p, normal, tri, distance in [tree.ray_cast(origin, direction)] if p is not None)
                row.append('1' if hits else '0')
                if not hits:
                    continue
                distance, name, p, normal, tri = hits[0]
                local_n = rotation.inverted() @ normal
                shade = int(105 + 125 * max(0, min(1, -.334*local_n.x + .459*local_n.y + .835*local_n.z)))
                key = name
                if name == 'Cap' and abs((p - cap_b).dot(cap_axis)) < 1e-5:
                    key = 'Front cap face'
                if len(hits) > 1 and {name, hits[1][1]} == {'Quad', 'Bend'} and hits[1][0] - distance > .025:
                    key = f'{name} in front'
                rays[x, y] = (key, shade, swatches[name][tri])
            mask.append(''.join(row))
        witnesses = {}
        for (x, y), (key, shade, rgb) in rays.items():
            # Keep only stable interior samples with the same winner and shade.
            if all(rays.get((x+dx, y+dy)) == (key, shade, rgb) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                w = [x, y, shade]
                if path == material_save: w.append(rgb)
                witnesses.setdefault(key, []).append(w)
        required = ('Bend in front', 'Quad in front', 'Front cap face', 'Loop') if 'Bend' in trees else ('Quad',)
        assert all(witnesses.get(k) for k in required), (f, witnesses.keys())
        for key in required:
            rows = witnesses[key]
            witnesses[key] = [rows[i] for i in sorted({len(rows)//4, len(rows)//2, 3*len(rows)//4})]
        samples.append({'frame': f, 'camera': camera.name, 'camera_x': origin.x,
                        'mask_runs': [[y, a, b] for y, row in enumerate(mask)
                                      for a, b in runs(row)],
                        'witnesses': {k: witnesses[k] for k in required}})
    return samples


def runs(row):
    ends = [i for i in range(len(row)+1) if ('0'+row+'0')[i] != ('0'+row+'0')[i+1]]
    return zip(ends[::2], ends[1::2])


visible = evaluated_reference(raw)
assert visible == evaluated_reference(zstd)
assert len({r['camera_x'] for r in visible[:3]}) == 3
hidden = evaluated_reference(dest / 'video-poly-hidden.blend')
(dest / 'video-poly-oracle.json').write_text(json.dumps({
    'blender': bpy.app.version_string, 'build': bpy.app.build_hash.decode(),
    'size': [W, H], 'visible': visible, 'hidden': hidden,
    'material': evaluated_reference(material_save)}, separators=(',', ':')) + '\n')
