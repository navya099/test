import unittest,json,tempfile,math
from pathlib import Path
from utype.core import Alignment
from utype.box_generator import make_chunk,generate_box
from utype.validation import normal,validate_mesh
from utype.frame import from_block
ROOT=Path(__file__).parents[1]; ALIGN=ROOT/'samples/bve_alignment.txt'; CFG=ROOT/'configs/box_mesh_example.json'
class BoxMeshTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=Alignment.load(ALIGN); cls.cfg=json.loads(CFG.read_text())
    def test_mesh_and_normals(self):
        for sta in (1800,1950,2000):
            v,f=make_chunk(self.a,self.a.stations(sta,sta+25,5),self.cfg)
            self.assertEqual((len(v),len(f)),(48,96)); self.assertGreater(validate_mesh(v,f),0)
            for k,(axis,sign) in enumerate(((1,-1),(0,1),(1,1),(0,-1))):
                for j in range(5):
                    for i in range(2):
                        self.assertGreater(normal(*(v[n] for n in f[j*16+k*4+i]))[axis]*sign,0)
                        self.assertLess(normal(*(v[n] for n in f[j*16+k*4+2+i]))[axis]*sign,0)
            for face in f[-16:-8]: self.assertLess(normal(*(v[n] for n in face))[2],0)
            for face in f[-8:]: self.assertGreater(normal(*(v[n] for n in face))[2],0)
    def test_open_hole_and_area(self):
        v,f=make_chunk(self.a,[1800,1825],self.cfg)
        area=sum(math.hypot(*normal(*(v[n] for n in t)))/2 for t in f[-16:-8])
        self.assertAlmostEqual(area,24.6,places=7)
    def test_world_reference(self):
        v,_=make_chunk(self.a,[2000,2025],self.cfg)
        p=self.a.at(2025); q=from_block(self.a,2000,v[12]); x=2.35-5
        self.assertLess(math.dist(q,(p.x+math.sin(p.bearing)*x,p.y-math.cos(p.bearing)*x,p.z-.7)),1e-8)
    def test_generation(self):
        with tempfile.TemporaryDirectory() as d:
            rows=generate_box(ALIGN,CFG,d); self.assertEqual(len(rows),12); self.assertEqual(sum(r['triangles'] for r in rows),1152)
            report=json.loads((Path(d)/'placement_report.json').read_text()); self.assertLess(report['max_reference_seam_m'],1e-6)
            self.assertIn('BOX\\box_0000.csv',(Path(d)/'route_structure.txt').read_text())
            for r in rows:
                lines=[l.split(',') for l in (Path(d)/r['file']).read_text().splitlines()]; v=[tuple(map(float,l[1:])) for l in lines if l[0]=='AddVertex']; f=[tuple(map(int,l[1:])) for l in lines if l[0]=='AddFace']; self.assertGreater(validate_mesh(v,f),0)
    def test_invalid_range_and_collision(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cfg.json'
            for changes in ({'start_sta':1801},{'end_sta':1800},{'openbve':{'freeobj_start_index':11000,'reserved_indices':[11001]}}):
                p.write_text(json.dumps(dict(self.cfg,**changes)))
                with self.assertRaises(ValueError): generate_box(ALIGN,p,d)
