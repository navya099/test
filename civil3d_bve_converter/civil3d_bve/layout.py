"""배선: 부본선 LandXML 을 본선 기준의 .rail 구문으로 바꾼다.

openBVE 는 블록 시작점에서 그 블록 원호의 현에 직각으로 X 만큼 떨어진 곳에 .rail 을 놓고, 블록 사이는 직선으로 잇는다.
그래서 설계 본선이 아니라 BVE 로 옮긴 본선의 노드에서 직각으로 부본선까지 잰다.
"""
from __future__ import annotations
import math, os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence
import numpy as np

from .core import BLOCK, ConversionResult, LandXMLAlignment, PathLike, ProgressCallback, alignment_names, arc, run_length, split_paths

CONNECT = 0.5           # 끝점이 다른 선로에서 이보다 가까우면 그 선로에 붙은 것으로 본다 [m]
PARALLEL = 0.13         # 한 블록에서 본선과의 거리가 이보다 적게 변하면 나란한 것으로 본다 (약 0.3°) [m]
REACH = 500.0           # 부본선 양 끝이 본선에서 이보다 멀면 거부한다 [m]
DIGITS = 4

@dataclass
class RailPoint:
    track_position: float; x: float; y: float
    station: float          # 부본선 측점. 부본선 밖이면 끝 접선을 연장한 값
    inside: bool            # 이 노드에 부본선이 실제로 있는지

@dataclass
class Siding:
    name: str; rail: int; alignment: LandXMLAlignment
    points: list[RailPoint]     # 마지막 점이 .railend
    final: dict                 # max_xy_m, max_z_m(종단이 없으면 None), inner_max_xy_m

@dataclass
class LayoutResult:
    sidings: list[Siding]; text: str; warnings: list[str]; path: str = ''

    def save(self, path: PathLike) -> str:
        p = Path(path); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(self.text, encoding='utf-8'); self.path = str(p); return self.path

    def summary(self) -> str:
        out = [f'배선 ({len(self.sidings)}개 선로)']
        for s in self.sidings:
            z = '종단 없음' if s.final['max_z_m'] is None else f'표고 {s.final["max_z_m"]*1000:.3f} mm'
            out.append(f'  .rail {s.rail} {s.name}: {s.points[0].track_position:g}~{s.points[-1].track_position:g}   노드 최대 {s.final["max_xy_m"]*1000:.3f} mm, {z}, 노드 사이 {s.final["inner_max_xy_m"]*1000:.0f} mm')
        return '\n'.join(out)

class _Frames:
    """본선 노드마다 .rail 이 쓰는 원점과 방향."""
    def __init__(self, main: ConversionResult):
        self.track = np.array([b.track_position for b in main.blocks]); nodes = main.nodes[:len(main.blocks)]
        self.n = np.array([p.northing for p in nodes]); self.e = np.array([p.easting for p in nodes]); self.z = np.array([p.elevation for p in nodes])
        self.a = np.array([math.radians(p.bearing_deg)+math.atan(b.turn)+arc(b.radius, run_length(b.pitch))[1] for p, b in zip(nodes, main.blocks)])

    def __len__(self): return len(self.track)

    def nearest(self, n, e):
        d = np.hypot(self.n-n, self.e-e); i = int(np.argmin(d)); return i, float(d[i])

    def cross(self, al, i, s):
        """노드 i 의 직각선이 선형과 만나는 (측점, 오른쪽 거리). s 는 측점의 첫 추정값. 만나지 않으면 None."""
        c, d = math.cos(self.a[i]), math.sin(self.a[i])
        for _ in range(30):
            n, e, a = al.plan(s); slope = math.cos(a-self.a[i])
            if abs(slope) < 0.05: return None
            step = ((n-self.n[i])*c+(e-self.e[i])*d)/slope; s -= step
            if abs(step) < 1e-9: break
        else: return None
        n, e, _ = al.plan(s); return s, -(n-self.n[i])*d+(e-self.e[i])*c

    def place(self, i, x, y=0.0):
        return self.n[i]-x*math.sin(self.a[i]), self.e[i]+x*math.cos(self.a[i]), self.z[i]+y

