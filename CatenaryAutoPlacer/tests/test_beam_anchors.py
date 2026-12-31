import unittest
from geometry.parser import parse_meshes
from beam_anchor_analyzer import analyze_mesh

class BeamAnchorTests(unittest.TestCase):
    def test_uniform(self):
        r,s=analyze_mesh(parse_meshes(b'CreateMeshBuilder\nCube,4,.2,.2\nTranslate,4,7,0'))
        self.assertEqual(r['geometry_y_range'],[6.8,7.2]); self.assertIsNone(r['left_end_zone']); self.assertIsNone(r['support_span_m']); self.assertFalse(r['placement_ready']); self.assertEqual(len(s),161)
    def test_ends(self):
        r,_=analyze_mesh(parse_meshes(b'CreateMeshBuilder\nCube,4,.2,.2\nCreateMeshBuilder\nCube,.5,.4,.4\nTranslate,-3.5,0,0\nCreateMeshBuilder\nCube,.5,.4,.4\nTranslate,3.5,0,0'))
        self.assertIsNotNone(r['end_zone_center_spacing_m']); self.assertIsNone(r['left_connection_xyz']); self.assertIsNone(r['right_connection_xyz'])
    def test_assembly(self):
        r,_=analyze_mesh(parse_meshes(b'CreateMeshBuilder\nCube,4,5,.2'))
        self.assertTrue(r['possible_assembly']); self.assertIsNone(r['left_end_zone'])
    def test_invalid(self):
        with self.assertRaises(ValueError): analyze_mesh([],0)
        with self.assertRaises(ValueError): analyze_mesh([])
