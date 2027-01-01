#!/usr/bin/env python3
"""Civil 3D -> openBVE 선형 변환 (UI 독립 코어 + Tk GUI).

입력 (정확도 순)
  1. LandXML (.xml)           : 선형 요소를 해석적으로 계산. 좌표 반올림/보간 오차가 없다.
  2. PROFCOORD.lsp CSV        : 1 m 간격 권장. 점 사이는 접선을 쓰는 3차 에르미트 보간.
  3. 수평 증분측점 + 종단 보고서 : 기존 입력. 간격이 넓으면 그만큼 부정확하다.
  LandXML 이나 CSV 를 여러 개 주면 끝점이 맞는 순서로 이어 붙여 한 선형으로 변환한다.

방식 (openBVE 는 25 m 블록마다 원호 하나, 구배 하나만 가진다)
  use_turn=True  : 블록마다 원호의 현을 다음 선형점에 맞추고 남는 방위각은 .turn 으로 보정한다.
                   모든 25 m 노드가 선형 위에 놓인다.
                   openBVE 는 .turn 과 .switch 가 한 루트에 같이 있으면 로딩을 거부한다.
  use_turn=False : .curve 만 사용. 직선은 반경 0 이고 위치와 방위각이 설계와 일치한다.
                   한 블록에 반경이 하나뿐이라 생기는 오차(cm 단위)는 곡선 구간 안에만 남는다.
"""
from __future__ import annotations
import csv, math, re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence
import numpy as np

BLOCK = 25.0
TOLERANCE = 0.001       # 목표 오차 [m]
JOIN_LIMIT = 1.0        # 이어 붙일 두 선형의 끝점과 시점이 이보다 멀면 거부한다 [m]
SHAPE_EPS = 1e-4        # 블록 안 처짐이 이보다 작으면 직선으로 본다 [m]
TURN_DEADBAND = 2e-4    # 다음 노드의 횡오차가 이보다 작으면 .turn 을 쓰지 않는다 [m]
R_DIGITS, PITCH_DIGITS, TURN_DIGITS = 6, 6, 9   # 파일에 쓰는 소수 자릿수

@dataclass
class C3DPoint:
    station: float; northing: float; easting: float; bearing_deg: float; elevation: float

@dataclass
class BVENode:
    track_position: float; c3d_station: float; northing: float; easting: float
    elevation: float; bearing_deg: float

@dataclass
class BVEBlock:
    track_position: float; c3d_station: float; radius: float; pitch: float
    target_n: float; target_e: float; target_z: float; target_bearing_deg: float
    turn: float = 0.0

@dataclass
class ConversionResult:
    nodes: list[BVENode]
    blocks: list[BVEBlock]
    final: dict
    csv_path: str
    curve_path: str
    pitch_path: str
    header_path: str
    warnings: list[str]

ProgressCallback = Callable[[str], None]

def wrap_rad(x):
    return (x + math.pi) % (2 * math.pi) - math.pi

# ---------------------------------------------------------------- 입력 파싱
def parse_station(v) -> float:
    s = str(v).strip().replace(',', '')
    if '+' in s:
        a, b = s.split('+', 1); return float(a) * 1000.0 + float(b)
    return float(s)

def parse_m(v) -> float:
    m = re.search(r'[-+]?\d+(?:\.\d+)?', str(v).replace(',', ''))
    if not m: raise ValueError(f'Cannot parse number: {v!r}')
    return float(m.group())

def parse_bearing(v) -> float:
    s = str(v).strip()
    m = re.search(r'N\s*(\d+)\D+(\d+)\D+(\d+(?:\.\d+)?)', s, re.I)
    if m: return float(m[1]) + float(m[2]) / 60 + float(m[3]) / 3600
    return float(s)

def _rows(path: str):
    p = Path(path)
    if p.suffix.lower() == '.csv':
        for enc in ('utf-8-sig', 'cp949'):
            try:
                with p.open(encoding=enc, newline='') as f: return list(csv.reader(f))
            except UnicodeDecodeError: pass
        # PROFCOORD 의 도(°) 기호만 깨진 파일. 숫자 열은 모두 ASCII 라 안전하다.
        with p.open(encoding='cp949', errors='replace', newline='') as f: return list(csv.reader(f))
    if p.suffix.lower() == '.xls':
        try: import xlrd
        except ImportError as e: raise RuntimeError('Legacy .XLS input requires xlrd. Install: pip install xlrd') from e
        sh = xlrd.open_workbook(str(p)).sheet_by_index(0)
        return [sh.row_values(i) for i in range(sh.nrows)]
    raise ValueError('Input must be .csv or legacy .xls')

PROFCOORD_COLUMNS = ('Real_Station', 'Easting', 'Northing', 'Elevation', 'Tangent(Rad)')

def load_profcoord(path: str) -> list[C3DPoint] | None:
    """PROFCOORD.lsp 출력. 그 형식이 아니면 None."""
    rows = _rows(path)
    names = [str(x).strip() for x in rows[0]] if rows else []
    if not all(c in names for c in PROFCOORD_COLUMNS): return None
    s, e, n, z, a = (names.index(c) for c in PROFCOORD_COLUMNS); out = []
    for line, r in enumerate(rows[1:], 2):
        if not any(r): continue
        try: out.append(C3DPoint(float(r[s]), float(r[n]), float(r[e]), math.degrees(float(r[a])), float(r[z])))
        except (ValueError, IndexError) as ex: raise ValueError(f'{Path(path).name} {line}행을 읽을 수 없습니다: {r}') from ex
    return out

def load_horizontal(path: str):
    rows = _rows(path); hdr = None
    for i, r in enumerate(rows):
        names = [str(x).strip() for x in r]
        if all(x in names for x in ('측점','Northing','Easting','접선 방향')): hdr = (i, names); break
    if not hdr: raise ValueError('Horizontal header not found')
    i, n = hdr; ix = {k:n.index(k) for k in ('측점','Northing','Easting','접선 방향')}; out = []
    for r in rows[i+1:]:
        try: out.append((parse_station(r[ix['측점']]), parse_m(r[ix['Northing']]), parse_m(r[ix['Easting']]), parse_bearing(r[ix['접선 방향']])))
        except (ValueError, IndexError): continue
    return out

def load_vertical(path: str):
    rows = _rows(path); hdr = None
    for i, r in enumerate(rows):
        names = [str(x).strip() for x in r]
        if '측점' in names and '표고 설계' in names: hdr = (i, names); break
    if not hdr: raise ValueError('Vertical header not found')
    i, n = hdr; si = n.index('측점'); zi = n.index('표고 설계'); out = []
    for r in rows[i+1:]:
        try: out.append((parse_station(r[si]), parse_m(r[zi])))
        except (ValueError, IndexError): continue
    return out

def combine(horizontal, vertical) -> list[C3DPoint]:
    vs=np.array([x[0] for x in vertical]); vz=np.array([x[1] for x in vertical])
    lo=max(horizontal[0][0],vs[0]); hi=min(horizontal[-1][0],vs[-1])
    out=[C3DPoint(s,n,e,a,float(np.interp(s,vs,vz))) for s,n,e,a in horizontal if lo-1e-9 <= s <= hi+1e-9]
    if len(out)<2: raise ValueError('No common station range')
    return out

