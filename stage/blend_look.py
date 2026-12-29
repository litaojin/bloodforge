"""Conservative SDNA shader reader for Stage; not a Blender shader evaluator."""
import math
import os
from io import BytesIO
from pathlib import Path, PureWindowsPath
import stat


_NODE_OUTPUT = 1 << 6
_NODE_MUTED = 1 << 9
_LINK_MUTED = 1 << 4
_MAX_IMAGE = 32 * 1024 * 1024
_MAX_IMAGES_TOTAL = 128 * 1024 * 1024
_MAX_IMAGE_PIXELS = 16 * 1024 * 1024


def _ptr(block, path, direct=None):
    if block is None:
        return None
    address = block.get(path, 0)
    if not address:
        return None
    if direct is not None and address in direct:
        return direct[address]
    return block.get_pointer(path, None)


def _name(block):
    return block.get((b'id', b'name'), b'')[2:].decode('utf-8', 'replace')


def _list(block, field, direct=None):
    item = _ptr(block, (field, b'first'), direct)
    seen = set()
    while item is not None and item.addr_old not in seen:
        seen.add(item.addr_old)
        yield item
        item = _ptr(item, b'next', direct)


def _sat(value, fallback, low=0., high=1.):
    return min(high, max(low, value)) if isinstance(value, (int, float)) and math.isfinite(value) else fallback


def _color(value, fallback, high=1.):
    if not isinstance(value, (list, tuple)) or len(value) < len(fallback):
        return list(fallback)
    return [_sat(a, b, high=high) for a, b in zip(value, fallback)]


def _kind(node):
    if node is not None and not node.get(b'flag', 0) & _NODE_MUTED:
        return node.get(b'idname', b'')
    return b''


class _Graph:
    def __init__(self, owner):
        from .blend_mesh import _direct_data

        self.direct = _direct_data(owner)
        tree = self.ptr(owner, b'nodetree')
        self.nodes = list(_list(tree, b'nodes', self.direct))
        self.edges = {}
        self.inputs = {}
        for link in _list(tree, b'links', self.direct):
            if link.get(b'flag', 0) & _LINK_MUTED:
                continue
            src, src_socket = self.ptr(link, b'fromnode'), self.ptr(link, b'fromsock')
            dest, dest_socket = self.ptr(link, b'tonode'), self.ptr(link, b'tosock')
            if all(part is not None for part in (src, src_socket, dest, dest_socket)):
                self.edges[dest.addr_old, dest_socket.get(b'identifier')] = (src, src_socket.get(b'identifier'))

    def ptr(self, block, path):
        return _ptr(block, path, self.direct)

    def output(self, kind):
        choices = [node for node in self.nodes if _kind(node) == kind]
        # If both a renderer-specific output and an All output are active in
        # the file, prefer Cycles (2), then All (0) and Eevee (1).
        return min(choices, key=lambda node: (not bool(node.get(b'flag', 0) & _NODE_OUTPUT),
                   {2: 0, 0: 1, 1: 2}.get(node.get(b'custom1', 0), 3)), default=None)

    def link(self, node, *sockets):
        if node is not None:
            for sock in sockets:
                edge = self.edges.get((node.addr_old, sock))
                if edge is not None:
                    return edge
        return None, None

    def source(self, node, *sockets):
        return self.link(node, *sockets)[0]

    def value(self, node, *names, default=None):
        if node is None:
            return default
        if node.addr_old not in self.inputs:
            self.inputs[node.addr_old] = {s.get(b'identifier'): s for s in _list(node, b'inputs', self.direct)}
        sockets = self.inputs[node.addr_old]
        for name in names:
            socket = sockets.get(name)
            data = self.ptr(socket, b'default_value')
            if data is not None:
                return data.get(b'value', default)
        return default


def _ramp(graph, node):
    data = graph.ptr(node, b'storage')
    if data is None or data.dna_type.dna_type_id != b'ColorBand':
        return []
    # RGB, linear interpolation. Other interpolation modes are left unevaluated.
    if data.get(b'color_mode') not in (0, b'\x00', b'') or data.get(b'ipotype') not in (0, b'\x00', b''):
        return []
    return sorted((
        _sat(data.get((b'data', i, b'pos')), 0.),
        [_sat(data.get((b'data', i, field)), 0.) for field in (b'r', b'g', b'b', b'a')],
    ) for i in range(min(data.get(b'tot'), 32)))


def _ramp_mean(stops):
    points = [(0., stops[0][1]), *stops, (1., stops[-1][1])]
    return [sum((b - a) * (u[i] + v[i]) / 2 for (a, u), (b, v) in zip(points, points[1:]))
            for i in range(4)]


