import unittest,json,tempfile
from pathlib import Path
from geometry_catalog_builder import keyed,require
from catalog.geometry_loader import GeometryCatalog
ROOT=Path(__file__).resolve().parents[1]
class IntegrationTests(unittest.TestCase):
    def setUp(self): self.cat=GeometryCatalog(ROOT/'integrated_results/geometry_catalog.json')
    def test_counts(self): self.assertEqual([len(self.cat.select(c)) for c in ('pole','beam','bracket')],[12,22,72])
    def test_duplicate(self):
        with self.assertRaises(ValueError): keyed([{'index':1},{'index':1}])
    def test_invalid_index(self):
        with self.assertRaises(ValueError): keyed([{'index':True}])
    def test_ready(self): self.assertEqual(self.cat.select(placement_ready=True),[])
    def test_review(self): self.assertEqual({r['index'] for r in self.cat.select() if r['review_flags']},{1130,1131,1132,1133,1145,1372,1377,1379,1380})
    def test_exact_filter(self): self.assertEqual(len(self.cat.select('bracket','CAKO250')),36)
    def test_original(self):
        for o in json.loads((ROOT/'results/catalog.json').read_text(encoding='utf-8'))['objects']: self.assertEqual(self.cat.get(o['index'])['catalog'],o)
    def test_reject_approval(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x.json'; p.write_text(json.dumps({'schema_version':1,'objects':[{'index':1,'placement_ready':True}]}))
            with self.assertRaises(ValueError): GeometryCatalog(p)