def _points(fr: _Frames, al) -> list[RailPoint]:
    """부본선이 걸친 노드와 그 양옆 노드 하나씩. 끝의 x 는 접선을 연장한 값이다."""
    ends = [fr.nearest(*al.plan(s)[:2]) for s in (al.start, al.end)]
    for (_, d), s in zip(ends, (al.start, al.end)):
        if d > REACH: raise ValueError(f'측점 {s:.1f} 끝이 본선에서 {d:.0f} m 떨어져 있습니다')
    (k0, _), (k1, _) = ends
    sign = 1 if k1 > k0 or (k1 == k0 and math.cos(al.bearing(al.start)-fr.a[k0]) > 0) else -1     # -1: 본선과 반대로 그린 선형
    first, last = (al.start, al.end) if sign > 0 else (al.end, al.start); lo, hi = min(k0, k1), max(k0, k1)
    found = {}
    def at(i, guess):
        if i not in found:
            hit = fr.cross(al, i, guess)
            if hit is None: raise ValueError(f'TrackPosition {fr.track[i]:g} 에서 본선의 직각선과 만나지 않습니다')
            found[i] = hit
        return found[i]
    before = lambda i: sign*(at(i, first)[0]-first) <= 1e-6      # 노드 i 가 시작점 이전
    after = lambda i: sign*(last-at(i, last)[0]) <= 1e-6
    while lo > 0 and not before(lo): lo -= 1
    while lo+1 < len(fr) and before(lo+1): lo += 1
    if hi != lo: found.pop(hi, None)        # 시작점 쪽에서 추정한 값은 버리고 끝점 쪽에서 다시 구한다
    while hi+1 < len(fr) and not after(hi): hi += 1
    while hi-1 > lo and after(hi-1): hi -= 1
    if lo >= hi: raise ValueError('본선 범위 밖에 있습니다')
    at(hi, last); s = at(lo, first)[0]
    for i in range(lo+1, hi): found.pop(i, None); s = at(i, s+sign*BLOCK)[0]
    out = []
    for i in range(lo, hi+1):
        s, x = found[i]; inside = al.start-1e-6 <= s <= al.end+1e-6
        out.append(RailPoint(float(fr.track[i]), float(x), float(al.elevation(s)-fr.z[i]) if al.pvi else 0.0, float(s), inside))
    return out

def _trim(main, sidings):
    """역 도면이 본선과 조금 어긋나, 합류한 뒤에도 본선과 겹친 채 나란히 가는 끝부분을 잘라 합류점에서 끝낸다."""
    for s in sidings:
        for k in (0, -1):
            P = s.points if k else s.points[::-1]; p = P[-1]; al = s.alignment
            if p.inside or not 0.05 < abs(p.x) <= CONNECT: continue
            edge = al.start if abs(p.station-al.start) < abs(p.station-al.end) else al.end
            if _distance(main.alignment, *al.plan(edge)[:2]) > CONNECT: continue
            i = len(P)-1
            while i > 1 and abs(P[i-1].x) <= CONNECT and abs(P[i].x-P[i-1].x) <= PARALLEL: i -= 1
            if i == len(P)-1: continue
            P = P[:i+1]; P[-1].x = P[-1].y = 0.0; P[-1].inside = False; s.points = P if k else P[::-1]

