import unittest, tempfile, json, zipfile
from pathlib import Path
from review_catalog import build, digest
class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name)
        self.data=b'CreateMeshBuilder\nAddVertex,0,0,0\nAddVertex,1,0,0\nAddVertex,0,1,0\nAddFace,0,1,2\n'
        self.row={'index':1,'component':'pole','catalog':{'candidates':'a.csv','definition':'.freeobj(1) a.csv','filename':'a','railway':'r','structure':'s'},'parsed_geometry':{'sha256':digest(self.data)},'measurement':{'bounds':{}},'review_flags':[],'placement_ready':False}
        self.cat=self.root/'cat.json'; self.cat.write_text(json.dumps({'schema_version':1,'objects':[self.row]})); self.zip=self.root/'a.zip'; self.out=self.root/'out'
    def archive(self,data):
        with zipfile.ZipFile(self.zip,'w') as z:z.writestr('a.csv',data)
    def test_pending(self):
        self.archive(self.data); self.assertEqual(build(self.cat,self.zip,self.out)['pending'],1); r=json.loads((self.out/'review.json').read_text())['objects'][0]; self.assertFalse(r['placement_ready']); self.assertEqual(r['anchors'],{}); self.assertTrue((self.out/'views/1.svg').exists())
    def test_changed(self):
        self.archive(self.data+b'\n'); self.assertRaisesRegex(ValueError,'Object changed',build,self.cat,self.zip,self.out)
    def test_no_overwrite(self):
        self.archive(self.data); self.out.mkdir(); self.assertRaises(FileExistsError,build,self.cat,self.zip,self.out)
    def test_missing(self):
        with zipfile.ZipFile(self.zip,'w'):pass
        self.assertRaisesRegex(ValueError,'missing/ambiguous',build,self.cat,self.zip,self.out)