# ---------------------------------------------------------------- 기준 선형
# plan(s) -> (northing, easting, bearing[rad]),  elevation(s) -> z
# 시종점 밖은 접선/마지막 구배로 연장한다 (마지막 블록이 종점을 넘어가기 때문).
class SampledAlignment:
    def __init__(self, points: Sequence[C3DPoint], straight_eps: float = 3e-6):
        self.straight_eps = straight_eps    # 블록 안 접선 변화가 이보다 작으면 직선 [rad]
        if len(points) < 2: raise ValueError('선형 점이 2개 이상 필요합니다')
        self.S=np.array([p.station for p in points]); self.N=np.array([p.northing for p in points]); self.E=np.array([p.easting for p in points])
        self.Z=np.array([p.elevation for p in points]); self.A=np.unwrap(np.radians([p.bearing_deg for p in points]))
        if np.any(np.diff(self.S) <= 0): raise ValueError('측점이 증가하지 않는 행이 있습니다')
        self.start, self.end = float(self.S[0]), float(self.S[-1])
        self.max_step = float(np.diff(self.S).max()); self.notes = []
        turn = np.degrees(np.diff(self.A))      # 꺾임: 한 간격에 0.1° 넘게, R100 보다 급하게 도는 곳
        self.kinks = [(float(self.S[i]+self.S[i+1])/2, float(turn[i])) for i in np.flatnonzero((np.abs(turn) > 0.1) & (np.abs(np.radians(turn))/np.diff(self.S) > 0.01))]

    def display_station(self, s): return s

    def plan(self, s):
        if s <= self.start or s >= self.end:
            i = 0 if s <= self.start else -1; d = s - self.S[i]; a = self.A[i]
            return self.N[i]+d*math.cos(a), self.E[i]+d*math.sin(a), a
        i = int(np.searchsorted(self.S, s, side='right')) - 1
        h = self.S[i+1]-self.S[i]; t = (s-self.S[i])/h
        h01 = t*t*(3-2*t); h10 = t*(1-t)**2*h; h11 = -t*t*(1-t)*h
        d01 = 6*t*(1-t)/h; d10 = (1-t)*(1-3*t); d11 = t*(3*t-2)
        v=[]; d=[]
        for P, f in ((self.N, math.cos), (self.E, math.sin)):
            dp = P[i+1]-P[i]; m0 = f(self.A[i]); m1 = f(self.A[i+1])
            v.append(P[i]+h01*dp+h10*m0+h11*m1); d.append(d01*dp+d10*m0+d11*m1)
        return float(v[0]), float(v[1]), math.atan2(d[1], d[0])

    def bearing(self, s): return float(np.interp(s, self.S, self.A))

    def is_straight(self, s0, s1):
        inside = self.A[(self.S > s0) & (self.S < s1)]
        return float(np.ptp([self.bearing(s0), *inside, self.bearing(s1)])) < self.straight_eps

    def elevation(self, s):
        S, Z = self.S, self.Z
        i = min(max(int(np.searchsorted(S, s, side='right')) - 1, 0), len(S)-2)
        return float(Z[i] + (s-S[i])*(Z[i+1]-Z[i])/(S[i+1]-S[i]))

