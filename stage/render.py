"""CPU triangle rasterizer for Stage previews (NumPy and Pillow only)."""
from io import BytesIO
from math import ceil, cos, floor, pi, tan

import numpy as np
from PIL import Image

from .scene import world_matrices

_BACKGROUND = (28, 31, 38)
_DEFAULT_COLOR = (0.72, 0.72, 0.72)
_AMBIENT = 0.22
_RASTER_BAND_PIXELS = 64 * 1024


def _to_srgb(linear):
    linear = np.clip(linear, 0, 1)
    return np.rint(255 * np.where(linear <= 0.0031308, 12.92 * linear,
                                1.055 * np.power(linear, 1 / 2.4) - 0.055)).astype(np.uint8)


def _clip_depth(vertices, z, sign):
    """Clip XYZ and any packed attributes against one camera-space plane."""
    distance = (vertices[:, 2] - z) * sign
    if np.all(distance >= 0):
        return vertices
    if np.all(distance < 0):
        return vertices[:0]
    polygon = []
    for i, current in enumerate(vertices):
        start, end = distance[i - 1], distance[i]
        if (start < 0 < end) or (end < 0 < start):
            previous = vertices[i - 1]
            vertex = previous + start / (start - end) * (current - previous)
            vertex[2] = z
            polygon.append(vertex)
        if end >= 0:
            polygon.append(current)
    return np.asarray(polygon)


def _decode_texture(texture):
    with Image.open(BytesIO(texture["data"])) as img:
        srgb = np.asarray(img.convert("RGB"), dtype=np.float32) / 255
    return np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)


