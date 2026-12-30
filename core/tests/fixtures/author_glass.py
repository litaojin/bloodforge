"""Generate and reopen the public first-opaque fixture with Blender 5.2 bpy.

Run with a Python that has bpy 5.2, or blender --background --python this.py -- OUT.blend.
"""
from pathlib import Path
import sys

import bpy

assert bpy.app.version[:2] == (5, 2)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.render.resolution_x = scene.render.resolution_y = 96
scene.render.resolution_percentage = 100
scene.render.fps = 4
scene.frame_start, scene.frame_end = 7, 10


def place(name, data, where=(0, 0, 0)):
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = where
    return obj


def material(name, color, target='ALL', shader='ShaderNodeBsdfGlass'):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = color
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    out = tree.nodes.new('ShaderNodeOutputMaterial')
    out.target = target
    node = tree.nodes.new(shader)
    tree.links.new(node.outputs[0], out.inputs['Surface'])
    return mat, out, node


def quad(l, r, b, t, z):
    return [(l, b, -z), (r, b, -z), (r, t, -z), (l, t, -z)]


def mesh(name, quads, materials, slots, reverse=False):
    data = bpy.data.meshes.new(name)
    data.from_pydata([v for q in quads for v in q], [],
                     [tuple(range(4*i, 4*i+4))[::(-1 if reverse else 1)] for i in range(len(quads))])
    for mat in materials:
        data.materials.append(mat)
    for face, slot in zip(data.polygons, slots, strict=True):
        face.material_index = slot
    return data


for frame, name, where in [(7, 'First', (0, 0, 0)), (9, 'Cut', (.21, .17, 0))]:
    cam = place(name, bpy.data.cameras.new(name), where)
    cam.data.lens, cam.data.sensor_width = 18, 36
    cam.data.clip_start, cam.data.clip_end = .5, 8
    scene.timeline_markers.new(name, frame=frame).camera = cam
    if frame == 7:
        scene.camera = cam

opaque, _, _ = material('Opaque', (.7, .12, .1, 1), shader='ShaderNodeBsdfDiffuse')
glass, _, _ = material('Direct glass', (.2, .6, .9, 1))
target_glass, _, _ = material('Target glass', (.2, .6, .9, 1), shader='ShaderNodeBsdfDiffuse')
tree = target_glass.node_tree
out = tree.nodes.new('ShaderNodeOutputMaterial')
out.target = 'CYCLES'
tree.links.new(tree.nodes.new('ShaderNodeBsdfGlass').outputs[0], out.inputs['Surface'])
# Exact-target opaque branch must win over All glass even with diffuse alpha < 1.
target, _, _ = material('Target and diffuse alpha', (.6, .2, .7, .2))
tree = target.node_tree
out = tree.nodes.new('ShaderNodeOutputMaterial')
out.target = 'CYCLES'
tree.links.new(tree.nodes.new('ShaderNodeBsdfDiffuse').outputs[0], out.inputs['Surface'])
mixed, out, p = material('Opaque mix', (.15, .8, .3, 1), shader='ShaderNodeBsdfPrincipled')
tree = mixed.node_tree
mix = tree.nodes.new('ShaderNodeMixShader')
mix.inputs[0].default_value = 1  # Principled only, but clay still omits the face.
tree.links.new(tree.nodes.new('ShaderNodeBsdfTransparent').outputs[0], mix.inputs[1])
tree.links.new(p.outputs[0], mix.inputs[2])
tree.links.new(mix.outputs[0], out.inputs['Surface'])
linked, _, g = material('Linked glass', (.4, .5, .8, 1), 'CYCLES')
linked.node_tree.links.new(linked.node_tree.nodes.new('ShaderNodeValue').outputs[0], g.inputs['Roughness'])
muted, _, g = material('Muted glass', (.4, .5, .8, 1))
g.mute = True
volume, out, _ = material('Glass with volume', (.4, .5, .8, 1))
volume.node_tree.links.new(volume.node_tree.nodes.new('ShaderNodeVolumePrincipled').outputs[0], out.inputs['Volume'])
displaced, out, _ = material('Glass with displacement', (.4, .5, .8, 1))
displaced.node_tree.links.new(displaced.node_tree.nodes.new('ShaderNodeDisplacement').outputs[0], out.inputs['Displacement'])
transmission, _, p = material('Principled transmission', (.4, .5, .8, 1), shader='ShaderNodeBsdfPrincipled')
p.inputs['Transmission Weight'].default_value = .6

shared = mesh('Shared pane', [quad(-1.68, -.90, -.18, .67, 2)], [glass], [0], reverse=True)
place('Glass only object', shared)
override = place('Opaque slot override', shared, (2.30, 0, 0))
override.material_slots[0].link = 'OBJECT'
override.material_slots[0].material = opaque
place('Front face slots', mesh('Mixed slots', [quad(-.83, -.10, -.18, .67, 2), quad(-.02, .55, -.18, .67, 2)],
                              [target_glass, opaque], [0, 1], reverse=True))
controls = [target, mixed, linked, muted, volume, displaced, transmission]
place('Unsupported controls', mesh('Controls', [quad(-1.70+.43*i, -1.35+.43*i, -.84, -.43, 2)
                                               for i in range(8)],
                                   controls, [0, 1, 2, 3, 4, 5, 6, 1], reverse=True))
place('Rear', mesh('Rear quad', [quad(-3.29, 3.33, -2.47, .46, 4)], [opaque], [0]))
place('Nearer opaque', mesh('Near quad', [quad(-.56, -.31, -.08, .16, 1.5)], [opaque], [0], reverse=True))

scene.frame_set(7)
bpy.context.preferences.filepaths.save_version = 0
path = str(Path(sys.argv[-1]).resolve())
bpy.ops.wm.save_as_mainfile(filepath=path, compress=True)
bpy.ops.wm.open_mainfile(filepath=path)
assert bpy.context.scene.render.engine == 'CYCLES'
assert [m.frame for m in bpy.context.scene.timeline_markers] == [7, 9]
a, b = (bpy.data.objects[n] for n in ('Glass only object', 'Opaque slot override'))
assert a.data == b.data and b.material_slots[0].link == 'OBJECT' and b.material_slots[0].material.name == 'Opaque'
assert [p.material_index for p in bpy.data.objects['Front face slots'].data.polygons] == [0, 1]
assert {n.target for n in bpy.data.materials['Target and diffuse alpha'].node_tree.nodes
        if n.type == 'OUTPUT_MATERIAL'} == {'ALL', 'CYCLES'}
for name, kind in [('Target and diffuse alpha', 'BSDF_DIFFUSE'), ('Target glass', 'BSDF_GLASS')]:
    selected = bpy.data.materials[name].node_tree.get_output_node('CYCLES')
    assert selected.target == 'CYCLES' and selected.inputs['Surface'].links[0].from_node.type == kind
print(f'Reopened {path} with Blender {bpy.app.version_string}', flush=True)