class LandXMLAlignment:
    """LandXML 의 Line / Curve / Spiral(japaneseCubic, cubicParabola, clothoid) 과 PVI / ParaCurve 종단."""
    max_step = 0.0

    def __init__(self, path: str, name: str | None = None):
        root = ET.parse(path).getroot(); ns = root.tag[:root.tag.index('}')+1] if root.tag[0] == '{' else ''
        found = [a for a in root.iter(ns+'Alignment') if name is None or a.get('name') == name]
        if not found: raise ValueError('LandXML 에 Alignment 가 없습니다')
        if len(found) > 1: raise ValueError('LandXML 에 선형이 여러 개입니다. 이름을 지정하세요: ' + ', '.join(a.get('name', '') for a in found))
        al = found[0]; s = self.start = float(al.get('staStart')); self.elements = []
        pt = lambda g, tag: tuple(float(v) for v in g.find(ns+tag).text.split()[:2])
        for g in al.find(ns+'CoordGeom'):
            kind = g.tag[len(ns):]
            if kind not in ('Line', 'Curve', 'Spiral'): raise ValueError(f'지원하지 않는 평면 요소: {kind}')
            L = float(g.get('length')); rot = 1 if g.get('rot') == 'cw' else -1; P, Q = pt(g, 'Start'), pt(g, 'End')
            if kind == 'Line': data = ()
            elif kind == 'Curve': data = (float(g.get('radius')), pt(g, 'Center'))
            else:
                if g.get('spiType') not in ('japaneseCubic', 'cubicParabola', 'clothoid'): raise ValueError(f"지원하지 않는 완화곡선: {g.get('spiType')}")
                entry = g.get('radiusStart') == 'INF'
                if not entry and g.get('radiusEnd') != 'INF': raise ValueError('원곡선 사이 완화곡선은 지원하지 않습니다')
                data = (pt(g, 'PI'), entry, self._spiral_shape(g, L, float(g.get('radiusEnd' if entry else 'radiusStart'))))
            self.elements.append((s, L, kind, rot, P, Q, data)); s += L
        self.end = s; self.starts = np.array([e[0] for e in self.elements])
        self.kinks = []             # 접선이 이어지지 않는 곳 [(측점, 꺾임각°)]
        for i in range(1, len(self.elements)):
            d = math.degrees(wrap_rad(self.plan_at(i, 0)[2]-self.plan_at(i-1, self.elements[i-1][1])[2]))
            if abs(d) > 0.01: self.kinks.append((self.starts[i].item(), d))
        prof = list(al.iter(ns+'ProfAlign'))
        if len(prof) != 1: raise ValueError(f'계획 종단(ProfAlign)이 1개여야 합니다 (현재 {len(prof)}개)')
        self.pvi = []
        for g in prof[0]:
            kind = g.tag[len(ns):]
            if kind not in ('PVI', 'ParaCurve'): raise ValueError(f'지원하지 않는 종단 요소: {kind}')
            a, z = (float(v) for v in g.text.split()[:2])
            self.pvi.append((a, z, float(g.get('length')) if kind == 'ParaCurve' else 0.0))
        self.pvs = np.array([p[0] for p in self.pvi]); self.notes = []
        if self.pvi[0][0] > self.start+0.01 or self.pvi[-1][0] < self.end-0.01:
            self.notes.append(f"{al.get('name', '')}: 종단이 {self.pvi[0][0]:.2f}~{self.pvi[-1][0]:.2f} 뿐이고 평면은 {self.start:.2f}~{self.end:.2f} 입니다. 종단이 없는 구간은 끝 구배를 그대로 연장했습니다.")
        # 측점 파정: (내부 측점, 그 뒤 표시 측점, 증가 방향)
        self.equations = sorted((float(g.get('staInternal')), float(g.get('staAhead')), -1.0 if g.get('staIncrement') == 'decreasing' else 1.0) for g in al.findall(ns+'StaEquation'))

    def display_station(self, s):
        """파정을 반영한 표시 측점. s 는 시점부터 끊김 없이 이어지는 내부 측점이다."""
        for at, ahead, sign in reversed(self.equations):
            if s >= at-1e-6: return ahead + sign*(s-at)
        return s

    @classmethod
    def _spiral_shape(cls, g, L, R):
        """직선 쪽 끝에서 길이 d 인 점의 (x, 곡선 안쪽 y, 접선각) 을 주는 함수."""
        kind = g.get('spiType')
        if kind == 'clothoid': return lambda d: cls._clothoid(R, L, math.radians(float(g.get('theta'))), d)
        if kind == 'cubicParabola': return lambda d: cls._cubic(R, L, d, True)
        X = float(g.get('totalX')); return lambda d: cls._cubic(R, X, d, False)

    @staticmethod
    def _cubic(R, X, d, full):
        """3차포물선 y=x^3/(6RX) 의 시점에서 길이 d 인 점. 일본식은 X = 완화곡선의 접선 방향 길이, 일반 3차포물선은 X = 곡선 길이 L.
        Civil 3D 는 길이를 급수로 계산하며 일본식은 x^5 항, 일반 3차포물선은 x^9 항까지 쓴다 (1 m 추출 좌표와 대조해 확인)."""
        c = 1/(2*R*X); x = d; c9 = c**4/72 if full else 0.0
        for _ in range(8): x -= (x + c*c*x**5/10 - c9*x**9 - d) / (1 + c*c*x**4/2 - 9*c9*x**8)
        return x, c*x**3/3, math.atan(c*x*x)

    @staticmethod
    def _clothoid(R, L, theta, d):
        """클로소이드와 그 오프셋. 오프셋 선형(상·하선)의 완화곡선도 LandXML 에는 clothoid 로 적히지만 실제로는
        중심선 클로소이드를 안쪽으로 w 옮긴 곡선이다. 접선각 theta 는 오프셋해도 같으므로 w = L/theta - 2R 로 되찾는다."""
        w = L/theta - 2*R
        if abs(w) < 1e-5: w = 0.0
        a = theta/(L+w*theta)**2        # 중심선 접선각 = a t^2
        t = d
        for _ in range(8): t -= (t - w*a*t*t - d)/(1 - 2*w*a*t)
        q = a*t*t; x = t*(1-q**2/10+q**4/216-q**6/9360); y = t*(q/3-q**3/42+q**5/1320-q**7/75600)
        return x - w*math.sin(q), y - w*(1-math.cos(q)), q

    def plan(self, s):
        i = min(max(int(np.searchsorted(self.starts, s, side='right')) - 1, 0), len(self.elements)-1)
        s0, L, kind, rot, P, Q, data = self.elements[i]; d = s - s0
        if d < 0 or d > L:          # 시종점 밖 접선 연장
            c = min(max(d, 0.0), L); n, e, a = self.plan_at(i, c)
            return n+(d-c)*math.cos(a), e+(d-c)*math.sin(a), a
        return self.plan_at(i, d)

    def plan_at(self, i, d):
        _, L, kind, rot, P, Q, data = self.elements[i]
        if kind == 'Line':
            a = math.atan2(Q[1]-P[1], Q[0]-P[0]); return P[0]+d*math.cos(a), P[1]+d*math.sin(a), a
        if kind == 'Curve':
            R, C = data; a = math.atan2(P[1]-C[1], P[0]-C[0]) + rot*d/R; r = math.hypot(P[0]-C[0], P[1]-C[1])
            return C[0]+r*math.cos(a), C[1]+r*math.sin(a), a+rot*math.pi/2
        PI, entry, shape = data
        if entry: O = P; a = math.atan2(PI[1]-P[1], PI[0]-P[0]); x, y, t = shape(d)
        else: O = Q; a = math.atan2(Q[1]-PI[1], Q[0]-PI[0]); x, y, t = shape(L-d); x, t = -x, -t
        return O[0]+x*math.cos(a)-rot*y*math.sin(a), O[1]+x*math.sin(a)+rot*y*math.cos(a), a+rot*t

    def bearing(self, s): return self.plan(s)[2]

    def is_straight(self, s0, s1):
        over = [i for i, e in enumerate(self.elements) if e[0] < s1-1e-6 and e[0]+e[1] > s0+1e-6]
        if not over: return True    # 시종점 밖 접선 연장
        return all(self.elements[i][2] == 'Line' for i in over) and abs(wrap_rad(self.plan_at(over[0], 0)[2]-self.plan_at(over[-1], 0)[2])) < 1e-8

    def elevation(self, s):
        p = self.pvi; i = min(max(int(np.searchsorted(self.pvs, s, side='right')) - 1, 0), len(p)-2)
        g = lambda j: (p[j+1][1]-p[j][1])/(p[j+1][0]-p[j][0]); z = p[i][1] + (s-p[i][0])*g(i)
        for j in (i, i+1):          # 종곡선 종거
            half = p[j][2]/2
            if half and 0 < j < len(p)-1 and abs(s-p[j][0]) < half: z += (g(j)-g(j-1))*(half-abs(s-p[j][0]))**2/(4*half)
        return z

class JoinedAlignment:
    """여러 선형을 이어 붙인 선형. 측점은 첫 선형의 측점에서 끊김 없이 이어지고, 표시 측점은 각 선형의 것을 쓴다.
    이음부의 진행 방향 틈은 접선을 연장해 채우고, 횡방향 틈은 블록 계산이 그 뒤에서 흡수한다."""
    def __init__(self, parts, names):
        self.parts, names = self._chain(list(parts), list(names))
        self.start = self.parts[0].start; self.max_step = max(a.max_step for a in self.parts)
        self.shifts = [0.0]; self.bounds = []; self.smooth = []; self.joints = []       # 선형 i 의 측점 = 이어진 측점 + shifts[i]
        self.kinks = list(self.parts[0].kinks); self.notes = [x for a in self.parts for x in a.notes]
        for i, (a, b) in enumerate(zip(self.parts, self.parts[1:])):
            along, side, turn, dz = self._joint(a, b); at = a.end - self.shifts[-1]     # at: 이음부의 이어진 측점
            self.bounds.append(at); self.shifts.append(b.start - at - along); k = self.shifts[-1]
            self.smooth.append(abs(side) < TOLERANCE and abs(turn) < 1e-5)
            if abs(math.degrees(turn)) > 0.01: self.kinks.append((at, math.degrees(turn)))
            self.kinks += [(s-k, d) for s, d in b.kinks]
            self.joints.append((at, f'{names[i]} → {names[i+1]}: 틈 {math.hypot(along, side)*1000:.1f} mm (횡 {side*1000:.1f} mm), 방위각차 {math.degrees(turn):.6f}°, 표고차 {dz*1000:.1f} mm'))
            if abs(side) > TOLERANCE or abs(dz) > 0.01 or abs(along) > 0.1: self.notes.append(f'이음부 {self.joints[-1][1]}. 두 선형이 정확히 맞닿지 않습니다.')
        self.end = self.parts[-1].end - self.shifts[-1]

    @staticmethod
    def _joint(a, b):
        """a 의 끝에서 b 의 시작까지 (진행 방향 틈, 오른쪽 횡방향 틈, 방위각차 rad, 표고차)."""
        n0, e0, _ = a.plan(a.end); n1, e1, _ = b.plan(b.start); t = a.bearing(a.end); dn, de = n1-n0, e1-e0
        return dn*math.cos(t)+de*math.sin(t), -dn*math.sin(t)+de*math.cos(t), float(wrap_rad(b.bearing(b.start)-t)), b.elevation(b.start)-a.elevation(a.end)

    @classmethod
    def _chain(cls, parts, names):
        """끝점과 시점이 맞는 순서로 정렬한다. 준 순서가 이미 맞으면 그대로 쓴다."""
        gap = lambda i, j: math.hypot(*cls._joint(parts[i], parts[j])[:2]); n = len(parts)
        def extend(order):
            if len(order) == n: return order
            for j in range(n):
                if j not in order and gap(order[-1], j) <= JOIN_LIMIT:
                    found = extend(order+[j])
                    if found: return found
        order = next((o for o in (extend([i]) for i in range(n)) if o), None)
        if order is None:
            gaps = ', '.join(f'{names[i]} → {names[i+1]} {gap(i, i+1):.3f} m' for i in range(n-1))
            raise ValueError(f'선형이 이어지지 않습니다. 끝점과 다음 시점이 {JOIN_LIMIT:g} m 안에 있어야 합니다 (준 순서의 틈: {gaps})')
        return [parts[i] for i in order], [names[i] for i in order]

    def _at(self, s):
        i = int(np.searchsorted(self.bounds, s, side='right')); return self.parts[i], s + self.shifts[i]

    def plan(self, s): a, t = self._at(s); return a.plan(t)
    def bearing(self, s): a, t = self._at(s); return a.bearing(t)
    def elevation(self, s): a, t = self._at(s); return a.elevation(t)
    def display_station(self, s): a, t = self._at(s); return a.display_station(t)

    def is_straight(self, s0, s1):
        cuts = [(i, b) for i, b in enumerate(self.bounds) if s0+1e-6 < b < s1-1e-6]
        if not all(self.smooth[i] for i, _ in cuts): return False
        edges = [s0, *(b for _, b in cuts), s1]
        for a, b in zip(edges, edges[1:]):
            i = int(np.searchsorted(self.bounds, (a+b)/2, side='right'))
            if not self.parts[i].is_straight(a+self.shifts[i], b+self.shifts[i]): return False
        return True

