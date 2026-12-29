"""Extract object-local Blender mesh surfaces as compact Stage numpy primitives."""
from bisect import bisect_left

import numpy as np


def _direct_data(owner):
    # Blender reloads the direct-data map for each ID. Save-time temp addresses
    # are reused across Mesh IDs, so BAT's file-wide address table is not enough.
    blocks = owner.bfile.blocks
    start = bisect_left(blocks, owner.file_offset, key=lambda block: block.file_offset)
    direct = {}
    for index in range(start + 1, len(blocks)):
        block = blocks[index]
        if block.code != b"DATA":
            break
        direct[block.addr_old] = block
    return direct


def _attributes(mesh, direct):
    root = b"attribute_storage"
    declarations = direct.get(mesh.get((root, b"dna_attributes"), 0))
    if declarations is None:
        return {}
    count = mesh.get((root, b"dna_attributes_num"), 0)
    if not 0 <= count <= declarations.count or count * declarations.dna_type.size > declarations.size:
        raise ValueError("invalid mesh attribute declaration count")
    attributes = {}
    for i in range(count):
        name = direct.get(declarations.get(b"name", array_index=i))
        if name is not None:
            key = (name.as_bytes_string(), declarations.get(b"domain", array_index=i),
                   declarations.get(b"data_type", array_index=i))
            storage = direct.get(declarations.get(b"data", array_index=i))
            attributes[key] = (storage, declarations.get(b"storage_type", array_index=i))
    return attributes


def _custom_data(mesh, direct, attributes):
    """Add generic attributes still stored as legacy CustomData layers."""
    # CustomData and AttributeStorage have distinct type enums.
    type_codes = {11: 3, 48: 7, 49: 6}
    active_uv = None
    for fields, domain in (((b"vdata", b"vert_data"), 0), ((b"pdata", b"face_data"), 2),
                           ((b"ldata", b"corner_data"), 3)):
        for field in fields:
            layers = direct.get(mesh.get((field, b"layers"), 0))
            if layers is not None:
                break
        else:
            continue
        count = mesh.get((field, b"totlayer"), 0)
        if not 0 <= count <= layers.count or count * layers.dna_type.size > layers.size:
            raise ValueError("invalid CustomData layer count")
        uv_names = []
        active_index = 0
        for i in range(count):
            kind = type_codes.get(layers.get(b"type", array_index=i))
            if kind is None:
                continue
            name = layers.get(b"name", array_index=i)
            block = direct.get(layers.get(b"data", array_index=i))
            attributes.setdefault((name, domain, kind), (block, None))
            if domain == 3 and kind == 6:
                if not uv_names:
                    active_index = layers.get(b"active", 0, array_index=i)
                uv_names.append(name)
        if 0 <= active_index < len(uv_names):
            active_uv = uv_names[active_index]
    return active_uv


def _read_array(block, length, dtype, width=1):
    if block is None or length < 0:
        raise ValueError("missing mesh array or invalid length")
    dtype = np.dtype(block.bfile.header.endian_str.decode() + dtype)
    size = length * width * dtype.itemsize
    if not size <= block.size:
        raise ValueError(f"mesh array needs {size} bytes but block has {block.size}")
    stream = block.bfile.fileobj
    stream.seek(block.file_offset)
    raw = stream.read(size)
    array = np.frombuffer(raw, dtype=dtype)
    return array.reshape(length, width) if width > 1 else array


def _attribute_array(entry, direct, length, dtype, width=1):
    storage, storage_type = entry
    if storage_type is None:
        return _read_array(storage, length, dtype, width)
    if storage is None or storage_type not in (0, 1):
        raise ValueError("missing mesh attribute storage or unsupported encoding")
    single = storage_type == 1 or bool(storage.get(b"is_single", 0))
    array = _read_array(direct.get(storage.get(b"data")), 1 if single else length, dtype, width)
    if single:
        return np.broadcast_to(array, (length,) + array.shape[1:])
    return array


def _cross2(u, v):
    return u[..., 0] * v[..., 1] - u[..., 1] * v[..., 0]


