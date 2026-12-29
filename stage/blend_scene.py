"""Read a saved Blender scene as static Stage IR, without a Blender runtime."""
from bisect import bisect_right
from collections import Counter
import math
from pathlib import Path
import struct

import numpy as np

from .scene import world_matrices


_ANIMATION_WARNING = ('Animation data (including FCurves, drivers and NLA) is not evaluated; '
                      'imported transforms are the saved authored values.')


def open_blend(path, *, legacy_only=False):
    from .blend_binary import open_blend as open_binary
    return open_binary(path, legacy_only=legacy_only)


def read_look(blend, active_scene, path, notes):
    from .blend_look import read_look as convert_look
    return convert_look(blend, active_scene, path, notes)


def read_mesh(mesh, materials, notes):
    from .blend_mesh import read_mesh as convert_mesh
    return convert_mesh(mesh, materials, notes)


def _name(block):
    value = block.get((b'id', b'name'), b'')[2:]
    return value.decode('utf-8', 'replace') or f'Unnamed {block.addr_old:x}'


def _ptr(block, key):
    return block.get_pointer(key, None) if block is not None else None


def _list(block, field):
    item = _ptr(block, (field, b'first'))
    seen = set()
    while item is not None and item.addr_old not in seen:
        seen.add(item.addr_old)
        yield item
        item = _ptr(item, b'next')


def _objects(active, view, warn):
    master = _ptr(active, b'master_collection')
    layer_root = _ptr(view, (b'layer_collections', b'first'))
    found, visited = {}, set()

    def walk(collection, layer):
        if collection is None:
            return
        if collection.get(b'flag', 0) & 8 or (layer is not None and layer.get(b'flag', 0) & 16):
            warn('excluded_collections', 'Collections disabled for rendering or excluded from the saved view layer are omitted.')
            return
        key = (collection.addr_old, layer.addr_old if layer is not None else None)
        if key in visited:
            return
        visited.add(key)
        if layer is not None and layer.get(b'flag', 0) & (32 | 64):
            warn('layer_effects', 'View-layer holdout and indirect-only settings are not applied.')
        for link in _list(collection, b'gobject'):
            obj = _ptr(link, b'ob')
            if obj is not None:
                found[obj.addr_old] = obj
        if layer is None:
            for link in _list(collection, b'children'):
                walk(_ptr(link, b'collection'), None)
        else:
            for child in _list(layer, b'layer_collections'):
                walk(_ptr(child, b'collection'), child)

    if layer_root is not None and _ptr(layer_root, b'collection') is not None:
        walk(_ptr(layer_root, b'collection'), layer_root)
    elif master is not None:
        walk(master, None)
    else:
        # Legacy pre-collection scenes stored Object links in Scene.base.
        for base in _list(active, b'base'):
            obj = _ptr(base, b'object')
            if obj is not None:
                found[obj.addr_old] = obj
    return list(found.values())


def _qmul(a, b):
    x, y, z, w = a
    X, Y, Z, W = b
    return [w*X + x*W + y*Z - z*Y, w*Y - x*Z + y*W + z*X,
            w*Z + x*Y - y*X + z*W, w*W - x*X - y*Y - z*Z]


def _rotation(obj, delta=False):
    mode = obj.get(b'rotmode', 1)
    prefix = b'd' if delta else b''
    if mode == 0:
        w, x, y, z = obj.get(prefix + b'quat', [1., 0., 0., 0.])
        raw = [x, y, z, w]
        length = math.hypot(*raw)
        return [value / length for value in raw] if length else [0., 0., 0., 1.]
    if mode == -1:
        axis = obj.get(prefix + b'rotAxis', [0., 1., 0.])
        half = obj.get(prefix + b'rotAngle', 0.) / 2
        length = math.hypot(*axis)
        return [*(component * math.sin(half) / length for component in axis), math.cos(half)] if length else [0., 0., 0., 1.]
    orders = ('XYZ', 'XZY', 'YXZ', 'YZX', 'ZXY', 'ZYX')
    q = [0., 0., 0., 1.]
    angles = obj.get(prefix + b'rot', [0., 0., 0.])
    for axis in orders[mode-1] if 1 <= mode <= 6 else 'XYZ':
        index = 'XYZ'.index(axis)
        half = angles[index] / 2
        r = [0., 0., 0., math.cos(half)]
        r[index] = math.sin(half)
        q = _qmul(r, q)
    return q


