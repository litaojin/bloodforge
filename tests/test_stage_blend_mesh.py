"""Native .blend tests: minimally serialized SDNA blocks, with no Blender runtime."""
from collections import Counter
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import importlib.util
import os
import unittest


NATIVE = all(importlib.util.find_spec(name) for name in ("blender_asset_tracer", "numpy", "zstandard"))
HEADER = b"BLENDER17-01v0502"


def _block(code, address=0, data=b"", sdna=0, count=1):
    return pack("<4siQqq", code, sdna, address, len(data), count) + data


def _dna(structs):
    names, sizes = [], {b"int": 4, b"char": 1, b"void": 0, b"short": 2, b"int8_t": 1, b"uint64_t": 8}
    for name, size, fields in structs:
        sizes[name] = size
        for _, field in fields:
            if field not in names:
                names.append(field)
    types = list(sizes)

    def padded(data):
        return data + b"\0" * (-len(data) % 4)

    return (
        b"SDNANAME" + pack("<I", len(names)) + padded(b"\0".join(names) + b"\0")
        + b"TYPE" + pack("<I", len(types)) + padded(b"\0".join(types) + b"\0")
        + b"TLEN" + padded(pack(f"<{len(types)}H", *sizes.values()))
        + b"STRC" + pack("<I", len(structs))
        + b"".join(pack("<HH", types.index(name), len(fields))
                   + b"".join(pack("<HH", types.index(kind), names.index(field)) for kind, field in fields)
                   for name, _, fields in structs)
    )


def _minimal_blend():
    dna = _dna([(b"Fixture", 4, [(b"int", b"value")])])
    return HEADER + _block(b"DATA", 64, pack("<i", 42)) + _block(b"DNA1", data=dna) + _block(b"ENDB")


@unittest.skipUnless(NATIVE, "requires the Stage native dependencies")
class BlendBinaryTests(unittest.TestCase):
    def test_502_sdna_and_bhead_decode_uncompressed(self):
        from stage.blend_binary import open_blend

        with TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.blend"
            path.write_bytes(_minimal_blend())
            with open_blend(path) as blend:
                self.assertEqual(blend.header.version, 502)
                self.assertEqual(blend.header.file_format_version, 1)
                self.assertEqual(blend.code_index[b"DATA"][0].addr_old, 64)
                self.assertEqual(blend.code_index[b"DATA"][0].get(b"value"), 42)
                fileobj = blend.fileobj
            self.assertTrue(fileobj.closed)

    def test_zstd_concatenated_frames_with_a_skippable_frame(self):
        from stage.blend_binary import open_blend
        import zstandard

        raw = _minimal_blend()
        compressor = zstandard.ZstdCompressor()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "multi-frame.blend"
            path.write_bytes(pack("<II", 0x184D2A5F, 3) + b"abc"
                             + compressor.compress(raw[:73]) + compressor.compress(raw[73:]))
            with open_blend(path) as blend:
                self.assertEqual(blend.filepath, path)
                self.assertEqual(blend.code_index[b"DATA"][0].get(b"value"), 42)
                staged = blend.raw_filepath
                self.assertTrue(staged.is_file())
            self.assertFalse(staged.exists())

    def test_staged_compressed_input_is_read_only(self):
        import gzip
        from stage.blend_binary import open_blend

        with TemporaryDirectory() as directory:
            path = Path(directory) / "gzip.blend"
            source = gzip.compress(_minimal_blend())
            path.write_bytes(source)
            with open_blend(path) as blend:
                self.assertEqual(blend.code_index[b"DATA"][0].get(b"value"), 42)
                self.assertFalse(blend.fileobj.writable())
                with self.assertRaises(OSError):
                    blend.code_index[b"DATA"][0].set(b"value", 43)
            self.assertEqual(path.read_bytes(), source)

    def test_rejects_compressed_payload_over_staging_limit(self):
        from stage import blend_binary
        from unittest.mock import patch
        import zstandard

        with TemporaryDirectory() as directory:
            path = Path(directory) / "large.blend"
            path.write_bytes(zstandard.ZstdCompressor().compress(_minimal_blend()))
            with patch.object(blend_binary, "_MAX_STAGED_BYTES", 100, create=True):
                with self.assertRaisesRegex(ValueError, "staging limit"):
                    with blend_binary.open_blend(path):
                        self.fail("over-limit file opened")

    def test_invalid_container_without_sdna_raises_value_error(self):
        from stage.blend_binary import open_blend

        with TemporaryDirectory() as directory:
            path = Path(directory) / "no-dna.blend"
            path.write_bytes(HEADER + _block(b"ENDB"))
            with self.assertRaisesRegex(ValueError, "DNA1"):
                with open_blend(path):
                    self.fail("file without SDNA opened")

    def test_rejects_truncated_file_without_end_block(self):
        from stage.blend_binary import open_blend

        with TemporaryDirectory() as directory:
            path = Path(directory) / "short.blend"
            path.write_bytes(_minimal_blend()[:-32])
            with self.assertRaisesRegex(ValueError, "ENDB"):
                with open_blend(path):
                    self.fail("truncated file opened")