def _ear_clip(points):
    """Tessellate a simple polygon projected along its dominant normal axis."""
    q = np.asarray(points, dtype=np.float64) - points[0]
    normal = np.cross(q, np.roll(q, -1, axis=0)).sum(axis=0)
    axis = int(np.argmax(np.abs(normal)))
    q = q[:, [(axis + 1) % 3, (axis + 2) % 3]]
    tolerance = np.max(np.abs(q)) ** 2 * (16 * np.finfo(np.float64).eps)
    if abs(normal[axis]) <= tolerance:
        return None
    winding = np.sign(normal[axis])
    ring = np.arange(len(q), dtype=np.int32)
    triangles = []
    while len(ring) > 3:
        xy = q[ring]
        prev, nxt = np.roll(xy, 1, axis=0), np.roll(xy, -1, axis=0)
        turns = winding * _cross2(xy - prev, nxt - xy)
        for i in np.flatnonzero(turns > tolerance):
            a, b, c = prev[i], xy[i], nxt[i]
            inside = ((winding * _cross2(b - a, xy - a) >= -tolerance)
                      & (winding * _cross2(c - b, xy - b) >= -tolerance)
                      & (winding * _cross2(a - c, xy - c) >= -tolerance))
            inside[[(i - 1) % len(ring), i, (i + 1) % len(ring)]] = False
            if not inside.any():
                break
        else:
            # If an edge has collinear corners, keep the corner in a zero-area
            # triangle only when it lies between its two neighbors.
            flat = np.flatnonzero((np.abs(turns) <= tolerance)
                                 & (np.sum((xy - prev) * (xy - nxt), axis=1) <= tolerance))
            if not len(flat):
                return None
            i = flat[0]
        triangles.append((ring[i - 1], ring[i], ring[(i + 1) % len(ring)]))
        ring = np.delete(ring, i)
    triangles.append(ring)
    return np.asarray(triangles, dtype=np.int32)


def _triangulate(positions, corners, offsets, sizes, notes):
    """Return triangle vertex references in corner space, keeping face order."""
    if np.all(sizes == 3):
        return np.arange(len(corners), dtype=np.int32).reshape(-1, 3)
    # A k-gon contributes k-2 triangles, so its output offset is input-2*face.
    starts = offsets[:-1] - 2 * np.arange(len(sizes), dtype=np.int32)
    triangles = np.empty((len(corners) - 2 * len(sizes), 3), dtype=np.int32)
    is_triangle = sizes == 3
    triangles[starts[is_triangle]] = offsets[:-1][is_triangle, None] + np.arange(3, dtype=np.int32)

    quads = np.flatnonzero(sizes == 4)
    diag_02 = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int32)
    diag_13 = np.array([[0, 1, 3], [1, 2, 3]], dtype=np.int32)
    for base in range(0, len(quads), 65536):
        faces = quads[base:base + 65536]
        start = offsets[faces]
        points = positions[corners[start[:, None] + np.arange(4, dtype=np.int32)]].astype(np.float64)
        a, b, c = np.moveaxis(points[:, 1:] - points[:, :1], 1, 0)
        first, second = np.cross(a, b), np.cross(b, c)
        normal = first + second
        axis = np.abs(normal).argmax(axis=1)[:, None]
        sign = np.sign(np.take_along_axis(normal, axis, axis=1))
        use_02 = ((sign * np.take_along_axis(first, axis, axis=1) >= 0)
                  & (sign * np.take_along_axis(second, axis, axis=1) >= 0)).ravel()
        batch = start[:, None, None] + np.where(use_02[:, None, None], diag_02, diag_13)
        triangles[starts[faces, None] + np.arange(2, dtype=np.int32)] = batch

    for face in np.flatnonzero(sizes > 4):
        start, stop = offsets[face:face + 2]
        out = triangles[starts[face]:starts[face] + sizes[face] - 2]
        local = _ear_clip(positions[corners[start:stop]])
        if local is None:
            out.fill(-1)
            notes["mesh_polygon_tessellation_failed"] += 1
        else:
            out[:] = start + local
    return triangles


