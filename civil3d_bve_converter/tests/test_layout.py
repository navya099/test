"""가상 역 배선: 분기, 사다리, 역방향, 막힌 선로, 종단 없음."""
import contextlib, io, json, math, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from civil3d_bve import convert, convert_layout
from civil3d_bve.cli import main as cli

class Draw:
    """(북, 동, 방위각) 에서 직선/원호/꺾임을 이어 그리는 LandXML 선형. 반경 + 는 우곡선."""
    def __init__(self, name, n, e, a, station=0.0): self.name, self.p, self.a, self.station, self.out, self.L, self.start = name, (n, e), a, station, [], 0.0, (n, e, a); self.marks = []
    def mark(self): self.marks.append((*self.p, self.a)); return self
    def turn(self, deg): self.a += math.radians(deg); return self
    def line(self, L):
        q = (self.p[0]+L*math.cos(self.a), self.p[1]+L*math.sin(self.a)); self.out.append(f'<Line length="{L:.12f}"><Start>{self.pt(self.p)}</Start><End>{self.pt(q)}</End></Line>'); self.p = q; self.L += L; return self
    def arc(self, R, deg):
        t = math.radians(deg); r = abs(R); sg = 1 if R > 0 else -1; h = self.a+sg*math.pi/2; c = (self.p[0]+r*math.cos(h), self.p[1]+r*math.sin(h)); self.a += sg*t; h = self.a-sg*math.pi/2
        q = (c[0]+r*math.cos(h), c[1]+r*math.sin(h)); self.out.append(f'<Curve rot="{"cw" if sg > 0 else "ccw"}" length="{r*t:.12f}" radius="{r}"><Start>{self.pt(self.p)}</Start><Center>{self.pt(c)}</Center><End>{self.pt(q)}</End></Curve>'); self.p = q; self.L += r*t; return self
    pt = staticmethod(lambda p: f'{p[0]:.12f} {p[1]:.12f}')
    def xml(self, grade=None):
        prof = '' if grade is None else f'<Profile><ProfAlign name="p"><PVI>{self.station} {grade[0]}</PVI><PVI>{self.station+self.L} {grade[0]+grade[1]*self.L}</PVI></ProfAlign></Profile>'
        return f'<Alignment name="{self.name}" length="{self.L}" staStart="{self.station}"><CoordGeom>{"".join(self.out)}</CoordGeom>{prof}</Alignment>'

def save(path, *xml): Path(path).write_text('<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2"><Alignments>'+''.join(xml)+'</Alignments></LandXML>', encoding='utf-8')

ANGLE = 7+9/60+10/3600      # F8
def branch(name, at, side=1, spacing=4.0, parallel=300.0, R=200.0):
    """본선 위 점에서 F8 각도로 꺾여 나가 spacing 만큼 떨어진 평행선으로 가는 선형."""
    d = Draw(name, *at); t = R*math.tan(math.radians(ANGLE)/2); diag = spacing/math.sin(math.radians(ANGLE)); return d.turn(side*ANGLE).line(diag-t).arc(-side*R, ANGLE).line(parallel)

class LayoutTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.dir = Path(tmp.name); self.xml = self.dir/'main.xml'; self.yard = self.dir/'yard.xml'
        m = self.main = Draw('본선', 500000, 200000, math.radians(40), 1000.0); m.line(507.0).mark().line(700).mark().arc(600, 40).line(800); self.grade = (30.0, 0.01); save(self.xml, m.xml(self.grade)); self.r = convert(self.xml)
    def rows(self, layout, rail): return [l.split(',', 1) for l in layout.text.splitlines() if l.split(',', 1)[1].startswith((f'.rail {rail};', f'.railend {rail};'))]

    def test_branch_returns_to_main(self):
        t = 200*math.tan(math.radians(ANGLE)/2); d = branch('부본선', self.main.marks[0]).arc(-200, ANGLE).line(4/math.sin(math.radians(ANGLE))-t)
        save(self.yard, self.main.xml(self.grade), d.xml()); l = convert_layout(self.r, self.yard, first_rail=11); s = l.sidings[0]
        self.assertEqual(len(l.sidings), 1); self.assertEqual(s.rail, 11); self.assertLess(s.final['max_xy_m'], 1e-4); self.assertIsNone(s.final['max_z_m'])
        rows = self.rows(l, 11); self.assertEqual(rows[0], ['1500', '.rail 11;0;0;0;']); self.assertTrue(rows[-1][1].startswith('.railend 11;0;0;'))     # 분기점 1507 은 1500 블록에서 시작
        self.assertAlmostEqual(next(p.x for p in s.points if p.track_position == 1700), 4.0, 3); self.assertTrue(any('종단이 없어' in w for w in l.warnings))

    def test_ladder_attaches_to_siding(self):
        a = branch('1번', self.main.marks[0], side=-1); i = Draw('x', *self.main.marks[0]).turn(-ANGLE).line(20); b = Draw('2번', *i.p, i.a).line(44.0).arc(200, ANGLE).line(200)
        save(self.yard, a.xml((35.1, 0.01)), b.xml((35.3, 0.01))); l = convert_layout(self.r, self.yard, rails={'2번': 5}); one, two = l.sidings
        self.assertEqual((one.rail, two.rail), (1, 5)); self.assertEqual(two.points[0].track_position, 1525.0); q = next(p for p in one.points if p.track_position == 1525.0)
        self.assertAlmostEqual(two.points[0].x, q.x, 9); self.assertLess(max(one.final['max_xy_m'], two.final['max_xy_m'], two.final['max_z_m']), 1e-3)

    def test_reversed_and_curved(self):
        """본선 곡선과 나란한 선로를 반대 방향으로 그린 것."""
        n, e, a = self.main.marks[1]; off = Draw('x', n-4.5*math.sin(a), e+4.5*math.cos(a), a).line(0.0).arc(600-4.5, 40).line(100)
        d = Draw('반대', *off.p, off.a+math.pi).line(100).arc(-(600-4.5), 40).line(50); save(self.yard, d.xml((50.0, -0.01))); s = convert_layout(self.r, self.yard).sidings[0]
        self.assertLess(s.final['max_xy_m'], 1e-4); self.assertLess(s.final['max_z_m'], 1e-4)
        for p in s.points[1:-1]: self.assertAlmostEqual(p.x, 4.5, 1)
        self.assertTrue(all(q.track_position-p.track_position == 25 for p, q in zip(s.points, s.points[1:])))

    def test_short_dead_end_within_block(self):
        n, e, a = self.main.marks[0]; d = Draw('막힘', n-5*math.sin(a), e+5*math.cos(a), a).line(6); save(self.yard, d.xml()); s = convert_layout(self.r, self.yard).sidings[0]
        self.assertEqual([p.track_position for p in s.points], [1500.0, 1525.0]); self.assertAlmostEqual(s.points[1].x, 5, 3)

    def test_trims_overlap_with_main(self):
        """본선에서 0.3 m 어긋난 선로가 합류한 뒤 나란히 가면 합류점에서 끝난다. 정확히 겹치면 그대로 둔다."""
        t = 200*math.tan(math.radians(ANGLE)/2); n, e, a = self.main.marks[0]
        for off in (0.3, 0.0):
            d = Draw('a', n-(4+off)*math.sin(a), e+(4+off)*math.cos(a), a).line(100).arc(-200, ANGLE).line(4/math.sin(math.radians(ANGLE))-2*t).arc(200, ANGLE).line(160); save(self.yard, d.xml()); s = convert_layout(self.r, self.yard).sidings[0]
            self.assertAlmostEqual(s.points[0].x, 4+off, 3); self.assertEqual(s.points[-1].x, 0); self.assertEqual(s.points[-1].track_position, 1675 if off else 1825)

    def test_ends_meeting_on_through_track(self):
        """본선에서 온 선로와 본선으로 가는 선로가 옆 선로 위에서 만나면, 둘 다 옆 선로에 붙는다."""
        n, e, a = self.main.marks[0]; h = math.radians(ANGLE); L = 4.5/math.sin(h); up = Draw('가', n, e, a+h).line(L); down = Draw('나', *up.p, a-h).line(L)
        side = Draw('옆', n-4.5*math.sin(a), e+4.5*math.cos(a), a).line(400); save(self.yard, up.xml(), down.xml(), side.xml()); u, d, t = convert_layout(self.r, self.yard).sidings
        x = {p.track_position: p.x for p in t.points}
        for p in (u.points[-1], d.points[0]): self.assertAlmostEqual(p.x, x[p.track_position], 6); self.assertAlmostEqual(p.x, 4.5, 2)

    def test_errors(self):
        d = Draw('먼곳', 510000, 200000, 0).line(50); save(self.yard, d.xml()); self.assertRaises(ValueError, convert_layout, self.r, self.yard)
        self.assertRaises(ValueError, convert_layout, self.r, self.xml); save(self.yard, branch('a', self.main.marks[0]).xml())
        self.assertRaises(ValueError, convert_layout, self.r, self.yard, rails={'b': 2}); self.assertRaises(ValueError, convert_layout, self.r, self.yard, first_rail=0)
        r = convert(self.xml, self.dir/'배선'); self.assertRaises(ValueError, convert_layout, r, self.yard, self.dir/'배선.txt')

    def test_cli(self):
        save(self.yard, branch('a', self.main.marks[0]).xml()); base = [str(self.xml), '-q', '--layout', str(self.yard), '--rail']; out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli([*base, 'a=7', '--json', '-o', str(self.dir/'out'/'평면선형')]), 0); self.assertEqual(cli([*base, 'a']), 1)
        self.assertEqual(json.loads(out.getvalue())['layout'][0]['rail'], 7); self.assertIn('.rail 7;', (self.dir/'out'/'배선.txt').read_text(encoding='utf-8'))

if __name__ == '__main__': unittest.main()
