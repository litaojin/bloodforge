"""Translate Stage materials into Mitsuba RGB BSDF and area-light inputs."""
from io import BytesIO
from pathlib import Path


def _pixels(texture):
    import numpy as np
    from PIL import Image

    with Image.open(BytesIO(texture['data'])) as image:
        return np.asarray(image.convert('RGB'), dtype=np.float32) / 255.0


def _bitmap(pixels):
    import mitsuba as mi
    import numpy as np

    # RGB32F and one-channel bitmaps both hold linear samples. Bitmap rows
    # increase with V, the same convention as Stage UVs on a direct mi.Mesh.
    return {'type': 'bitmap', 'raw': True,
            'bitmap': mi.Bitmap(np.ascontiguousarray(pixels, dtype=np.float32))}


def _base_texture(texture, factor):
    import numpy as np

    rgb = _pixels(texture)
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return _bitmap(linear * np.asarray(factor[:3], dtype=np.float32))


def _wood_texture(wood, factor):
    import numpy as np

    # The long grain runs along V. Modulate the band phase and color with
    # slower changes along that axis and fine fibers across the bands.
    scale = float(wood.get('scale', 18))
    size = min(2048, max(256, int(12 * scale)))
    axis = (np.arange(size, dtype=np.float32) + 0.5) / size
    u, v = axis[None, :], axis[:, None]
    phase = (scale * u + 0.48 * np.sin(np.pi * (6 * u + 2 * v))
             + 0.22 * np.sin(np.pi * (12 * u - 4 * v)))
    rings = 0.5 + 0.5 * np.sin(2 * np.pi * phase)
    fibers = 0.5 + 0.5 * np.sin(2 * np.pi * (3 * phase + 0.23 * np.sin(6 * np.pi * v)))
    grain = (0.8 * np.sqrt(rings) + 0.2 * fibers)[..., None]
    dark = np.asarray(wood['dark'][:3], dtype=np.float32)
    light = np.asarray(wood['light'][:3], dtype=np.float32)
    return _bitmap((dark + (light - dark) * grain) * np.asarray(factor[:3], dtype=np.float32))


def _rgb(color):
    return {'type': 'rgb', 'value': [float(channel) for channel in color[:3]]}


def material_spec(material: dict, textures: dict, working_dir: Path) -> tuple[dict, list[float] | None]:
    """Return an RGB BSDF dictionary and optional linear RGB area radiance.

    Textures use Stage's top-left UVs on a directly constructed ``mi.Mesh``.
    Bitmaps, including procedural wood grain, stay in memory; ``working_dir``
    is reserved for on-disk assets. A base-color image takes precedence over
    wood. Wood colors are linear RGB and ``scale`` controls density across U.

    Baked occlusion does not describe the scene's actual visibility and is
    ignored. Alpha, texture-coordinate transforms, and explicit glTF tangent
    handedness are not reproduced. Thin glass is smooth even with authored
    roughness, and glass tint modulates transmission per surface interaction
    rather than using a thickness-dependent absorbing medium.
    """
    factor = material.get('base_color', [1, 1, 1, 1])
    name = material.get('texture')
    wood = material.get('wood')
    if name is not None:
        color = _base_texture(textures[name], factor)
    elif wood is not None:
        color = _wood_texture(wood, factor)
    else:
        color = _rgb(factor)
    roughness_factor = float(material.get('roughness', 0.7))
    metallic_factor = float(material.get('metallic', 0))
    metallic, roughness = metallic_factor, roughness_factor
    packed = material.get('metallic_roughness_texture')
    if packed is not None:
        pixels = _pixels(textures[packed])
        roughness_values = pixels[..., 1] * roughness_factor
        metallic_values = pixels[..., 2] * metallic_factor
        roughness = _bitmap(roughness_values)
        metallic = _bitmap(metallic_values)
    ior = float(material.get('ior', 1.5))
    bsdf = {'type': 'principled', 'base_color': color, 'roughness': roughness,
            'metallic': metallic, 'eta': ior}
    transmission = float(material.get('transmission', 0))
    weight = transmission
    if transmission > 0 and metallic_factor > 0:
        weight = (transmission * (1 - metallic_factor) if packed is None
                  else _bitmap(transmission * (1 - metallic_values)))
    if weight != 0:
        glass = {'type': 'dielectric', 'int_ior': ior, 'ext_ior': 1.0,
                 'specular_transmittance': color}
        if material.get('thin_walled', True):
            glass['type'] = 'thindielectric'
        elif roughness_factor > 0 and ior != 1:
            # GGX's slope parameter is the square of perceptual roughness.
            alpha = roughness_factor ** 2 if packed is None else _bitmap(roughness_values ** 2)
            glass.update(type='roughdielectric', distribution='ggx', alpha=alpha)
        bsdf = glass if weight == 1 else {
            'type': 'blendbsdf', 'weight': weight, 'bsdf_0': bsdf, 'bsdf_1': glass,
        }
    normal = material.get('normal_texture')
    if normal is not None:
        bsdf = {'type': 'normalmap', 'normalmap': _bitmap(_pixels(textures[normal])), 'bsdf': bsdf}
    if material.get('double_sided', False) and weight == 0:
        bsdf = {'type': 'twosided', 'bsdf': bsdf}
    strength = float(material.get('emissive_strength', 1))
    radiance = [float(channel) * strength for channel in material.get('emissive', [0, 0, 0])]
    return bsdf, radiance if any(radiance) else None
