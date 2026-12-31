import json, tempfile, unittest
from pathlib import Path
from utype.composite import generate_composite

class CompositeTests(unittest.TestCase):
    def run_case(self, change=lambda c:None):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); c=json.loads(Path('configs/composite_example.json').read_text()); change(c)
            (p/'config.json').write_text(json.dumps(c))
            rows=generate_composite('samples/bve_alignment.txt',p/'config.json',p/'out')
            return rows,json.loads((p/'out/junction_report.json').read_text()),(p/'out/route_track.txt').read_text()
    def test_forward(self):
        rows,r,track=self.run_case(); self.assertEqual(len(rows),12); self.assertEqual(sum(x['triangles'] for x in rows),1128); self.assertLess(r['joins'][0]['max_error_m'],1e-6); self.assertIn('12011',track)
    def test_reverse(self):
        def change(c):
            u,b=c['segments']; b.update(start_sta=1800,end_sta=1950); u.update(start_sta=1950,end_sta=2100,start_height=7,end_height=.5); c['segments']=[b,u]
        rows,r,_=self.run_case(change); self.assertEqual(r['joins'][0]['from_type'],'box'); self.assertLess(r['joins'][0]['max_error_m'],1e-6)
    def test_adjustment(self):
        _,r,_=self.run_case(lambda c:c['segments'][0].update(end_height=6)); self.assertEqual(r['height_adjustments'][0]['applied'],7)
    def test_gap_overlap(self):
        for s in (1925,1975):
            with self.assertRaises(ValueError): self.run_case(lambda c:c['segments'][1].update(start_sta=s))
    def test_collision(self):
        with self.assertRaises(ValueError): self.run_case(lambda c:c.update(openbve={'reserved_indices':[12005]}))
    def test_unaligned(self):
        with self.assertRaises(ValueError): self.run_case(lambda c:c['segments'][0].update(start_sta=1801))