def _wood_color(graph, ramp):
    # Recognize the shape, not the datablock's name: RGB ramp fed by a
    # noise / banded wave mix, with an Object-space coordinate input.
    mix = graph.source(ramp, b'Fac')
    if _kind(mix) != b'ShaderNodeMixRGB' or mix.get(b'custom1', 0) != 0:
        return None
    sources = [graph.source(mix, socket) for socket in (b'Color1', b'Color2')]
    if {_kind(node) for node in sources} != {b'ShaderNodeTexNoise', b'ShaderNodeTexWave'}:
        return None
    wave = next(node for node in sources if _kind(node) == b'ShaderNodeTexWave')
    storage = graph.ptr(wave, b'storage')
    if storage is None or storage.get(b'wave_type', -1) != 0:
        return None
    coord, socket = graph.link(wave, b'Vector')
    if _kind(coord) == b'ShaderNodeVectorMath' and coord.get(b'custom1') == 2:
        coord, socket = graph.link(coord, b'Vector')
    if _kind(coord) != b'ShaderNodeTexCoord' or socket != b'Object':
        return None
    stops = _ramp(graph, ramp)
    # Stage's wood bitmap takes UVs; source Object axes and physical scale
    # aren't recoverable from a 2D UV alone. Keep the authored mean RGB.
    return _ramp_mean(stops)[:3] if len(stops) >= 2 else None


def _mime(data):
    if not data or not data.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')):
        return None
    from PIL import Image

    try:
        with Image.open(BytesIO(data), formats=('PNG', 'JPEG')) as image:
            if not 0 < image.width * image.height <= _MAX_IMAGE_PIXELS or getattr(image, 'is_animated', False):
                return None
            image.verify()
            return {'PNG': 'image/png', 'JPEG': 'image/jpeg'}.get(image.format)
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        return None


