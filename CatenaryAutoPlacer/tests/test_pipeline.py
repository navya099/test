import tempfile, unittest
from pathlib import Path
from pipeline_runner import compare, normalize
class PipelineTests(unittest.TestCase):
    def test_comparisons(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=Path(d)/'a.json',Path(d)/'b.json';a.write_bytes(b'{\n"x":1\n}')
            self.assertEqual(compare(a,b),'MISSING')
            for data,status in [(b'{\n"x":1\n}','EXACT_MATCH'),(b'{\r\n"x":1\r\n}','NEWLINE_ONLY'),(b'{"x":1}','CONTENT_MATCH'),(b'{"x":2}','CONTENT_MISMATCH')]:
                b.write_bytes(data);self.assertEqual(compare(a,b),status)
    def test_normalize(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'a.json';p.write_bytes(b'{\r\n}');normalize(Path(d));self.assertEqual(p.read_bytes(),b'{\n}')
