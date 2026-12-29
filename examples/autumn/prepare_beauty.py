"""One-time Blender-to-Stage handoff for Autumn Panoramic Study; does not render."""
import argparse
from itertools import accumulate
import json
from math import isfinite, pi, sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


FOG = 'Layered valley atmosphere'
VALLEY = '05 • Three-dimensional autumn valley'
CURVED_WOOD = {'Elliptical ceiling lamella': 144, 'Window surround | sculpted oak reveal': 256}


def export_glb(source, target):
    result = bpy.ops.export_scene.gltf(
        filepath=str(target), export_format='GLB', export_apply=True,
        export_cameras=True, export_lights=True, export_import_convert_lighting_mode='RAW',
        export_animations=False, export_materials='EXPORT', export_texcoords=True,
        export_normals=True,
    )
    if 'FINISHED' not in result or not target.is_file():
        raise RuntimeError(f'glTF export failed: {source} -> {target}: {result}')


def curved_grain(obj, count, uv):
    """Unwrap the generated ring lofts in metres, with one explicit seam."""
    vertices = obj.data.vertices
    rings = [[v.co for v in vertices[i:i + count]] for i in range(0, len(vertices), count)]
    if any(len(ring) != count for ring in rings):
        raise ValueError(f'{obj.name}: unexpected wood loft topology')
    reference = rings[0]
    along = list(accumulate(((reference[i] - reference[i - 1]).length for i in range(1, count)), initial=0))
    perimeter = along[-1] + (reference[-1] - reference[0]).length
    across = [list(accumulate(((rings[j][i] - rings[j - 1][i]).length for j in range(1, len(rings))),
                              initial=0)) for i in range(count)]
    for face in obj.data.polygons:
        seam = any(index % count == count - 1 for index in face.vertices)
        for loop, index in zip(face.loop_indices, face.vertices, strict=True):
            j, i = divmod(index, count)
            uv[loop].vector = (across[i][j], perimeter if seam and i == 0 else along[i])


def wood_uv(obj, axes_by_material):
    mesh = obj.data
    layer = mesh.uv_layers.new(name='Stage wood | V along grain', do_init=False)
    mesh.uv_layers.active = layer
    layer.active_render = True
    for prefix, count in CURVED_WOOD.items():
        if obj.name.startswith(prefix):
            curved_grain(obj, count, layer.uv)
            return

    mins = Vector([min(v.co[i] for v in mesh.vertices) for i in range(3)])
    maxs = Vector([max(v.co[i] for v in mesh.vertices) for i in range(3)])
    longest_first = sorted(range(3), key=lambda i: mins[i] - maxs[i])
    basis = [Vector((i == 0, i == 1, i == 2)) for i in range(3)]
    handrail = None
    if obj.name.startswith('Footbridge walnut handrail'):
        # Native rods are two matching rings. Use their center-to-center axis, not world X.
        half = len(mesh.vertices) // 2
        handrail = sum((b.co - a.co for a, b in zip(mesh.vertices[:half], mesh.vertices[half:])),
                       Vector()).normalized()
    for face in mesh.polygons:
        material = mesh.materials[face.material_index]
        if material is None or material.name not in axes_by_material:
            continue
        axis = axes_by_material[material.name]
        if obj.name in {'Ceiling slab', 'Subfloor and exterior fascia', 'Pavilion curved platform'}:
            # Slabs have wide faces normal to the nominal material grain; treat them as boards.
            axis = longest_first[0]
        grain = handrail if handrail is not None else basis[axis]
        normal = face.normal
        # On end caps choose a nondegenerate face projection rather than flattening a UV dimension.
        if abs(normal.dot(grain)) > .95:
            grain = next(basis[i] for i in longest_first if abs(normal.dot(basis[i])) < .95)
        across = normal.cross(grain).normalized()
        for loop, index in zip(face.loop_indices, face.vertices, strict=True):
            co = mesh.vertices[index].co - mins
            layer.uv[loop].vector = (co.dot(across), co.dot(grain))


def area_light(obj, multiplier):
    data = obj.data
    if data.shape in {'DISK', 'ELLIPSE'}:
        # Equal-area Stage rectangle for native round/elliptical emitters.
        factor = sqrt(pi) / 2
        width = data.size * factor
        height = (data.size if data.shape == 'DISK' else data.size_y) * factor
    else:
        width = data.size
        height = width if data.shape == 'SQUARE' else data.size_y
    pos, quat, scale = obj.matrix_world.decompose()
    width, height = width * abs(scale.x), height * abs(scale.y)
    return {'name': f'Area | {obj.name}', 'translation': list(pos),
            'rotation': [quat.x, quat.y, quat.z, quat.w],
            'light': {'type': 'area', 'size': [width, height], 'color': list(data.color),
                      'intensity': multiplier * data.energy / (pi * width * height)}}


def world_look(scene, obj, material, density):
    bounds = [obj.matrix_world @ Vector(p) for p in obj.bound_box]
    scatter = next(n for n in material.node_tree.nodes if n.type == 'VOLUME_SCATTER')
    ambient = scene.world.node_tree.nodes['Background']
    strength = ambient.inputs['Strength'].default_value
    return {'ambient': [x * strength for x in ambient.inputs['Color'].default_value[:3]],
            'fog': {'density': density, 'color': list(scatter.inputs['Color'].default_value[:3]),
                    'min': [min(p[i] for p in bounds) for i in range(3)],
                    'max': [max(p[i] for p in bounds) for i in range(3)]}}


