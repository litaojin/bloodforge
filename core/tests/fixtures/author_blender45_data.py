"""Author and reopen public Blender 4.5.18 CPU data-pass controls."""
import json
from pathlib import Path
import sys

import bpy

out = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
assert bpy.app.version == (4, 5, 18), bpy.app.version_string
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version = 0
scene = bpy.context.scene
r = scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = 160, 96, 100
r.fps = 24
r.filepath = '//'
scene.unit_settings.system = 'METRIC'
scene.unit_settings.scale_length = .375
scene.frame_start, scene.frame_end = 11, 16


def triangle(name, points):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], [(0, 1, 2)])
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj


def camera(name, x, yaw, near, far):
    data = bpy.data.cameras.new(name)
    data.lens = 45
    data.clip_start, data.clip_end = near, far
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = (x, 0, 10)
    obj.rotation_euler.y = yaw
    return obj


def save(stem, enc='raw'):
    scene.frame_set(11)
    bpy.ops.wm.save_as_mainfile(filepath=str(out / f'{stem}-{enc}.blend'), compress=enc == 'zstd', copy=True)


def key(obj, path, frame, value, axis=-1):
    if axis == -1:
        setattr(obj, path, value)
    else:
        getattr(obj, path)[axis] = value
    obj.keyframe_insert(data_path=path, frame=frame, index=axis)


# Opposite winding and oblique normals distinguish each nearest surface.
mover = triangle('Mover', [(-1.3, -1., .32), (.1, 1.65, -.28), (1.45, -.93, .05)])
rear = triangle('Stationary', [(-2.35, -1.6, -.28), (2.28, -1.4, .23), (.34, 1.9, .12)])
mover.scale = (.91, 1.07, 1.16)
mover.rotation_euler.z = .08
mover.delta_location.x = .15
mover.location.y = .1
for frame, x, z in ((11, -.7, 2.45), (13, .18, -1.3), (16, .98, 2.15)):
    key(mover, 'location', frame, x, 0)
    key(mover, 'location', frame, z, 2)
a = camera('A', 0, 0, .625, 18)
b = camera('B', .65, -.105, 1.25, 21)
scene.camera = a
scene.timeline_markers.new('Opening', frame=11).camera = a
scene.timeline_markers.new('Hard cut', frame=14).camera = b
key(a, 'location', 11, 0, 0)
key(a, 'location', 13, .1, 0)
key(a.data, 'lens', 11, 44.)
key(a.data, 'lens', 13, 47.)

shutter = triangle('Shutter', [(.6, -1.15, 3.2), (1.65, -.7, 3.2), (1.21, .5, 3.2)])
for f,v in ((11, True), (13, False), (15, True)):
    key(shutter, 'hide_render', f, v)
    key(shutter, 'hide_viewport', f, v)
# A second Base has the same visibility action but its collection is
# render-disabled. Conversely, a static render-disabled collection must not
# turn visible merely because the data route now uses Blender 4.5 Base records.
omitted = bpy.data.collections.new('Render disabled')
omitted.hide_render = True
scene.collection.children.link(omitted)
for i in range(2):
    ob = shutter.copy()
    ob.name = f'Omitted {i}'
    omitted.objects.link(ob)
    ob.location.z = 2
    if i == 1:
        ob.animation_data_clear()
        ob.hide_render = False
        ob.hide_viewport = False

# Direct Glass in front of an opaque mesh must expose the rear winner.
glass = triangle('Glass', [(-.45, -.75, 4.3), (.55, -.65, 4.3), (.0, .19, 4.3)])
mat = bpy.data.materials.new('Direct glass')
mat.use_nodes = True
tree = mat.node_tree
tree.nodes.clear()
tree.links.new(tree.nodes.new('ShaderNodeBsdfGlass').outputs['BSDF'], tree.nodes.new('ShaderNodeOutputMaterial').inputs['Surface'])
glass.data.materials.append(mat)
for enc in ('raw', 'zstd'):
    save('cut', enc)
key(mover, 'rotation_euler', 11, .13, 2)
save('rotation')
# Starting from the unmodified positive scene for each independent refusal.
bpy.ops.wm.open_mainfile(filepath=str(out/'cut-raw.blend'), use_scripts=False, load_ui=False)
scene=bpy.context.scene
mover=scene.objects['Mover']
mover.modifiers.new('Out of scope', 'BEVEL')
save('modifier')
mover.modifiers.clear()
# Reuse the saved nonplanar fold from author_video_quad.py. CPU data must
# not publish a rear winner after silently dropping this opaque polygon.
fold_mesh = bpy.data.meshes.new('Folded Quad')
fold_mesh.from_pydata([(-1,-.72,0),(1,.75,.05),(-1,.87,0),(.76,-.57,.013)], [], [(0,1,2,3)])
fold = bpy.data.objects.new('Folded Quad', fold_mesh)
scene.collection.objects.link(fold)
save('folded')
bpy.data.objects.remove(fold, do_unlink=True)
# Pose budget: 64 animated meshes × 1,024 samples exactly; one frame beyond fails.
bpy.data.objects.remove(scene.objects['Shutter'], do_unlink=True)
for i in range(63):
    ob=mover.copy()
    ob.name=f'Offscreen {i:02}'
    scene.collection.objects.link(ob)
    ob.location.y=100
scene.frame_end=1035
save('pose', 'zstd')


def sample(scene, frame):
    scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    cam = scene.camera.evaluated_get(dg)
    assert cam.is_evaluated
    view = cam.matrix_world.inverted()
    sx, sy = zip(*[(p.x/-p.z, p.y/-p.z) for p in cam.data.view_frame(scene=scene)])
    triangles = []
    for name in ('Mover', 'Stationary', 'Shutter', 'Glass'):
        ob = bpy.data.objects[name]
        e = ob.evaluated_get(dg)
        # A hide_viewport track can exclude a render-hidden ID from the depsgraph.
        if e.hide_render or not e.is_evaluated:
            assert name == 'Shutter' and frame in (11, 12, 15, 16)
            continue
        transform = view @ e.matrix_world
        e.data.calc_loop_triangles()
        for tri in e.data.loop_triangles:
            triangles.append(dict(name=name, points=[list(transform @ e.data.vertices[i].co) for i in tri.vertices]))
    return dict(frame=frame, camera=cam.name, near=cam.data.clip_start, far=cam.data.clip_end,
                slopes=[min(sx), max(sx), min(sy), max(sy)], triangles=triangles)


oracle = {}
for enc in ('raw', 'zstd'):
    src = out/f'cut-{enc}.blend'
    bpy.ops.wm.open_mainfile(filepath=str(src), use_scripts=False, load_ui=False)
    scene = bpy.context.scene
    engine = {'CYCLES': 'CYCLES', 'BLENDER_EEVEE': 'EEVEE', 'BLENDER_EEVEE_NEXT': 'EEVEE'}.get(scene.render.engine, 'ALL')
    glass = bpy.data.objects['Glass'].material_slots[0].material.node_tree.get_output_node(engine)
    assert glass.inputs['Surface'].links[0].from_node.type == 'BSDF_GLASS'
    assert scene.collection.children['Render disabled'].hide_render
    oracle[enc] = [sample(scene,f) for f in range(11,17)]
(out/'oracle.json').write_text(json.dumps(oracle))
