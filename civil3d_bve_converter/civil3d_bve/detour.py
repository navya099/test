"""자선 분기: 본선(rail 0)이 역에서 옆 선로로 갈라졌다가 돌아오는 구간을 원래 본선에 끼워 넣는다.

역 도면의 본선은 역 밖에서 옛 버전이거나 짧을 수 있으므로, 지정한 구간만 쓰고 나머지는 원래 본선을 그대로 둔다.
"""
from __future__ import annotations
import copy, math, os
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .core import LandXMLAlignment, PathLike, _project, _read_landxml, alignment_names, wrap_rad

GAP = 0.5               # 갈라지기 전과 돌아온 뒤의 직선이 본선과 이 거리, 각도 안에서 겹쳐야 한다. 옛 도면의 차이를 허용하는 값이다
ANGLE = math.radians(0.3)
EXACT = 1e-4            # 이보다 가까우면 도면이 본선과 정확히 이어진 것으로 보고 형상을 그대로 쓴다

@dataclass
class Detour:
    source: str
    name: str                           # 쓴 선형 이름
    start: float; end: float            # 갈라지는 점과 돌아오는 점의 원래 본선 측점
    length_change: float                # 길이 변화. 이 뒤의 연속 측점은 이만큼 밀린다
    max_offset: float                   # 원래 본선에서 가장 멀리 떨어진 거리. 오른쪽 +
    gaps: tuple[float, float]           # 도면의 직선이 본선과 어긋나 있던 거리 (맞춰서 없앰)

def _ns(root): return root.tag[:root.tag.index('}')+1] if root.tag[0] == '{' else ''
def _find(root, name): return next(a for a in root.iter(_ns(root)+'Alignment') if a.get('name', '') == name)
def _unit(a): return math.cos(a), math.sin(a)
def _node(ns, kind, points, **attr):
    g = ET.Element(ns+kind, {k: v if isinstance(v, str) else f'{v:.12f}' for k, v in attr.items()})
    for tag, p in points: ET.SubElement(g, ns+tag).text = f'{p[0]:.12f} {p[1]:.12f}'
    return g
def _line(ns, p, q): return _node(ns, 'Line', (('Start', p), ('End', q)), dir=math.degrees(math.atan2(q[0]-p[0], q[1]-p[1])) % 360, length=math.hypot(q[0]-p[0], q[1]-p[1]))

def _fillet(p, a, q, b, R):
    """점 p 방위 a 인 직선과 점 q 방위 b 인 직선에 접하는 반경 R 원호의 (시점, 중심, 종점, 길이, 회전, PI)."""
    u, v = _unit(a), _unit(b); t = wrap_rad(b-a); k = ((q[0]-p[0])*v[1]-(q[1]-p[1])*v[0])/(u[0]*v[1]-u[1]*v[0]); I = (p[0]+k*u[0], p[1]+k*u[1])
    T = R*math.tan(abs(t)/2); S = (I[0]-T*u[0], I[1]-T*u[1]); E = (I[0]+T*v[0], I[1]+T*v[1]); rot = 1 if t > 0 else -1
    return S, (S[0]-rot*R*u[1], S[1]+rot*R*u[0]), E, R*abs(t), rot, I

def _splice(root, name, source, start, end) -> Detour:
    """역 도면에서 이 구간을 갈라졌다 돌아오는 선형을 찾아 끼운다. 본선과 이름이 같은 것을 먼저 본다."""
    names = sorted(alignment_names(source), key=lambda n: n != name); errors = []; fits = []
    for n in names:
        try: _splice_one(copy.deepcopy(root), name, source, n, start, end)
        except ValueError as e: errors.append(e); continue
        if n == name: fits = [n]; break
        fits.append(n)
    if not fits: raise ValueError('\n'.join(map(str, errors)))
    if len(fits) > 1: raise ValueError(f'{os.path.basename(source)}: 갈라졌다 돌아오는 선형이 여러 개입니다: {", ".join(fits)}')
    return _splice_one(root, name, source, fits[0], start, end)

