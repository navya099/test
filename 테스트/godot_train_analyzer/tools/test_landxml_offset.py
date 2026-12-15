"""Regression tests for GUI-03-A. Run beside landxml_offset.py."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from landxml import read_landxml
from landxml_gui import build_config
from landxml_offset import generate


class OffsetTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / 'center.xml'
        self.output = Path(folder.name) / 'dual.xml'
        self.source.write_text('''<LandXML version="1.2"><Units><Metric linearUnit="meter"/></Units>
<CoordinateSystem ogcWktCode="test"/><Alignments><Alignment name="center" staStart="100" length="100">
<CoordGeom><Line length="60"><Start>0 0</Start><End>60 0</End></Line>
<Line length="40"><Start>60 0</Start><End>100 0</End></Line></CoordGeom>
<Profile><ProfAlign><PVI>100 10</PVI><PVI>200 12</PVI></ProfAlign></Profile>
</Alignment></Alignments></LandXML>''', encoding='utf-8')

    def tracks(self):
        return read_landxml(self.output, allow_missing_profile=True)[1]

    def test_offsets_and_source_preserved(self):
        original = self.source.read_bytes()
        generate(self.source, self.output)
        up, down = self.tracks()
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(len(up.horizontal), 2)
        self.assertFalse(up.vertical or down.vertical)
        for a, b in zip(up.horizontal, down.horizontal):
            self.assertAlmostEqual(a.first[0], -2.2)
            self.assertAlmostEqual(b.first[0], 2.2)
            self.assertAlmostEqual(math.dist(a.last, b.last), 4.4)
        self.assertAlmostEqual(up.horizontal[-1].end, 100)

    def test_trim_and_custom_station_origins(self):
        generate(self.source, self.output, selector='center', trim=(120, 180), up_start=500, down_start=20)
        up, down = self.tracks()
        self.assertEqual((up.horizontal[0].start, up.horizontal[-1].end), (500, 560))
        self.assertEqual((down.horizontal[0].start, down.horizontal[-1].end), (20, 80))
        self.assertAlmostEqual(up.horizontal[0].first[1], 20)
        self.assertAlmostEqual(up.horizontal[-1].last[1], 80)

    def test_swap_side(self):
        generate(self.source, self.output, up_side='right', spacing=6)
        up, down = self.tracks()
        self.assertEqual(up.horizontal[0].first[0], 3)
        self.assertEqual(down.horizontal[0].first[0], -3)

    def test_invalid_spacing_and_trim(self):
        for kwargs in ({'spacing': 0}, {'spacing': float('nan')}, {'trim': (90, 120)}, {'trim': (150, 150)}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                generate(self.source, self.output, **kwargs)
        self.assertFalse(self.output.exists())

    def test_no_overwrite(self):
        self.output.write_text('keep')
        with self.assertRaises(ValueError):
            generate(self.source, self.output)
        self.assertEqual(self.output.read_text(), 'keep')

    def test_angular_join_rejected(self):
        self.source.write_text(self.source.read_text().replace('<End>100 0</End>', '<End>60 40</End>'))
        with self.assertRaisesRegex(ValueError, 'Angular'):
            generate(self.source, self.output)
        self.assertFalse(self.output.exists())

    def test_arc_rejected(self):
        text = self.source.read_text().replace('<Line length="40"><Start>60 0</Start><End>100 0</End></Line>',
            f'<Curve length="{math.pi*20}" crvType="arc" rot="cw" radius="40"><Start>60 0</Start><Center>60 40</Center><End>100 40</End></Curve>')
        text = text.replace('length="100"', f'length="{60+math.pi*20}"').replace('<PVI>200 12</PVI>', f'<PVI>{160+math.pi*20} 12</PVI>')
        self.source.write_text(text)
        with self.assertRaisesRegex(ValueError, 'straight spans only'):
            generate(self.source, self.output)
        self.assertFalse(self.output.exists())

    def test_gui01_recipe(self):
        generate(self.source, self.output)
        config = build_config({'path': self.source, 'index': 1}, [
            {'path': self.output, 'index': 1, 'id': 'up', 'name': '상선'},
            {'path': self.output, 'index': 2, 'id': 'down', 'name': '하선'}])
        self.assertEqual([entry['id'] for entry in config], ['up', 'down'])
        for entry in config:
            self.assertEqual(entry['edit']['profile']['reference']['path'], str(self.source))


if __name__ == '__main__':
    unittest.main(verbosity=2)
