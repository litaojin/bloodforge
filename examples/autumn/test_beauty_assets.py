"""Verify the handoff without Blender: python -B examples/autumn/test_beauty_assets.py DIR."""
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import unittest

STUDY = Path('/home/tli/workspace/autumn-panoramic-study')
SOURCE = STUDY / 'Autumn-Panoramic-Study.blend'
SOURCE_SHA = 'c141b53d1585dd22c8f9fd6c6d8cbadf65dad6b5376d447f9795af4467cb3b05'
CAMERA = 'Camera 01 | reference composition'
PANO_GLASS = 'Panorama | lightly reflective glazing'
BLUE_GLASS = 'Balustrade | blue glass'
OUTPUT = STUDY / 'beauty-input'


def glb_document(path):
    with path.open('rb') as f:
        magic, version, total = struct.unpack('<4sII', f.read(12))
        size, kind = struct.unpack('<I4s', f.read(8))
        assert (magic, version, total, kind) == (b'glTF', 2, path.stat().st_size, b'JSON')
        return json.loads(f.read(size))


def float_rows(path, doc, index, width):
    accessor = doc['accessors'][index]
    view = doc['bufferViews'][accessor['bufferView']]
    assert accessor['componentType'] == 5126 and view['buffer'] == 0
    row = struct.Struct('<' + 'f' * width)
    step = view.get('byteStride', row.size)
    with path.open('rb') as f:
        f.seek(12)
        json_size, = struct.unpack('<I', f.read(4))
        f.seek(20 + json_size + 8 + view.get('byteOffset', 0) + accessor.get('byteOffset', 0))
        data = f.read((accessor['count'] - 1) * step + row.size)
    return [row.unpack_from(data, i * step) for i in range(accessor['count'])]


