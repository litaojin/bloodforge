"""Run the Stage material adapter against Mitsuba's real scalar RGB plugins."""
import importlib.util
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


def _png(rows):
    from PIL import Image

    image = Image.new('RGB', (len(rows[0]), len(rows)))
    image.putdata([pixel for row in rows for pixel in row])
    stream = io.BytesIO()
    image.save(stream, format='PNG')
    return {'mime': 'image/png', 'data': stream.getvalue()}


class MaterialEmissionTests(unittest.TestCase):
    def test_emission_strength_sets_unclipped_radiance(self):
        from stage.beauty_materials import material_spec

        with TemporaryDirectory() as tmp:
            _, radiance = material_spec({'emissive': [0.5, 0.25, 0], 'emissive_strength': 4}, {}, Path(tmp))
        self.assertEqual(radiance, [2.0, 1.0, 0.0])


@unittest.skipUnless(importlib.util.find_spec('mitsuba'), 'requires the Stage beauty dependencies')
class BeautyMaterialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import mitsuba as mi

        cls.previous_variant = mi.variant()
        mi.set_variant('scalar_rgb')
        cls.mi = mi

    @classmethod
    def tearDownClass(cls):
        if cls.previous_variant is not None:
            cls.mi.set_variant(cls.previous_variant)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.working_dir = Path(tmp.name)

    def load(self, material, textures=None):
        from stage.beauty_materials import material_spec

        spec, emission = material_spec(material, textures or {}, self.working_dir)
        return self.mi.load_dict(spec), emission

    def test_opaque_base_color_is_linear(self):
        bsdf, emission = self.load({'base_color': [0.5, 0.15, 0.03, 1],
                                    'roughness': 0.4, 'metallic': 0.25})
        si = self.mi.SurfaceInteraction3f()
        for actual, expected in zip(bsdf.eval_diffuse_reflectance(si), (0.5, 0.15, 0.03)):
            self.assertAlmostEqual(actual, expected, places=6)
        self.assertIsNone(emission)

    def test_base_texture_decodes_srgb_multiplies_factor_and_uses_top_left_uv(self):
        mi = self.mi
        textures = {'color': _png([[(128, 0, 0)] * 2, [(0, 0, 255)] * 2])}
        bsdf, _ = self.load({'texture': 'color', 'base_color': [0.5, 1, 0.25, 1]}, textures)
        mesh = mi.Mesh('triangle', 3, 1, has_vertex_texcoords=True)
        params = mi.traverse(mesh)
        params['vertex_positions'] = [0, 0, 0, 1, 0, 0, 0, 1, 0]
        params['faces'] = [0, 1, 2]
        params['vertex_texcoords'] = [0, 0, 1, 0, 0, 1]
        params.update()
        scene = mi.load_dict({'type': 'scene', 'triangle': mesh})

        def sample(v):
            hit = scene.ray_intersect(mi.Ray3f([0.1, v, 1], [0, 0, -1]))
            self.assertTrue(hit.is_valid())
            # Mitsuba's float32 UV interpolation can be off by one ULP at 0.75 (~6e-8).
            self.assertAlmostEqual(hit.uv.y, v, delta=1e-7)
            return bsdf.eval_diffuse_reflectance(hit)

        top = sample(0.25)
        self.assertAlmostEqual(top[0], 0.5 * ((128 / 255 + 0.055) / 1.055) ** 2.4, places=6)
        self.assertAlmostEqual(top[2], 0.0, places=6)
        bottom = sample(0.75)
        self.assertAlmostEqual(bottom[0], 0.0, places=6)
        self.assertAlmostEqual(bottom[2], 0.25, places=6)

    def test_embedded_jpeg_loads_as_base_color(self):
        from PIL import Image

        stream = io.BytesIO()
        Image.new('RGB', (4, 4), (128, 128, 128)).save(stream, format='JPEG')
        bsdf, _ = self.load({'texture': 'photo'}, {'photo': {'mime': 'image/jpeg', 'data': stream.getvalue()}})
        color = bsdf.eval_diffuse_reflectance(self.mi.SurfaceInteraction3f())
        for channel in color:
            self.assertAlmostEqual(channel, 0.21586, places=4)

    def test_wood_bake_is_deterministic_and_varies_with_uv_and_scale(self):
        mi = self.mi
        wood = {'light': [0.6, 0.35, 0.12], 'dark': [0.08, 0.035, 0.01], 'scale': 9}
        first, _ = self.load({'wood': wood})
        second, _ = self.load({'wood': wood})
        finer, _ = self.load({'wood': {**wood, 'scale': 18}})

        def samples(bsdf):
            si = mi.SurfaceInteraction3f()
            result = []
            for u in (0.09, 0.31, 0.57, 0.88):
                si.uv = mi.Point2f(u, 0.37)
                result.append(tuple(bsdf.eval_diffuse_reflectance(si)))
            return result

        colors = samples(first)
        self.assertEqual(colors, samples(second))
        self.assertNotEqual(colors, samples(finer))
        self.assertGreater(max(c[0] for c in colors) - min(c[0] for c in colors), 0.1)
        for rgb in colors:
            for channel, dark, light in zip(rgb, wood['dark'], wood['light']):
                self.assertGreaterEqual(channel, dark - 1e-6)
                self.assertLessEqual(channel, light + 1e-6)

    def test_packed_material_map_uses_green_and_blue_as_linear_factors(self):
        mi = self.mi
        textures = {'mra': _png([[(255, 64, 192), (0, 200, 32)]] * 2)}
        material = {'base_color': [0.6, 0.12, 0.04, 1], 'metallic': 0.8, 'roughness': 0.6}
        mapped, _ = self.load({**material, 'metallic_roughness_texture': 'mra'}, textures)
        si = mi.SurfaceInteraction3f()
        si.wi = mi.Vector3f(0, 0, 1)
        ctx = mi.BSDFContext()
        wo = mi.Vector3f(0.175, 0, 0.9845684)
        for u, green, blue in [(0.25, 64, 192), (0.75, 200, 32)]:
            with self.subTest(u=u):
                si.uv = mi.Point2f(u, 0.5)
                reference, _ = self.load({**material, 'metallic': 0.8 * blue / 255,
                                          'roughness': 0.6 * green / 255})
                for actual, expected in zip(mapped.eval(ctx, si, wo), reference.eval(ctx, si, wo)):
                    self.assertAlmostEqual(actual, expected, places=5)

    def test_normal_map_tilts_the_scattering_lobe_towards_u(self):
        mi = self.mi
        textures = {'normal': _png([[(200, 128, 232)] * 2] * 2)}
        bsdf, _ = self.load({'normal_texture': 'normal'}, textures)
        rectangle = mi.load_dict({'type': 'rectangle'})
        si = rectangle.ray_intersect(mi.Ray3f([0, 0, 1], [0, 0, -1]))
        ctx = mi.BSDFContext()
        toward = bsdf.eval(ctx, si, mi.Vector3f(0.6, 0, 0.8))[0]
        away = bsdf.eval(ctx, si, mi.Vector3f(-0.6, 0, 0.8))[0]
        self.assertGreater(toward, away + 0.05)
        # Mid-green is neutral in tangent space, not an sRGB color to decode.
        along_v = bsdf.eval(ctx, si, mi.Vector3f(0, 0.6, 0.8))[0]
        against_v = bsdf.eval(ctx, si, mi.Vector3f(0, -0.6, 0.8))[0]
        self.assertAlmostEqual(along_v, against_v, delta=0.01)

    def test_thin_glass_has_fresnel_reflection_and_does_not_bend_transmission(self):
        mi = self.mi
        bsdf, _ = self.load({'transmission': 1, 'ior': 1.5, 'base_color': [0.8, 1, 1, 1]})
        si = mi.SurfaceInteraction3f()
        si.wi = mi.Vector3f(0.6, 0, 0.8)
        ctx = mi.BSDFContext()
        uv = mi.Point2f(0.5)
        reflect, _ = bsdf.sample(ctx, si, 0.0, uv)
        transmit, weight = bsdf.sample(ctx, si, 0.9, uv)
        self.assertGreater(reflect.wo.z, 0)
        self.assertGreater(reflect.pdf, 0.07)
        self.assertLess(reflect.pdf, 0.1)
        self.assertAlmostEqual(transmit.wo.x, -0.6)
        self.assertAlmostEqual(transmit.wo.z, -0.8)
        self.assertAlmostEqual(weight[0], 0.8)

    def test_closed_smooth_glass_refracts_at_the_interface(self):
        mi = self.mi
        bsdf, _ = self.load({'transmission': 1, 'ior': 1.5, 'thin_walled': False, 'roughness': 0})
        si = mi.SurfaceInteraction3f()
        si.wi = mi.Vector3f(0.6, 0, 0.8)
        sample, _ = bsdf.sample(mi.BSDFContext(), si, 0.9, mi.Point2f(0.5))
        self.assertAlmostEqual(sample.wo.x, -0.4)
        self.assertLess(sample.wo.z, -0.8)

    def test_closed_rough_glass_has_a_glossy_transmission_lobe(self):
        mi = self.mi
        bsdf, _ = self.load({'transmission': 1, 'thin_walled': False, 'roughness': 0.35})
        self.assertTrue(mi.has_flag(bsdf.flags(), mi.BSDFFlags.GlossyTransmission))
        self.assertFalse(mi.has_flag(bsdf.flags(), mi.BSDFFlags.DiffuseReflection))

    def test_fully_metallic_surface_does_not_transmit(self):
        mi = self.mi
        bsdf, _ = self.load({'metallic': 1, 'transmission': 1})
        self.assertFalse(mi.has_flag(bsdf.flags(), mi.BSDFFlags.Null))

    def test_packed_metallic_map_masks_transmission(self):
        mi = self.mi
        textures = {'mra': _png([[(0, 255, 255), (0, 255, 0)]] * 2)}
        bsdf, _ = self.load({'metallic': 1, 'transmission': 1, 'metallic_roughness_texture': 'mra'}, textures)
        si = mi.SurfaceInteraction3f()
        si.wi = mi.Vector3f(0, 0, 1)
        for u, sign in [(0.25, 1), (0.75, -1)]:
            with self.subTest(u=u):
                si.uv = mi.Point2f(u, 0.5)
                sample, _ = bsdf.sample(mi.BSDFContext(), si, 0.9, mi.Point2f(0.5))
                self.assertGreater(sign * sample.wo.z, 0)

    def test_render_sees_area_emission_through_thin_glass(self):
        import numpy as np

        mi = self.mi
        lamp, radiance = self.load({'base_color': [0, 0, 0, 1], 'emissive': [0.5, 0.25, 0.125],
                                    'emissive_strength': 4})
        pane, _ = self.load({'base_color': [0.5, 1, 1, 1], 'transmission': 1})
        scene = mi.load_dict({
            'type': 'scene',
            'integrator': {'type': 'path'},
            'camera': {'type': 'perspective', 'fov': 20,
                       'to_world': mi.ScalarTransform4f.look_at(origin=[0, 0, 3], target=[0, 0, 0], up=[0, 1, 0]),
                       'film': {'type': 'hdrfilm', 'width': 8, 'height': 8, 'pixel_format': 'rgb'}},
            'lamp': {'type': 'rectangle', 'bsdf': lamp,
                     'emitter': {'type': 'area', 'radiance': {'type': 'rgb', 'value': radiance}}},
            'pane': {'type': 'rectangle', 'to_world': mi.ScalarTransform4f.translate([0, 0, 1]), 'bsdf': pane},
        })
        image = np.asarray(mi.render(scene, spp=32, seed=27))
        red, green, blue = image.mean(axis=(0, 1))
        self.assertGreater(green, 0.75)
        self.assertLess(green, 1.0)
        self.assertAlmostEqual(red / green, 1.0, places=5)
        self.assertAlmostEqual(blue / green, 0.5, places=5)

    def test_partial_transmission_preserves_a_diffuse_lobe(self):
        mi = self.mi
        bsdf, _ = self.load({'transmission': 0.4, 'base_color': [0.6, 0.4, 0.2, 1]})
        si = mi.SurfaceInteraction3f()
        si.wi = mi.Vector3f(0, 0, 1)
        self.assertTrue(mi.has_flag(bsdf.flags(), mi.BSDFFlags.Null))
        self.assertTrue(mi.has_flag(bsdf.flags(), mi.BSDFFlags.DiffuseReflection))
        opaque, _ = self.load({'base_color': [0.6, 0.4, 0.2, 1]})
        wo = mi.Vector3f(0, 0, 1)
        self.assertAlmostEqual(bsdf.eval(mi.BSDFContext(), si, wo)[0],
                               0.6 * opaque.eval(mi.BSDFContext(), si, wo)[0])