def read_mesh(mesh_block, materials, notes):
    """Import a Blender Mesh in object coordinates, using physical material slots."""
    mesh = mesh_block
    materials = () if materials is None else materials
    nv, nf, nc = (mesh.get(key) for key in (b"totvert", b"totpoly", b"totloop"))
    if nf == 0:
        return {"primitives": []}
    direct = _direct_data(mesh)
    try:
        attributes = _attributes(mesh, direct)
        legacy_uv = _custom_data(mesh, direct, attributes)
        positions = _attribute_array(attributes[(b"position", 0, 7)], direct, nv, "f4", 3)
        corners = _attribute_array(attributes[(b".corner_vert", 3, 3)], direct, nc, "i4")
        offsets = _read_array(direct.get(mesh.get(b"poly_offset_indices")), nf + 1, "i4")
        if nv < 0 or nc < 0 or nf < 0 or offsets[0] != 0 or offsets[-1] != nc:
            raise ValueError("invalid mesh face offsets")
        if np.any(offsets < 0) or np.any(offsets > nc):
            raise ValueError("mesh face offsets outside the corner buffer")
        sizes = np.diff(offsets)
        if np.any(sizes < 3):
            raise ValueError("invalid mesh face size")
        if np.any(corners < 0) or np.any(corners >= nv) or not np.isfinite(positions).all():
            raise ValueError("invalid mesh vertex index or position")
    except (KeyError, ValueError):
        notes["mesh_geometry_unavailable"] += 1
        return {"primitives": []}
    slots = _material_slots(attributes, direct, nf, len(materials), notes)
    uv = _mesh_uv(mesh, attributes, legacy_uv, direct, nc, notes)
    if uv is None and np.all(sizes == 3):
        triangles, triangle_slots = corners.reshape(-1, 3), slots
    else:
        triangle_corners = _triangulate(positions, corners, offsets, sizes, notes)
        triangle_slots = np.repeat(slots, sizes - 2) if isinstance(slots, np.ndarray) else slots
        valid = triangle_corners[:, 0] >= 0
        if not valid.all():
            triangle_corners = triangle_corners[valid]
            if isinstance(triangle_slots, np.ndarray):
                triangle_slots = triangle_slots[valid]
        triangles = corners[triangle_corners] if uv is None else triangle_corners
    if not len(triangles):
        return {"primitives": []}
    primitives = []
    for slot, selected in _batches(triangle_slots):
        if selected is None:
            points, indices = positions if uv is None else positions[corners], triangles
            local_uv = uv
        else:
            local = triangles[selected]
            used, mapping = np.unique(local.ravel(), return_inverse=True)
            points = positions[used if uv is None else corners[used]]
            indices = mapping.astype(np.int32).reshape(-1, 3)
            local_uv = None if uv is None else uv[used]
        primitive = {"positions": points, "triangles": indices, "material": materials[slot] if materials else None}
        if local_uv is not None:
            primitive["uv"] = local_uv
        primitives.append(primitive)
    return {"primitives": primitives}


def _mesh_uv(mesh, attributes, legacy_uv, direct, corners, notes):
    uvs = {name: entry for (name, domain, kind), entry in attributes.items()
           if domain == 3 and kind == 6 and not name.startswith(b".")}
    if not uvs:
        return None
    selected = None
    for field in (b"active_uv_map_attribute", b"default_uv_map_attribute"):
        block = direct.get(mesh.get(field, 0))
        if block is not None:
            selected = uvs.get(block.as_bytes_string())
            if selected is not None:
                break
    if selected is None:
        selected = uvs.get(legacy_uv, next(iter(uvs.values())))
    if len(uvs) > 1:
        notes["mesh_extra_uv_layers"] += len(uvs) - 1
    try:
        uv = _attribute_array(selected, direct, corners, "f4", 2).astype(np.float32, copy=True)
        if not np.isfinite(uv).all():
            raise ValueError("non-finite mesh UV")
    except ValueError:
        notes["mesh_uv_unavailable"] += 1
        return None
    uv[:, 1] = 1 - uv[:, 1]
    return uv


def _material_slots(attributes, direct, faces, slot_count, notes):
    entry = attributes.get((b"material_index", 2, 3))
    if slot_count == 0 or entry is None:
        return 0
    try:
        slots = _attribute_array(entry, direct, faces, "i4")
    except ValueError:
        notes["mesh_material_index_unavailable"] += 1
        return 0
    invalid = (slots < 0) | (slots >= slot_count)
    if invalid.any():
        notes["mesh_material_slot_out_of_range"] += int(np.count_nonzero(invalid))
        slots = np.where(invalid, 0, slots)
    first = int(slots[0])
    return first if np.all(slots == first) else slots


def _batches(slots):
    if isinstance(slots, int):
        yield slots, None
        return
    order = np.argsort(slots, kind="stable")
    sorted_slots = slots[order]
    boundaries = np.r_[0, np.flatnonzero(sorted_slots[1:] != sorted_slots[:-1]) + 1, len(order)]
    if len(boundaries) == 2:
        yield int(sorted_slots[0]), None
    else:
        for start, stop in zip(boundaries[:-1], boundaries[1:]):
            yield int(sorted_slots[start]), order[start:stop]
