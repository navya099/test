import unittest,json,math
from pathlib import Path
from utype.box_section import make_box_section

class TestBoxSection(unittest.TestCase):
    def setUp(self):
        self.cfg=json.loads((Path(__file__).parents[1]/'configs/box_example.json').read_text())
    def test_dimensions(self):
        s=make_box_section(self.cfg)
        self.assertAlmostEqual(s.inner[1][0]-s.inner[0][0],10)
        self.assertAlmostEqual(s.inner[2][1]-s.inner[1][1],7)
        self.assertAlmostEqual(s.outer[1][0]-s.outer[0][0],11)
        self.assertAlmostEqual(s.outer[2][1]-s.outer[1][1],8.6)
        self.assertAlmostEqual(s.concrete_area,24.6)
    def test_track_reference(self):
        s=make_box_section(self.cfg)
        self.assertAlmostEqual(s.inner[0][1],-.7)
        self.assertAlmostEqual(s.outer[0][1],-1.5)
        self.assertAlmostEqual(s.inner[2][1],6.3)
        self.assertAlmostEqual(s.outer[2][1],7.1)
    def test_offsets(self):
        for c in (-2.35,0,2.35):
            s=make_box_section(dict(self.cfg,center_offset=c))
            self.assertAlmostEqual((s.inner[0][0]+s.inner[1][0])/2,c)
            self.assertAlmostEqual(s.concrete_area,24.6)
    def test_invalid(self):
        for k in ('inner_width','inner_height','wall_thickness','slab_thickness','roof_thickness'):
            for v in (0,-1,math.nan,math.inf,True):
                with self.subTest(k=k,v=v),self.assertRaises(ValueError): make_box_section(dict(self.cfg,**{k:v}))
        for v in (-1,math.nan,True):
            with self.assertRaises(ValueError): make_box_section(dict(self.cfg,track_offset=v))
    def test_utype_interface(self):
        s=make_box_section(self.cfg)
        # U-type wall tops must reach roof underside, not roof top.
        self.assertAlmostEqual(s.inner[2][1]-s.inner[0][1],7)
        self.assertAlmostEqual(s.inner[0][0],-2.65)
        self.assertAlmostEqual(s.inner[1][0],7.35)