def split_paths(text: str) -> list[str]:
    """'|' 로 구분한 경로 목록."""
    return [p.strip() for p in text.split('|') if p.strip()]

def load_joined(paths: Sequence[str], name: str | None = None):
    """선형 파일 여러 개를 이어 붙인다. name 은 선형이 여러 개 든 LandXML 에서만 쓴다."""
    parts = []; names = []
    for path in paths:
        if Path(path).suffix.lower() not in ('.xml', '.landxml', '.csv'): raise ValueError(f'이어 붙이기는 LandXML 과 CSV 만 됩니다: {path}')
        found = alignment_names(path); pick = name if len(found) > 1 and name in found else None
        parts.append(load_alignment(path, name=pick)); names.append(pick or (found[0] if found else Path(path).stem))
    return JoinedAlignment(parts, names)

def alignment_names(path: str) -> list[str]:
    if Path(path).suffix.lower() not in ('.xml', '.landxml'): return []
    return [e.get('name', '') for e in ET.parse(path).getroot().iter() if e.tag.rsplit('}', 1)[-1] == 'Alignment']

def load_alignment(path: str, vertical_path: str = '', name: str | None = None):
    if Path(path).suffix.lower() in ('.xml', '.landxml'): return LandXMLAlignment(path, name)
    points = load_profcoord(path) if Path(path).suffix.lower() == '.csv' else None
    if points is None:
        if not vertical_path: raise ValueError('수평 보고서 입력에는 종단 보고서도 필요합니다')
        return SampledAlignment(combine(load_horizontal(path), load_vertical(vertical_path)), straight_eps=1e-5)   # 접선이 1초 단위로 반올림됨
    return SampledAlignment(points)

def first_block(al, offset=0.0):
    """첫 블록의 TrackPosition. TrackPosition = 측점 + offset 이고, 시점 이후 첫 25 m 배수에서 시작한다."""
    return math.ceil((al.start+offset)/BLOCK - 1e-6)*BLOCK

# ---------------------------------------------------------------- openBVE 블록 계산
def run_length(pitch): return BLOCK / math.sqrt(1.0 + pitch*pitch)

def arc(radius, run):
    """(현 길이, 반 회전각). openBVE ApplyRouteData 와 같은 식이라 큰 반경의 부동소수 오차까지 같다."""
    if radius == 0.0: return run, 0.0
    b = run/abs(radius); return math.sqrt(2.0*radius*radius*(1.0-math.cos(b))), math.copysign(0.5*b, radius)

def to_radius(k):
    """곡률 -> 파일에 적힐 반경. 처짐이 SHAPE_EPS 이하인 초대반경(약 780 km)은
    openBVE 의 현 길이 식이 부동소수 오차로 흔들리므로 직선으로 둔다."""
    return 0.0 if abs(k)*BLOCK*BLOCK/8 < SHAPE_EPS else round(1.0/k, R_DIGITS)

def to_pitch(g): return round(g*1000, PITCH_DIGITS)/1000

def integrate(n, e, z, bearing, blocks: Sequence[BVEBlock]):
    """openBVE 와 같은 순서로 적분한 노드 [(track, n, e, z, 방위각[rad])]. 방위각은 그 노드의 .turn 적용 전."""
    th = bearing; rec = [(blocks[0].track_position, n, e, z, th)]
    for b in blocks:
        th += math.atan(b.turn); run = run_length(b.pitch); c, a = arc(b.radius, run)
        th += a; n += math.cos(th)*c; e += math.sin(th)*c; th += a; z += run*b.pitch
        rec.append((b.track_position+BLOCK, n, e, z, th))
    return rec

def _next_station(al, s, z):
    """측점 s, 표고 z 에서 한 블록 나간 점의 (측점, 구배). 표고가 계획고와 일치하는 구배를 쓴다."""
    g = 0.0
    for _ in range(4):
        t = s + run_length(g); g = to_pitch((al.elevation(t)-z)/run_length(g))
    return s + run_length(g), g

def _shape_curvature(al, s0, s1):
    """[s0,s1] 의 선형 모양에 최소제곱으로 가장 가까운 원호 곡률."""
    n0, e0, _ = al.plan(s0); n1, e1, _ = al.plan(s1); c = math.hypot(n1-n0, e1-e0); cn, ce = (n1-n0)/c, (e1-e0)/c
    num = den = big = 0.0
    for j in range(1, 20):
        n, e, _ = al.plan(s0+(s1-s0)*j/20); u = (n-n0)*cn+(e-e0)*ce; f = -(n-n0)*ce+(e-e0)*cn
        g = -u*(c-u)/2; num += f*g; den += g*g; big = max(big, abs(f))
    return 0.0 if big < SHAPE_EPS else num/den

