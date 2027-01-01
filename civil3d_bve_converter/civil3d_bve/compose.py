"""구간 구성: 여러 도면의 선형을 골라 본선(rail 0) 하나로 잇는다.

중심선만 있는 구간은 옆으로 띄워 쓰고, 종단이 없는 구간은 다른 선형의 종단을 빌려 쓴다.
구성 파일은 달리는 순서대로 한 줄에 한 구간씩 적는다. # 뒤는 설명이다.

    # LandXML ; 선형 이름 ; 옆으로 띄울 거리[m] (오른쪽 +) ; 종단 LandXML ; 종단 선형 이름
    송도오이도.xml ; 수인선-상선
    안산선.xml ; 안산선 ; -2.15
    한대앞수원.xml ; 상선 ; 0 ; 임시.xml ; 인천발KTX

앞뒤 선형이 이 구간의 중간에서 만나면 만나는 점에서 자른다.
"""
from __future__ import annotations
import math, os
from pathlib import Path
import numpy as np

from .core import JOIN_LIMIT, JoinedAlignment, LandXMLAlignment, PathLike, _project, alignment_names, wrap_rad

SAME_GRADE = 2e-5       # 이음부 앞뒤의 구배가 이만큼 안에서 같으면 종단점을 옮겨 표고를 맞춘다

def _nearest(al, n, e):
    """(가장 가까운 측점, 오른쪽 횡거리). 시종점 밖은 접선 연장으로 잰다."""
    S = np.linspace(al.start, al.end, max(2, int((al.end-al.start)/25)+2)); P = np.array([al.plan(s)[:2] for s in S])
    s = float(S[int(np.argmin(np.hypot(P[:, 0]-n, P[:, 1]-e)))])
    for _ in range(4): s = _project(al, n, e, s)
    p = al.plan(s); return s, -(n-p[0])*math.sin(p[2])+(e-p[1])*math.cos(p[2])

