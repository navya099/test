import tempfile, unittest, json
from pathlib import Path
from geometry_catalog_builder import write_json

class JsonOutputTests(unittest.TestCase):
    def test_exact_utf8_lf(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'output.json'
            write_json(p, {'name':'전주','value':1})
            self.assertEqual(p.read_bytes(), '{\n  "name": "전주",\n  "value": 1\n}\n'.encode('utf-8'))
    def test_repeat_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'output.json'; data={'text':'a\r\nb','items':[1,False,None]}
            write_json(p,data); first=p.read_bytes(); write_json(p,data)
            self.assertEqual(first,p.read_bytes()); self.assertEqual(json.loads(first),data)
            self.assertNotIn(b'\r',first)
