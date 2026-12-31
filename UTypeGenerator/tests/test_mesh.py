import unittest,json,tempfile
from pathlib import Path
from utype.core import Alignment
from utype.generator import make_chunk,generate
from utype.validation import validate_mesh,normal
ROOT=Path(__file__).parents[1]
class TestMesh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=Alignment.load(ROOT/'samples/bve_alignment.txt')
        cls.cfg=json.loads((ROOT/'configs/utype_example.json').read_text())
    def test_surface_directions(self):
        for sta in (1800,2000):
            v,f=make_chunk(self.a,self.a.stations(sta,sta+25,5),self.cfg)
            self.assertEqual((len(v),len(f)),(48,92))
            expected=[(1,-1),(0,1),(1,1),(0,-1),(1,1),(0,1),(1,1),(0,-1)]
            for j in range(5):
                for k,(axis,sign) in enumerate(expected):
                    for face in f[j*16+k*2:j*16+k*2+2]:
                        self.assertGreater(normal(*(v[i] for i in face))[axis]*sign,0)
            for face in f[-12:-6]: self.assertLess(normal(*(v[i] for i in face))[2],0)
            for face in f[-6:]: self.assertGreater(normal(*(v[i] for i in face))[2],0)
    def test_csv_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            rows=generate(ROOT/'samples/bve_alignment.txt',ROOT/'configs/utype_example.json',d)
            for row in rows:
                lines=[x.split(',') for x in (Path(d)/row['file']).read_text().splitlines()]
                v=[tuple(map(float,x[1:])) for x in lines if x[0]=='AddVertex']; f=[tuple(map(int,x[1:])) for x in lines if x[0]=='AddFace']
                self.assertEqual((len(v),len(f)),(48,92)); self.assertGreater(validate_mesh(v,f),0)
                self.assertEqual(lines[-1],['SetColor','170','170','170','255'])
                ev,ef=make_chunk(self.a,self.a.stations(row['start_sta'],row['end_sta'],5),self.cfg)
                self.assertEqual(f,ef)
                for a,b in zip(v,ev):
                    for x,y in zip(a,b): self.assertAlmostEqual(x,y,places=8)
    def test_invalid_mesh(self):
        v,f=make_chunk(self.a,[1800,1825],self.cfg)
        for bad in (f[:-1],f+[f[0]],[(0,0,1)]+f[1:], [f[0][::-1]]+f[1:]):
            with self.assertRaises(ValueError): validate_mesh(v,bad)
    def test_zero_height_explicit(self):
        cfg=dict(self.cfg,wall_profile=[{'sta':1800,'left':0,'right':1},{'sta':2100,'left':1,'right':1}])
        with self.assertRaisesRegex(ValueError,'positive wall'): make_chunk(self.a,[1800,1825],cfg)
