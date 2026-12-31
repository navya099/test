import json,tempfile,unittest
from pathlib import Path
from collections import Counter
from utype.composite import generate_composite
from utype.generator import generate
from utype.box_generator import generate_box
from utype.materials import classify_faces

class MaterialTests(unittest.TestCase):
    def run_case(self, filename, fn):
        cfg=json.loads(Path('configs',filename).read_text())
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); c=p/'config.json'; cfg['material_report']=False; c.write_text(json.dumps(cfg))
            base=fn('samples/bve_alignment.txt',c,p/'base')
            cfg['material_report']=True; c.write_text(json.dumps(cfg))
            rows=fn('samples/bve_alignment.txt',c,p/'report')
            self.assertEqual(base,rows)
            for f in (p/'base').iterdir(): self.assertEqual(f.read_bytes(),(p/'report'/f.name).read_bytes())
            report=json.loads((p/'report/material_report.json').read_text()); counts=Counter()
            for row,obj in zip(rows,report['objects']):
                self.assertEqual(row['file'],obj['file']); self.assertEqual(row['triangles'],len(obj['face_materials']))
                self.assertEqual(Counter(obj['face_materials']),obj['counts']); counts.update(obj['counts'])
            self.assertEqual(counts,report['counts']); self.assertEqual(sum(counts.values()),sum(r['triangles'] for r in rows))
            return counts
    def test_utype(self):
        c=self.run_case('utype_double_track.json',generate); self.assertEqual(c['wall_left_top'],120); self.assertNotIn('roof_top',c)
    def test_box(self):
        c=self.run_case('box_mesh_example.json',generate_box); self.assertEqual(c['roof_underside'],120); self.assertEqual(c['roof_top'],120)
    def test_mixed_optimized(self):
        c=self.run_case('composite_bidirectional.json',generate_composite); self.assertEqual(c['roof_end_start'],4); self.assertEqual(c['roof_end_end'],4); self.assertEqual(c['structure_end_start'],6); self.assertEqual(c['structure_end_end'],6); self.assertEqual(sum(c.values()),984)
    def test_mixed_closed(self):
        c=self.run_case('composite_example.json',generate_composite); self.assertNotIn('roof_end_start',c); self.assertEqual(sum(c.values()),1128)
    def test_invalid(self):
        with self.assertRaises(ValueError): classify_faces('box',[(0,2,10)],2)
