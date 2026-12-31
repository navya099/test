import unittest
from geometry.parser import parse_meshes
from pole_anchor_analyzer import analyze_mesh

class PoleAnchorTests(unittest.TestCase):
    def test_uniform(self):
        r,s=analyze_mesh(parse_meshes(b'CreateMeshBuilder\nCube,1,4,2\nTranslate,3,5,7'))
        self.assertEqual(r['shaft_axis_xz_candidate'],[3,7]); self.assertIsNone(r['transition_interval_y']); self.assertLessEqual(r['sample_spacing_m'],.05)
    def test_foundation(self):
        r,s=analyze_mesh(parse_meshes(b'CreateMeshBuilder\nCube,1,1,1\nTranslate,0,-1,0\nCreateMeshBuilder\nCube,.2,4,.2\nTranslate,0,4,0'))
        self.assertIsNotNone(r['transition_interval_y']); self.assertLessEqual(r['transition_interval_y'][0],0); self.assertGreaterEqual(r['transition_interval_y'][1],0)
        self.assertIsNone(r['ground_reference_y']); self.assertIsNone(r['foundation_top_y']); self.assertFalse(r['placement_ready'])
    def test_invalid_step(self):
        for v in (0,float('nan'),.5):
            with self.assertRaises(ValueError): analyze_mesh([],v)
    def test_empty(self):
        with self.assertRaises(ValueError): analyze_mesh([])