def _attach(fr: _Frames, main, sidings):
    """부본선 밖으로 나간 첫/끝 노드는, 끝점이 본선이나 다른 부본선에 붙어 있으면 그 선로 위에 놓는다.
    두 부본선의 끝이 세 번째 선로 위에서 만나면, 서로가 아니라 그곳을 지나가는 선로에 붙인다."""
    fixes = []
    for s in sidings:
        for k in (0, -1):
            p = s.points[k]
            if p.inside: continue
            al = s.alignment; edge = al.start if abs(p.station-al.start) < abs(p.station-al.end) else al.end; n, e, _ = al.plan(edge)
            best = None
            for other in [None, *(o for o in sidings if o is not s)]:
                ref = main.alignment if other is None else other.alignment; d = _distance(ref, n, e)
                if d > CONNECT: continue
                if other is not None and min(math.hypot(*(a-b for a, b in zip(ref.plan(t), (n, e)))) for t in (ref.start, ref.end)) < 0.1: d += 0.1     # 끝끼리 만나는 선로는 나중에
                if best and d >= best[0]: continue
                if other is None: best = (d, 0.0, 0.0)
                else:
                    q = next((q for q in other.points if q.track_position == p.track_position and q.inside), None)
                    if q: best = (d, q.x, q.y if al.pvi or other.alignment.pvi else 0.0)
            if best: fixes.append((p, best[1], best[2]))
    for p, x, y in fixes: p.x, p.y = x, y

def _distance(al, n, e):
    S = np.linspace(al.start, al.end, max(2, int((al.end-al.start)/BLOCK)+2)); P = np.array([al.plan(s)[:2] for s in S]); s = float(S[int(np.argmin(np.hypot(P[:, 0]-n, P[:, 1]-e)))])
    for _ in range(20):
        pn, pe, a = al.plan(s); s = min(max(s+(n-pn)*math.cos(a)+(e-pe)*math.sin(a), al.start), al.end)
    pn, pe, _ = al.plan(s); return math.hypot(n-pn, e-pe)

def rail_text(sidings: Sequence[Siding], rail_type: int | None = 0) -> str:
    out = []; num = lambda v: f'{round(v, DIGITS)+0.0:.{DIGITS}f}'.rstrip('0').rstrip('.')
    for s in sidings:
        out.append(f',;{s.name}\n')
        for i, p in enumerate(s.points):
            last = i == len(s.points)-1; kind = '' if i or rail_type is None else str(rail_type)
            out.append(f'{p.track_position:g},.railend {s.rail};{num(p.x)};{num(p.y)};\n' if last else f'{p.track_position:g},.rail {s.rail};{num(p.x)};{num(p.y)};{kind};\n')
    return ''.join(out)

def read_rails(text: str) -> dict[int, list[tuple[float, float, float]]]:
    """.rail/.railend 구문을 다시 읽은 {번호: [(track, x, y)]}."""
    out = {}
    for line in text.splitlines():
        if line.startswith(','): continue
        pos, cmd = line.split(',', 1); v = cmd.split(None, 1)[1].split(';'); out.setdefault(int(v[0]), []).append((float(pos), float(v[1]), float(v[2])))
    return out

def _validate(fr: _Frames, s: Siding, written) -> dict:
    """출력한 구문이 놓는 좌표와 부본선 설계의 차이."""
    at = {float(t): i for i, t in enumerate(fr.track)}; al = s.alignment; P = [fr.place(at[t], x, y) for t, x, y in written]; xy = [0.0]; dz = [0.0]; inner = [0.0]
    def off(n, e, guess):
        t = guess
        for _ in range(8): pn, pe, a = al.plan(t); t += (n-pn)*math.cos(a)+(e-pe)*math.sin(a)
        pn, pe, _ = al.plan(t); return t, math.hypot(n-pn, e-pe)
    for i, (p, q) in enumerate(zip(s.points, P)):
        if p.inside:
            t, d = off(q[0], q[1], p.station); xy.append(d)
            if al.pvi: dz.append(abs(q[2]-al.elevation(t)))
        if i+1 < len(P):
            for j in range(1, int(BLOCK)):
                u = j/BLOCK; t, d = off(q[0]+u*(P[i+1][0]-q[0]), q[1]+u*(P[i+1][1]-q[1]), p.station+u*(s.points[i+1].station-p.station))
                if al.start <= t <= al.end: inner.append(d)
    return {'max_xy_m': max(xy), 'max_z_m': max(dz) if al.pvi else None, 'inner_max_xy_m': max(inner)}