class Section:
    """선형의 [first, last] 구간을 옆으로 side 만큼 띄운 선. 측점은 0 부터 실제 길이로 센다.
    띄운 선의 길이는 s = t - side*(방위각 변화) 로 정확히 계산되므로 완화곡선도 근사하지 않는다."""
    def __init__(self, base: LandXMLAlignment, side=0.0, profile: LandXMLAlignment | None = None):
        self.base, self.side, self.name = base, side, base.name; self.source = profile or base
        self.turned = [0.0]     # 요소 시작점까지의 누적 회전
        for i, e in enumerate(base.elements):
            d = wrap_rad(base.plan_at(i, e[1])[2]-base.plan_at(i, 0)[2]); d += wrap_rad(base.plan_at(i+1, 0)[2]-base.plan_at(i, e[1])[2]) if i+1 < len(base.elements) else 0.0
            if e[2] == 'Curve' and abs(e[1]/e[6][0]) >= math.pi: raise ValueError(f'{self.name}: 180° 이상 도는 원곡선은 지원하지 않습니다')
            if e[2] == 'Curve' and side*e[3] >= e[6][0]: raise ValueError(f'{self.name}: 반경 {e[6][0]:g} m 곡선을 안쪽으로 {abs(side):g} m 띄울 수 없습니다')
            self.turned.append(self.turned[-1]+d)
        if side and base.kinks: raise ValueError(f'{self.name}: 꺾인 곳이 있는 선형은 띄울 수 없습니다')
        self.cut(base.start, base.end)

    def _turn(self, t):
        b = self.base; i = min(max(int(np.searchsorted(b.starts, t, side='right'))-1, 0), len(b.elements)-1)
        return self.turned[i]+wrap_rad(b.plan(t)[2]-b.plan_at(i, 0)[2])

    def cut(self, first, last):
        self.first, self.last, self.start = first, last, 0.0; self.end = self.from_base(last)
        self.kinks = [(self.from_base(k), d) for k, d in self.base.kinks if first+1e-6 < k < last-1e-6]; self.notes = []; return self

    def from_base(self, t): return float(t-self.first-self.side*(self._turn(t)-self._turn(self.first)))

    def to_base(self, s):
        t = self.first+s
        for _ in range(30):
            d = s-self.from_base(t); t += d
            if abs(d) < 1e-10: break
        return t

    def plan(self, s):
        n, e, a = self.base.plan(self.to_base(s) if self.side else self.first+s); return n-self.side*math.sin(a), e+self.side*math.cos(a), a

    def bearing(self, s): return self.plan(s)[2]
    def is_straight(self, s0, s1): return self.base.is_straight(self.to_base(s0), self.to_base(s1))
    def display_station(self, s): return self.base.display_station(self.to_base(s))

    def load_profile(self):
        """종단점을 이 구간의 측점으로 옮긴다. 다른 선형의 종단은 그 선형의 직각 방향으로 옮긴다."""
        src = self.source
        if not src.pvi: raise ValueError(f'{self.name}: 종단이 없습니다. 종단을 빌려 올 LandXML 을 넷째 칸에 적으세요')
        if src is self.base: put = self.from_base; ends = self.first, self.last
        else:
            put = lambda u: _nearest(self, *src.plan(u)[:2])[0]; ends = [_nearest(src, *self.plan(s)[:2])[0] for s in (0.0, self.end)]
            if ends[0] >= ends[1]: raise ValueError(f'{self.name}: 종단 선형 {src.name} 과 진행 방향이 다릅니다')
        for u in ends:
            for s, _, h in src.pvi:
                if h and abs(u-s) < h/2-1e-6: raise ValueError(f'{self.name}: 이음부가 종곡선 안에 있습니다 (종단 측점 {u:.1f})')
        if ends[0] < src.pvi[0][0]-1 or ends[1] > src.pvi[-1][0]+1: self.notes.append(f'{self.name}: 종단 {src.name} 이 {src.pvi[0][0]:.1f}~{src.pvi[-1][0]:.1f} 뿐입니다. 없는 구간은 끝 구배를 연장했습니다.')
        inner = [(put(s), z, h) for s, z, h in src.pvi if ends[0]+1e-3 < s < ends[1]-1e-3]
        self._set([(0.0, src.elevation(ends[0]), 0.0), *inner, (self.end, src.elevation(ends[1]), 0.0)])

    def _set(self, pvi): self.pvi = pvi; self.pvs = np.array([p[0] for p in pvi])
    elevation = LandXMLAlignment.elevation

