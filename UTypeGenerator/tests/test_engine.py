import unittest, math, tempfile, json
from pathlib import Path
from utype.core import Alignment,Point
from utype.generator import generate

class TestEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=Alignment.load(Path(__file__).parents[1]/'samples'/'bve_alignment.txt')
    def test_anchor_exact(self):
        for p in self.a.points:
            self.assertEqual(self.a.at(p.sta),p)
    def test_first_straight(self):
        p=self.a.at(12.5)
        self.assertAlmostEqual(p.x,0,places=7)
        self.assertAlmostEqual(p.y,12.499975,places=4)
        self.assertAlmostEqual(p.z,-.02499995,places=5)
    def test_curved(self):
        p=self.a.at(1912.5)
        self.assertTrue(math.isfinite(p.x+p.y+p.z+p.bearing))
        self.assertGreater(p.x,0)
    def test_generate(self):
        root=Path(__file__).parents[1]
        with tempfile.TemporaryDirectory() as d:
            m=generate(root/'samples'/'bve_alignment.txt',root/'configs'/'utype_example.json',d)
            self.assertEqual(len(m),12)
            self.assertTrue((Path(d)/m[0]['file']).exists())
            self.assertGreater(m[0]['triangles'],0)
    def test_outside(self):
        with self.assertRaises(ValueError): self.a.at(-1)

if __name__=='__main__': unittest.main()