def _same(a, b) -> bool:
    """두 선형이 같은 선인지. 본선이 배선 파일에 같이 들어 있으면 건너뛰기 위함이다."""
    parts = getattr(b, 'parts', [b]); near = lambda p, q: math.hypot(p[0]-q[0], p[1]-q[1]) < 1e-3
    return any(near(a.plan(a.start), p.plan(p.start)) and near(a.plan(a.end), p.plan(p.end)) and near(a.plan((a.start+a.end)/2), p.plan((p.start+p.end)/2)) for p in parts)

def convert_layout(main: ConversionResult, source: PathLike | Sequence[PathLike], output: PathLike | None = None, *, first_rail: int = 1,
                   rails: Mapping[str, int] | None = None, rail_type: int | None = 0, progress: ProgressCallback | None = None) -> LayoutResult:
    """source 의 LandXML 에 든 모든 선형을 본선 main 기준의 .rail 로 바꾼다. 본선과 같은 선형은 건너뛴다.
    rails: {선형 이름: .rail 번호}. 없는 선형은 first_rail 부터 빈 번호를 차례로 쓴다. rail_type: 첫 .rail 에 쓸 레일 오브젝트 번호 (None 이면 생략)."""
    msg = progress or (lambda s: None); warnings = []; rails = dict(rails or {}); sidings = []
    paths = split_paths(source) if isinstance(source, str) else [os.fspath(source)] if isinstance(source, os.PathLike) else [os.fspath(p) for p in source]
    if not paths: raise ValueError('배선 LandXML 파일을 지정하세요')
    if first_rail < 1 or any(v < 1 for v in rails.values()): raise ValueError('.rail 번호는 1 이상이어야 합니다 (0 은 본선)')
    if len(set(rails.values())) < len(rails): raise ValueError('같은 .rail 번호를 두 선로에 지정했습니다')
    msg('배선 읽는 중...'); fr = _Frames(main); seen = set(); used = set(rails.values()); number = first_rail
    for path in paths:
        for name in alignment_names(path):
            try: al = LandXMLAlignment(path, name, need_profile=False)
            except ValueError as e: raise ValueError(f'{name}: {e}') from e
            if _same(al, main.alignment): msg(f'  {name}: 본선이라 건너뜀'); continue
            if name in seen: raise ValueError(f'배선에 이름이 같은 선형이 있습니다: {name}')
            seen.add(name)
            try: points = _points(fr, al)
            except ValueError as e: raise ValueError(f'{name}: {e}') from e
            if name in rails: rail = rails[name]
            else:
                while number in used: number += 1
                rail = number; used.add(rail)
            sidings.append(Siding(name, rail, al, points, {})); warnings += al.notes
            for k in (0, -1):
                if points[k].inside and min(abs(points[k].station-al.start), abs(points[k].station-al.end)) > BLOCK: warnings.append(f'{name}: 본선이 끝나는 TrackPosition {points[k].track_position:g} 에서 잘랐습니다.')
    flat = [s.name for s in sidings if not s.alignment.pvi]
    if flat: warnings.append(f'종단이 없어 높이를 본선과 같게 (Y=0) 둔 선로: {", ".join(flat)}')
    unknown = set(rails)-seen
    if unknown: raise ValueError('배선 파일에 없는 선형 이름입니다: '+', '.join(sorted(unknown)))
    if not sidings: raise ValueError('본선 말고는 배선 파일에 선형이 없습니다')
    _trim(main, sidings); _attach(fr, main, sidings); text = rail_text(sidings, rail_type); written = read_rails(text)
    for s in sidings: s.final = _validate(fr, s, written[s.rail])
    result = LayoutResult(sidings, text, warnings)
    if output is not None:
        if Path(output).absolute() in {Path(p).absolute() for p in main.files.values()}: raise ValueError(f'배선 출력이 본선 출력 파일과 겹칩니다: {output}')
        result.save(output)
    return result