_MESH_DNA = _dna([
    (b"Mesh", 56, [(b"int", b"totvert"), (b"int", b"totpoly"), (b"int", b"totloop"),
                   (b"char", b"_pad[4]"), (b"int", b"*poly_offset_indices"),
                   (b"AttributeStorage", b"attribute_storage"), (b"char", b"*active_uv_map_attribute")]),
    (b"AttributeStorage", 24, [(b"Attribute", b"*dna_attributes"), (b"int", b"dna_attributes_num"),
                               (b"char", b"_pad[4]"), (b"void", b"*runtime")]),
    (b"Attribute", 24, [(b"char", b"*name"), (b"short", b"data_type"), (b"int8_t", b"domain"),
                        (b"int8_t", b"storage_type"), (b"char", b"_pad[4]"), (b"void", b"*data")]),
    (b"AttributeArray", 32, [(b"void", b"*data"), (b"void", b"*sharing_info"), (b"uint64_t", b"size"),
                             (b"int8_t", b"is_single"), (b"char", b"_pad[7]")]),
    (b"AttributeSingle", 16, [(b"void", b"*data"), (b"void", b"*sharing_info")]),
])


def _mesh_blocks(address, positions, faces, attributes=(), active_uv=0):
    corners = [v for face in faces for v in face]
    offsets = [0]
    for face in faces:
        offsets.append(offsets[-1] + len(face))
    entries = [(b"position", 7, 0, "3f", positions, False),
               (b".corner_vert", 3, 3, "i", [(v,) for v in corners], False), *attributes]
    mesh = _block(b"ME", address, pack("<iii4xQQi4xQQ", len(positions), len(faces), len(corners),
                                       100, 200, len(entries), 0, active_uv))
    declarations, children = [], []
    for i, (name, kind, domain, fmt, values, single) in enumerate(entries):
        name_addr, storage_addr, data_addr = 1000 + 3*i, 1001 + 3*i, 1002 + 3*i
        declarations.append(pack("<Qhbb4xQ", name_addr, kind, domain, int(single), storage_addr))
        children.extend([_block(b"DATA", name_addr, name + b"\0"),
                         _block(b"DATA", storage_addr, pack("<QQ", data_addr, 0) if single else
                                pack("<QQQ8x", data_addr, 0, len(values)), 4 if single else 3),
                         _block(b"DATA", data_addr, b"".join(pack("<" + fmt, *v) for v in values))])
    return (mesh + _block(b"DATA", 100, pack(f"<{len(offsets)}i", *offsets))
            + _block(b"DATA", 200, b"".join(declarations), 2, len(entries)) + b"".join(children))


def _read_meshes(*meshes, materials=(), notes=None, dna=_MESH_DNA):
    from stage.blend_binary import open_blend
    from stage.blend_mesh import read_mesh

    with TemporaryDirectory() as directory:
        path = Path(directory) / "mesh.blend"
        path.write_bytes(HEADER + b"".join(meshes) + _block(b"DNA1", data=dna) + _block(b"ENDB"))
        with open_blend(path) as blend:
            return [read_mesh(mesh, materials, Counter() if notes is None else notes)
                    for mesh in blend.code_index[b"ME"]]


