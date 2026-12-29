"""Pixel fixtures for the Blender-free scene preview renderer."""
import io
import math
import unittest


def _camera(**options):
    return {"name": "camera", "camera": {"yfov": math.pi / 2, "znear": 0.5, "zfar": 20}, **options}


def _triangle(name, positions, material=None, **attributes):
    return {"name": name, "mesh": {"primitives": [{
        "positions": positions, "triangles": [[0, 1, 2]], "material": material, **attributes,
    }]}}


def _scene(*nodes, materials=None, tracks=None, textures=None):
    return {"fps": 24, "duration": 3.0, "nodes": list(nodes), "materials": materials or {},
            "tracks": tracks or [], "textures": textures or {}}


def _render(scene, time=0, clay=False):
    from stage.render import render_frame
    return render_frame(scene, "camera", time, 80, 60, clay=clay)


def _light(kind, color=(1, 1, 1), intensity=2, rotation=None, **options):
    return {"name": "lamp", "rotation": rotation or [0, 0, 0, 1],
            "light": {"type": kind, "color": color, "intensity": intensity, **options}}


class RenderTests(unittest.TestCase):
    def test_perspective_depth_is_independent_of_draw_order(self):
        # Both triangles cover the centre; only the far triangle reaches the lower left.
        front = _triangle("front", [[-1, -1, -2], [1, -1, -2], [0, 1, -2]], "red")
        back = _triangle("back", [[-4, -4, -4], [4, -4, -4], [0, 4, -4]], "blue")
        materials = {"red": {"base_color": [1, 0, 0, 1]}, "blue": {"base_color": [0, 0, 1, 1]}}
        first = _render(_scene(_camera(), front, back, materials=materials))
        second = _render(_scene(_camera(), back, front, materials=materials))
        self.assertEqual((first.mode, first.size), ("RGB", (80, 60)))
        self.assertEqual(first.tobytes(), second.tobytes())
        centre, outer = first.getpixel((40, 30)), first.getpixel((22, 48))
        self.assertGreater(centre[0], centre[2])
        self.assertGreater(outer[2], outer[0])

    def test_depth_order_can_change_within_the_same_pair_of_triangles(self):
        # The triangles share a projected outline, but red goes from 2 m on the
        # left to 8 m on the right, while the blue plane is 4 m throughout.
        red = _triangle("red", [[-2, -4/3, -2], [8, -16/3, -8], [0, 16/3, -8]], "red")
        blue = _triangle("blue", [[-4, -8/3, -4], [4, -8/3, -4], [0, 8/3, -4]], "blue")
        materials = {"red": {"base_color": [1, 0, 0, 1]}, "blue": {"base_color": [0, 0, 1, 1]}}
        image = _render(_scene(_camera(), red, blue, materials=materials))
        left, right = image.getpixel((34, 40)), image.getpixel((50, 40))
        self.assertGreater(left[0], left[2])
        self.assertGreater(right[2], right[0])

    def test_animated_camera_uses_parent_world_pose(self):
        rig = {"name": "rig"}
        triangle = _triangle("shape", [[-0.4, -0.5, -3], [0.4, -0.5, -3], [0, 0.5, -3]])
        scene = _scene(rig, _camera(parent="rig"), triangle, tracks=[{
            "node": "rig", "path": "translation", "times": [0, 2],
            "values": [[0, 0, 0], [2, 0, 0]],
        }])
        before, halfway, after = (_render(scene, time=t) for t in (0, 1, 2))
        background = before.getpixel((0, 0))
        for image, x in ((before, 40), (halfway, 30), (after, 20)):
            self.assertNotEqual(image.getpixel((x, 30)), background)
        self.assertEqual(after.getpixel((40, 30)), background)

    def test_triangle_crossing_near_plane_is_clipped_not_dropped(self):
        crossing = _triangle("crossing", [[-1, -1, -2], [1, -1, -2], [0, 0.65, 0.2]])
        image = _render(_scene(_camera(), crossing))
        background = image.getpixel((0, 0))
        self.assertNotEqual(image.getpixel((40, 37)), background)
        self.assertEqual(image.getpixel((40, 15)), background)
        self.assertEqual(image.getpixel((15, 30)), background)

    def test_triangles_outside_depth_planes_are_hidden(self):
        near = _triangle("near", [[-0.1, -0.1, -0.2], [0.1, -0.1, -0.2], [0, 0.1, -0.2]])
        far = _triangle("far", [[-20, -20, -25], [20, -20, -25], [0, 20, -25]])
        image = _render(_scene(_camera(), near, far))
        self.assertEqual(image.tobytes(), _render(_scene(_camera())).tobytes())

    def test_triangle_crossing_far_plane_is_clipped_not_dropped(self):
        crossing = _triangle("crossing", [[-8, -6, -12], [8, -6, -12], [0, 15, -30]])
        image = _render(_scene(_camera(), crossing))
        background = image.getpixel((0, 0))
        self.assertNotEqual(image.getpixel((40, 35)), background)
        self.assertEqual(image.getpixel((40, 20)), background)

    def test_skewed_triangle_uses_perspective_correct_uvs(self):
        from PIL import Image
        stripe = Image.new("RGB", (8, 1))
        stripe.putdata([(255, 0, 0)] * 4 + [(0, 0, 255)] * 4)
        encoded = io.BytesIO()
        stripe.save(encoded, format="PNG")
        # Project to (10,50), (70,50), (40,10). At (40.5,40.5) affine u
        # is >0.60 (blue), but correcting for the closer left vertex puts u <0.30 (red).
        triangle = _triangle("shape", [[-2, -4/3, -2], [8, -16/3, -8], [0, 16/3, -8]],
                             "paint", uv=[[0, 0], [1, 0], [1, 0]])
        scene = _scene(_camera(), triangle, materials={"paint": {"base_color": [1, 1, 1, 1], "texture": "stripe"}},
                       textures={"stripe": {"mime": "image/png", "data": encoded.getvalue()}})
        red, _, blue = _render(scene).getpixel((40, 40))
        self.assertGreater(red, 80)
        self.assertLess(blue, 10)

    def test_texture_v_zero_samples_top_row(self):
        from PIL import Image
        swatch = Image.new("RGB", (1, 2))
        swatch.putdata([(0, 255, 0), (255, 0, 0)])
        encoded = io.BytesIO()
        swatch.save(encoded, format="PNG")
        triangle = _triangle("shape", [[-1, -1, -2], [1, -1, -2], [0, 1, -2]],
                             "paint", uv=[[0, 0]] * 3)
        scene = _scene(_camera(), triangle, materials={"paint": {"base_color": [1, 1, 1, 1], "texture": "swatch"}},
                       textures={"swatch": {"mime": "image/png", "data": encoded.getvalue()}})
        red, green, _ = _render(scene).getpixel((40, 30))
        self.assertGreater(green, 80)
        self.assertLess(red, 10)

    def test_clay_ignores_material_and_does_not_decode_texture(self):
        triangle = _triangle("shape", [[-1, -1, -2], [1, -1, -2], [0, 1, -2]],
                             "paint", uv=[[0, 0]] * 3)
        scene = _scene(_camera(), triangle, materials={"paint": {"base_color": [0, 1, 0, 0], "texture": "bad"}},
                       textures={"bad": {"mime": "image/png", "data": b"not a png"}})
        clay = _render(scene, clay=True)
        plain = _render(_scene(_camera(), triangle), clay=True)
        self.assertEqual(clay.tobytes(), plain.tobytes())
        r, g, b = clay.getpixel((40, 30))
        self.assertEqual(r, g)
        self.assertEqual(g, b)
        self.assertGreater(r, 80)

    def test_rotating_colored_directional_light_changes_shading(self):
        triangle = _triangle("shape", [[-1, -1, -2], [1, -1, -2], [0, 1, -2]])
        facing = _light("directional", color=(1, 0, 0))
        away = _light("directional", color=(1, 0, 0), rotation=[0, 1, 0, 0])
        lit = _render(_scene(_camera(), triangle, facing)).getpixel((40, 30))
        unlit = _render(_scene(_camera(), triangle, away)).getpixel((40, 30))
        self.assertGreater(lit[0], unlit[0] + 50)
        self.assertEqual(lit[1:], unlit[1:])

    def test_point_light_obeys_range(self):
        triangle = _triangle("shape", [[-1, -1, -2], [1, -1, -2], [0, 1, -2]])
        inside = _render(_scene(_camera(), triangle, _light("point", range=8))).getpixel((40, 30))
        outside = _render(_scene(_camera(), triangle, _light("point", range=1))).getpixel((40, 30))
        self.assertGreater(inside[0], outside[0] + 30)

    def test_spot_light_obeys_cone(self):
        triangle = _triangle("shape", [[-1, -1, -2], [1, -1, -2], [0, 1, -2]])
        aimed = _light("spot", inner=0.1, outer=0.2)
        away = _light("spot", rotation=[0, 1, 0, 0], inner=0.1, outer=0.2)
        lit = _render(_scene(_camera(), triangle, aimed)).getpixel((40, 30))
        unlit = _render(_scene(_camera(), triangle, away)).getpixel((40, 30))
        self.assertGreater(lit[0], unlit[0] + 30)

    def test_vertex_normals_use_inverse_transpose_under_nonuniform_scale(self):
        def surface(scale):
            node = _triangle("shape", [[-1, -1, 0], [1, -1, 0], [0, 1, 0]], normals=[[0.6, 0, 0.8]] * 3)
            return dict(node, scale=scale, translation=[0, 0, -3])

        light = _light("directional", intensity=0.5)
        wide = _render(_scene(_camera(), surface([4, 1, 1]), light)).getpixel((40, 30))
        deep = _render(_scene(_camera(), surface([1, 1, 4]), light)).getpixel((40, 30))
        self.assertGreater(wide[0], deep[0] + 25)

    def test_metallic_removes_diffuse_reflection(self):
        triangle = _triangle("shape", [[-1, -1, -2], [1, -1, -2], [0, 1, -2]], "paint")
        light = _light("directional", intensity=0.5, rotation=[0, math.sin(0.5), 0, math.cos(0.5)])

        def red(metallic):
            material = {"base_color": [0.6, 0.2, 0.1, 1], "metallic": metallic, "roughness": 0.15}
            return _render(_scene(_camera(), triangle, light, materials={"paint": material})).getpixel((40, 30))[0]

        self.assertGreater(red(0), red(1) + 25)

    def test_roughness_changes_the_strength_of_a_head_on_highlight(self):
        triangle = _triangle("shape", [[-1, -1, -2], [1, -1, -2], [0, 1, -2]], "paint")
        light = _light("directional", intensity=1)

        def red(roughness):
            material = {"base_color": [0.6, 0.2, 0.1, 1], "metallic": 1, "roughness": roughness}
            return _render(_scene(_camera(), triangle, light, materials={"paint": material})).getpixel((40, 30))[0]

        self.assertGreater(red(0.1), red(1) + 50)