def _splice_one(root, name, source, alt_name, start, end) -> Detour:
    ns = _ns(root); al = _find(root, name); geom = al.find(ns+'CoordGeom'); nodes = list(geom); main = LandXMLAlignment(root, name)
    oroot = _read_landxml(source); ons = _ns(oroot); alt = LandXMLAlignment(oroot, alt_name, need_profile=False); anodes = [copy.deepcopy(g) for g in _find(oroot, alt_name).find(ons+'CoordGeom')]
    for g in anodes:
        for c in g.iter(): c.tag = ns+c.tag[len(ons):]
    label = f'{os.path.basename(source)} {alt_name}'
    if not main.start <= start < end <= main.end: raise ValueError(f'{label}: 구간 {start:g}~{end:g} 이 본선 {main.start:.1f}~{main.end:.1f} 밖입니다')
    side = []
    for s in (start, end):          # 구간 양 끝에서 두 선형이 모두 직선이고 겹치는지
        n, e, a = main.plan(s); i = max(k for k, x in enumerate(main.elements) if x[0] <= s+1e-9); best = None
        for k, x in enumerate(alt.elements):
            if x[2] != 'Line': continue
            P = alt.plan_at(k, 0); b = P[2]; along = (n-P[0])*math.cos(b)+(e-P[1])*math.sin(b); off = -(n-P[0])*math.sin(b)+(e-P[1])*math.cos(b)
            if -1e-6 <= along <= x[1]+1e-6 and abs(off) <= GAP and abs(wrap_rad(a-b)) <= ANGLE: best = (k, off, abs(off) <= EXACT and abs(wrap_rad(a-b)) <= 1e-6)
        if main.elements[i][2] != 'Line' or best is None: raise ValueError(f'{label}: 측점 {s:g} 에서 원래 본선과 역 도면의 본선이 직선으로 겹치지 않습니다. 갈라지기 직전과 돌아온 직후의 직선 위 측점을 지정하세요')
        side.append((i, *best))
    (i0, k0, g0, e0), (i1, k1, g1, e1) = side
    if k1-k0 < 4: raise ValueError(f'{label}: {start:g}~{end:g} 에 갈라졌다 돌아오는 선형이 없습니다')
    mid = anodes[k0+1:k1]
    def refit(c, l, forward):
        """본선에 닿는 곡선을 같은 반경으로 본선 직선에 다시 접하게 한다."""
        if alt.elements[c][2] != 'Curve' or alt.elements[l][2] != 'Line': raise ValueError(f'{label}: 본선에 닿는 부분은 원곡선과 직선이어야 합니다')
        m = main.plan_at(i0 if forward else i1, 0); q = alt.plan_at(l, 0); R = alt.elements[c][6][0]
        f = _fillet(m[:2], m[2], q[:2], q[2], R) if forward else _fillet(q[:2], q[2], m[:2], m[2], R)
        if f[4] != alt.elements[c][3]: raise ValueError(f'{label}: 본선에 닿는 곡선을 맞출 수 없습니다')
        return f, _node(ns, 'Curve', (('Start', f[0]), ('Center', f[1]), ('End', f[2]), ('PI', f[5])), rot='cw' if f[4] > 0 else 'ccw', crvType='arc', radius=R, length=f[3], delta=math.degrees(f[3]/R))
    arc = lambda c, l: alt.elements[c][2] == 'Curve' and alt.elements[l][2] == 'Line'
    # 정확히 이어진 도면은 완화곡선 중간에서 갈라져도 되고, 어긋난 도면은 본선에 닿는 원곡선을 다시 접하게 한다
    first = refit(k0+1, k0+2, True) if not e0 or arc(k0+1, k0+2) else None; last = refit(k1-1, k1-2, False) if not e1 or arc(k1-1, k1-2) else None
    start_pt = first[0][0] if first else alt.elements[k0+1][4]; end_pt = last[0][2] if last else alt.elements[k1-1][5]
    if first: mid[0] = first[1]
    if last: mid[-1] = last[1]
    if len(mid) == 3 and first and last: mid[1] = _line(ns, first[0][2], last[0][0])
    else:
        if first: mid[1] = _line(ns, first[0][2], alt.elements[k0+2][5])
        if last: mid[-2] = _line(ns, alt.elements[k1-2][4], last[0][0])
    def station(i, p): x = main.elements[i]; a = main.plan_at(i, 0)[2]; return x[0]+(p[0]-x[4][0])*math.cos(a)+(p[1]-x[4][1])*math.sin(a)
    s0, s1 = station(i0, start_pt), station(i1, end_pt); x0, x1 = main.elements[i0], main.elements[i1]
    # 정확히 겹친 도면의 직선이 본선 직선보다 길게 이어지면, 본선 직선의 끝에서 갈라지는 것으로 본다
    if e0 and s0 > x0[0]+x0[1]+1e-6: mid.insert(0, _line(ns, x0[5], start_pt)); start_pt = x0[5]; s0 = x0[0]+x0[1]
    if e1 and s1 < x1[0]-1e-6: mid.append(_line(ns, end_pt, x1[4])); end_pt = x1[4]; s1 = x1[0]
    if not (x0[0] < s0 <= x0[0]+x0[1]+1e-6 and x1[0]-1e-6 <= s1 < x1[0]+x1[1] and s0 < s1): raise ValueError(f'{label}: 갈라지거나 돌아오는 점이 본선 직선 밖입니다 ({s0:.2f}, {s1:.2f})')
    far = 0.0
    for k in range(k0+1, k1):
        for j in range(5):
            n, e, _ = alt.plan_at(k, alt.elements[k][1]*j/4); t = _project(main, n, e, min(max(s0+alt.starts[k]-alt.starts[k0+1], s0), s1)); m = main.plan(t); x = -(n-m[0])*math.sin(m[2])+(e-m[1])*math.cos(m[2])
            if abs(x) > abs(far): far = x
    shown = main.display_station(s1); change = sum(float(g.get('length')) for g in mid)-(s1-s0)
    for g in nodes: geom.remove(g)
    for g in [*nodes[:i0], _line(ns, x0[4], start_pt), *mid, _line(ns, end_pt, x1[5]), *nodes[i1+1:]]: geom.append(g)
    al.set('length', f'{main.end-main.start+change:.12f}')
    move = lambda s: s if s <= s0 else s+change if s >= s1 else s+change*(s-s0)/(s1-s0)
    for g in al.findall(ns+'StaEquation'): g.set('staInternal', repr(move(float(g.get('staInternal')))))
    eq = ET.Element(ns+'StaEquation', staAhead=repr(shown), staBack=repr(shown+change), staInternal=repr(s1+change), staIncrement='increasing'); al.insert(list(al).index(geom)+1, eq)    # 뒤쪽 도면 측점 유지
    for prof in al.iter(ns+'ProfAlign'):
        for s in (s0, s1):      # 구배가 이어지는 중간이면 종단점을 넣어 구간 밖의 표고가 바뀌지 않게 한다 (종곡선 안이면 넣을 수 없다)
            if any(abs(s-v) <= h/2+1e-6 for v, _, h in main.pvi) or not main.pvi[0][0] < s < main.pvi[-1][0]: continue
            g = ET.Element(ns+'PVI'); g.text = f'{s!r} {main.elevation(s)!r}'; prof.insert(sum(float(x.text.split()[0]) < s for x in prof), g)
        for g in prof: v = g.text.split(); g.text = ' '.join([repr(move(float(v[0]))), *v[1:]])
    return Detour(source, alt_name, s0, s1, change, far, (g0, g1))