@unittest.skipUnless(NATIVE, "requires the Stage native dependencies")
class BlendMeshTests(unittest.TestCase):
    def test_duplicate_temporary_addresses_are_scoped_to_each_mesh(self):
        import numpy as np

        first = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        second = [(0, 0, 2), (2, 0, 2), (0, 2, 2)]
        a, b = _read_meshes(_mesh_blocks(11, first, [(0, 1, 2)]),
                            _mesh_blocks(12, second, [(2, 1, 0)]))
        np.testing.assert_array_equal(a["primitives"][0]["positions"], first)
        np.testing.assert_array_equal(a["primitives"][0]["triangles"], [[0, 1, 2]])
        np.testing.assert_array_equal(b["primitives"][0]["positions"], second)
        np.testing.assert_array_equal(b["primitives"][0]["triangles"], [[2, 1, 0]])

    def test_concave_ngon_keeps_winding_and_covers_the_polygon(self):
        self._assert_tessellation([(0, 0, 0), (4, 0, 0), (4, 4, 0), (2, 1, 0), (0, 4, 0)], 10)

    def test_concave_quad_uses_the_interior_diagonal(self):
        self._assert_tessellation([(3, 0, 0), (1, 1, 0), (0, 3, 0), (0, 0, 0)], 3)

    def _assert_tessellation(self, positions, area):
        import numpy as np

        for direction in (1, -1):
            with self.subTest(direction=direction):
                face = tuple(range(len(positions)))[::direction]
                mesh, = _read_meshes(_mesh_blocks(11, positions, [face]))
                primitive, = mesh["primitives"]
                triangles = np.asarray(primitive["positions"])[primitive["triangles"]]
                self.assertEqual(len(triangles), len(positions) - 2)
                signed = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])[:, 2]
                self.assertTrue(np.all(direction * signed > 0))
                self.assertAlmostEqual(float(np.sum(direction * signed)) / 2, area)

    def test_multiple_materials_keep_empty_slots_and_face_assignments(self):
        positions = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1)]
        faces = [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 1)]
        indices = [(2,), (0,), (1,), (0,)]
        attributes = [(b"material_index", 3, 2, "i", indices, False)]
        mesh, = _read_meshes(_mesh_blocks(11, positions, faces, attributes), materials=["red", None, "blue"])
        counts = {p["material"]: len(p["triangles"]) for p in mesh["primitives"]}
        self.assertEqual(counts, {"red": 2, None: 1, "blue": 1})
        for primitive in mesh["primitives"]:
            for face in primitive["triangles"]:
                points = tuple(tuple(primitive["positions"][i]) for i in face)
                index = [tuple(positions[i] for i in f) for f in faces].index(points)
                self.assertEqual(primitive["material"], ["red", None, "blue"][indices[index][0]])

    def test_constant_material_index_is_broadcast(self):
        positions = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        attributes = [(b"material_index", 3, 2, "i", [(1,)], True)]
        mesh, = _read_meshes(_mesh_blocks(11, positions, [(0, 1, 2, 3)], attributes),
                             materials=["red", "blue"])
        primitive, = mesh["primitives"]
        self.assertEqual(primitive["material"], "blue")
        self.assertEqual(len(primitive["triangles"]), 2)

    def test_uses_active_corner_uv_and_preserves_seam_in_top_left_coordinates(self):
        import numpy as np

        points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
        faces = [(0, 1, 2), (0, 2, 3)]
        uv = [(0, .25), (1, .5), (1, 1), (.5, .75), (0, 0), (0, 1)]
        attributes = [(b"Other UV", 6, 3, "2f", [(0, 0)] * len(uv), False),
                      (b"Selected UV", 6, 3, "2f", uv, False)]
        # Name + payload + wrapper have fixed addresses in our fixture.
        fixture = _mesh_blocks(11, points, faces, attributes, active_uv=1009)
        mesh, = _read_meshes(fixture, materials=None)
        primitive, = mesh["primitives"]
        tris = primitive["triangles"]
        np.testing.assert_array_equal(np.asarray(primitive["positions"])[tris], np.asarray(points)[faces, :])
        expected = np.asarray([(u, 1 - v) for u, v in uv]).reshape(2, 3, 2)
        np.testing.assert_array_equal(np.asarray(primitive["uv"])[tris], expected)
        self.assertNotEqual(tris[0][0], tris[1][0])

    def test_direct_customdata_buffers_are_read_without_attribute_storage(self):
        import numpy as np

        dna = _dna([
            (b"Mesh", 72, [(b"int", b"totvert"), (b"int", b"totpoly"), (b"int", b"totloop"),
                           (b"char", b"_pad[4]"), (b"int", b"*poly_offset_indices"),
                           *((b"CustomData", field) for field in (b"vdata", b"ldata", b"pdata"))]),
            (b"CustomData", 16, [(b"CustomDataLayer", b"*layers"), (b"int", b"totlayer"),
                                 (b"char", b"_pad[4]")]),
            (b"CustomDataLayer", 80, [(b"int", b"type"), (b"int", b"active"),
                                      (b"char", b"name[64]"), (b"void", b"*data")]),
        ])
        points = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        uv = [(0, .25), (1, .5), (0, 1)]
        layer = lambda kind, active, name, addr: pack("<ii64sQ", kind, active, name, addr)
        raw = b"".join([
            _block(b"ME", 11, pack("<iii4xQQi4xQi4xQi4x", 3, 1, 3, 100, 200, 1, 300, 3, 400, 1)),
            _block(b"DATA", 100, pack("<2i", 0, 3)),
            _block(b"DATA", 200, layer(48, 0, b"position", 500), 2),
            _block(b"DATA", 300, layer(11, 0, b".corner_vert", 600) + layer(49, 1, b"first", 700)
                   + layer(49, 1, b"chosen", 800), 2, 3),
            _block(b"DATA", 400, layer(11, 0, b"material_index", 900), 2),
            _block(b"DATA", 500, b"".join(pack("<3f", *p) for p in points)),
            _block(b"DATA", 600, pack("<3i", 0, 1, 2)),
            _block(b"DATA", 700, bytes(24)),
            _block(b"DATA", 800, b"".join(pack("<2f", *p) for p in uv)),
            _block(b"DATA", 900, pack("<i", 1)),
        ])
        mesh, = _read_meshes(raw, materials=["red", "blue"], dna=dna)
        primitive, = mesh["primitives"]
        self.assertEqual(primitive["material"], "blue")
        np.testing.assert_array_equal(primitive["positions"], points)
        np.testing.assert_array_equal(primitive["triangles"], [[0, 1, 2]])
        np.testing.assert_array_equal(primitive["uv"], [(u, 1 - v) for u, v in uv])

    @unittest.skipUnless(os.getenv("STAGE_AUTUMN_BLEND"), "set STAGE_AUTUMN_BLEND to the native Autumn asset")
    def test_exact_autumn_header_and_geometry(self):
        import sys
        from stage.blend_binary import open_blend
        from stage.blend_mesh import read_mesh

        with open_blend(Path(os.environ["STAGE_AUTUMN_BLEND"])) as blend:
            blend.fileobj.seek(0)
            self.assertEqual(blend.fileobj.read(17), HEADER)
            meshes = blend.code_index[b"ME"]
            self.assertEqual(len(meshes), 912)
            notes = Counter()
            totals = Counter()
            for mesh in meshes:
                slots = [str(i) for i in range(mesh.get(b"totcol"))]
                primitives = read_mesh(mesh, slots, notes)["primitives"]
                totals.update(faces=mesh.get(b"totpoly"), primitives=len(primitives),
                              triangles=sum(len(p["triangles"]) for p in primitives))
            self.assertEqual(totals, {"faces": 1_927_668, "primitives": 1028, "triangles": 2_073_116})
            self.assertFalse(notes)
        self.assertNotIn("bpy", sys.modules)
