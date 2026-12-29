import pathlib
import tempfile
import unittest

from stage.glb import read_glb, write_glb


class TwoSidedTests(unittest.TestCase):
    def test_gltf_two_sided_material_survives_exchange(self):
        scene = {'nodes':[], 'tracks':[], 'fps':24,'duration':1, 'textures':{},
                 'materials':{'leaf':{'base_color':[.2,.4,.1,1], 'metallic':0,'roughness':.6,'double_sided':True}}}
        with tempfile.TemporaryDirectory() as directory:
            path=pathlib.Path(directory)/'sample.glb'
            write_glb(scene,path)
            self.assertTrue(read_glb(path)['materials']['leaf'].get('double_sided',False))

    def test_two_sided_opaque_material_has_rear_reflection(self):
        import mitsuba as mi
        from stage.beauty_materials import material_spec
        mi.set_variant('scalar_rgb')
        spec,_=material_spec({'base_color':[.2,.4,.1,1], 'double_sided':True},{},pathlib.Path('.'))
        bsdf=mi.load_dict(spec)
        interaction=mi.SurfaceInteraction3f()
        interaction.wi=mi.Vector3f(0,0,-1)
        lighting=bsdf.eval(mi.BSDFContext(),interaction,mi.Vector3f(0,0,-1))
        self.assertGreater(float(lighting[1]),.01)