def _transform(obj):
    return {
        'translation': [a + b for a, b in zip(obj.get(b'loc', [0.] * 3), obj.get(b'dloc', [0.] * 3))],
        'rotation': _qmul(_rotation(obj, True), _rotation(obj)),
        'scale': [a * b for a, b in zip(obj.get(b'size', [1.] * 3), obj.get(b'dscale', [1.] * 3))],
    }


def _matrix_quaternion(m):
    trace = np.trace(m)
    if trace > 0:
        s = math.sqrt(trace + 1) * 2
        return [float((m[2, 1]-m[1, 2])/s), float((m[0, 2]-m[2, 0])/s),
                float((m[1, 0]-m[0, 1])/s), s/4]
    i = int(np.argmax(m.diagonal()))
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(1 + m[i, i] - m[j, j] - m[k, k]) * 2
    q = [0., 0., 0., float((m[k, j] - m[j, k])/s)]
    q[i], q[j], q[k] = s/4, float((m[j, i]+m[i, j])/s), float((m[k, i]+m[i, k])/s)
    return q


def _parent_inverse(values):
    """Represent Blender's column-major affine parent inverse by one or two TRS nodes."""
    if values is None:
        return []
    matrix = np.asarray(values, dtype=float).reshape(4, 4).T
    if np.array_equal(matrix, np.eye(4)):
        return []
    linear = matrix[:3, :3]
    scales = np.linalg.norm(linear, axis=0)
    orthogonal = linear / np.where(scales == 0, 1, scales)
    extra = []
    if not np.allclose(orthogonal.T @ orthogonal, np.eye(3), rtol=0, atol=1e-6):
        # Shear has no single TRS decomposition. A chain U·S then Vh preserves it.
        orthogonal, scales, right = np.linalg.svd(linear)
        if np.linalg.det(right) < 0:
            right[-1] *= -1
            scales[-1] *= -1
        extra.append({'rotation': _matrix_quaternion(right)})
    if np.linalg.det(orthogonal) < 0:
        orthogonal[:, -1] *= -1
        scales[-1] *= -1
    return [{'translation': matrix[:3, 3].tolist(), 'rotation': _matrix_quaternion(orthogonal),
             'scale': scales.tolist()}, *extra]


def _named_nodes(objects, active_camera, warn):
    # Hidden/unlinked ancestors still transform their visible descendants.
    visible = {obj.addr_old for obj in objects if not obj.get(b'restrictflag', 0) & 4}
    if active_camera is not None:
        visible.add(active_camera.addr_old)
    all_objects = {obj.addr_old: obj for obj in objects if obj.addr_old in visible}
    if active_camera is not None:
        all_objects.setdefault(active_camera.addr_old, active_camera)
    parents = {}
    for obj in list(all_objects.values()):
        chain = {obj.addr_old}
        while obj.addr_old not in parents:
            parent = _ptr(obj, b'parent')
            if parent is None or parent.addr_old in chain:
                if parent is not None:
                    warn('parent_cycles', 'A cyclic object parent link was ignored.')
                parents[obj.addr_old] = None
                break
            parents[obj.addr_old] = parent.addr_old
            all_objects.setdefault(parent.addr_old, parent)
            chain.add(parent.addr_old)
            obj = parent

    used = set()

    def unique(name):
        if name in used:
            suffix = 2
            while f'{name} [{suffix}]' in used:
                suffix += 1
            name = f'{name} [{suffix}]'
        used.add(name)
        return name

    names = {address: unique(_name(obj)) for address, obj in all_objects.items()}
    for address, obj in all_objects.items():
        name = names[address]
        node = {'name': name, **_transform(obj)}
        parent = parents[address]
        if parent is not None:
            if obj.get(b'partype', 0) & 15:
                warn('special_parenting', 'Bone, vertex or other special parenting is treated as object parenting.')
            parent_name = names[parent]
            for index, pose in enumerate(_parent_inverse(obj.get(b'parentinv', None))):
                helper = unique(f'{name} [parent inverse {index + 1}]')
                yield None, {'name': helper, 'parent': parent_name, **pose}, False
                parent_name = helper
            node['parent'] = parent_name
        yield obj, node, address in visible


