import unittest
from geometry.parser import parse_meshes
from pole_analyzer import measure,section

class PoleTests(unittest.TestCase):
    def setUp(self):
        self.meshes=parse_meshes(b'CreateMeshBuilder\nCube,1,4,2\nTranslate,3,5,7')
    def test_dimensions(self):
        b,_,_=measure(self.meshes);self.assertEqual(b['extent_xyz'],[2,8,4])
    def test_section(self):
        self.assertEqual(section(self.meshes,5)['envelope']['center_xyz'],[3,5,7])
    def test_bottom(self):
        _,s,a=measure(self.meshes);self.assertEqual(len(s),9);self.assertEqual(a['bottom_envelope_center_xyz'],[3,1,7])
    def test_unverified(self):
        _,_,a=measure(self.meshes);self.assertIsNone(a['installation_anchor_xyz']);self.assertIsNone(a['beam_connection_xyz'])
    def test_outside(self):
        self.assertIsNone(section(self.meshes,100)['envelope'])
    def test_empty(self):
        with self.assertRaises(ValueError): measure([])
