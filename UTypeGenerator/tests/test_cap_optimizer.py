import json,tempfile,unittest
from pathlib import Path
from utype.composite import generate_composite
from utype.core import Alignment
from utype.frame import from_block
from utype.validation import validate_mesh

class CapTests(unittest.TestCase):
    def run_case(self, reverse=False, single=None):
        c=json.loads(Path('configs/composite_optimized.json').read_text())
        if reverse:
            u,b=c['segments']; b.update(start_sta=1800,end_sta=1950); u.update(start_sta=1950,end_sta=2100,start_height=7,end_height=.5); c['segments']=[b,u]
        if single is not None:
            c['segments']=[c['segments'][single]]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); (p/'cfg.json').write_text(json.dumps(c)); rows=generate_composite('samples/bve_alignment.txt',p/'cfg.json',p/'out')
            a=Alignment.load('samples/bve_alignment.txt'); vertices=[]; faces=[]; keys={}
            for row in rows:
                ids=[]
                for line in (p/'out'/row['file']).read_text().splitlines():
                    fields=line.split(',')
                    if fields[0]=='AddVertex':
                        xyz=from_block(a,row['start_sta'],tuple(map(float,fields[1:])))
                        xyz=(xyz[0],xyz[2],xyz[1]) # restore object-axis handedness
                        key=tuple(round(x,5) for x in xyz)
                        if key not in keys: keys[key]=len(vertices); vertices.append(xyz)
                        ids.append(keys[key])
                    elif fields[0]=='AddFace': faces.append(tuple(ids[int(x)] for x in fields[1:]))
            self.assertGreater(validate_mesh(vertices,faces),0)
            report=json.loads((p/'out/junction_report.json').read_text())
            self.assertFalse(report['internal_caps_retained'])
            return len(faces),report['triangles_removed']
    def test_forward_welded(self): self.assertEqual(self.run_case(),(980,148))
    def test_reverse_welded(self): self.assertEqual(self.run_case(True),(980,148))
    def test_u_only(self): self.assertEqual(self.run_case(single=0),(492,60))
    def test_box_only(self): self.assertEqual(self.run_case(single=1),(496,80))