def _camera(data, aspect, warn):
    if data.get(b'type', 0) != 0:
        warn('non_perspective_cameras', 'Skipped non-perspective camera optics; Stage requires a perspective camera.')
        return None
    lens = data.get(b'lens', 50.)
    fit = data.get(b'sensor_fit', 0)
    # Blender uses sensor_x for AUTO even when portrait output makes it fit vertically.
    height = data.get(b'sensor_y', 24.) if fit == 2 else data.get(b'sensor_x', 36.)
    if fit == 1 or (fit == 0 and aspect >= 1):
        height /= aspect
    znear, zfar = data.get(b'clipsta', .1), data.get(b'clipend', 1000.)
    if not (lens > 0 and height > 0 and 0 < znear < zfar):
        warn('invalid_cameras', 'Skipped invalid camera optics.')
        return None
    if data.get(b'shiftx', 0.) or data.get(b'shifty', 0.):
        warn('shifted_cameras', 'Camera lens shifts are not applied.')
    if data.get((b'dof', b'flag'), 0) & 1:
        warn('dof_cameras', 'Camera depth of field is not applied.')
    return {'yfov': 2 * math.atan2(height, 2 * lens), 'znear': znear, 'zfar': zfar}


def _light(data, matrix, warn):
    kind = {0: 'point', 1: 'directional', 2: 'spot', 4: 'area'}.get(data.get(b'type'))
    if kind is None:
        warn('unsupported_lights', 'Unsupported light types are omitted.')
        return None
    # 5.x writes new energy independently of the backwards-compatible energy field.
    power = data.get(b'energy_new', None)
    if power is None:
        power = data.get(b'energy', 0.) * (math.pi / 4 if kind == 'area' else 1)
    else:
        power *= 2. ** data.get(b'exposure', 0.)
    mode = data.get(b'mode', 0)
    if mode & (1 << 24):
        warn('light_temperature', 'Light temperature overrides are not evaluated.')
    if data.get(b'nodetree', 0):
        warn('light_nodes', 'Light shader nodes are not evaluated; imported lights use datablock color and power.')
    light = {'type': kind, 'color': [max(0., min(1., data.get(key, 1.))) for key in (b'r', b'g', b'b')]}
    if kind in ('point', 'spot'):
        if data.get(b'radius', 0.) > 0:
            warn('finite_lights', 'Lights with a finite radius use point-source intensity and do not produce soft shadows.')
        # Cycles treats a normalized point and spot as an isotropic point power;
        # the spotlight then masks that distribution without renormalizing it.
        power /= math.pi * (1 if mode & (1 << 25) else 4)
        if kind == 'spot':
            outer = max(.001, min(math.pi / 2, data.get(b'spotsize', math.pi / 4) / 2))
            blend = max(.001, min(1., data.get(b'spotblend', .15)))
            inner = math.acos(min(1., math.cos(outer) + blend * (1 - math.cos(outer))))
            light.update(inner=inner, outer=outer)
        if mode & (1 << 20) and data.get(b'att_dist', 0.) > 0:
            light['range'] = data.get(b'att_dist')
    elif kind == 'area':
        shape = data.get(b'area_shape', 0)
        width = data.get(b'area_size', 1.)
        height = data.get(b'area_sizey', width) if shape in (1, 5) else width
        if shape in (4, 5):
            # Equal-area rectangle retains total flux without requiring an ellipse emitter.
            width *= math.sqrt(math.pi) / 2
            height *= math.sqrt(math.pi) / 2
            warn('elliptical_lights', 'Disk and ellipse emitters are represented by equal-area rectangles.')
        basis = np.asarray(matrix)[:3, :2]
        area = width * height * float(np.linalg.norm(np.cross(basis[:, 0], basis[:, 1])))
        if width <= 0 or height <= 0 or area <= 0:
            warn('degenerate_area_lights', 'Area lights with zero or invalid area are omitted.')
            return None
        if data.get(b'area_spread', math.pi) < math.pi - 1e-5:
            warn('area_light_spread', 'Area light beam spread is replaced by Lambertian emission.')
        power /= math.pi * (1 if mode & (1 << 25) else area)
        light['size'] = [width, height]
    elif data.get(b'sun_angle', 0.) > 0:
        warn('sun_angular_size', 'Sun angular diameter is approximated by a directional emitter.')
    light['intensity'] = max(0., power)
    return light