class BeautyAssets(unittest.TestCase):
    def artifacts(self):
        path = OUTPUT / 'beauty.glb'
        self.assertTrue(path.is_file(), f'GLB missing: {path}')
        return glb_document(path)

    def look(self):
        path = OUTPUT / 'look.json'
        self.assertTrue(path.is_file(), f'Stage look sidecar missing: {path}')
        return json.loads(path.read_text())

    def test_native_source_unchanged(self):
        with SOURCE.open('rb') as stream:
            self.assertEqual(hashlib.file_digest(stream, 'sha256').hexdigest(), SOURCE_SHA)

    def test_native_composition(self):
        doc = self.artifacts()
        camera = next(n for n in doc['nodes'] if n['name'] == CAMERA)
        lens = doc['cameras'][camera['camera']]['perspective']
        self.assertAlmostEqual(lens['yfov'], 2 * math.atan(36 / (2 * 21.1) * 896 / 1600), places=6)
        self.assertAlmostEqual(lens['aspectRatio'], 1600 / 896)
        self.assertAlmostEqual(lens['znear'], .1)
        self.assertEqual(lens['zfar'], 1400)
        for actual, expected in zip(camera['translation'], (-.86, 1.64, 2.69), strict=True):
            self.assertAlmostEqual(actual, expected, places=6)
        # Rotate local -Z by the stored glTF quaternion. Compare with the native target vector in Y-up.
        x, y, z, w = camera['rotation']
        direction = (-2 * (x*z + w*y), -2 * (y*z - w*x), 2 * (x*x + y*y) - 1)
        up = (2 * (x*y - w*z), 1 - 2 * (x*x + z*z), 2 * (y*z + w*x))
        dd = (1.02, -.15, -7.57)
        for actual, expected in zip(direction, (n / math.hypot(*dd) for n in dd), strict=True):
            self.assertAlmostEqual(actual, expected, places=6)
        self.assertAlmostEqual(up[1], math.hypot(dd[0], dd[2]) / math.hypot(*dd), places=6)

    def test_glazing_meshes_survive_and_volume_mesh_does_not(self):
        doc = self.artifacts()
        nodes = [(n['name'], doc['meshes'][n['mesh']]) for n in doc['nodes'] if 'mesh' in n]
        glazing = {}
        for name, mesh in nodes:
            self.assertFalse(name.startswith('Outdoor atmospheric volume'))
            mats = [doc['materials'][p['material']]['name'] for p in mesh['primitives'] if 'material' in p]
            for mat in (PANO_GLASS, BLUE_GLASS):
                if mat in mats:
                    glazing.setdefault(mat, []).append(name)
        self.assertEqual(len(glazing[PANO_GLASS]), 4)
        self.assertEqual(len(glazing[BLUE_GLASS]), 30)
        for prefix, count in (('Bridge | walkable blue glass deck', 9),
                              ('Bridge | laminated safety balustrade', 16),
                              ('Pavilion curved insulated pavilion glass', 5)):
            self.assertEqual(sum(n.startswith(prefix) for n in glazing[BLUE_GLASS]), count)

    def test_look_material_keys_bind_to_real_primitives(self):
        doc = self.artifacts()
        look = self.look()
        used = {doc['materials'][p['material']]['name'] for m in doc['meshes']
                for p in m['primitives'] if 'material' in p}
        self.assertEqual(set(look), {'materials', 'lights', 'world'})
        self.assertFalse(set(look['materials']) - used)
        self.assertEqual({n for n, m in look['materials'].items() if m.get('transmission')},
                         {PANO_GLASS, BLUE_GLASS})
        for name in (PANO_GLASS, BLUE_GLASS):
            glass = look['materials'][name]
            self.assertIs(glass['thin_walled'], True)
            self.assertGreaterEqual(glass['transmission'], .95)
            self.assertGreater(glass['ior'], 1)
        for name, strength in [('Concealed amber LED', 6), ('Desk task light diffuser', 9),
                               ('Cool display accents', .8)]:
            patch = look['materials'][name]
            self.assertAlmostEqual(patch['emissive_strength'], strength)
            self.assertEqual(len(patch['emissive']), 3)
            self.assertTrue(all(0 < x <= 1 for x in patch['emissive']))

    def test_area_lights_and_fog_are_in_stage_space(self):
        doc = self.artifacts()
        look = self.look()
        lights = look['lights']
        names = {node['name'] for node in lights}
        self.assertEqual(len(lights), 17)
        self.assertEqual(len(names), 17)
        self.assertFalse(names.intersection(node['name'] for node in doc['nodes']))
        for node in lights:
            self.assertAlmostEqual(math.hypot(*node['rotation']), 1, places=6)
            self.assertEqual(node['light']['type'], 'area')
            self.assertGreater(node['light']['intensity'], 0)
        overcast = next(n for n in lights if n['name'].endswith('Soft overcast entering through the panorama'))
        for actual, expected in zip(overcast['translation'], (.65, 5.2, 4.6), strict=True):
            self.assertAlmostEqual(actual, expected, places=6)
        for actual, expected in zip(overcast['light']['size'], (6.1, 4.2), strict=True):
            self.assertAlmostEqual(actual, expected, places=6)
        x, y, z, w = overcast['rotation']
        direction = (-2 * (x*z + w*y), -2 * (y*z - w*x), 2 * (x*x + y*y) - 1)
        target_vector = (-.49, -5.6, -4.3)
        for actual, expected in zip(direction, (n / math.hypot(*target_vector) for n in target_vector), strict=True):
            self.assertAlmostEqual(actual, expected, places=6)
        self.assertLess(overcast['light']['intensity'], 430 / (math.pi * 6.1 * 4.2))
        fog = look['world']['fog']
        self.assertEqual(fog['min'], [-360, 13, -17])
        self.assertEqual(fog['max'], [360, 495, 85])
        self.assertGreater(fog['density'], 0)
        self.assertLessEqual(fog['density'], .014 * .8)
        self.assertEqual(len(look['world']['ambient']), 3)
        native_sun = doc['extensions']['KHR_lights_punctual']['lights']
        self.assertEqual([(n['name'], n['type']) for n in native_sun],
                         [('High overcast late-afternoon key', 'directional')])
        self.assertAlmostEqual(native_sun[0]['intensity'], 1.05, places=6)

    def test_wood_keeps_uv_without_any_baked_texture(self):
        doc = self.artifacts()
        wood = {n: m for n, m in self.look()['materials'].items() if 'wood' in m}
        self.assertEqual(len(wood), 12)
        for material in wood.values():
            # Stage multiplies the wood endpoints by base_color; avoid a second wood tint.
            self.assertEqual(material.get('base_color'), [1, 1, 1, 1])
            self.assertGreaterEqual(material['wood']['scale'], 10)
        self.assertFalse(doc.get('textures'))
        for mesh in doc['meshes']:
            for p in mesh['primitives']:
                if 'material' in p and doc['materials'][p['material']]['name'] in wood:
                    self.assertIn('TEXCOORD_0', p['attributes'], mesh['name'])

    def test_worktop_v_runs_along_the_local_x_grain(self):
        doc = self.artifacts()
        node = next(n for n in doc['nodes'] if n['name'] == 'Waterfall desk | solid walnut worktop')
        attrs = doc['meshes'][node['mesh']]['primitives'][0]['attributes']
        path = OUTPUT / 'beauty.glb'
        positions = float_rows(path, doc, attrs['POSITION'], 3)
        self.assertIn('TEXCOORD_0', attrs)
        uv = float_rows(path, doc, attrs['TEXCOORD_0'], 2)
        # glTF export mirrors Blender's V; the Stage wood bitmap's grain runs along V.
        top = [(x, 1 - v) for (x, y, z), (u, v) in zip(positions, uv, strict=True) if y > .05249]
        self.assertGreaterEqual(len(top), 4)
        x0, v0 = min(top)
        for x, v in top:
            self.assertAlmostEqual(v - v0, x - x0, places=5)
        self.assertGreater(max(v for x, v in top) - v0, 3.1)


if __name__ == '__main__':
    if len(sys.argv) > 1 and not sys.argv[1].startswith('-'):
        OUTPUT = Path(sys.argv.pop(1))
    unittest.main()
