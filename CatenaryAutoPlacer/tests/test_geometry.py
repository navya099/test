import unittest
from geometry.parser import parse

class GeometryTests(unittest.TestCase):
    def test_bounds(self):
        r=parse(b'CreateMeshBuilder,\nAddVertex,-2,0,1,\nAddVertex,3,4,0\nAddVertex,0,1,-1\nAddFace,0,1,2,')
        self.assertEqual(r['extent_xyz'],[5,4,2]); self.assertEqual(r['face_count'],1)
    def test_mesh_scope(self):
        with self.assertRaises(ValueError): parse(b'CreateMeshBuilder\nAddVertex,0,0,0\nCreateMeshBuilder\nAddFace,0,0,0')
    def test_unsupported_transform(self):
        with self.assertRaisesRegex(ValueError,'Unsupported command'): parse(b'CreateMeshBuilder\nAddVertex,0,0,0\nUnknownTransform,1,2,3')
    def test_nonfinite(self):
        with self.assertRaises(ValueError): parse(b'CreateMeshBuilder\nAddVertex,nan,0,0')
    def test_encoding(self):
        self.assertEqual(parse('CreateMeshBuilder\nAddVertex,0,0,0 ; 한글'.encode('cp949'))['vertex_count'],1)
    def test_empty(self):
        with self.assertRaises(ValueError): parse(b'CreateMeshBuilder')
