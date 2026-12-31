import unittest
from geometry.parser import parse_meshes
from beam_analyzer import measure, section

class BeamTests(unittest.TestCase):
    def setUp(self):
        self.meshes=parse_meshes(b'CreateMeshBuilder\nCube,4,1,2\nTranslate,3,5,7')
    def test_dimensions(self):
        b,_,_=measure(self.meshes); self.assertEqual(b['extent_xyz'],[8,2,4])
    def test_section(self):
        self.assertEqual(section(self.meshes,3)['envelope']['center_xyz'],[3,5,7])
    def test_ends(self):
        _,s,a=measure(self.meshes); self.assertEqual(len(s),9); self.assertEqual(a['negative_x_end_envelope_center_xyz'],[-1,5,7]); self.assertEqual(a['positive_x_end_envelope_center_xyz'],[7,5,7])
    def test_unverified(self):
        _,_,a=measure(self.meshes)
        for k in ('left_connection_xyz','right_connection_xyz','support_span_m'): self.assertIsNone(a[k])
    def test_outside(self):
        self.assertIsNone(section(self.meshes,100)['envelope'])
    def test_empty(self):
        with self.assertRaises(ValueError): measure([])