def _direct_block(owner, key):
    address = owner.get(key, 0)
    if not address:
        return None
    # Blender may reuse temporary direct-data addresses across datablocks.
    # Read material arrays only within the owning ID, not BAT's global pointer map.
    blocks = owner.bfile.blocks
    start = bisect_right(blocks, owner.file_offset, key=lambda block: block.file_offset)
    for index in range(start, len(blocks)):
        block = blocks[index]
        if block.code != b'DATA':
            break
        if block.addr_old == address:
            return block
    return None


def _material_slots(obj, mesh, known_materials, warn):
    def slots(owner):
        block = _direct_block(owner, b'mat')
        if block is None:
            return []
        header = owner.bfile.header
        count = min(owner.get(b'totcol', 0), block.size // header.pointer_size)
        if count <= 0:
            return []
        fmt = header.endian_str.decode() + str(count) + ('Q' if header.pointer_size == 8 else 'I')
        return list(struct.unpack_from(fmt, block.raw_data()))

    addresses = slots(mesh)
    overrides = _direct_block(obj, b'matbits')
    if overrides is not None:
        obj_slots = slots(obj)
        for i, use_object in enumerate(overrides.raw_data()[:len(obj_slots)]):
            if use_object:
                addresses.extend([0] * (i + 1 - len(addresses)))
                addresses[i] = obj_slots[i]
    materials = []
    for address in addresses:
        mat = mesh.bfile.dereference_pointer(address) if address else None
        name = _name(mat) if mat is not None else None
        if name and name not in known_materials:
            warn('missing_materials', 'Unresolved material slots use the Stage default material.')
            name = None
        materials.append(name)
    return tuple(materials)


def _object_features(obj, warn):
    if obj.get(b'adt', 0):
        warn('animated_ids', _ANIMATION_WARNING)
    for list_name, key, message in (
        (b'modifiers', 'modifiers', 'Object modifiers are not applied; meshes use saved base geometry.'),
        (b'constraints', 'constraints', 'Object constraints are not evaluated.'),
        (b'particlesystem', 'particles', 'Particle systems are not evaluated.'),
    ):
        for _ in _list(obj, list_name):
            warn(key, message)
    if obj.get(b'transflag', 0) & ((1 << 4) | (1 << 8) | (1 << 9) | (1 << 11)):
        warn('instances', 'Object and collection instances are not expanded.')
    if obj.get(b'rigidbody_object', 0):
        warn('rigid_bodies', 'Physics simulations are not evaluated.')


def read_blend(path: Path, *, legacy_only=False) -> dict:
    """Import the active scene and report features not evaluated by this reader."""
    path = Path(path)
    with open_blend(path, legacy_only=legacy_only) as blend:
        globals_ = blend.code_index.get(b'GLOB', [])
        glob = globals_[0] if globals_ else None
        scenes = blend.code_index.get(b'SC', [])
        active = _ptr(glob, b'curscene') or (scenes[0] if scenes else None)
        if active is None:
            raise ValueError('No Scene datablock in .blend file')
        view = _ptr(glob, b'cur_view_layer') or _ptr(active, (b'view_layers', b'first'))
        notes, counts, adapter_notes = [], Counter(), Counter()

        def warn(key, message):
            counts[key] += 1
            if message not in notes:
                notes.append(message)

        def render(field, default):
            return active.get((b'r', field), default)

        percent = max(1, render(b'size', 100))
        width = max(1, render(b'xsch', 1920) * percent // 100)
        height = max(1, render(b'ysch', 1080) * percent // 100)
        xasp = render(b'xasp', 1.) or 1.
        yasp = render(b'yasp', 1.) or 1.
        if xasp != yasp:
            warn('non_square_pixels', 'Blender pixel aspect informs camera FOV; Stage output pixels are square.')
        if active.get((b'unit', b'scale_length'), 1.) not in (0., 1.):
            warn('scene_unit_scale', 'Non-default Blender scene unit scale is not applied; one Blender unit is treated as one metre.')
        aspect = width * xasp / (height * yasp)
        fps_base = render(b'frs_sec_base', 1.) or 1.
        source_fps = render(b'frs_sec', 24) / fps_base
        fps = max(1, round(source_fps))
        if not math.isclose(source_fps, fps, abs_tol=1e-6):
            warn('fractional_fps', 'Scene frame rate was rounded to Stage’s integer frame rate.')
        duration = max(1, render(b'efra', 250) - render(b'sfra', 1) + 1) / fps
        active_camera = _ptr(active, b'camera')
        materials, textures, world = read_look(blend, active, path, adapter_notes)
        nodes, cameras, lights = [], [], []
        mesh_cache = {}
        selected_camera = None
        if active.get(b'adt', 0):
            warn('animated_ids', _ANIMATION_WARNING)
        for block in getattr(blend, 'blocks', ()):
            if block.code == b'DATA' and block.dna_type.dna_type_id == b'FCurve':
                counts['fcurves_in_file'] += block.count
        if counts['fcurves_in_file']:
            notes.append('FCurve datablocks were found in the file; no animation was imported.')
        for obj, node, visible in _named_nodes(_objects(active, view, warn), active_camera, warn):
            nodes.append(node)
            if obj is not None:
                _object_features(obj, warn)
            if not visible:
                continue
            kind = obj.get(b'type')
            expected = {1: b'ME', 10: b'LA', 11: b'CA'}.get(kind)
            data = _ptr(obj, b'data') if expected else None
            if expected and (data is None or data.code != expected):
                warn('missing_data', 'Missing or externally linked Object data is not loaded.')
                continue
            if data is not None and data.get(b'adt', 0):
                warn('animated_ids', _ANIMATION_WARNING)
            if kind == 11:
                camera = _camera(data, aspect, warn)
                if camera is not None:
                    node['camera'] = camera
                    cameras.append(node)
                    if active_camera is not None and obj.addr_old == active_camera.addr_old:
                        selected_camera = node['name']
            elif kind == 10:
                lights.append((node, data))
            elif kind == 1:
                names = _material_slots(obj, data, materials, warn)
                key = data.addr_old, names
                if key not in mesh_cache:
                    raw_mesh = read_mesh(data, list(names), adapter_notes)
                    primitives = []
                    for primitive in raw_mesh['primitives']:
                        if materials.get(primitive.get('material'), {}).get('volume_only'):
                            continue
                        if primitive.get('material') is None:
                            primitive.pop('material', None)
                        primitives.append(primitive)
                    mesh_cache[key] = {**raw_mesh, 'primitives': primitives}
                if mesh_cache[key]['primitives']:
                    node['mesh'] = mesh_cache[key]
                if data.get(b'key', 0):
                    warn('shape_keys', 'Mesh shape keys are not evaluated; imported meshes use the basis geometry.')
                if obj.get(b'restrictflag', 0) & (0x1f << 3):
                    warn('ray_visibility', 'Per-ray mesh visibility settings are not applied.')
            elif kind in (2, 3, 4, 27):
                warn('curves', 'Curve, text, and surface geometry is not converted; only its transform is retained.')
            elif kind != 0:
                warn('unsupported_objects', 'Unsupported Object types have their transforms only.')
        if active_camera is not None and selected_camera is None:
            warn('active_camera_unavailable', 'The saved active camera cannot be rendered by Stage.')
        if lights or cameras:
            matrices = world_matrices({'nodes': nodes}, 0)
            for node in cameras:
                basis = np.asarray(matrices[node['name']])[:3, :3]
                if not np.allclose(basis.T @ basis, np.eye(3), rtol=0, atol=1e-5) or np.linalg.det(basis) < 0:
                    warn('transformed_camera_basis', 'Scaled, sheared, or mirrored camera transforms may not match Blender framing.')
            for node, data in lights:
                light = _light(data, matrices[node['name']], warn)
                if light is not None:
                    node['light'] = light
        counts.update(adapter_notes)
        notes.extend(f'{issue} ({count})' for issue, count in sorted(adapter_notes.items()) if count)
        counts.update({name: sum(name in node for node in nodes) for name in ('mesh', 'camera', 'light')})
        counts.update(nodes=len(nodes), materials=len(materials), textures=len(textures))
        return {
            'fps': fps, 'duration': duration, 'tracks': [], 'nodes': nodes,
            'materials': materials, 'textures': textures, 'world': world,
            'blend_report': {'format': 'BLENDER', 'version': blend.header.version,
                             'file_format_version': blend.header.file_format_version,
                             'compressed': getattr(blend, 'is_compressed', False),
                             'scene': _name(active), 'camera': selected_camera, 'width': width, 'height': height,
                             'frame': render(b'cfra', 1), 'counts': counts, 'warnings': notes},
        }
