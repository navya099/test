import unittest
from geometry.parser import parse_meshes
from bracket_analyzer import measure

class BracketTests(unittest.TestCase):
    def mesh(self, x=3):
        return parse_meshes(f'CreateMeshBuilder\nCube,2,1,1\nTranslate,{x},5,0'.encode())
    def test_dimensions(self):
        b,_,_,_=measure(self.mesh()); self.assertEqual(b['extent_xyz'],[4,2,2])
    def test_positive(self):
        *_,r=measure(self.mesh()); self.assertEqual((r['reach_negative'],r['reach_positive'],r['envelope_bias']),(0,5,'POSITIVE_X'))
    def test_negative(self):
        *_,r=measure(self.mesh(-3)); self.assertEqual((r['reach_negative'],r['reach_positive'],r['envelope_bias']),(5,0,'NEGATIVE_X'))
    def test_balanced(self):
        *_,r=measure(self.mesh(0)); self.assertEqual(r['envelope_bias'],'BALANCED')
    def test_sections(self):
        _,s,a,_=measure(self.mesh()); self.assertEqual([len(s[k]) for k in ('x','y')],[9,9]); self.assertEqual(a['negative_x_end_envelope_center_xyz'],[1,5,0])
    def test_unverified(self):
        _,_,a,_=measure(self.mesh()); self.assertFalse(a['anchors_verified']); self.assertTrue(all(a[k] is None for k in ('mount_anchor','contact_wire_anchor','messenger_wire_anchor','installation_rotation')))
    def test_empty(self):
        with self.assertRaises(ValueError): measure([])
