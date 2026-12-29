from collections import Counter
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


STUDY = Path(__file__).resolve().parents[2] / 'autumn-panoramic-study/Autumn-Panoramic-Study.blend'


@unittest.skipUnless(STUDY.is_file() and find_spec('blender_asset_tracer') and find_spec('zstandard'),
                     'external study fixture or native dependencies unavailable')
class BlendLookTests(unittest.TestCase):
    def test_study_extracts_authored_principled_material(self):
        from stage.blend_look import read_look
        from stage.blend_binary import open_blend

        with open_blend(STUDY) as blend:
            scene = next(block for block in blend.blocks if block.code == b'SC')
            mats, _, _ = read_look(blend, scene, STUDY, Counter())
        material = mats['American walnut | longitudinal grain']
        self.assertAlmostEqual(material['roughness'], .39)
        self.assertEqual(len(material['base_color']), 4)
        self.assertNotIn('MAAmerican walnut | longitudinal grain', mats)

    def test_study_approximates_glazing_without_making_it_opaque(self):
        mats, _, _, notes = self.read_study()
        glass = mats['Panorama | lightly reflective glazing']
        self.assertAlmostEqual(glass['transmission'], .977)
        self.assertTrue(glass['thin_walled'])
        self.assertEqual(notes['look: transparent mix approximated as thin glass'], 2)
        self.assertEqual(mats['Concealed amber LED']['emissive_strength'], 6)

    def test_study_recovers_environment_and_bounds(self):
        mats, textures, world, notes = self.read_study()
        self.assertAlmostEqual(world['ambient'][0], .381326 * .67, places=6)
        self.assertEqual(world['fog']['min'], [-360, 13, -17])
        self.assertEqual(world['fog']['max'], [360, 495, 85])
        self.assertAlmostEqual(world['fog']['density'], .003115, places=6)
        self.assertTrue(mats['Layered valley atmosphere']['volume_only'])
        self.assertEqual(textures, {})
        self.assertGreater(notes['look: object-space wood ramp averaged (no equivalent Stage UV)'], 0)

    @staticmethod
    def read_study():
        from stage.blend_look import read_look
        from stage.blend_binary import open_blend

        notes = Counter()
        with open_blend(STUDY) as blend:
            scene = next(block for block in blend.blocks if block.code == b'SC')
            mats, textures, world = read_look(blend, scene, STUDY, notes)
        return mats, textures, world, notes


class RelativeImageTests(unittest.TestCase):
    def test_image_identification_checks_encoded_data_not_just_magic(self):
        from io import BytesIO
        from PIL import Image
        from stage.blend_look import _mime

        for format, mime in [('PNG', 'image/png'), ('JPEG', 'image/jpeg')]:
            with self.subTest(format=format):
                stream = BytesIO()
                Image.new('RGB', (2, 2)).save(stream, format=format)
                self.assertEqual(_mime(stream.getvalue()), mime)
        self.assertIsNone(_mime(b'\x89PNG\r\n\x1a\n'))

    def test_relative_reader_refuses_symlink_and_escape(self):
        from stage.blend_look import _read_relative_image

        with TemporaryDirectory() as directory:
            base = Path(directory) / 'project'
            base.mkdir()
            asset = base / 'sample.png'
            asset.write_bytes(b'local bytes')
            external = base.parent / 'outside.png'
            external.write_bytes(b'outside bytes')
            (base / 'outside.png').symlink_to(external)
            (base / 'alias.png').symlink_to(asset)
            self.assertEqual(_read_relative_image(base, '//sample.png', 20), b'local bytes')
            for name in ('../outside.png', str(external), '//outside.png', '//alias.png', 'C:outside.png'):
                with self.subTest(name=name):
                    self.assertIsNone(_read_relative_image(base, name, 20))
            self.assertIsNone(_read_relative_image(base, 'sample.png', 5))
