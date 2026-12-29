"""Blender-free CPU path tracing for the Stage scene IR."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

from .scene import world_matrices


def _mitsuba():
    import drjit as dr
    import mitsuba as mi

    if "llvm_ad_rgb" in mi.variants() and dr.has_backend(dr.JitBackend.LLVM):
        try:
            mi.set_variant("llvm_ad_rgb")
            return mi
        except (ImportError, RuntimeError):
            pass
    mi.set_variant("scalar_rgb")
    return mi


def _rgb(color):
    return {"type": "rgb", "value": [float(x) for x in color]}


def _area_emitter(radiance):
    return {"type": "area", "radiance": radiance}


def _sensor(mi, camera, matrix, width, height):
    position = matrix[:3, 3]
    forward = -matrix[:3, 2]
    depth_scale = np.linalg.norm(forward)
    # A Mitsuba perspective sensor is rigid. Keep world orientation and apply
    # the Z scale to the clip distances (also preserves uniform camera scaling).
    return {
        "type": "perspective", "fov_axis": "y", "fov": math.degrees(camera["yfov"]),
        "near_clip": camera["znear"] * depth_scale, "far_clip": camera["zfar"] * depth_scale,
        "to_world": mi.ScalarAffineTransform4f.look_at(
            origin=position, target=position + forward, up=matrix[:3, 1]),
        "film": {"type": "hdrfilm", "width": width, "height": height,
                 "pixel_format": "rgb", "component_format": "float32", "rfilter": {"type": "box"}},
        "sampler": {"type": "independent"},
    }


def _light(mi, light, matrix):
    kind = light["type"]
    power = _rgb(np.asarray(light["color"]) * light["intensity"])
    position, forward = matrix[:3, 3], -matrix[:3, 2]
    # Use physical inverse-square falloff instead of the preview's finite range.
    if kind == "point":
        return {"type": "point", "intensity": power, "position": position.tolist()}
    if kind == "directional":
        return {"type": "directional", "irradiance": power,
                "direction": (forward / np.linalg.norm(forward)).tolist()}
    if kind == "spot":
        return {"type": "spot", "intensity": power,
                "cutoff_angle": math.degrees(light.get("outer", math.pi / 4)),
                "beam_width": math.degrees(light.get("inner", 0)),
                "to_world": mi.ScalarAffineTransform4f.look_at(
                    origin=position, target=position + forward, up=matrix[:3, 1])}
    if kind == "area":
        width, height = light["size"]
        # Mitsuba's two-unit rectangle emits along +Z; Stage emits along -Z.
        transform = matrix @ np.diag([width / 2, -height / 2, -1, 1])
        return {"type": "rectangle", "to_world": mi.ScalarAffineTransform4f(transform),
                "bsdf": {"type": "diffuse", "reflectance": 0.0}, "emitter": _area_emitter(power)}
    raise ValueError(f"unsupported Stage beauty light: {kind!r}")


def _mesh(mi, name, primitive, matrix, bsdf_spec, emission):
    positions = np.asarray(primitive["positions"], dtype=float).reshape(-1, 3)
    faces = np.asarray(primitive["triangles"], dtype=np.uint32).reshape(-1, 3)
    linear = matrix[:3, :3]
    positions = positions @ linear.T + matrix[:3, 3]
    normals, uv = primitive.get("normals"), primitive.get("uv")
    props = mi.Properties()
    props["bsdf"] = mi.load_dict(bsdf_spec)
    if emission is not None:
        props["emitter"] = mi.load_dict(_area_emitter(_rgb(emission)))
    mesh = mi.Mesh(name, len(positions), len(faces), props,
                   has_vertex_normals=normals is not None, has_vertex_texcoords=uv is not None)
    params = mi.traverse(mesh)
    params["vertex_positions"] = np.asarray(positions, dtype=np.float32).ravel()
    params["faces"] = faces.ravel()
    if uv is not None:
        # Mesh and bitmap plugins use Stage's top-left UV convention.
        params["vertex_texcoords"] = np.asarray(uv, dtype=np.float32).ravel()
    params.update()
    if normals is not None:
        # Position edits recompute smooth normals, so assign authored normals afterwards.
        normals = np.asarray(normals, dtype=float).reshape(-1, 3) @ np.linalg.inv(linear)
        lengths = np.linalg.norm(normals, axis=1, keepdims=True)
        params["vertex_normals"] = np.asarray(normals / np.where(lengths > 0, lengths, 1), dtype=np.float32).ravel()
        params.update()
    return mesh


def _display_image(hdr, exposure):
    # Reinhard shoulder retains detail above linear 1.0; then encode to sRGB.
    exposed = np.maximum(np.asarray(hdr, dtype=np.float64), 0) * np.exp2(exposure)
    linear = 1 - 1 / (1 + exposed)
    srgb = np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * np.power(linear, 1 / 2.4) - 0.055)
    return Image.fromarray(np.rint(255 * srgb).astype(np.uint8))


def _add_fog(mi, definition, fog, camera_world):
    if not fog or fog["density"] == 0:
        return
    low, high = (np.asarray(fog[key], dtype=float) for key in ("min", "max"))
    definition["integrator"]["type"] = "volpath"
    definition["fog_medium"] = {"type": "homogeneous", "sigma_t": float(fog["density"]),
                                "albedo": _rgb(fog["color"])}
    ref = {"type": "ref", "id": "fog_medium"}
    transform = mi.ScalarAffineTransform4f.translate((high + low) / 2)
    transform = transform @ mi.ScalarAffineTransform4f.scale((high - low) / 2)
    definition["fog_boundary"] = {"type": "cube", "to_world": transform,
                                  "bsdf": {"type": "null"}, "interior": ref}
    position, backward = camera_world[:3, 3], camera_world[:3, 2]
    # Perspective rays start on the near plane, not at the pinhole.
    near_center = position - backward * (definition["sensor"]["near_clip"] / np.linalg.norm(backward))
    if np.all((low <= near_center) & (near_center <= high)):
        definition["sensor"]["medium"] = ref


def render_beauty(scene, camera_name, time, width, height, spp=32, exposure=0., max_depth=8, seed=0, world=None, denoise=False):
    """Render a Stage camera to a tone-mapped Pillow RGB image on the CPU.

    Exposure is in stops. `world` may supply constant environment radiance
    and a bounded homogeneous fog whose color is its single-scattering albedo.
    """
    if width < 1 or height < 1 or spp < 1 or max_depth < 1:
        raise ValueError("render dimensions, sample count and max depth must be positive")
    camera = next((node["camera"] for node in scene["nodes"]
                   if node["name"] == camera_name and "camera" in node), None)
    if camera is None:
        raise ValueError(f"not a camera: {camera_name!r}")
    mi = _mitsuba()
    from .beauty_materials import material_spec

    matrices = {name: np.asarray(matrix) for name, matrix in world_matrices(scene, time).items()}
    definition = {"type": "scene", "integrator": {"type": "path", "max_depth": max_depth},
                  "sensor": _sensor(mi, camera, matrices[camera_name], width, height)}
    world = world or {}
    ambient = world.get("ambient", [0, 0, 0])
    if any(ambient):
        definition["environment"] = {"type": "constant", "radiance": _rgb(ambient)}
    _add_fog(mi, definition, world.get("fog"), matrices[camera_name])
    materials, textures = scene.get("materials", {}), scene.get("textures", {})
    with TemporaryDirectory(prefix="stage-beauty-") as directory:
        specs = {}
        for i, node in enumerate(scene["nodes"]):
            if "light" in node and node["light"]["intensity"] > 0:
                definition[f"light_{i}"] = _light(mi, node["light"], matrices[node["name"]])
            for j, primitive in enumerate(node.get("mesh", {}).get("primitives", ())):
                if not len(primitive["triangles"]):
                    continue
                material = primitive.get("material")
                if material not in specs:
                    specs[material] = material_spec(materials.get(material, {}), textures, Path(directory))
                bsdf, emission = specs[material]
                definition[f"mesh_{i}_{j}"] = _mesh(mi, node["name"], primitive, matrices[node["name"]], bsdf, emission)
        hdr = mi.render(mi.load_dict(definition), spp=spp, seed=seed)
        if denoise:
            from .denoise import denoise_hdr
            hdr = denoise_hdr(hdr)
        return _display_image(hdr, exposure)
