"""Scene-graph adapter tests using a small typed SDNA pointer graph."""
from contextlib import nullcontext
import math
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from stage.scene import world_matrices


class Block:
    _address = 0

    def __init__(self, name=None, **fields):
        Block._address += 1
        self.addr_old = Block._address
        self.code = name[:2].encode() if name else b'DATA'
        self.fields = {tuple(k.encode() for k in key.split('__')): value for key, value in fields.items()}
        if name is not None:
            self.fields[b'id', b'name'] = name.encode()

    def get(self, field, default=None):
        return self.fields.get((field,) if isinstance(field, bytes) else field, default)

    def get_pointer(self, field, default=None):
        return self.get(field, default) or None


def linked(*items):
    for item, nxt in zip(items, items[1:]):
        item.fields[b'next',] = nxt
    return items[0] if items else None


def collection(*objects, flag=0, children=()):
    return Block(flag=flag, gobject__first=linked(*(Block(ob=node) for node in objects)),
                 children__first=linked(*(Block(collection=child) for child in children)))


def document(*objects, camera=None, master=None, view=None, **render):
    scene = Block('SCActive', camera=camera, master_collection=master or collection(*objects), **render)
    other = Block('SCOther', master_collection=collection(Block('OBOther scene', type=0)))
    index = {b'SC': [other, scene], b'GLOB': [Block(curscene=scene, cur_view_layer=view)]}
    return SimpleNamespace(header=SimpleNamespace(version=502, file_format_version=1), code_index=index)


def read(doc):
    from stage import blend_scene
    with (patch.object(blend_scene, 'open_blend', return_value=nullcontext(doc)),
          patch.object(blend_scene, 'read_look', return_value=({}, {}, {'ambient': [0.1, 0.2, 0.3]}))):
        return blend_scene.read_blend(Path('synthetic.blend'))


