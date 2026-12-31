from pathlib import Path
import unittest, math, json
from utype.core import Alignment
from utype.generator import make_chunk
from utype.frame import from_block
from utype.placement import world
class FrameTests(unittest.TestCase):
    def test_world_preserved(self):
        a=Alignment.load('samples/bve_alignment.txt')
        cfg=json.loads(Path('configs/utype_example.json').read_text())
        for sta in (1800,1875,1950,2000,2400,4500):
            ss=a.stations(sta,sta+25,5)
            v,f=make_chunk(a,ss,cfg)
            old,g=make_chunk(a,ss,dict(cfg,openbve={'frame_mode':'legacy'}))
            self.assertEqual(f,g)
            for x,y in zip(v,old): self.assertLess(math.dist(from_block(a,sta,x),world(a.at(sta),y)),1e-8)
    def test_grade_double_application(self):
        a=Alignment.load('samples/bve_alignment.txt'); cfg=json.loads(Path('configs/utype_example.json').read_text())
        v,_=make_chunk(a,[1800,1825],cfg)
        old,_=make_chunk(a,[1800,1825],dict(cfg,openbve={'frame_mode':'legacy'}))
        self.assertAlmostEqual(from_block(a,1800,v[12])[2],a.at(1825).z-.7)
        self.assertGreater(abs(from_block(a,1800,old[12])[2]-(a.at(1825).z-.7)),.6)
