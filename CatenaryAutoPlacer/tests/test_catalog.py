import unittest,tempfile,csv,json
from pathlib import Path
from catalog_builder import build,read
from catalog import load_catalog,select
from catalog.models import make_record,index_of
B=Path(__file__).resolve().parents[1]/'baseline'
class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.out=Path(self.tmp.name)
        self.report=build(B/'audit.csv',B/'path_matched.csv',B/'summary.json',self.out)
        self.data=load_catalog(self.out/'catalog.json')
    def test_counts(self):
        self.assertEqual(self.report['components'],{'pole':12,'beam':22,'bracket':72});self.assertEqual(self.report['excluded'],145)
    def test_ids(self):
        self.assertEqual({r['index'] for r in self.data['objects']},{index_of(r['index']) for r in read(B/'path_matched.csv')})
    def test_filters(self):
        self.assertEqual(len(select(self.data,component='pole',structure='토공')),12)
        self.assertEqual(len(select(self.data,component='beam',category3='트러스')),16)
        self.assertEqual(len(select(self.data,component='bracket',railway='CAKO250')),36)
    def test_lengths(self):
        lengths={r['nominal_length_m'] for r in select(self.data,component='beam')};self.assertIn(26.35,lengths);self.assertNotIn(9,lengths)
    def test_geometry(self):
        self.assertTrue(all(not r['geometry_verified'] and r['installation_anchors'] is None for r in self.data['objects']))
    def test_assembly(self):
        r=read(B/'path_matched.csv')[0];r['comment']='조립체';self.assertRaises(ValueError,make_record,r)
    def test_index(self):
        self.assertEqual(index_of('570.0'),570);self.assertRaises(ValueError,index_of,'1.5')
    def test_definition(self):
        r=read(B/'path_matched.csv')[0];r['definition']='.freeobj(999) test.csv';self.assertRaises(ValueError,make_record,r)
    def test_summary_mismatch(self):
        s=json.loads((B/'summary.json').read_text());s['status']['PATH_MATCH']=0;p=self.out/'bad.json';p.write_text(json.dumps(s));self.assertRaises(ValueError,build,B/'audit.csv',B/'path_matched.csv',p,self.out)
    def test_matched_mismatch(self):
        p=self.out/'bad.csv';p.write_text('status\nPATH_MATCH\n');self.assertRaises(ValueError,build,B/'audit.csv',p,B/'summary.json',self.out)
    def test_duplicate(self):
        d=self.data;d['objects'].append(d['objects'][0]);p=self.out/'bad.json';p.write_text(json.dumps(d));self.assertRaises(ValueError,load_catalog,p)
if __name__=='__main__':unittest.main()
