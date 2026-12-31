import json,tempfile,unittest
from pathlib import Path
from utype import uv
from utype.generator import generate
from utype.box_generator import generate_box
from utype.composite import generate_composite

class UVTests(unittest.TestCase):
    def run_case(self,filename,fn):
        cfg=json.loads(Path('configs',filename).read_text()); cfg.pop('uv',None)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); c=p/'c.json'; c.write_text(json.dumps(cfg)); rows=fn('samples/bve_alignment.txt',c,p/'base')
            cfg['uv']={'enabled':True}; c.write_text(json.dumps(cfg)); self.assertEqual(rows,fn('samples/bve_alignment.txt',c,p/'uv'))
            for f in (p/'base').iterdir(): self.assertEqual(f.read_bytes(),(p/'uv'/f.name).read_bytes())
            report=json.loads((p/'uv/uv_report.json').read_text()); self.assertEqual(report['face_count'],sum(r['triangles'] for r in rows))
            previous=None
            for row,obj in zip(rows,report['objects']):
                self.assertEqual(len(obj['faces']),row['triangles']); start={}; end={}
                for face in obj['faces']:
                    self.assertEqual(len(face['uv']),3)
                    if '_end_' in face['material']: continue
                    for u,v in face['uv']:
                        self.assertGreaterEqual(u,row['start_sta']/4-1e-8); self.assertLessEqual(u,row['end_sta']/4+1e-8)
                        for target,sta in ((start,row['start_sta']),(end,row['end_sta'])):
                            if abs(u-sta/4)<1e-8: target.setdefault(face['material'],set()).add(round(v,8))
                if previous:
                    for k in previous.keys() & start.keys():
                        # Outer wall at mixed joints has an extra roof-height corner.
                        if k.endswith('_outer') and row.get('type')!=previous_type: self.assertTrue(previous[k]<=start[k] or start[k]<=previous[k])
                        else: self.assertEqual(previous[k],start[k])
                previous=end; previous_type=row.get('type')
    def test_u(self): self.run_case('utype_double_track.json',generate)
    def test_box(self): self.run_case('box_mesh_example.json',generate_box)
    def test_composite(self): self.run_case('composite_uv.json',generate_composite)
    def test_invalid(self):
        for x in (0,-1,float('nan'),True,'4'):
            with self.assertRaises(ValueError): uv.settings({'uv':{'enabled':True,'repeat_length_m':x}})
