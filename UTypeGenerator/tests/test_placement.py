import unittest, tempfile, json
from pathlib import Path
from utype.generator import generate
from utype.placement import settings
class PlacementTests(unittest.TestCase):
    def test_fragments(self):
        with tempfile.TemporaryDirectory() as d:
            rows=generate('samples/bve_alignment.txt','configs/utype_example.json',d)
            p=Path(d)
            self.assertEqual(len(rows),12)
            self.assertEqual(sum(r['triangles'] for r in rows),1104)
            self.assertIn(r'Structure.FreeObj(10000).Load UTYPE\utype_0000.csv',(p/'route_structure.txt').read_text())
            self.assertIn('1800.000000000, Track.FreeObj 0;10000;0;0;0;0;0',(p/'route_track.txt').read_text())
            self.assertLess(json.loads((p/'placement_report.json').read_text())['max_reference_seam_m'],1e-6)
    def test_collision(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'route.csv'; p.write_text('With Structure\n.FreeObj(10000) test.csv')
            with self.assertRaisesRegex(ValueError,'collision'):
                generate('samples/bve_alignment.txt','configs/utype_example.json',d,p)
    def test_invalid_settings(self):
        for o in [{'rail_index':1},{'object_directory':'../bad'},{'freeobj_start_index':-1}]:
            with self.assertRaises(ValueError): settings({'openbve':o})