def build_turn_blocks(al, offset=0.0) -> list[BVEBlock]:
    """노드마다 실제 적분 위치에서 다시 조준하므로 반올림 오차가 누적되지 않는다."""
    origin = first_block(al, offset); s = origin-offset; n, e, _ = al.plan(s); z = al.elevation(s); th = math.radians(round(math.degrees(al.bearing(s)), 9)); out = []
    while s < al.end - 1e-6:
        t, g = _next_station(al, s, z); run = run_length(g)
        radius = to_radius(_shape_curvature(al, s, t)); c, a = arc(radius, run)
        for _ in range(3):          # 현 길이와 같은 거리의 선형점
            tn, te, ta = al.plan(t); t -= (math.hypot(tn-n, te-e)-c) / math.cos(wrap_rad(math.atan2(te-e, tn-n)-ta))
        tn, te, _ = al.plan(t); miss = wrap_rad(math.atan2(te-e, tn-n) - a - th)
        turn = round(math.tan(miss), TURN_DIGITS) if abs(miss)*c > TURN_DEADBAND else 0.0
        p = al.plan(s); b = BVEBlock(origin+len(out)*BLOCK, s, radius, g, p[0], p[1], al.elevation(s), math.degrees(p[2])%360, turn)
        out.append(b); _, n, e, z, th = integrate(n, e, z, th, [b])[1]
        s = _project(al, n, e, t)
    return out

def _project(al, n, e, s):
    """점을 선형에 수직으로 내린 측점."""
    for _ in range(4):
        pn, pe, a = al.plan(s); s += (n-pn)*math.cos(a)+(e-pe)*math.sin(a)
    return s

CURVE_ONLY_WEIGHT = 0.1     # 노드 횡오차 1 mm 의 벌점 (곡률이 설계에서 1e-4 /m 벗어나면 1)
SHAPE_MARGIN = 1.1*SHAPE_EPS  # 미세 조정해도 직선으로 반올림되지 않는 처짐
SHORT_CURVE_LIMIT = 0.06    # 한 블록짜리 곡선 뒤 직선에 남겨도 되는 횡오차 (m)
CURVE_ONLY_PEAK = 0.3       # 곡선 구간 최대 횡오차 1 mm 의 벌점

def _plan_curvature(run, kr, y, psi, bow, zero):
    """곡선 구간 블록들의 곡률. 구간 끝에서 횡오차와 방위각오차가 모두 0 이 되는 해 가운데
    횡오차와 (설계 곡률에서 벗어난 양)의 가중 절댓값 합이 가장 작은 것을 선형계획법으로 고른다.
    zero: 곡률을 0 으로 고정할 블록.
    bow: 블록 평균 곡률로 달렸을 때 블록 끝에서 생기는 횡오차 (곡률이 블록 안에서 변하기 때문)."""
    import scipy.sparse as sp
    from scipy.optimize import linprog
    n = len(kr); K, Y = 1e-4, 1e-3          # 변수 배율: 곡률 1e-4 /m, 횡오차 mm, 방위각 mrad
    H = sp.diags(run); D = sp.diags([-np.ones(n), np.ones(n)], [0, 1], shape=(n, n+1)); A0 = sp.diags([np.ones(n)], [0], shape=(n, n+1))
    M = sp.diags([0.5*run*kr**2]*2, [0, 1], shape=(n, n+1)); I, J = sp.eye(n), sp.eye(n+1)
    ends = sp.csr_matrix(([1.0, 1.0], ([0, 1], [0, n])), shape=(2, n+1))
    # 변수: 곡률 이탈 x(n), 횡오차 y(n+1), 방위각오차 psi(n+1), |x|, |y|, max|y|.   y' = psi,  psi' = x - kr^2 y
    eq = sp.bmat([[-(H@H)*(K/Y/2), D, -H@A0], [-H*(K/Y), M, D], [None, ends, None], [None, None, ends]])
    eq = sp.hstack([eq, sp.csr_matrix((eq.shape[0], 2*n+2))])
    ub = sp.bmat([[I, None, sp.csr_matrix((n, n+1)), -I, None], [-I, None, None, -I, None], [None, J, None, None, -J], [None, -J, None, None, -J]])
    ub = sp.bmat([[ub, None], [sp.hstack([sp.csr_matrix((n+1, 4*n+2)), J]), -np.ones((n+1, 1))]])
    sol = linprog(np.r_[np.zeros(3*n+2), np.ones(n), np.full(n+1, CURVE_ONLY_WEIGHT), CURVE_ONLY_PEAK], A_ub=ub.tocsr(), b_ub=np.zeros(ub.shape[0]),
                  A_eq=eq.tocsr(), b_eq=np.r_[bow/Y, np.zeros(n), y/Y, 0, psi/Y, 0], bounds=[(-c/K, -c/K) if fix else (None, None) for c, fix in zip(kr, zero)]+[(None, None)]*(2*n+2)+[(0, None)]*(2*n+2), method='highs')
    if sol.status: raise RuntimeError(f'곡률 최적화 실패: {sol.message}')
    return np.where(zero, 0.0, kr + sol.x[:n]*K)

def _drive(al, state, curvatures):
    """state = (측점, n, e, z, 방위각) 에서 곡률 목록대로 달린 (블록, 지나간 state 목록)."""
    blocks=[]; states=[state]
    for k in curvatures:
        s, n, e, z, th = states[-1]; t, g = _next_station(al, s, z); p = al.plan(s)
        b = BVEBlock(0.0, s, to_radius(k), g, p[0], p[1], al.elevation(s), math.degrees(p[2])%360)
        _, n, e, z, th = integrate(n, e, z, th, [b])[1]; blocks.append(b); states.append((_project(al, n, e, t), n, e, z, th))
    return blocks, states

def _offset(al, state, at=None):
    """측점 at(없으면 제자리)의 접선을 기준으로 한 (오른쪽 횡오차, 방위각오차)."""
    s, n, e, _, th = state; at = s if at is None else at; p = al.plan(at); a = al.bearing(at)
    return -(n-p[0])*math.sin(a) + (e-p[1])*math.cos(a), float(wrap_rad(th-a))