class BlendSceneTest(unittest.TestCase):
    def test_active_perspective_camera_uses_saved_scene_and_resolution(self):
        lens = Block('CALens', type=0, lens=50., sensor_fit=0, sensor_x=36., sensor_y=24., clipsta=.1, clipend=200.)
        camera = Block('OBHero', type=11, data=lens, loc=[2., 3., 4.], rot=[math.pi / 2, 0., 0.], runtime=0)
        scene = read(document(camera, camera=camera, r__xsch=1500, r__ysch=1000, r__size=50))
        self.assertEqual(scene['blend_report']['camera'], 'Hero')
        self.assertEqual((scene['blend_report']['width'], scene['blend_report']['height']), (750, 500))
        self.assertEqual(scene['blend_report']['version'], 502)
        self.assertEqual([n['name'] for n in scene['nodes']], ['Hero'])
        self.assertEqual(scene['tracks'], [])
        self.assertEqual(scene['world']['ambient'], [0.1, 0.2, 0.3])
        self.assertAlmostEqual(scene['nodes'][0]['camera']['yfov'], 2 * math.atan(24 / 100))
        mat = np.asarray(world_matrices(scene, 0)['Hero'])
        np.testing.assert_allclose(mat[:3, 3], [2, 3, 4])
        np.testing.assert_allclose(-mat[:3, 2], [0, 1, 0], atol=1e-8)

    def test_collection_membership_and_parent_inverse_preserve_world_pose(self):
        parent = Block('OBParent', type=0, loc=[10., 0., 0.], restrictflag=4)
        inv = [2, 0, 0, 0, 0, 3, 0, 0, 0, 0, 1, 0, -3, 1, 0, 1]
        child = Block('OBChild', type=0, parent=parent, parentinv=inv, loc=[2., 0., 0.],
                      dloc=[0., 1., 0.], rotmode=0,
                      quat=[math.cos(math.pi / 8), 0., 0., math.sin(math.pi / 8)])
        included = collection(child)
        excluded = collection(Block('OBExcluded', type=0))
        hidden = collection(Block('OBHidden', type=0), flag=8)
        root = collection(child, children=(included, excluded, hidden))
        view = Block(layer_collections__first=Block(collection=root, layer_collections__first=linked(
            Block(collection=included), Block(collection=excluded, flag=16), Block(collection=hidden))))
        scene = read(document(master=root, view=view))
        worlds = world_matrices(scene, 0)
        self.assertNotIn('Excluded', worlds)
        self.assertNotIn('Hidden', worlds)
        self.assertEqual(len([n for n in scene['nodes'] if n['name'] == 'Child']), 1)
        matrix = np.asarray(worlds['Child'])
        np.testing.assert_allclose(matrix[:3, 3], [11, 4, 0])
        np.testing.assert_allclose(matrix[:3, 0], [math.sqrt(2), 3 / math.sqrt(2), 0])

    def test_light_types_map_to_stage_radiometric_quantities(self):
        area = Block('LAArea', type=4, area_shape=1, area_size=2., area_sizey=1., energy_new=16., exposure=1.)
        spot = Block('LASpot', type=2, spotsize=math.pi / 2, spotblend=.3, energy_new=40.)
        point = Block('LAPoint', type=0, energy=20.)
        sun = Block('LASun', type=1, energy_new=3.)
        scene = read(document(*(Block('OB' + name, type=10, data=data)
                                for name, data in [('Area', area), ('Spot', spot), ('Point', point), ('Sun', sun)])))
        lights = {node['name']: node['light'] for node in scene['nodes']}
        self.assertEqual(lights['Area']['size'], [2., 1.])
        self.assertAlmostEqual(lights['Area']['intensity'], 16 / math.pi)
        self.assertEqual(lights['Spot']['type'], 'spot')
        self.assertAlmostEqual(lights['Spot']['outer'], math.pi / 4)
        self.assertAlmostEqual(lights['Spot']['intensity'], 10 / math.pi)
        self.assertAlmostEqual(lights['Point']['intensity'], 5 / math.pi)
        self.assertEqual(lights['Sun']['type'], 'directional')
        self.assertEqual(lights['Sun']['intensity'], 3.)

    def test_unevaluated_curve_modifier_and_animation_are_reported(self):
        curve = Block('OBCurve', type=2, modifiers__first=Block(), adt=Block())
        scene = read(document(curve))
        self.assertEqual(scene['tracks'], [])
        self.assertNotIn('mesh', scene['nodes'][0])
        counts = scene['blend_report']['counts']
        self.assertEqual(counts['curves'], 1)
        self.assertEqual(counts['modifiers'], 1)
        self.assertEqual(counts['animated_ids'], 1)


STUDY = Path(__file__).resolve().parents[2] / 'autumn-panoramic-study/Autumn-Panoramic-Study.blend'


@unittest.skipUnless(STUDY.is_file() and find_spec('blender_asset_tracer') and find_spec('zstandard'),
                     'external study fixture or native dependencies unavailable')
class BlendSceneIntegrationTest(unittest.TestCase):
    def test_imports_compressed_study_without_blender(self):
        from stage.blend_scene import read_blend

        scene = read_blend(STUDY)
        report = scene['blend_report']
        self.assertEqual(report['camera'], 'Camera 01 | reference composition')
        self.assertEqual((report['width'], report['height']), (1600, 896))
        self.assertEqual(report['version'], 502)
        self.assertEqual(scene['tracks'], [])
        nodes = {node['name']: node for node in scene['nodes']}
        self.assertIn('camera', nodes['Camera 02 | reverse desk detail'])
        self.assertEqual(nodes['Cove wash 00']['light']['type'], 'area')
        self.assertEqual(nodes['High overcast late-afternoon key']['light']['type'], 'directional')
        self.assertGreater(sum('mesh' in node for node in scene['nodes']), 800)
        self.assertEqual(report['counts']['curves'], 47)
        assigned = {primitive.get('material') for node in scene['nodes'] if 'mesh' in node
                    for primitive in node['mesh']['primitives']}
        self.assertIn('American walnut | longitudinal grain', assigned)
        self.assertNotIn('Layered valley atmosphere', assigned)
        self.assertIn('ambient', scene['world'])
        self.assertIn('fog', scene['world'])