def apply_detours(main: PathLike, detours: Sequence[tuple[PathLike, float, float]], output: PathLike, *, name: str | None = None) -> list[Detour]:
    """main 의 본선에 자선 분기 구간을 끼워 넣은 LandXML 을 output 에 쓴다. 파일에는 그 선형만 남긴다.
    detours: (역 도면 LandXML, 시작, 끝). 시작과 끝은 갈라지기 직전과 돌아온 직후 직선 위의, 원래 본선 연속 측점이다.
    역 도면의 본선은 이름이 달라도 찾는다. 돌아온 점에 파정을 넣어 그 뒤의 도면 측점은 그대로 둔다."""
    main = os.fspath(main); base = LandXMLAlignment(main, name); root = _read_landxml(main); todo = sorted(((os.fspath(p), float(a), float(b)) for p, a, b in detours), key=lambda d: d[1])
    if Path(output).absolute() in {Path(p).absolute() for p in (main, *(d[0] for d in todo))}: raise ValueError(f'출력이 입력 파일과 겹칩니다: {output}')
    if any(a[2] > b[1] for a, b in zip(todo, todo[1:])): raise ValueError('자선 분기 구간이 서로 겹칩니다')
    out = [_splice(root, base.name, *d) for d in reversed(todo)][::-1]; ns = _ns(root)     # 뒤에서부터 넣어야 앞 구간 측점이 바뀌지 않는다
    for group in root.iter(ns+'Alignments'):
        for a in list(group):
            if a.tag == ns+'Alignment' and a.get('name', '') != base.name: group.remove(a)
    if ns: ET.register_namespace('', ns[1:-1])
    p = Path(output); p.parent.mkdir(parents=True, exist_ok=True); ET.ElementTree(root).write(p, encoding='utf-8', xml_declaration=True); return out