def build_curve_blocks(al, progress: ProgressCallback | None = None, offset=0.0) -> list[BVEBlock]:
    """.curve 만 사용. 직선에 완전히 들어가는 블록은 반경 0 으로 고정하고, 곡선 구간마다
    끝에서 다음 직선의 위치와 방위각에 정확히 올라타게 한다. 오차는 곡선 안에만 남는다."""
    origin = first_block(al, offset); s = origin-offset; n, e, th = al.plan(s); state = (s, n, e, al.elevation(s), math.radians(round(math.degrees(al.bearing(s)), 9))); out = []
    while state[0] < al.end - 1e-6:
        S=[state[0]]; z=state[3]; run=[]; G=0
        while True:                 # 다음 직선 블록까지가 한 곡선 구간
            t, g = _next_station(al, S[-1], z)
            need = 3 if any(S[0] <= k < S[-1] for k, _ in al.kinks) else 1     # 꺾임은 최소 3블록에 나눠 돌린다
            if al.is_straight(S[-1], t) and (G == 0 or G >= need): break
            S.append(t); run.append(run_length(g)); z += run[-1]*g; G += 1
        if G == 0:
            blocks, states = _drive(al, state, [0.0]); out += blocks; state = states[-1]; continue
        T = np.array([[*al.plan(x)[:2], al.bearing(x)] for x in S]); run = np.array(run); d = wrap_rad(np.diff(T[:, 2])); kr = d/run; kr[np.abs(kr) < 1e-8] = 0.0
        # 블록 현의 방향이 양 끝 방위각의 평균과 다른 만큼이 bow
        bow = -run*wrap_rad(np.arctan2(np.diff(T[:, 1]), np.diff(T[:, 0])) - T[:-1, 2] - d/2)
        target = (S[-1]+t)/2        # 다음 직선 블록의 중앙. 경계점은 곡선 쪽 접선이 섞일 수 있다
        if G == 1:                  # 한 블록에 들어가는 짧은 곡선: 미지수가 하나라 방위각만 맞추고 횡오차는 다음 곡선에서 없앤다
            y, psi = _offset(al, state); k = np.array([(al.bearing(target)-state[4]+math.pi)%(2*math.pi)-math.pi])/run
            for _ in range(5):
                blocks, states = _drive(al, state, k); y, psi = _offset(al, states[-1], target)
                if abs(psi) < 1e-9: break
                k = k - psi/run
            if abs(y) <= SHORT_CURVE_LIMIT and abs(psi) <= 1e-7:
                out += blocks; state = states[-1]
                if progress: progress(f'  짧은 곡선 측점 {S[0]:.0f}~{S[-1]:.0f}: 다음 직선이 옆으로 {abs(y)*1000:.1f} mm 평행하게 벗어남')
                continue
            # 너무 크면 직선 블록을 하나 더 써서 둘 다 맞춘다
            S.append(t); run = np.r_[run, run_length(g)]; G = 2; t = _next_station(al, S[-1], z + run[-1]*g)[0]
            T = np.array([[*al.plan(x)[:2], al.bearing(x)] for x in S]); d = wrap_rad(np.diff(T[:, 2])); kr = d/run; kr[np.abs(kr) < 1e-8] = 0.0
            bow = -run*wrap_rad(np.arctan2(np.diff(T[:, 1]), np.diff(T[:, 0])) - T[:-1, 2] - d/2); target = (S[-1]+t)/2
        zero = np.zeros(len(run), bool)
        while True:                 # 처짐이 작아 직선으로 반올림될 블록은 0 으로 고정하고 나머지로 다시 계획한다 (긴 곡선에서 각도가 누적되지 않게)
            k = _plan_curvature(run, kr, *_offset(al, state), bow, zero); free = np.abs(k)*BLOCK**2/8 > SHAPE_MARGIN
            if (free | zero).all() or free.sum() < 2: break
            zero = ~free
        if free.sum() < 2: free[:] = True
        for _ in range(20):         # 선형화 오차 제거: 끝점의 횡오차와 방위각오차를 실제 적분으로 0 에 맞춤
            blocks, states = _drive(al, state, k); y, psi = _offset(al, states[-1], target)
            if abs(y) < 1e-6 and abs(psi) < 1e-9: break
            _, n1, e1, _, th1 = states[-1]; mid = [((a[1]+b[1])/2, (a[2]+b[2])/2) for a, b in zip(states, states[1:])]
            arm = np.array([(n1-q[0])*math.cos(th1)+(e1-q[1])*math.sin(th1) for q in mid]); L = max(arm.max(), 1.0)
            k = k - np.linalg.pinv(np.array([run, run*arm/L])*free) @ np.array([psi, y/L])
        if abs(y) > 1e-4 or abs(psi) > 1e-7: raise RuntimeError(f'측점 {S[0]:.1f}~{S[-1]:.1f} 곡선 구간이 수렴하지 않았습니다')
        peak = max(abs(_offset(al, q)[0]) for q in states)
        out += blocks; state = states[-1]
        if progress: progress(f'  곡선 구간 측점 {S[0]:.0f}~{S[-1]:.0f}: 최대 횡오차 {peak*1000:.1f} mm')
    while len(out) > 1 and out[-1].c3d_station >= al.end - 1e-6: out.pop()
    for i, b in enumerate(out): b.track_position = origin+i*BLOCK
    return out