def _sample_texture(texture, uv):
    # IR has no sampler state: bilinear, clamp to edge, V=0 at the image top.
    height, width = texture.shape[:2]
    xy = np.clip(uv * (width, height) - 0.5, 0, (width - 1, height - 1))
    x0, y0 = xy.astype(np.intp).T
    x1, y1 = np.minimum(x0 + 1, width - 1), np.minimum(y0 + 1, height - 1)
    fx, fy = (xy - np.column_stack((x0, y0))).T[:, :, None]
    top = texture[y0, x0] * (1 - fx) + texture[y0, x1] * fx
    bottom = texture[y1, x0] * (1 - fx) + texture[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def _unit(vectors):
    length = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return vectors / np.where(length > 0, length, 1)


def _lights(nodes, worlds):
    for node in nodes:
        if "light" not in node:
            continue
        light = node["light"]
        world = worlds[node["name"]]
        cone = None
        if light["type"] == "spot":
            cone = cos(light.get("outer", pi / 4)), cos(light.get("inner", 0))
        yield (light["type"], np.asarray(light["color"]) * light["intensity"], world[:3, 3],
               _unit(world[:3, 2]), light.get("range"), cone)


def _shade_lit(base, metallic, roughness, normals, camera_points, camera_world, lights):
    to_camera = -(camera_points @ camera_world[:3, :3].T)
    view_direction = _unit(to_camera)
    world_points = camera_world[:3, 3] - to_camera
    diffuse_color = base * (1 - metallic)
    specular_color = 0.04 * (1 - metallic) + base * metallic
    gloss = max(2, 2 / max(roughness, 0.05) ** 2 - 2)
    specular_strength = 1 - 0.75 * roughness
    result = np.broadcast_to(base * _AMBIENT, world_points.shape).copy()
    for kind, strength, position, backward, radius, cone in lights:
        if kind == "directional":
            to_light = backward  # Light emits down local -Z, so incidence uses +Z.
            attenuation = 1
            lambert = normals @ to_light
        else:
            offset = position - world_points
            d2 = np.einsum("ij,ij->i", offset, offset)
            to_light = _unit(offset)
            lambert = np.einsum("ij,ij->i", normals, to_light)
            attenuation = 1 / np.maximum(d2, 0.01)
            if radius is not None:
                attenuation *= np.maximum(1 - (d2 / radius**2)**2, 0) ** 2
            if cone is not None:
                outer, inner = cone
                angle = np.clip((to_light @ backward - outer) / (inner - outer), 0, 1)
                attenuation *= angle**2 * (3 - 2 * angle)

        diffuse = lambert.clip(0, 1)
        halfway = _unit(to_light + view_direction)
        specular = specular_strength * np.einsum("ij,ij->i", normals, halfway).clip(0, 1) ** gloss
        incident = (diffuse * attenuation)[:, None] * strength
        result += incident * (diffuse_color + specular[:, None] * specular_color)
    return result


def _rasterize(vertices, focal, image, depth, shade):
    height, width = depth.shape
    reciprocal = -1 / vertices[:, 2]
    screen = vertices[:, :2] * reciprocal[:, None] * (focal, -focal)
    screen += (width / 2, height / 2)
    x0 = max(0, ceil(screen[:, 0].min() - 0.5))
    x1 = min(width - 1, floor(screen[:, 0].max() - 0.5))
    y0 = max(0, ceil(screen[:, 1].min() - 0.5))
    y1 = min(height - 1, floor(screen[:, 1].max() - 0.5))
    if x0 > x1 or y0 > y1:
        return
    a, b = screen[1:] - screen[0]
    area = a[0] * b[1] - a[1] * b[0]
    if abs(area) < 1e-12:
        return
    # Sample at pixel centres, with no winding cull.
    x = np.arange(x0, x1 + 1)[None, :] + 0.5 - screen[0, 0]
    # A full-screen polygon should not require full-frame shading temporaries.
    band_height = max(1, _RASTER_BAND_PIXELS // x.size)
    for start in range(y0, y1 + 1, band_height):
        stop = min(start + band_height, y1 + 1)
        y = np.arange(start, stop)[:, None] + 0.5 - screen[0, 1]
        w1 = (x * b[1] - y * b[0]) / area
        w2 = (a[0] * y - a[1] * x) / area
        w0 = 1 - w1 - w2
        inv_depth = w0 * reciprocal[0] + w1 * reciprocal[1] + w2 * reciprocal[2]
        region = depth[start:stop, x0:x1 + 1]
        visible = (w0 >= -1e-10) & (w1 >= -1e-10) & (w2 >= -1e-10) & (inv_depth > region)
        if not np.any(visible):
            continue
        weights = np.column_stack((w0[visible], w1[visible], w2[visible]))
        weights *= reciprocal / inv_depth[visible, None]
        region[visible] = inv_depth[visible]
        image[start:stop, x0:x1 + 1][visible] = _to_srgb(shade(vertices, weights))


def render_frame(scene, camera_name, time, width, height, clay=False):
    """Render a Stage camera to a Pillow RGB image using CPU rasterization.

    Lit mode approximates direct lighting with ambient, diffuse and Blinn–Phong
    highlights; it does not cast shadows or blend alpha. Clay replaces authored
    materials and lights with a neutral gray material and a camera-relative key.
    """
    if width < 1 or height < 1:
        raise ValueError("render dimensions must be positive")
    camera = next((node["camera"] for node in scene["nodes"]
                   if node["name"] == camera_name and "camera" in node), None)
    if camera is None:
        raise ValueError(f"not a camera: {camera_name!r}")
    worlds = {name: np.asarray(matrix, dtype=float) for name, matrix in world_matrices(scene, time).items()}
    camera_world = worlds[camera_name]
    view = np.linalg.inv(camera_world)
    lights = () if clay else tuple(_lights(scene["nodes"], worlds))
    studio_key = _unit(camera_world[:3, :3] @ [-0.4, 0.55, 1.0])
    focal = height / (2 * tan(camera["yfov"] / 2))
    near_z, far_z = -camera["znear"], -camera["zfar"]
    image = np.empty((height, width, 3), dtype=np.uint8)
    image[:] = _BACKGROUND
    depth = np.zeros((height, width), dtype=float)
    materials = scene.get("materials", {})
    textures = scene.get("textures", {})
    decoded = {}
    for node in scene["nodes"]:
        if "mesh" not in node:
            continue
        model = worlds[node["name"]]
        model_view = view @ model
        for primitive in node["mesh"]["primitives"]:
            xyz = np.asarray(primitive["positions"], dtype=float).reshape(-1, 3)
            vertices = xyz @ model_view[:3, :3].T + model_view[:3, 3]
            normals = primitive.get("normals")
            # Normals transform as covectors. Row arrays multiply by M^-1.
            if normals is not None:
                normals = _unit(np.asarray(normals) @ np.linalg.inv(model[:3, :3]))
            material = {} if clay else materials.get(primitive.get("material"), {})
            color = np.asarray(material.get("base_color", _DEFAULT_COLOR)[:3])
            metallic, roughness = material.get("metallic", 0), material.get("roughness", 0.7)
            texture = None
            name = material.get("texture")
            if name in textures and "uv" in primitive:
                if name not in decoded:
                    decoded[name] = _decode_texture(textures[name])
                texture = decoded[name]
            uv = np.asarray(primitive["uv"]) if texture is not None else None

            def shade(corners, weights):
                base = color if texture is None else color * _sample_texture(texture, weights @ corners[:, 6:8])
                surface_normals = _unit(weights @ corners[:, 3:6])
                if not lights:
                    diffuse = np.maximum(surface_normals @ studio_key, 0)[:, None]
                    return base * (_AMBIENT + 0.67 * diffuse)
                return _shade_lit(base, metallic, roughness, surface_normals,
                                  weights @ corners[:, :3], camera_world, lights)

            for triangle in primitive["triangles"]:
                points = vertices[triangle]
                if normals is None:
                    edges = (points[1:] - points[0]) @ camera_world[:3, :3].T
                    face = _unit(np.cross(edges[0], edges[1]))
                    # Store one normal per vertex so it is clipped/interpolated like UVs.
                    triangle_normals = np.broadcast_to(face, (3, 3))
                else:
                    triangle_normals = normals[triangle]
                attributes = (points, triangle_normals) if uv is None else (points, triangle_normals, uv[triangle])
                points = _clip_depth(np.column_stack(attributes), near_z, -1)
                points = _clip_depth(points, far_z, 1)
                if len(points) == 3:
                    _rasterize(points, focal, image, depth, shade)
                else:
                    for i in range(1, len(points) - 1):
                        _rasterize(points[[0, i, i + 1]], focal, image, depth, shade)
    return Image.fromarray(image)
