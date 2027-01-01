"""가상 선형(직선-원곡선-직선)으로 코어와 명령줄을 확인한다."""
import contextlib, io, json, math, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from civil3d_bve import alignment_names, convert, load_alignment
from civil3d_bve.cli import main

def landxml(path, name='A', n=500000.0, e=200000.0, bearing=30.0, station=1000.0, lines=(500.0, 600.0), R=2000.0, arc=800.0, copies=1):
    """끝점 (n, e, 방위각°) 을 돌려준다."""
    a = math.radians(bearing); pt = lambda p: f'{p[0]:.12f} {p[1]:.12f}'; mv = lambda p, a, d: (p[0]+d*math.cos(a), p[1]+d*math.sin(a))
    p0 = (n, e); p1 = mv(p0, a, lines[0]); c = mv(p1, a+math.pi/2, R); b = a+arc/R; p2 = mv(c, b-math.pi/2, R); p3 = mv(p2, b, lines[1]); L = sum(lines)+arc
    geom = (f'<Line length="{lines[0]}"><Start>{pt(p0)}</Start><End>{pt(p1)}</End></Line>'
            f'<Curve rot="cw" length="{arc}" radius="{R}"><Start>{pt(p1)}</Start><Center>{pt(c)}</Center><End>{pt(p2)}</End></Curve>'
            f'<Line length="{lines[1]}"><Start>{pt(p2)}</Start><End>{pt(p3)}</End></Line>')
    one = lambda k: (f'<Alignment name="{name}{k or ""}" length="{L}" staStart="{station}"><CoordGeom>{geom}</CoordGeom><Profile><ProfAlign name="p">'
                     f'<PVI>{station} 50.</PVI><PVI>{station+L} {50+L*0.01}</PVI></ProfAlign></Profile></Alignment>')
    Path(path).write_text('<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2"><Alignments>'+''.join(one(k) for k in range(copies))+'</Alignments></LandXML>', encoding='utf-8')
    return p3[0], p3[1], math.degrees(b)

class ConvertTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.dir = Path(tmp.name); self.a = self.dir/'a.xml'; self.end = landxml(self.a)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): code = main([str(x) for x in args])
        return code, out.getvalue(), err.getvalue()

    def test_memory_only(self):
        r = convert(self.a)
        self.assertEqual(r.files, {}); self.assertEqual([p.name for p in self.dir.iterdir()], ['a.xml'])
        self.assertLess(r.final['straight_max_bearing_deg'], 1e-6); self.assertLess(r.final['max_xy_m'], 0.01); self.assertLess(r.final['max_z_m'], 1e-4)
        self.assertEqual(r.blocks[0].track_position, 1000.0)

    def test_turn(self):
        r = convert(self.a, use_turn=True); self.assertEqual(r.final['over_tolerance'], 0)

    def test_save(self):
        r = convert(self.a, self.dir/'out'/'평면선형')
        self.assertEqual({p.name for p in (self.dir/'out').iterdir()}, {'평면선형.txt', '평면선형.csv', '종단선형.txt', '시작좌표.txt'})
        self.assertEqual(Path(r.files['curve']).read_text(encoding='utf-8'), r.curve_text)
        with self.assertRaises(ValueError): r.save(self.dir/'out'/'종단선형')

    def test_join_any_order(self):
        b = self.dir/'b.xml'; landxml(b, 'B', *self.end, station=5000.0)
        r = convert([b, self.a]); self.assertLess(r.final['straight_max_bearing_deg'], 1e-6); self.assertAlmostEqual(r.alignment.end, 1000+2*1900, 6)
        self.assertAlmostEqual(r.alignment.display_station(r.alignment.end), 6900, 6); self.assertEqual(r.curve_text, convert(f'{self.a} | {b}').curve_text)
        landxml(b, 'B'); self.assertRaises(ValueError, convert, [self.a, b])

    def test_names(self):
        m = self.dir/'m.xml'; landxml(m, copies=2); self.assertEqual(alignment_names(m), ['A', 'A1'])
        self.assertRaises(ValueError, convert, m); self.assertEqual(load_alignment(m, 'A1').name, 'A1')

    def test_cli(self):
        code, out, err = self.cli(self.a, '--json', '-q', '-o', self.dir/'평면선형'); data = json.loads(out)
        self.assertEqual((code, err), (0, '')); self.assertLess(data['validation']['max_xy_m'], 0.01); self.assertTrue(Path(data['files']['pitch']).exists())
        self.assertEqual(self.cli(self.a, '--list')[:2], (0, 'A\n'))
        bad = self.dir/'bad.xml'; bad.write_text('x')
        for p in (bad, self.dir/'none.xml'): code, out, err = self.cli(p); self.assertEqual((code, out), (1, '')); self.assertIn('오류', err)

    def test_no_gui_dependency(self):
        code = "import sys; sys.modules['tkinter'] = None; import civil3d_bve, civil3d_bve.cli; assert 'civil3d_bve.gui' not in sys.modules"
        subprocess.run([sys.executable, '-c', code], cwd=ROOT, check=True)

if __name__ == '__main__': unittest.main()
