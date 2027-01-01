"""자선 분기: 본선이 옆 선로로 갈라졌다 돌아오는 구간 끼워넣기."""
import contextlib, io, math, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
from civil3d_bve import apply_detours, convert, load_alignment
from civil3d_bve.cli import main as cli
from test_layout import Draw, save

D = 5.64
def station(name, n, e, a, out=1):
    """본선 직선 위 점에서 갈라져 평행하게 가다가 돌아오는 역 도면의 본선. 역 밖은 짧다."""
    d = Draw(name, n, e, a, 50.0).line(60); return d.arc(-165*out, D).line(40).arc(200*out, D).line(500).arc(200*out, D).line(40).arc(-165*out, D).line(80)

class DetourTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.dir = Path(tmp.name); self.xml = self.dir/'main.xml'; self.out = self.dir/'merged.xml'
        m = Draw('본선', 500000, 200000, math.radians(40), 1000.0).line(500).mark().line(900).arc(600, 30).line(300).mark().line(900); self.main = m; save(self.xml, m.xml((30.0, 0.01)), Draw('딴것', 0, 0, 0).line(9).xml()); self.a = load_alignment(self.xml, '본선')
    def drawn(self, mark, gap=0.0, out=1):
        n, e, a = self.main.marks[mark]; p = self.dir/f'yard{mark}.xml'; save(p, station('본선', n-gap*math.sin(a), e+gap*math.cos(a), a, out).xml()); return p
    def same(self, m, s, t):
        for u, v in zip(self.a.plan(s), m.plan(t)): self.assertAlmostEqual(u, v, 6)
        self.assertAlmostEqual(self.a.elevation(s), m.elevation(t), 6); self.assertAlmostEqual(self.a.display_station(s), m.display_station(t), 6)

    def test_two_stations(self):
        s2 = self.a.end-900; ds = apply_detours(self.xml, [(self.drawn(1, out=-1), s2+10, s2+780), (self.drawn(0, 0.03), 1510, 2285)], self.out, name='본선'); m = load_alignment(self.out); self.assertEqual(m.kinks, [])
        x, y = ds; self.assertLess(x.start, y.start); self.assertLess(x.max_offset, -5); self.assertGreater(y.max_offset, 5); self.assertAlmostEqual(abs(x.gaps[0]), 0.03, 6); self.same(m, 1400, 1400)
        self.same(m, 2600, 2600+x.length_change); self.same(m, self.a.end-5, self.a.end-5+x.length_change+y.length_change)
        for p, q in zip(m.elements, m.elements[1:]): self.assertLess(math.dist(p[5], q[4]), 1e-6)
        self.assertLess(convert(self.out).final['end_xy_m'], 1e-3)

    def test_rejects(self):
        p = self.drawn(0)
        for d in ((p, 1700, 2285), (p, 1510, 1900), (p, 1505, 1520), (p, 10, 2285), (self.drawn(1), 1510, 2285)): self.assertRaises(ValueError, apply_detours, self.xml, [d], self.out, name='본선')
        self.assertRaises(ValueError, apply_detours, self.xml, [(p, 1510, 2285)], p, name='본선'); self.assertRaises(ValueError, apply_detours, self.xml, [(p, 1510, 2285)]*2, self.out, name='본선')

    def test_other_name(self):
        n, e, a = self.main.marks[0]; p = self.dir/'y.xml'; straight = Draw('1', n, e, a).line(800); save(p, straight.xml(), station('역본선', n, e, a).xml()); d, = apply_detours(self.xml, [(p, 1510, 2285)], self.out, name='본선'); self.assertEqual(d.name, '역본선')
        save(p, straight.xml(), station('a', n, e, a).xml(), station('b', n, e, a, -1).xml()); self.assertRaises(ValueError, apply_detours, self.xml, [(p, 1510, 2285)], self.out, name='본선')

    def test_exact_start_keeps_any_shape(self):
        """본선과 정확히 이어진 도면은 본선에 닿는 첫 요소가 원곡선-직선이 아니어도 그대로 쓴다. 어긋나 있으면 거부한다."""
        n, e, a = self.main.marks[0]
        for gap in (0.03, 0.0):
            d = Draw('본선', n-gap*math.sin(a), e+gap*math.cos(a), a, 50.0).line(60).arc(-400, 2).arc(-165, D-2).line(40).arc(200, D).line(500).arc(200, D).line(40).arc(-165, D).line(80); p = self.dir/'e.xml'; save(p, d.xml())
            if gap: self.assertRaises(ValueError, apply_detours, self.xml, [(p, 1510, 2285)], self.out, name='본선')
        x, = apply_detours(self.xml, [(p, 1510, 2285)], self.out, name='본선'); m = load_alignment(self.out); self.assertEqual(m.kinks, []); self.assertAlmostEqual(x.start, 1560, 3); self.same(m, 2600, 2600+x.length_change)

    def test_exact_line_runs_past_main_line(self):
        """본선은 이미 굽었는데 도면은 직선으로 더 가거나, 본선이 직선이 되기 전에 도면이 먼저 직선이 되는 경우."""
        m = self.main; R = 600; t = math.radians(30); k = 20.0; r = R-k/math.tan(t/2)     # 접선을 양쪽으로 k 씩 줄인 반경
        n, e, a = m.marks[0]
        q = self.dir/'s.xml'; d2 = Draw('본선', n, e, a, 50.0).line(900+k).arc(r, 10).arc(r, 10).arc(r, 10).line(k+100); save(q, d2.xml())
        x, = apply_detours(self.xml, [(q, 2300, 2400+R*t+50)], self.out, name='본선'); g = load_alignment(self.out); self.assertAlmostEqual(x.start, 2400, 6); self.assertAlmostEqual(x.end, 2400+R*t, 2); self.assertEqual(g.kinks, [])
        for u, v in zip(g.elements, g.elements[1:]): self.assertLess(math.dist(u[5], v[4]), 1e-5)
        self.same_near(g, 2395, 2395); self.same_near(g, 2800, 2800+x.length_change)

    def same_near(self, g, s, t):
        for u, v in zip(self.a.plan(s), g.plan(t)): self.assertAlmostEqual(u, v, 2)

    def test_cli(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            base = [str(self.xml), '-n', '본선', '--detour', str(self.drawn(0)), '1510', '2285']; self.assertEqual(cli([*base, '-o', str(self.dir/'o'/'평면선형')]), 0); self.assertEqual(cli(base), 1)
        self.assertTrue((self.dir/'o'/'본선.xml').exists())

if __name__ == '__main__': unittest.main()
