import unittest
from geometry.parser import parse
class TransformTests(unittest.TestCase):
    def runmesh(self,s): return parse(('CreateMeshBuilder\n'+s).encode())
    def test_translate(self): self.assertEqual(self.runmesh('AddVertex,1,2,3\nTranslate,2,3,4')['bounds_min_xyz'],[3,5,7])
    def test_scope(self):
        s='AddVertex,0,0,0\nCreateMeshBuilder\nAddVertex,1,0,0\nTranslate,2,0,0'
        self.assertEqual(self.runmesh(s)['extent_xyz'],[3,0,0])
        self.assertEqual(self.runmesh(s+'\nTranslateAll,5,0,0')['bounds_min_xyz'],[5,0,0])
    def test_rotate(self):
        p=self.runmesh('AddVertex,1,0,0\nRotate,0,0,2,90')['bounds_min_xyz']; self.assertAlmostEqual(p[0],0); self.assertAlmostEqual(p[1],1)
    def test_order(self): self.assertEqual(self.runmesh('AddVertex,1,2,3\nTranslate,1,0,0\nScale,2,3,4\nMirror,1,0,0')['bounds_min_xyz'],[-4,6,12])
    def test_shear(self): self.assertEqual(self.runmesh('AddVertex,2,0,0\nShear,1,0,0,0,1,0,3')['bounds_min_xyz'],[2,6,0])
    def test_cube(self):
        r=self.runmesh('Cube,1,2,3'); self.assertEqual(r['extent_xyz'],[2,4,6]); self.assertEqual(r['face_count'],6)
    def test_cylinder(self):
        r=self.runmesh('Cylinder,4,2,1,6'); self.assertEqual(r['extent_xyz'],[4,6,4]); self.assertEqual(r['face_count'],6)
    def test_open_cylinder(self): self.assertEqual(self.runmesh('Cylinder,4,-2,1,6')['face_count'],5)
    def test_future_vertex(self): self.assertEqual(self.runmesh('AddVertex,0,0,0\nTranslateAll,5,0,0\nAddVertex,0,0,0')['extent_xyz'],[5,0,0])
    def test_invalid(self):
        for cmd in ['Rotate,0,0,0,90','Scale,nan,1,1','Cylinder,2,1,1,2','Mirror,2,0,0','Translate,1,2']:
            with self.subTest(cmd=cmd), self.assertRaises(ValueError): self.runmesh('AddVertex,0,0,0\n'+cmd)