def prepare(scene, area_scale, fog_density):
    lights, used, world = [], set(), None
    bpy.context.view_layer.update()
    for obj in list(scene.objects):
        materials = [s.material for s in obj.material_slots if s.material]
        fog_mat = next((m for m in materials if m.name == FOG), None)
        if fog_mat:
            world = world_look(scene, obj, fog_mat, fog_density)
        native_area = obj.type == 'LIGHT' and obj.data.type == 'AREA'
        if native_area and not obj.hide_render:
            lights.append(area_light(obj, area_scale))
        if obj.hide_render or fog_mat or native_area:
            bpy.data.objects.remove(obj, do_unlink=True)
            continue
        if obj.type == 'LIGHT' and obj.data.type == 'SUN' and obj.data.node_tree:
            # Blender 5.2's Cycles glTF exporter reads this node socket rather than Light.energy.
            emission = next((n for n in obj.data.node_tree.nodes if n.type == 'EMISSION'), None)
            if emission is not None:
                emission.inputs['Strength'].default_value = obj.data.energy
        used.update(materials)
        if (obj.type == 'MESH' and len(obj.data.polygons) > 12_000
                and any(c.name == VALLEY for c in obj.users_collection)):
            faces = len(obj.data.polygons)
            modifier = obj.modifiers.new('Stage forest LOD', 'DECIMATE')
            modifier.ratio = min(.15, 5500 / faces)
            print(f'LOD: {obj.name}: {faces:,} native polygons, ratio {modifier.ratio:.5g}', flush=True)

    patches, axes = {}, {}
    for mat in sorted(used, key=lambda m: m.name):
        tree = mat.node_tree
        if not tree:
            continue
        output = tree.nodes.get('Material Output')
        principled = tree.nodes.get('Principled BSDF')
        if not output or not principled:
            continue
        patch = {}
        if any(n.type == 'TEX_WAVE' for n in tree.nodes):
            ramp = next(n.color_ramp for n in tree.nodes if n.type == 'VALTORGB')
            stretched = next(n.inputs[1].default_value for n in tree.nodes if n.type == 'VECT_MATH')
            axis = min(range(3), key=lambda i: abs(stretched[i]))
            axes[mat.name] = axis
            patch['base_color'] = [1, 1, 1, 1]  # Stage multiplies wood by this factor.
            patch['wood'] = {'dark': list(ramp.elements[0].color[:3]),
                             'light': list(ramp.elements[-1].color[:3]),
                             'scale': 28 * abs(stretched[axis]) / 2.1}
        transparent = next((n for n in tree.nodes if n.type == 'BSDF_TRANSPARENT'), None)
        if transparent:
            # Keep real surfaces in the GLB; the Stage sidecar supplies transmission.
            principled.inputs['Base Color'].default_value = transparent.inputs[0].default_value
            principled.inputs['Metallic'].default_value = 0
            patch.update(transmission=1.0, ior=1.4 if mat.name.startswith('Panorama |') else 1.46,
                         thin_walled=True)
        emission = principled.inputs['Emission Strength'].default_value
        if emission > 0:
            patch.update(emissive=list(principled.inputs['Emission Color'].default_value[:3]),
                         emissive_strength=emission)
        if patch:
            patches[mat.name] = patch
        for socket in principled.inputs:
            # Native shaders are procedural; static PBR fallbacks are the interchange baseline.
            for link in list(socket.links):
                tree.links.remove(link)
        tree.links.new(principled.outputs[0], output.inputs['Surface'])
    for obj in scene.objects:
        if obj.type == 'MESH' and any(s.material and s.material.name in axes for s in obj.material_slots):
            wood_uv(obj, axes)
    if world is None:
        raise ValueError(f'missing native fog volume material {FOG!r}')
    return {'materials': patches, 'lights': sorted(lights, key=lambda n: n['name']), 'world': world}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output_directory', type=Path)
    parser.add_argument('--area-scale', type=float, default=.1, help='multiplier on W/(area*pi) radiance')
    parser.add_argument('--fog-density', type=float, default=.0055, help='effective homogeneous extinction')
    args = parser.parse_args()
    if not (isfinite(args.area_scale) and 0 < args.area_scale <= 1):
        parser.error('--area-scale must be in (0, 1]')
    if not (isfinite(args.fog_density) and 0 <= args.fog_density <= 1000):
        parser.error('--fog-density must be in [0, 1000]')
    source = args.source.resolve(strict=True)
    output = args.output_directory.absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    bpy.context.preferences.filepaths.use_scripts_auto_execute = False
    bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False, load_ui=False)
    look = prepare(bpy.context.scene, args.area_scale, args.fog_density)
    with TemporaryDirectory(prefix='.autumn-export-', dir=output.parent) as work:
        staging = Path(work) / 'handoff'
        staging.mkdir()
        export_glb(source, staging / 'beauty.glb')
        (staging / 'look.json').write_text(json.dumps(look, indent=2, allow_nan=False) + '\n', encoding='utf-8')
        staging.rename(output)


if __name__ == '__main__':
    main()
