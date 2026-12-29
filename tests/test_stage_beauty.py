"""Independent image fixtures for the optional CPU path tracer."""
import importlib.util
from io import BytesIO
import math
import unittest


def _camera(**options):
    return {"name": "camera", "camera": {"yfov": math.pi / 2, "znear": 0.5, "zfar": 20}, **options}


def _quad(name, x0, x1, y0, y1, z, material=None, **attributes):
    return {"name": name, "mesh": {"primitives": [{
        "positions": [[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]],
        "triangles": [[0, 1, 2], [0, 2, 3]], "material": material, **attributes,
    }]}}


def _scene(*nodes, materials=None, tracks=None, textures=None):
    return {"nodes": list(nodes), "materials": materials or {}, "tracks": tracks or [],
            "textures": textures or {}}


def _render(scene, time=0, **options):
    from stage.beauty import render_beauty
    return render_beauty(scene, "camera", time, 48, 32, **{"spp": 16, **options})


def _light(kind, translation=(0, 0, -1), rotation=(0, 0, 0, 1), **options):
    return {"name": "lamp", "translation": list(translation), "rotation": list(rotation),
            "light": {"type": kind, "color": [1, 1, 1], "intensity": 20, **options}}


@unittest.skipUnless(importlib.util.find_spec("mitsuba"), "requires the Stage beauty dependencies")
class BeautyTests(unittest.TestCase):
    def test_direct_emitters_light_a_surface(self):
        target = _quad("target", -4, 4, -4, 4, -4)
        for kind in ("point", "spot", "directional"):
            with self.subTest(kind=kind):
                lamp = _light(kind, outer=0.35, inner=0.25) if kind == "spot" else _light(kind)
                image = _render(_scene(_camera(), target, lamp))
                self.assertGreater(image.getpixel((24, 16))[0], 100)
                if kind == "spot":
                    self.assertEqual(image.getpixel((35, 15)), (0, 0, 0))

    def test_area_light_produces_a_penumbra(self):
        target = _quad("target", -4, 4, -4, 4, -4)
        blocker = _quad("blocker", -0.4, 0.4, 0.25, 1.0, -3)
        area = _light("area", translation=(0, 2, -1), size=[2, 0.8])
        point = _light("point", translation=(0, 2, -1))
        covered = _render(_scene(_camera(), target, blocker, area), spp=96, max_depth=2)
        uncovered = _render(_scene(_camera(), target, area), spp=96, max_depth=2)
        hard = _render(_scene(_camera(), target, blocker, point), spp=96, max_depth=2)
        pixel = (24, 16)
        self.assertGreater(covered.getpixel(pixel)[0], hard.getpixel(pixel)[0] + 25)
        self.assertLess(covered.getpixel(pixel)[0], uncovered.getpixel(pixel)[0] - 20)

    def test_emissive_mesh_retains_hdr_highlight_detail(self):
        dim = _quad("dim", -2.5, -0.5, -1, 1, -3, "dim")
        bright = _quad("bright", 0.5, 2.5, -1, 1, -3, "bright")
        scene = _scene(_camera(), dim, bright, materials={
            "dim": {"emissive": [1, 0, 0], "emissive_strength": 2},
            "bright": {"emissive": [1, 0, 0], "emissive_strength": 8},
        })
        image, exposed = (_render(scene, exposure=ev) for ev in (0, 1))
        dim_pixel, bright_pixel = (16, 16), (32, 16)
        low, high = (image.getpixel(pixel) for pixel in (dim_pixel, bright_pixel))
        self.assertGreater(low[0], 190)
        self.assertGreater(high[0], low[0] + 15)
        self.assertLess(high[0], 255)
        self.assertEqual(low[1:], (0, 0))
        self.assertGreater(exposed.getpixel(dim_pixel)[0], low[0] + 5)

    def test_bounded_fog_absorbs_only_rays_through_its_volume(self):
        scene = _scene(_camera())
        ambient = [0.5, 0.5, 0.5]
        clear = _render(scene, world={"ambient": ambient}, spp=128)
        fog = {"density": 1.2, "color": [0, 0, 0], "min": [-0.8, -0.8, -4], "max": [0.8, 0.8, -2]}
        mist = _render(scene, world={"ambient": ambient, "fog": fog}, spp=128)
        self.assertLess(mist.getpixel((24, 16))[0], clear.getpixel((24, 16))[0] - 60)
        self.assertEqual(mist.getpixel((4, 16)), clear.getpixel((4, 16)))

    def test_bounded_fog_scatters_light_with_camera_inside(self):
        scene = _scene(_camera(), _light("point", translation=(0.5, 1.5, -2)))
        fog = {"density": 0.6, "color": [0.1, 0.7, 0.9], "min": [-2, -2, -5], "max": [2, 2, 1]}
        clear = _render(scene, spp=128)
        mist = _render(scene, world={"fog": fog}, spp=128)
        red, green, blue = mist.getpixel((24, 16))
        self.assertEqual(clear.getpixel((24, 16)), (0, 0, 0))
        self.assertGreater(green, red + 20)
        self.assertGreater(blue, green)

    def test_extra_path_depth_adds_indirect_color_to_a_shadow(self):
        target = _quad("target", -4, 4, -4, 4, -4)
        blocker = _quad("blocker", -0.5, 0.5, 0.25, 1.0, -3)
        side = {"name": "red wall", "mesh": {"primitives": [{
            "positions": [[1.4, -2, -3.9], [1.4, -2, -1.7], [1.4, 2, -1.7], [1.4, 2, -3.9]],
            "triangles": [[0, 1, 2], [0, 2, 3]], "material": "red",
        }]}}
        lamp = _light("point", translation=(0, 2, -1), intensity=60)
        scene = _scene(_camera(), target, blocker, side, lamp,
                       materials={"red": {"base_color": [0.95, 0.01, 0.01, 1]}})
        direct, bounced = (_render(scene, max_depth=depth, spp=256) for depth in (2, 4))
        self.assertEqual(direct.getpixel((24, 16)), (0, 0, 0))
        red, green, blue = bounced.getpixel((24, 16))
        self.assertGreater(red, 30)
        self.assertGreater(red, max(green, blue) + 20)

    def test_antialiasing_integrates_subpixel_edges_and_seed_is_repeatable(self):
        # The projected edge lands exactly half-way across pixel (24, 16).
        target = _quad("edge", -3, 3 / 32, -3, 3, -3, "glow")
        scene = _scene(_camera(), target, materials={"glow": {"emissive": [1, 1, 1]}})
        a, b = (_render(scene, spp=128, seed=17) for _ in range(2))
        self.assertEqual(a.tobytes(), b.tobytes())
        inner = a.getpixel((23, 16))[0]
        edge = a.getpixel((24, 16))[0]
        self.assertGreater(edge, 40)
        self.assertLess(edge, inner - 20)
        self.assertEqual(a.getpixel((25, 16)), (0, 0, 0))

    def test_perspective_matches_stage_orientation_and_animated_parent(self):
        scene = _scene({"name": "rig"}, _camera(parent="rig"),
                       _quad("upper right", 0.6, 1.65, 0.6, 1.65, -3, "red"),
                       materials={"red": {"base_color": [1, 0.02, 0.02, 1]}},
                       tracks=[{"node": "rig", "path": "translation", "times": [0, 1],
                                "values": [[0, 0, 0], [1.5, 0, 0]]}])
        before, after = (_render(scene, time=t, world={"ambient": [1, 1, 1]}) for t in (0, 1))
        self.assertEqual((before.mode, before.size), ("RGB", (48, 32)))
        for image, x in ((before, 30), (after, 22)):
            r, g, b = image.getpixel((x, 10))
            self.assertGreater(r, max(g, b) + 40)
        self.assertEqual(before.getpixel((17, 10)), before.getpixel((30, 22)))
        self.assertEqual(after.getpixel((30, 10)), after.getpixel((30, 22)))

    def test_camera_applies_near_and_far_clip_planes(self):
        near = _quad("too near", -0.3, 0.3, -0.3, 0.3, -0.25, "glow")
        far = _quad("too far", -30, 30, -30, 30, -25, "glow")
        image = _render(_scene(_camera(), near, far, materials={"glow": {"emissive": [1, 1, 1]}}))
        self.assertIsNone(image.getbbox())

    def test_world_inverse_transpose_transforms_authored_normals(self):
        def surface(x, z, normal, **trs):
            node = _quad("surface", -x, x, -4, 4, z, normals=[normal] * 4)
            return {**node, **trs}

        transformed = surface(2, -8, [1, 0, 1], scale=[2, 1, 0.5])
        baked = surface(4, -4, [0.5, 0, 2])
        flat = surface(4, -4, [0, 0, 1])
        lamp = _light("directional", rotation=(0, math.sin(math.pi / 8), 0, math.cos(math.pi / 8)), intensity=2)
        images = [_render(_scene(_camera(), item, lamp)) for item in (transformed, baked, flat)]
        actual, reference, faceted = (image.getpixel((24, 16))[0] for image in images)
        self.assertEqual(actual, reference)
        self.assertGreater(actual, faceted + 5)

    def test_indexed_uv_samples_the_top_row_of_the_resolved_texture(self):
        from PIL import Image

        texels = Image.new("RGB", (4, 4))
        texels.putdata([(255, 0, 0)] * 8 + [(0, 0, 255)] * 8)
        data = BytesIO()
        texels.save(data, format="PNG")
        target = _quad("target", -2, 2, -2, 2, -3, "paint", uv=[[0, 1], [1, 1], [1, 0], [0, 0]])
        scene = _scene(_camera(), target, materials={"paint": {"texture": "checker"}},
                       textures={"checker": {"mime": "image/png", "data": data.getvalue()}})
        image = _render(scene, world={"ambient": [0.5, 0.5, 0.5]})
        top, bottom = image.getpixel((24, 10)), image.getpixel((24, 22))
        self.assertGreater(top[0], top[2] + 60)
        self.assertGreater(bottom[2], bottom[0] + 60)
