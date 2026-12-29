"""Integration tests: run with the project's bpy-enabled Python."""

import math
import tempfile
import unittest
from pathlib import Path

import bpy


SCENE = {
    "objects": [
        {
            "name": "base",
            "vertices": [[0, 0, 0], [2, 0, 0], [0, 3, 0], [0, 0, 4]],
            "faces": [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
            "color": [0.15, 0.45, 0.8],
        },
        {
            "name": "badge",
            "vertices": [[5, 0, 1], [6, 0, 1], [5, 2, 1]],
            "faces": [[0, 1, 2]],
            "color": [0.7, 0.2, 0.1],
        },
    ]
}


def oriented_triangles(mesh):
    triangles = []
    for face in mesh["faces"]:
        corners = [tuple(round(x, 6) for x in mesh["vertices"][i]) for i in face]
        start = corners.index(min(corners))
        triangles.append(tuple(corners[start:] + corners[:start]))
    return sorted(triangles)


class BlenderIOTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_blend_reads_world_space_triangles_in_metres(self):
        from bridge.blender_io import read_scene

        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.unit_settings.system = "METRIC"
        scene.unit_settings.scale_length = 0.01
        parent = bpy.data.objects.new("offset", None)
        scene.collection.objects.link(parent)
        parent.location = (3, 4, 5)
        parent.rotation_euler.z = math.pi / 2
        mesh = bpy.data.meshes.new("quad")
        mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
        obj = bpy.data.objects.new("panel", mesh)
        scene.collection.objects.link(obj)
        obj.parent = parent
        obj.location.x = 1
        obj.scale = (-2, 3, 4)
        camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
        scene.collection.objects.link(camera)
        light = bpy.data.objects.new("light", bpy.data.lights.new("light", "POINT"))
        scene.collection.objects.link(light)
        material = bpy.data.materials.new("paint")
        material.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = (0.1, 0.2, 0.3, 1)
        mesh.materials.append(material)
        path = self.directory / "native.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
        bpy.context.preferences.filepaths.use_scripts_auto_execute = True

        result = read_scene(path)
        self.assertFalse(bpy.context.preferences.filepaths.use_scripts_auto_execute)
        self.assertEqual(len(result["objects"]), 1)
        panel, = result["objects"]
        self.assertEqual(panel["name"], "panel")
        expected = [[0.03, 0.05, 0.05], [0.03, 0.03, 0.05], [0, 0.03, 0.05], [0, 0.05, 0.05]]
        self.assertEqual(len(panel["vertices"]), len(expected))
        for actual, vertex in zip(panel["vertices"], expected, strict=True):
            for component, value in zip(actual, vertex, strict=True):
                self.assertAlmostEqual(component, value, places=6)
        self.assertEqual(len(panel["faces"]), 2)
        self.assertTrue(all(len(face) == 3 for face in panel["faces"]))
        self.assertEqual({index for face in panel["faces"] for index in face}, {0, 1, 2, 3})
        for face in panel["faces"]:
            (ax, ay, _), (bx, by, _), (cx, cy, _) = (panel["vertices"][i] for i in face)
            self.assertGreater((bx - ax) * (cy - ay) - (by - ay) * (cx - ax), 0)
        for actual, expected in zip(panel["color"], [0.1, 0.2, 0.3], strict=True):
            self.assertAlmostEqual(actual, expected, places=6)

    def test_glb_round_trip_preserves_mesh_geometry_names_and_colors(self):
        from bridge.blender_io import read_scene, write_scene

        path = self.directory / "preview.glb"
        self.assertIsNone(write_scene(SCENE, path))
        with path.open("rb") as stream:
            self.assertEqual(stream.read(8), b"glTF\x02\x00\x00\x00")
        self.assertEqual(list(self.directory.iterdir()), [path])

        objects = {obj["name"]: obj for obj in read_scene(path)["objects"]}
        self.assertEqual(set(objects), {"base", "badge"})
        for spec in SCENE["objects"]:
            obj = objects[spec["name"]]
            self.assertEqual(len(obj["vertices"]), len(spec["vertices"]))
            for actual, expected in zip(sorted(obj["vertices"]), sorted(spec["vertices"]), strict=True):
                for component, value in zip(actual, expected, strict=True):
                    self.assertAlmostEqual(component, value, places=6)
            self.assertEqual(len(obj["faces"]), len(spec["faces"]))
            self.assertTrue(all(len(face) == 3 for face in obj["faces"]))
            self.assertEqual(
                {index for face in obj["faces"] for index in face},
                set(range(len(spec["vertices"]))),
            )
            self.assertEqual(oriented_triangles(obj), oriented_triangles(spec))
            for actual, expected in zip(obj["color"], spec["color"], strict=True):
                self.assertAlmostEqual(actual, expected, places=6)

    def test_unsupported_extensions_are_rejected(self):
        from bridge.blender_io import read_scene, write_scene

        path = self.directory / "other.obj"
        with self.assertRaisesRegex(ValueError, r"unsupported.*\.obj"):
            write_scene(SCENE, path)
        with self.assertRaisesRegex(ValueError, r"unsupported.*\.obj"):
            read_scene(path)
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_blend_writes_independently_editable_meshes_at_exact_path(self):
        from bridge.blender_io import write_scene

        path = self.directory / ".staging.blend"
        path.touch()  # Callers may reserve a staging filename first.
        self.assertIsNone(write_scene(SCENE, path))
        write_scene(SCENE, path)
        self.assertEqual(list(self.directory.iterdir()), [path])

        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False, load_ui=False)
        scene = bpy.context.scene
        self.assertEqual(scene.unit_settings.system, "METRIC")
        self.assertEqual(scene.unit_settings.scale_length, 1)
        self.assertEqual(set(scene.objects.keys()), {"base", "badge"})
        self.assertNotEqual(scene.objects["base"].data, scene.objects["badge"].data)
        self.assertNotEqual(scene.objects["base"].active_material, scene.objects["badge"].active_material)
        for spec in SCENE["objects"]:
            obj = scene.objects[spec["name"]]
            self.assertEqual(obj.type, "MESH")
            self.assertEqual([list(obj.matrix_world @ v.co) for v in obj.data.vertices], spec["vertices"])
            self.assertEqual([list(p.vertices) for p in obj.data.polygons], spec["faces"])
            for actual, expected in zip(obj.active_material.diffuse_color[:3], spec["color"], strict=True):
                self.assertAlmostEqual(actual, expected, places=6)