class ComposedAlignment(JoinedAlignment):
    """구간들을 이은 본선. 종단은 이어진 측점의 종단점 목록(pvi) 하나로 합친다."""
    def __init__(self, sections):
        super().__init__(sections, [s.name for s in sections])
        if [id(p) for p in self.parts] != [id(s) for s in sections]: raise ValueError('구간이 적은 순서대로 이어지지 않습니다')
        edges = [self.start, *self.bounds]; pvi = [(s+e, z, h) for p, e in zip(self.parts, edges) for s, z, h in p.pvi]
        self.notes = [x for p in self.parts for x in p.notes]; self.moved = []      # [(이음부, 옮기기 전 종단점 측점, 옮긴 뒤, 표고차)]
        for at, (_, text) in zip(self.bounds, self.joints):
            i = max(k for k, p in enumerate(pvi) if p[0] <= at+1e-6 and k+1 < len(pvi) and pvi[k+1][0] >= at-1e-6 and abs(p[0]-at) < 1e-6)
            a, b = (pvi[i-1], pvi[i]) if abs(pvi[i-1][0]-at) < 1e-6 else (pvi[i], pvi[i+1]); i = pvi.index(a); dz = b[1]-a[1]
            g = lambda j: (pvi[j+1][1]-pvi[j][1])/(pvi[j+1][0]-pvi[j][0]); after = g(i+1)
            if abs(dz) > 1e-6:
                last = pvi[i-1]; prev = pvi[i-2] if i > 1 else None; x = None
                if prev and abs(g(i-1)-after) < SAME_GRADE and abs(g(i-2)-after) > SAME_GRADE:     # 두 구배선의 교점
                    into = g(i-2); x = (b[1]-after*(b[0]-prev[0])-prev[1])/(into-after)+prev[0]
                if x is None or not prev[0]+(prev[2]+last[2])/2 <= x <= at-last[2]/2:
                    self.notes.append(f'이음부 {text}. 표고차를 없애지 못했습니다. 도면의 종단을 확인하세요.'); dz = None
                else: self.moved.append((at, last[0], x, dz)); pvi[i-1] = (x, prev[1]+into*(x-prev[0]), last[2])
            pvi[i:i+2] = [b] if dz is not None else [(a[0]-1e-3, a[1], 0.0), b]
        # 구배가 바뀌지 않는 점은 뺀다
        keep = [p for k, p in enumerate(pvi) if k in (0, len(pvi)-1) or p[2] or abs((p[1]-pvi[k-1][1])/(p[0]-pvi[k-1][0])-(pvi[k+1][1]-p[1])/(pvi[k+1][0]-p[0])) > 1e-7]
        self.pvi = keep; self.pvs = np.array([p[0] for p in keep])
        for at, old, new, dz in self.moved: self.notes.append(f'측점 {at:.1f} 이음부의 표고차 {dz*1000:.0f} mm 를 없애려고 종단점을 {old:.1f} 에서 {new:.1f} 로 옮겼습니다 (구배는 그대로).')
        for (at, text), ok, p, q in zip(self.joints, self.smooth, self.parts, self.parts[1:]):
            if not ok: self.notes.append(f'이음부 {text}. 두 선형의 평면이 정확히 맞닿지 않습니다.')
    elevation = LandXMLAlignment.elevation

def read_sections(path: PathLike) -> list[Section]:
    folder = Path(path).parent; cache = {}; out = []
    def load(file, name, need):
        p = os.fspath(folder/file.replace('\\', '/')); key = p, name
        if key not in cache:
            names = alignment_names(p)
            if name and name not in names: raise ValueError(f'{file} 에 선형 {name} 이(가) 없습니다. 있는 선형: {", ".join(names)}')
            cache[key] = LandXMLAlignment(p, name or None, need_profile=need)
        return cache[key]
    for number, line in enumerate(Path(path).read_text(encoding='utf-8-sig').splitlines(), 1):
        v = [x.strip() for x in line.split('#', 1)[0].split(';')]
        if not any(v): continue
        v += ['']*(5-len(v))
        try: out.append(Section(load(v[0], v[1], False), float(v[2] or 0), load(v[3], v[4], True) if v[3] else None))
        except (ValueError, OSError) as e: raise type(e)(f'{Path(path).name} {number}행: {e}') from e
    if not out: raise ValueError(f'{Path(path).name}: 구간이 없습니다')
    return out

def load_composition(path: PathLike) -> ComposedAlignment:
    """구성 파일을 읽어 본선을 만든다. convert() 와 명령줄에 구성 파일(.txt)을 주면 이 함수를 쓴다."""
    parts = read_sections(path)
    for a, b in zip(parts, parts[1:]):      # 만나는 점에서 자른다: 앞 구간의 끝이 뒤 구간 위에 있거나, 뒤 구간의 시작이 앞 구간 위에 있다
        tail, head = _nearest(a, *b.plan(0.0)[:2]), _nearest(b, *a.plan(a.end)[:2])
        if abs(tail[1]) <= JOIN_LIMIT and 0 < tail[0] < a.end-1e-4: a.cut(a.first, a.to_base(tail[0]))
        elif abs(head[1]) <= JOIN_LIMIT and 1e-4 < head[0] < b.end: b.cut(b.to_base(head[0]), b.last)
    for p in parts: p.load_profile()
    return ComposedAlignment(parts)