# ---------------------------------------------------------------- 출력 / 검증
def write_csv(path,blocks,al):
    with open(path,'w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f); w.writerow(['TrackPosition','C3DStation','Radius','Pitch','TargetNorthing','TargetEasting','TargetElevation','TargetBearing','Turn','DisplayStation'])
        for b in blocks: w.writerow([f'{b.track_position:.3f}',f'{b.c3d_station:.6f}',f'{b.radius:.6f}',f'{b.pitch:.9f}',f'{b.target_n:.4f}',f'{b.target_e:.4f}',f'{b.target_z:.4f}',f'{b.target_bearing_deg:.9f}',f'{b.turn:.9f}',f'{al.display_station(b.c3d_station):.6f}'])

def write_header(path, al, offset=0.0):
    """With Route 에 넣을 시작 좌표. .Direction 은 수학각(동=0, 반시계)."""
    s = first_block(al, offset)-offset; n, e, _ = al.plan(s); a = al.bearing(s)
    with open(path,'w',encoding='utf-8') as f:
        f.write(f'.PositionX {e:.6f}\n.PositionY {n:.6f}\n.Direction {(90-math.degrees(a))%360:.9f}\n.Elevation {al.elevation(s):.6f}\n')

def write_curve(path,blocks,cant=0.0):
    with open(path,'w',encoding='utf-8') as f:
        for b in blocks:
            f.write(f'{b.track_position:g},.curve {b.radius:.{R_DIGITS}f};{cant:g};\n')
            if b.turn: f.write(f'{b.track_position:g},.turn {b.turn:.{TURN_DIGITS}f};\n')

def write_pitch(path,blocks):
    with open(path,'w',encoding='utf-8') as f:
        for b in blocks: f.write(f'{b.track_position:g},.pitch {b.pitch*1000:.{PITCH_DIGITS}f};\n')

def read_output(header_path, curve_path, pitch_path):
    """저장한 파일을 다시 읽어 (시작 좌표, 블록) 을 만든다. 검증은 메모리 값이 아니라 파일로 한다."""
    head = {k.lower(): float(v) for k, v in (l.split() for l in Path(header_path).read_text(encoding='utf-8').splitlines())}; by = {}
    for path in (curve_path, pitch_path):
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            pos, cmd = line.split(',', 1); name, value = cmd.split(None, 1)
            b = by.setdefault(float(pos), BVEBlock(float(pos), 0, 0, 0, 0, 0, 0, 0)); v = float(value.split(';')[0])
            if name == '.curve': b.radius = v
            elif name == '.turn': b.turn = v
            else: b.pitch = 0.001*v
    return (head['.positiony'], head['.positionx'], head['.elevation'], math.radians(90-head['.direction'])), [by[k] for k in sorted(by)]

def validation(al, start, blocks, offset=0.0):
    """노드와 블록 내부(1 m 간격)에서 선형까지의 수직 거리와 표고차."""
    rec = integrate(*start, blocks); xy=[]; dz=[]; sxy=[]; saz=[]; kink=[]; inner=[]; innerz=[]; s=blocks[0].track_position-offset
    for b, r in zip(blocks, rec):
        s = _project(al, r[1], r[2], s)
        if s > al.end + 1e-6: break
        p = al.plan(s); xy.append(math.hypot(r[1]-p[0], r[2]-p[1])); dz.append(abs(r[3]-al.elevation(s))); kink.append(abs(math.degrees(math.atan(b.turn))))
        th = r[4] + math.atan(b.turn); run = run_length(b.pitch)
        if al.is_straight(s, s+run) and not any(s-3*BLOCK < k < s+3*BLOCK for k, _ in al.kinks): sxy.append(xy[-1]); saz.append(max(abs(math.degrees(wrap_rad(h-al.bearing(s)))) for h in (th, th+2*arc(b.radius, run)[1])))
        for j in range(1, int(BLOCK)):
            u = run*j/BLOCK; c, a = (u, 0.0) if not b.radius else (2*b.radius*math.sin(u/b.radius/2), u/b.radius/2)
            n, e = r[1]+c*math.cos(th+a), r[2]+c*math.sin(th+a); t = _project(al, n, e, s+u)
            if t > al.end: break
            p = al.plan(t); inner.append(math.hypot(n-p[0], e-p[1])); innerz.append(abs(r[3]+u*b.pitch-al.elevation(t)))
    im = int(np.argmax(xy))
    return {'nodes':len(xy),'max_xy_m':max(xy),'max_xy_track_position':rec[im][0],'rms_xy_m':float(np.sqrt(np.mean(np.square(xy)))),'end_xy_m':xy[-1],
            'over_tolerance':sum(x > TOLERANCE for x in xy),'max_z_m':max(dz),'inner_max_xy_m':max(inner),'inner_p99_xy_m':float(np.quantile(inner, .99)),'inner_max_z_m':max(innerz),
            'straight_blocks':len(saz),'straight_max_xy_m':max(sxy, default=0.0),'straight_max_bearing_deg':max(saz, default=0.0),
            'turns':sum(k > 0 for k in kink),'max_turn_deg':max(kink)}

def convert(alignment_path: str | Sequence[str], vertical_path: str, output_prefix: str, use_turn: bool=False, cant: float=0.0, progress: ProgressCallback|None=None,
            alignment_name: str|None=None, offset: float|None=None) -> ConversionResult:
    """alignment_path: 파일 하나, 또는 이어 붙일 파일 목록 ('|' 로 구분한 문자열도 된다).
    offset: TrackPosition = 측점 + offset. None 이면 0 (시점 측점이 음수일 때만 시점을 0 으로)."""
    msg = progress or (lambda s: None); warnings = []
    paths = split_paths(alignment_path) if isinstance(alignment_path, str) else list(alignment_path)
    if not paths: raise ValueError('선형 파일을 지정하세요')
    msg('선형 읽는 중...'); al = load_joined(paths, alignment_name) if len(paths) > 1 else load_alignment(paths[0], vertical_path, alignment_name)
    for _, text in getattr(al, 'joints', []): msg('  이음부 '+text)
    warnings += al.notes
    if abs(al.display_station(al.end)-al.end) > TOLERANCE: warnings.append('측점 파정이나 이음부 때문에 표시 측점이 이어지지 않습니다. CSV 의 C3DStation 은 시점부터 이어 센 측점이고, 도면의 측점은 DisplayStation 열입니다.')
    if offset is None:
        offset = max(0.0, -al.start)
        if offset: warnings.append(f'시점 측점이 음수라서 TrackPosition = 측점 + {offset:g} 로 출력했습니다.')
    if first_block(al, offset) < 0: raise ValueError('TrackPosition 이 음수가 됩니다. 측점에 더할 값을 늘리세요.')
    if al.max_step > 1.0 + 1e-6: warnings.append(f'입력 좌표 간격이 {al.max_step:g} m 입니다. 곡선 시종점 부근에서 mm~cm 오차가 생깁니다. LandXML 이나 1 m 간격 추출을 쓰세요.')
    for k, d in al.kinks: warnings.append(f'측점 {k:.2f} 에서 접선이 {d:+.3f}° 꺾입니다. 25 m 원호로는 꺾임을 만들 수 없어 그 앞뒤 블록은 최대 수십 cm 벗어납니다 (직선 통계에서는 제외).')
    msg('블록 계산 중...'); blocks = build_turn_blocks(al, offset) if use_turn else build_curve_blocks(al, progress, offset)
    if any(b.turn for b in blocks): warnings.append('.turn 을 사용했습니다. .switch 가 있는 루트에 넣으면 openBVE 가 로딩을 거부합니다. 그런 루트는 ".turn 보정" 을 끄고 변환하세요.')
    prefix=Path(output_prefix); prefix.parent.mkdir(parents=True,exist_ok=True)
    csv_path=str(prefix.with_suffix('.csv')); curve_path=str(prefix.with_suffix('.txt')); pitch_path=str(prefix.parent/'종단선형.txt'); header_path=str(prefix.parent/'시작좌표.txt')
    msg('결과 파일 저장...'); write_csv(csv_path,blocks,al); write_curve(curve_path,blocks,cant); write_pitch(pitch_path,blocks); write_header(header_path, al, offset)
    msg('저장한 파일로 검증...'); start, written = read_output(header_path, curve_path, pitch_path); final = validation(al, start, written, offset)
    if final['max_turn_deg'] > 0.57: warnings.append(f"최대 .turn 이 {final['max_turn_deg']:.3f}° 입니다. openBVE 는 0.57° 를 넘는 .turn 주변 궤적을 곡선으로 다듬어 좌표가 달라질 수 있습니다.")
    if not use_turn and final['max_xy_m'] > SHORT_CURVE_LIMIT and not any(abs(final['max_xy_track_position']-offset-k) < 3*BLOCK for k, _ in [*al.kinks, *getattr(al, 'joints', [])]):
        warnings.append(f"TrackPosition {final['max_xy_track_position']:g} 부근의 짧은 곡선에서 {final['max_xy_m']*1000:.0f} mm 벗어납니다. 측점에 더할 값을 몇 m 바꾸면 블록 경계가 옮겨져 줄어들 수 있습니다.")
    nodes = [BVENode(r[0], b.c3d_station, r[1], r[2], r[3], math.degrees(r[4])%360) for r, b in zip(integrate(*start, written), blocks)]
    msg('완료')
    return ConversionResult(nodes,blocks,final,csv_path,curve_path,pitch_path,header_path,warnings)

# ---------------------------------------------------------------- GUI
import queue, threading, traceback
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Civil 3D → BVE 선형 변환기')
        self.geometry('820x620'); self.minsize(760,560)
        self.q=queue.Queue(); self.worker=None
        self.horizontal=tk.StringVar(); self.vertical=tk.StringVar(); self.output=tk.StringVar(value=r'c:\temp\평면선형')
        self.use_turn=tk.BooleanVar(value=False); self.cant=tk.DoubleVar(value=0.0); self.offset=tk.StringVar(); self.alignment=tk.StringVar(); self.status=tk.StringVar(value='대기 중')
        self._build(); self.after(100,self._poll)

    def _build(self):
        root=ttk.Frame(self,padding=14); root.pack(fill='both',expand=True); root.columnconfigure(1,weight=1); root.rowconfigure(7,weight=1)
        ttk.Label(root,text='Civil 3D → BVE 실제선형 변환',font=('',16,'bold')).grid(row=0,column=0,columnspan=3,sticky='w',pady=(0,14))
        self._file_row(root,1,'선형 (LandXML / CSV / 보고서, 여러 개면 이어 붙임)',self.horizontal,self._pick_horizontal)
        self._file_row(root,2,'종단 표고차 보고서 (수평 보고서일 때만)',self.vertical,self._pick_vertical)
        ttk.Label(root,text='출력 Prefix').grid(row=3,column=0,sticky='w',pady=6); ttk.Entry(root,textvariable=self.output).grid(row=3,column=1,sticky='ew',padx=8); ttk.Button(root,text='선택...',command=self._pick_output).grid(row=3,column=2)
        opt=ttk.LabelFrame(root,text='변환 옵션',padding=10); opt.grid(row=4,column=0,columnspan=3,sticky='ew',pady=10)
        ttk.Checkbutton(opt,text='.turn 보정 (곡선도 1 mm 이내, .switch 루트에는 사용 불가)',variable=self.use_turn).pack(side='left',padx=(0,20)); ttk.Label(opt,text='Cant').pack(side='left'); ttk.Entry(opt,textvariable=self.cant,width=10).pack(side='left',padx=6); ttk.Label(opt,text='BVE Block = 25 m (고정)').pack(side='right')
        sel=ttk.Frame(opt); sel.pack(side='top',fill='x',pady=(0,8),before=opt.winfo_children()[0]); ttk.Label(sel,text='LandXML 선형').pack(side='left')
        self.names=ttk.Combobox(sel,textvariable=self.alignment,state='readonly',width=34); self.names.pack(side='left',padx=6)
        ttk.Label(sel,text='측점에 더할 값 (비우면 자동)').pack(side='left',padx=(14,0)); ttk.Entry(sel,textvariable=self.offset,width=10).pack(side='left',padx=6)
        bar=ttk.Frame(root); bar.grid(row=5,column=0,columnspan=3,sticky='ew',pady=(0,8)); bar.columnconfigure(1,weight=1)
        self.run_btn=ttk.Button(bar,text='변환 실행',command=self._run); self.run_btn.grid(row=0,column=0,padx=(0,10)); self.pb=ttk.Progressbar(bar,mode='indeterminate'); self.pb.grid(row=0,column=1,sticky='ew'); ttk.Label(bar,textvariable=self.status).grid(row=0,column=2,padx=(10,0))
        ttk.Label(root,text='실행 결과').grid(row=6,column=0,columnspan=3,sticky='w')
        self.log=tk.Text(root,height=20,wrap='word',font=('Consolas',10)); self.log.grid(row=7,column=0,columnspan=3,sticky='nsew',pady=(5,0)); sy=ttk.Scrollbar(root,orient='vertical',command=self.log.yview); sy.grid(row=7,column=3,sticky='ns'); self.log.configure(yscrollcommand=sy.set)

    def _file_row(self,parent,row,label,var,cmd):
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky='w',pady=6); ttk.Entry(parent,textvariable=var).grid(row=row,column=1,sticky='ew',padx=8); ttk.Button(parent,text='찾기...',command=cmd).grid(row=row,column=2)
    def _pick_horizontal(self):
        p=filedialog.askopenfilenames(title='선형 파일 (여러 개 선택하면 이어 붙입니다)',filetypes=[('LandXML / CSV / XLS','*.xml *.csv *.xls'),('All files','*.*')]);
        if p:self.horizontal.set(' | '.join(p)); self._load_names()
    def _load_names(self):
        try: lists=[alignment_names(p) for p in split_paths(self.horizontal.get())]
        except (OSError,ET.ParseError): lists=[]
        names=list(dict.fromkeys(n for x in lists if len(lists)==1 or len(x)>1 for n in x))     # 이어 붙일 때는 골라야 하는 이름만
        self.names.configure(values=names)
        if self.alignment.get() not in names: self.alignment.set(names[0] if names else '')
    def _pick_vertical(self):
        p=filedialog.askopenfilename(title='종단 표고차 보고서',filetypes=[('Civil report','*.xls *.csv'),('All files','*.*')]);
        if p:self.vertical.set(p)
    def _pick_output(self):
        p=filedialog.asksaveasfilename(title='출력 Prefix 선택',initialfile='평면선형',defaultextension='',filetypes=[('Output prefix','*.*')]);
        if p:self.output.set(str(Path(p).with_suffix('')))
    def _append(self,s): self.log.insert('end',s+'\n'); self.log.see('end')
    def _run(self):
        if self.worker and self.worker.is_alive(): return
        h,v,o=self.horizontal.get().strip(),self.vertical.get().strip(),self.output.get().strip()
        if not h or not o: messagebox.showwarning('입력 확인','선형 파일과 출력 Prefix를 지정하세요.'); return
        if self.alignment.get() not in self.names.cget('values'): self._load_names()
        try: offset=float(self.offset.get()) if self.offset.get().strip() else None
        except ValueError: messagebox.showwarning('입력 확인','측점에 더할 값은 숫자여야 합니다.'); return
        name=self.alignment.get() or None
        self.log.delete('1.0','end'); self.run_btn.state(['disabled']); self.pb.start(12); self.status.set('계산 중...')
        self.worker=threading.Thread(target=self._work,args=(h,v,o,name,offset),daemon=True); self.worker.start()
    def _work(self,h,v,o,name,offset):
        try:
            r=convert(h,v,o,use_turn=self.use_turn.get(),cant=self.cant.get(),progress=lambda s:self.q.put(('log',s)),alignment_name=name,offset=offset)
            self.q.put(('done',r))
        except Exception:
            self.q.put(('error',traceback.format_exc()))
    def _fmt_metrics(self,m):
        return (f'25 m 노드 ({m["nodes"]}개)\n  최대 평면오차 : {m["max_xy_m"]*1000:.3f} mm @ Track {m["max_xy_track_position"]:g} m   RMS {m["rms_xy_m"]*1000:.3f} mm   종점 {m["end_xy_m"]*1000:.3f} mm\n'
                f'  {TOLERANCE*1000:g} mm 초과 : {m["over_tolerance"]}개\n  최대 표고오차 : {m["max_z_m"]*1000:.3f} mm\n'
                f'블록 내부 (25 m 원호 1개/구배 1개의 한계)\n  평면 최대 {m["inner_max_xy_m"]*1000:.1f} mm, 99% {m["inner_p99_xy_m"]*1000:.1f} mm   표고 최대 {m["inner_max_z_m"]*1000:.1f} mm\n'
                f'직선 블록 ({m["straight_blocks"]}개)\n  방위각오차 최대 {m["straight_max_bearing_deg"]:.6f}°   평면오차 최대 {m["straight_max_xy_m"]*1000:.3f} mm\n'
                f'.turn : {m["turns"]}개, 최대 {m["max_turn_deg"]:.3f}°')
    def _poll(self):
        try:
            while True:
                typ,data=self.q.get_nowait()
                if typ=='log': self._append(data)
                elif typ=='done':
                    self.pb.stop(); self.run_btn.state(['!disabled']); self.status.set('완료')
                    self._append(''); self._append(f'nodes: {len(data.nodes)}  blocks: {len(data.blocks)}'); self._append(self._fmt_metrics(data.final)); [self._append('경고: '+w) for w in data.warnings]; self._append(''); self._append('출력 파일:'); self._append('  '+data.csv_path); self._append('  '+data.curve_path); self._append('  '+data.pitch_path); self._append('  '+data.header_path)
                    messagebox.showinfo('완료','BVE 선형 변환이 완료되었습니다.')
                elif typ=='error':
                    self.pb.stop(); self.run_btn.state(['!disabled']); self.status.set('오류'); self._append(data); messagebox.showerror('변환 오류','변환 중 오류가 발생했습니다. 실행 결과 창을 확인하세요.')
        except queue.Empty: pass
        self.after(100,self._poll)

if __name__=='__main__': App().mainloop()
