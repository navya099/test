"""구간 구성: 옆으로 띄우기, 만나는 점에서 자르기, 종단 빌려 쓰기, 이음부 표고 맞추기."""
import math, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT), str(ROOT/'tests')]
from civil3d_bve import convert, load_alignment, load_composition
from test_layout import Draw

def write(path, name, draw, profile=None):
    """profile: [(측점, 표고, 종곡선 길이)]"""
    text = draw.xml()
    if profile:
        pvi = ''.join(f'<ParaCurve length="{h}">{s} {z}</ParaCurve>' if h else f'<PVI>{s} {z}</PVI>' for s, z, h in profile)
        text = text.replace('</CoordGeom>', f'</CoordGeom><Profile><ProfAlign name="p">{pvi}</ProfAlign></Profile>')
    Path(path).write_text('<LandXML xmlns="http://www.landxml.org/schema/LandXML-1.2"><Alignments>'+text+'</Alignments></LandXML>', encoding='utf-8')

def side(p, d): return p[0]-d*math.sin(p[2]), p[1]+d*math.cos(p[2]), p[2]

class ComposeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.dir = Path(tmp.name)
        write(self.dir/'c.xml', '중심', Draw('중심', 500000, 200000, 0.7).line(400).arc(600, 30).line(700), [(0, 50, 0), (900, 50, 80), (1414.159, 52.57, 0)])
        self.c = load_alignment(self.dir/'c.xml')
    def compose(self, *lines): p = self.dir/'구성.txt'; p.write_text('# 설명\n'+'\n'.join(lines), encoding='utf-8'); return p
    def after(self, at, d, length, name='뒤'): return Draw(name, *side(self.c.plan(at), d)).line(length)

    def test_offset_is_exact(self):
        worst = convert(self.dir/'c.xml').final['max_xy_m']        # 완화곡선이 없어 띄우지 않아도 생기는 오차
        for d in (-2.15, 2.15):
            m = load_composition(self.compose(f'c.xml;중심;{d}')); turn = math.radians(30)*(1 if self.c.plan(1400)[2] > self.c.plan(0)[2] else -1)
            self.assertAlmostEqual(m.end, self.c.end-d*turn, 6)
            for s in range(0, int(m.end), 50):
                p = m.plan(s); near = min((math.hypot(self.c.plan(t/10)[0]-p[0], self.c.plan(t/10)[1]-p[1]) for t in range(max(0, s*10-50), s*10+50)))
                self.assertAlmostEqual(near, 2.15, 3)
            r = convert(self.dir/'구성.txt'); self.assertLess(r.final['straight_max_bearing_deg'], 1e-6); self.assertLess(r.final['max_xy_m'], worst+0.005)

    def test_cut_where_next_section_starts(self):
        write(self.dir/'n.xml', '뒤', self.after(1200, -2.15, 500)); write(self.dir/'p.xml', '종단', Draw('종단', *side(self.c.plan(1000), 3.0)).line(900), [(0, 50.5, 0), (900, 55.0, 0)])
        m = load_composition(self.compose('c.xml;중심;-2.15', 'n.xml;뒤;0;p.xml;종단'))
        self.assertAlmostEqual(m.joints[0][0], m.parts[0].from_base(1200), 6); self.assertAlmostEqual(m.end, m.joints[0][0]+500, 6); self.assertTrue(m.smooth[0])
        self.assertAlmostEqual(m.elevation(m.joints[0][0]+100), 52.0, 5)     # 종단 선형의 300 m 지점

    def test_previous_section_ends_inside_next(self):
        write(self.dir/'n.xml', '뒤', self.after(1000, -2.15, 2000), [(0, 50, 0), (2000, 60, 0)])
        m = load_composition(self.compose('c.xml;중심;-2.15', 'n.xml;뒤')); self.assertLess(abs(m.end-(m.parts[0].from_base(1000)+2000)), 1e-6)

    def test_profile_point_slides(self):
        z = self.c.elevation(1200)+0.1; g = 2.57/514.159; write(self.dir/'n.xml', '뒤', self.after(1200, 0, 500), [(0, z, 0), (500, z+500*g, 0)])
        m = load_composition(self.compose('c.xml;중심', 'n.xml;뒤')); (at, old, new, dz), = m.moved
        self.assertAlmostEqual(dz, 0.1, 6); self.assertAlmostEqual(new, 900-0.1/g, 3); self.assertAlmostEqual(m.elevation(at-1e-7), m.elevation(at+1e-7), 6)
        self.assertAlmostEqual(m.elevation(at+300), z+300*g, 6); self.assertAlmostEqual(m.elevation(700), 50, 6); self.assertLess(convert(self.dir/'구성.txt').final['max_z_m'], 1e-3)

    def test_step_is_reported(self):
        write(self.dir/'n.xml', '뒤', self.after(1200, 0, 500), [(0, 60, 0), (500, 50, 0)])
        m = load_composition(self.compose('c.xml;중심', 'n.xml;뒤')); self.assertEqual(m.moved, []); self.assertTrue(any('없애지 못했습니다' in x for x in m.notes))

    def test_errors(self):
        write(self.dir/'n.xml', '뒤', self.after(1200, 20, 500)); bad = [('c.xml;없음', '없습니다'), ('n.xml', '종단이 없습니다'), ('c.xml;중심;700', '띄울 수 없습니다') , ('c.xml;중심;-700', '띄울 수 없습니다')]
        caught = 0
        for line, text in bad:
            try: load_composition(self.compose(line))
            except ValueError as e: self.assertIn(text, str(e)); caught += 1
        self.assertEqual(caught, 3)     # 700 m 는 곡선 안쪽으로만 불가능하다
        self.assertRaises(ValueError, load_composition, self.compose('c.xml;중심', 'n.xml;뒤;0;c.xml'))

if __name__ == '__main__': unittest.main()
