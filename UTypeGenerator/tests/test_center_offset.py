import json, math, tempfile, unittest
from pathlib import Path
from utype.core import Alignment
from utype.generator import make_chunk, generate
from utype.frame import from_block
from utype.validation import validate_mesh

class CenterOffsetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=Alignment.load('samples/bve_alignment.txt')
        cls.cfg=json.loads(Path('configs/utype_example.json').read_text())

    def test_zero_compatibility(self):
        self.assertEqual(make_chunk(self.a,[1800,1825],self.cfg),make_chunk(self.a,[1800,1825],dict(self.cfg,center_offset=0)))

    def test_signed_offsets_world(self):
        for sta in (1800,1875,1950,2000):
            ss=self.a.stations(sta,sta+25,5)
            base,f=make_chunk(self.a,ss,self.cfg)
            for shift in (2.35,-2.35):
                v,g=make_chunk(self.a,ss,dict(self.cfg,center_offset=shift))
                self.assertEqual(f,g)
                validate_mesh(v,g)
                for j,s in enumerate(ss):
                    p=self.a.at(s)
                    for k in range(8):
                        x=from_block(self.a,sta,v[j*8+k]); y=from_block(self.a,sta,base[j*8+k])
                        expected=(y[0]+shift*math.sin(p.bearing),y[1]-shift*math.cos(p.bearing),y[2])
                        self.assertLess(math.dist(x,expected),1e-8)
                    l=from_block(self.a,sta,v[j*8+5]); r=from_block(self.a,sta,v[j*8+4])
                    self.assertAlmostEqual(math.dist(l,r),10)
                    self.assertAlmostEqual(l[2],p.z-.7)

    def test_invalid_offset(self):
        for value in (True,None,'2.35',float('nan'),float('inf')):
            with self.assertRaises(ValueError): make_chunk(self.a,[1800,1825],dict(self.cfg,center_offset=value))

    def test_double_track_generation(self):
        with tempfile.TemporaryDirectory() as d:
            rows=generate('samples/bve_alignment.txt','configs/utype_double_track.json',d)
            self.assertEqual(len(rows),12)
            self.assertEqual(sum(r['triangles'] for r in rows),1104)