def _read_relative_image(directory, name, limit):
    # // is Blender's project-relative marker, not an OS path or UNC root.
    if name.startswith('//'):
        name = name[2:]
    relative = Path(name)
    if not relative.parts or '\\' in name or relative.is_absolute() or PureWindowsPath(name).drive or '..' in relative.parts:
        return None
    if not hasattr(os, 'O_NOFOLLOW') or os.open not in os.supports_dir_fd:
        return None
    # Descriptor-relative traversal prevents a path/symlink swap escaping
    # the project between validation and the read. Refuse symlinks outright.
    fd = asset = None
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
        fd = os.open(directory, flags)
        for part in relative.parts[:-1]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        asset = os.open(relative.parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        info = os.fstat(asset)
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
            return None
        with os.fdopen(asset, 'rb', closefd=False) as stream:
            data = stream.read(limit + 1)
        return data if len(data) <= limit else None
    except (OSError, ValueError):
        return None
    finally:
        if asset is not None:
            os.close(asset)
        if fd is not None:
            os.close(fd)


class _Images:
    def __init__(self, path):
        self.directory = path.parent.resolve()
        self.textures = {}
        self.addresses = {}
        self.remaining = _MAX_IMAGES_TOTAL

    def load(self, graph, node):
        from .blend_mesh import _direct_data

        coords, socket = graph.link(node, b'Vector')
        if coords is not None and (_kind(coords) != b'ShaderNodeTexCoord' or socket != b'UV'):
            return None
        if node.get(b'custom1', 0) != 0:
            return None  # only flat projection
        settings = graph.ptr(node, b'storage')
        if settings is not None and any(settings.get(key, 0) != 0 for key in (b'projection', b'interpolation', b'extension')):
            return None  # only flat, linear and repeat (Stage defaults)
        image = _ptr(node, b'id')
        if image is None or image.code != b'IM' or image.get(b'source', 1) != 1 or image.get((b'id', b'lib'), 0):
            return None
        if image.addr_old in self.addresses:
            return self.addresses[image.addr_old]
        colorspace = image.get((b'colorspace_settings', b'name'), b'sRGB')
        if colorspace not in (b'sRGB', b''):
            return None  # Stage's base-color image path assumes sRGB.
        limit = min(_MAX_IMAGE, self.remaining)
        direct = _direct_data(image)
        packed_files = _list(image, b'packedfiles', direct)
        first = next(packed_files, None)
        packed = _ptr(first or image, b'packedfile', direct)
        if next(packed_files, None) is not None:
            return None
        if packed is not None:
            block = _ptr(packed, b'data', direct)
            size = packed.get(b'size', 0)
            if block is None or not 0 < size <= limit or block.size < size:
                return None
            block.bfile.fileobj.seek(block.file_offset)
            data = block.bfile.fileobj.read(size)
            if len(data) != size:
                return None
        else:
            data = _read_relative_image(self.directory, image.get(b'name', b'').decode('utf-8', 'replace'), limit)
        mime = _mime(data)
        if mime is None:
            return None
        name = _name(image)
        if not name or name in self.textures:
            return None
        self.textures[name] = {'mime': mime, 'data': data}
        self.addresses[image.addr_old] = name
        self.remaining -= len(data)
        return name


def _principled(entry, graph, node, images, notes):
    base = _color(graph.value(node, b'Base Color'), entry['base_color'])
    source, output = graph.link(node, b'Base Color')
    if _kind(source) == b'ShaderNodeTexImage' and output == b'Color':
        image = images.load(graph, source)
        if image is not None:
            base[:3] = [1., 1., 1.]
            entry['texture'] = image
        else:
            notes['look: unsupported, missing or unsafe base-color image'] += 1
    elif source is not None:
        mean = _wood_color(graph, source) if _kind(source) == b'ShaderNodeValToRGB' else None
        if mean is not None:
            base[:3] = mean
            notes['look: object-space wood ramp averaged (no equivalent Stage UV)'] += 1
        else:
            notes['look: unsupported base-color graph; retained authored default'] += 1
    entry['base_color'] = base
    for key, inputs, fallback, low, high in (
        ('metallic', (b'Metallic',), entry['metallic'], 0., 1.),
        ('roughness', (b'Roughness',), entry['roughness'], 0., 1.),
        ('transmission', (b'Transmission Weight', b'Transmission'), 0., 0., 1.),
        ('ior', (b'IOR',), 1.5, 1.0001, 5.),
        ('emissive_strength', (b'Emission Strength',), 1., 0., 1e6),
    ):
        if graph.source(node, *inputs) is not None:
            notes['look: linked Principled scalar inputs use defaults'] += 1
        entry[key] = _sat(graph.value(node, *inputs), fallback, low, high)
    if graph.source(node, b'Emission Color', b'Emission') is not None:
        notes['look: linked Principled emission color uses default'] += 1
    entry['emissive'] = _color(graph.value(node, b'Emission Color', b'Emission'), [0., 0., 0.], high=1e6)
    entry['base_color'][3] = _sat(graph.value(node, b'Alpha'), base[3])
    if entry['base_color'][3] < 1 or graph.source(node, b'Alpha') is not None:
        notes['look: surface alpha not reproduced by beauty renderer'] += 1
    if entry['transmission']:
        entry['thin_walled'] = bool(graph.value(node, b'Thin Wall', default=False))
    if graph.source(node, b'Normal', b'Coat Normal', b'Tangent') is not None:
        notes['look: unsupported normal, bump or tangent graph'] += 1
    if any(graph.value(node, key, default=0.) or graph.source(node, key) is not None for key in
           (b'Coat Weight', b'Coat', b'Subsurface Weight', b'Subsurface', b'Sheen Weight', b'Sheen',
            b'Anisotropic', b'Thin Film Thickness', b'Diffuse Roughness')):
        notes['look: extended Principled lobes not reproduced'] += 1


def _material(material, images, notes):
    entry = {'base_color': [_sat(material.get(ch, fallback), fallback)
                            for ch, fallback in zip((b'r', b'g', b'b', b'a'), (.8, .8, .8, 1.))],
             'roughness': _sat(material.get(b'roughness', .7), .7),
             'metallic': _sat(material.get(b'metallic', 0.), 0.)}
    if (not material.get(b'nodetree', 0) or not material.get(b'use_nodes', 1)
            or material.get((b'id', b'lib'), 0)):
        return entry, None
    graph = _Graph(material)
    output = graph.output(b'ShaderNodeOutputMaterial')
    surface = graph.source(output, b'Surface')
    volume = graph.source(output, b'Volume')
    if volume is not None:
        if surface is None:
            entry['volume_only'] = True  # native scene importer omits the visible boundary mesh
        else:
            notes['look: combined surface and volume shader unsupported'] += 1
    if graph.source(output, b'Displacement') is not None:
        notes['look: shader displacement not reproduced'] += 1
    if _kind(surface) == b'ShaderNodeBsdfPrincipled':
        _principled(entry, graph, surface, images, notes)
    elif _kind(surface) == b'ShaderNodeMixShader' and graph.source(surface, b'Fac') is None:
        a, b = (graph.source(surface, key) for key in (b'Shader', b'Shader_001'))
        if {_kind(a), _kind(b)} == {b'ShaderNodeBsdfTransparent', b'ShaderNodeBsdfPrincipled'}:
            transparent, opaque = (a, b) if _kind(a) == b'ShaderNodeBsdfTransparent' else (b, a)
            if graph.source(transparent, b'Color') is None:
                _principled(entry, graph, opaque, images, notes)
                weight = _sat(graph.value(surface, b'Fac'), .5)
                if transparent is a:
                    weight = 1 - weight
                # Reflective thin glass is not a straight-through alpha mask.
                # Stage attenuates transmission by (1-metallic), so the proxy
                # is deliberately nonmetallic to preserve the authored mix.
                if weight > 0:
                    entry.pop('texture', None)
                    entry.update(base_color=_color(graph.value(transparent, b'Color'), entry['base_color']),
                                 metallic=0., transmission=weight, thin_walled=True)
                notes['look: transparent mix approximated as thin glass'] += 1
            else:
                notes['look: unsupported material surface graph; used diffuse fallback'] += 1
        else:
            notes['look: unsupported material surface graph; used diffuse fallback'] += 1
    elif surface is not None or output is None:
        notes['look: unsupported material surface graph; used diffuse fallback'] += 1
    return entry, _volume(graph, volume, notes) if volume is not None and surface is None else None


def _volume(graph, node, notes):
    if _kind(node) != b'ShaderNodeVolumeScatter' or graph.source(node, b'Color') is not None or node.get(b'custom1', 0) != 0:
        notes['look: unsupported volume shader'] += 1
        return None
    density = graph.source(node, b'Density')
    if density is None:
        amount = _sat(graph.value(node, b'Density'), 0., high=1000.)
    else:
        # A linear ramp of Generated Z times a constant reduces to its
        # height average. Accept grayscale only (no color-to-value ambiguity).
        ramp = graph.source(density, b'Value')
        separate, z = graph.link(ramp, b'Fac')
        texcoord, coord = graph.link(separate, b'Vector')
        stops = _ramp(graph, ramp) if _kind(ramp) == b'ShaderNodeValToRGB' else []
        if (_kind(density) != b'ShaderNodeMath' or density.get(b'custom1') != 2 or density.get(b'custom2', 0)
                or graph.source(density, b'Value_001') is not None or _kind(separate) != b'ShaderNodeSeparateXYZ'
                or z != b'Z' or _kind(texcoord) != b'ShaderNodeTexCoord' or coord != b'Generated'
                or not stops or any(r != g or g != b for _, (r, g, b, _) in stops)):
            notes['look: unsupported procedural volume density'] += 1
            return None
        amount = _ramp_mean(stops)[0] * _sat(graph.value(density, b'Value_001'), 0., high=1000.)
        notes['look: layered volume density averaged over height'] += 1
    if graph.value(node, b'Anisotropy', default=0.) or graph.source(node, b'Anisotropy') is not None:
        notes['look: volume anisotropy approximated as isotropic'] += 1
    return {'density': amount, 'color': _color(graph.value(node, b'Color'), [.8, .8, .8])}


def _world(scene, notes):
    world = _ptr(scene, b'world')
    if world is None:
        return {}
    fallback = [_sat(world.get(ch, .05), .05, high=1e6) for ch in (b'horr', b'horg', b'horb')]
    if not world.get(b'nodetree', 0) or not world.get(b'use_nodes', 1):
        return {'ambient': fallback}
    if world.get((b'id', b'lib'), 0):
        notes['look: linked-library world uses local color fallback'] += 1
        return {'ambient': fallback}
    graph = _Graph(world)
    root = graph.output(b'ShaderNodeOutputWorld')
    background = graph.source(root, b'Surface')
    if graph.source(root, b'Volume') is not None:
        notes['look: unbounded world volume unsupported'] += 1
    if root is not None and background is None:
        return {'ambient': [0., 0., 0.]}
    if _kind(background) == b'ShaderNodeMixShader':
        light_path, ray = graph.link(background, b'Fac')
        if _kind(light_path) == b'ShaderNodeLightPath' and ray == b'Is Camera Ray':
            background = graph.source(background, b'Shader')
            notes['look: camera-only sky branch ignored; retained lighting branch'] += 1
    if _kind(background) != b'ShaderNodeBackground':
        notes['look: unsupported world surface graph; used world color fallback'] += 1
        return {'ambient': fallback}
    if graph.source(background, b'Color', b'Strength') is not None:
        notes['look: unsupported background inputs; used socket defaults'] += 1
    color = _color(graph.value(background, b'Color'), fallback, high=1e6)
    strength = _sat(graph.value(background, b'Strength'), 1., high=1e6)
    return {'ambient': [min(1e6, channel * strength) for channel in color]}


def _box_bounds(obj, mesh, transform):
    from .blend_mesh import _attribute_array, _attributes, _direct_data, _read_array

    if (mesh.get(b'totvert', 0), mesh.get(b'totpoly', 0), mesh.get(b'totloop', 0)) != (8, 6, 24):
        return None
    if any(obj.get(field, 0) for field in (b'adt', b'parent', (b'modifiers', b'first'), (b'constraints', b'first'))):
        return None
    rotation = transform['rotation']
    if not all(abs(angle) < 1e-8 for angle in rotation[:3]) or abs(abs(rotation[3]) - 1.) > 1e-8:
        return None
    direct = _direct_data(mesh)
    try:
        attrs = _attributes(mesh, direct)
        points = [tuple(p) for p in _attribute_array(attrs[b'position', 0, 7], direct, 8, 'f4', 3).tolist()]
        vertices = _attribute_array(attrs[b'.corner_vert', 3, 3], direct, 24, 'i4').tolist()
        offsets = _read_array(direct.get(mesh.get(b'poly_offset_indices', 0)), 7, 'i4').tolist()
    except (KeyError, ValueError):
        return None
    if (offsets != [0, 4, 8, 12, 16, 20, 24]
            or any(not 0 <= i < 8 for i in vertices) or any(not math.isfinite(v) for point in points for v in point)):
        return None
    axes = [set(axis) for axis in zip(*points)]
    if any(len(axis) != 2 for axis in axes) or len(set(points)) != 8:
        return None
    faces = {frozenset(vertices[i:i+4]) for i in range(0, 24, 4)}
    planes = {frozenset(i for i, p in enumerate(points) if p[axis] == coord)
              for axis in range(3) for coord in axes[axis]}
    if faces != planes:
        return None
    intervals = [sorted(origin + scale * coord for coord in axis)
                 for axis, origin, scale in zip(axes, transform['translation'], transform['scale'])]
    if not all(math.isfinite(b - a) and a < b for a, b in intervals):
        return None
    return {'min': [a for a, _ in intervals], 'max': [b for _, b in intervals]}


def _fog(blend, scene, volumes, notes):
    # Share the native scene's collection selection and TRS conventions.
    from .blend_scene import _material_slots, _objects, _transform

    glob = next(iter(blend.code_index.get(b'GLOB', [])), None)
    active = _ptr(glob, b'curscene')
    view = _ptr(glob, b'cur_view_layer') if active is not None and active.addr_old == scene.addr_old else None
    view = view or _ptr(scene, (b'view_layers', b'first'))
    candidates = []
    for obj in _objects(scene, view, lambda *_: None):
        if obj.get(b'type') != 1 or obj.get(b'restrictflag', 0) & 4 or obj.get(b'totcol', 0) != 1:
            continue
        mesh = _ptr(obj, b'data')
        if mesh is None:
            continue
        slots = _material_slots(obj, mesh, volumes, lambda *_: None)
        if len(slots) != 1 or slots[0] not in volumes:
            continue
        bounds = _box_bounds(obj, mesh, _transform(obj))
        if bounds is None:
            notes['look: volume enclosure is not a supported static axis-aligned box'] += 1
        else:
            candidates.append({**volumes[slots[0]], **bounds})
    if len(candidates) == 1:
        return candidates[0]
    if candidates:
        notes['look: multiple bounded volumes unsupported'] += len(candidates)
    return None


def read_look(blend, active_scene_block, path, notes):
    """Return native material/texture tables and Stage's constant sky/box fog.

    ``notes`` counts unsupported or approximated authored features. Volume-only
    entries deliberately have no renderable surface; readers must omit their
    primitives rather than drawing the volume enclosure as an opaque mesh.
    """
    images = _Images(Path(path))
    materials, volumes = {}, {}
    for material in blend.code_index.get(b'MA', []):
        name = _name(material)
        if not name or name in materials:
            notes['look: unnamed or duplicate material skipped'] += 1
            continue
        if material.get((b'id', b'lib'), 0):
            notes['look: linked-library material uses local diffuse fallback'] += 1
        materials[name], volume = _material(material, images, notes)
        if volume is not None:
            volumes[name] = volume
    world = _world(active_scene_block, notes)
    if volumes:
        fog = _fog(blend, active_scene_block, volumes, notes)
        if fog is not None:
            world['fog'] = fog
    return materials, images.textures, world
