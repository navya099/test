"""U-05-E synthetic alignment and serialized mesh regression."""
import csv, json, math, tempfile, unittest
from pathlib import Path
from utype.core import Alignment
from utype.composite import generate_composite
from utype.frame import from_block
from utype.validation import validate_mesh
from utype.generator import make_chunk


def synthetic(path, radius, grade, variable=False):
    x=y=z=0.; bearing=math.pi/2; expected=[]
    with path.open('w', encoding='utf-8', newline='') as f:
        w=csv.writer(f); w.writerow(['측점','X','Y','Z','Bearing','Radius','Cant','Pitch','height'])
        for sta in range(0,325,25):
            r=radius if not variable or sta<150 else -radius
            g=grade if not variable or sta<150 else -grade
            expected.append((sta,x,y,z)); w.writerow([sta,x,y,z,bearing,r,0,g,0])
            h=25/math.sqrt(1+g*g); turn=h/r if r else 0
            x+=h*math.cos(bearing+turn/2); y+=h*math.sin(bearing+turn/2); z+=h*g; bearing+=turn
    return expected


def config():
    c=json.loads(Path('configs/composite_optimized.json').read_text()); u,b=c['segments']; u.update(start_sta=0,end_sta=75); b.update(start_sta=75,end_sta=225); c['segments'].append(dict(type='utype',start_sta=225,end_sta=300,start_height=7,end_height=.5)); return c

class RegressionMatrix(unittest.TestCase):
    def run_case(self,r,g,offset,variable=False):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); expected=synthetic(p/'a.csv',r,g,variable); a=Alignment.load(p/'a.csv')
            for s,x,y,z in expected:
                q=a.at(s); self.assertEqual((q.x,q.y,q.z),(x,y,z))
            c=config(); c['center_offset']=offset; (p/'c.json').write_text(json.dumps(c)); out=p/'out'; rows=generate_composite(p/'a.csv',p/'c.json',out)
            self.assertEqual(len(rows),12); self.assertEqual(sum(t['triangles'] for t in rows),984)
            vertices=[]; faces=[]; keys={}; max_error=0
            for row in rows:
                ids=[]
                for line in (out/row['file']).read_text().splitlines():
                    fields=line.split(',')
                    if fields[0]=='AddVertex':
                        x,y,z=from_block(a,row['start_sta'],tuple(map(float,fields[1:]))); xyz=(x,z,y); key=tuple(round(t,5) for t in xyz)
                        if key not in keys: keys[key]=len(vertices); vertices.append(xyz)
                        idx=keys[key]; max_error=max(max_error,math.dist(vertices[idx],xyz)); ids.append(idx)
                    elif fields[0]=='AddFace': faces.append(tuple(ids[int(t)] for t in fields[1:]))
            self.assertGreater(validate_mesh(vertices,faces),0); self.assertLessEqual(max_error,1e-5)
            self.assertEqual(len({tuple(sorted(f)) for f in faces}),len(faces))
            report=json.loads((out/'junction_report.json').read_text()); self.assertEqual(len(report['joins']),2)
            self.assertLessEqual(json.loads((out/'placement_report.json').read_text())['max_reference_seam_m'],1e-5)
    def test_matrix(self):
        for r in (0,300,1000,3000,6000,-300,-1000,-3000,-6000):
            for g in (0,.01,-.01,.025,-.025,.035,-.035):
                for offset in (0,2.35,-2.35):
                    with self.subTest(radius=r,grade=g,offset=offset): self.run_case(r,g,offset)
    def test_variable(self):
        for r in (300,-300,3000,-3000):
            with self.subTest(radius=r): self.run_case(r,.035,2.35,True)
    def test_asymmetric_standalone(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.csv'; synthetic(p,300,-.025); a=Alignment.load(p); c=config(); c['wall_profile']=[dict(sta=0,left=1,right=3),dict(sta=25,left=2,right=4)]; v,f=make_chunk(a,a.stations(0,25,5),c); self.assertEqual(len(f),92)
            for base,lh,rh in ((0,1,3),(40,2,4)):
                z=[from_block(a,0,t)[2] for t in v[base:base+8]]; self.assertAlmostEqual(z[6]-z[5],lh); self.assertAlmostEqual(z[3]-z[4],rh)
