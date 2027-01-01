"""명령줄 실행: python -m civil3d_bve 선형.xml -o out/평면선형"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path

from .core import alignment_names, convert
from .detour import apply_detours
from .layout import convert_layout

def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='civil3d-bve', description='Civil 3D LandXML 선형을 openBVE 구문(.curve/.pitch)으로 변환합니다.')
    p.add_argument('landxml', nargs='+', help='LandXML 파일. 여러 개면 끝점이 맞는 순서로 이어 붙인다. 구간 구성 파일(.txt)도 된다')
    p.add_argument('-o', '--output', metavar='PREFIX', help='출력 이름 (예: out/평면선형). 생략하면 파일을 쓰지 않고 검증만 한다')
    p.add_argument('-n', '--name', help='파일에 선형이 여러 개일 때 변환할 선형 이름')
    p.add_argument('--offset', type=float, help='측점에 더할 값 (TrackPosition = 측점 + 값)')
    p.add_argument('--turn', action='store_true', help='.turn 보정 사용 (.switch 가 있는 루트에는 쓸 수 없음)')
    p.add_argument('--cant', type=float, default=0.0, help='.curve 에 쓸 캔트 [mm] (기본 0)')
    p.add_argument('--detour', nargs=3, action='append', default=[], metavar=('XML', '시작', '끝'), help='자선 분기. 역 도면의 본선에서 이 측점 구간만 본선에 끼워 넣고, 바뀐 본선을 출력 폴더의 본선.xml 에 쓴다 (여러 번 쓸 수 있음)')
    p.add_argument('--layout', nargs='+', metavar='XML', help='배선 LandXML. 든 선형을 모두 .rail 로 바꿔 출력 폴더의 배선.txt 에 쓴다 (본선은 건너뜀)')
    p.add_argument('--rail', action='append', default=[], metavar='이름=번호', help='선로의 .rail 번호 지정 (여러 번 쓸 수 있음)')
    p.add_argument('--first-rail', type=int, default=1, metavar='N', help='지정하지 않은 선로에 차례로 붙일 첫 .rail 번호 (기본 1)')
    p.add_argument('--rail-type', type=int, default=0, metavar='N', help='첫 .rail 에 쓸 레일 오브젝트 번호 (기본 0)')
    p.add_argument('--list', action='store_true', help='파일에 든 선형 이름만 출력')
    p.add_argument('--json', action='store_true', help='결과를 JSON 으로 표준출력에 출력')
    p.add_argument('-q', '--quiet', action='store_true', help='진행 상황을 출력하지 않음')
    return p

def main(argv: list[str] | None = None) -> int:
    """종료 코드: 0 성공, 1 변환 실패, 2 인자 오류. 진행 상황, 경고, 오류는 표준오류로 나간다."""
    args = _parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):     # 콘솔 인코딩에 없는 글자 때문에 중단되지 않게
        if hasattr(stream, 'reconfigure'): stream.reconfigure(errors='replace')
    log = (lambda s: None) if args.quiet else (lambda s: print(s, file=sys.stderr))
    try:
        if args.list:
            names = {p: alignment_names(p) for p in args.landxml}
            if args.json: print(json.dumps(names))
            else: [print(n if len(names) == 1 else f'{p}\t{n}') for p, found in names.items() for n in found]
            return 0
        detours = []
        if args.detour:
            if len(args.landxml) > 1 or not args.output: raise ValueError('--detour 는 본선 파일 하나와 -o 가 필요합니다')
            merged = Path(args.output).parent/'본선.xml'; detours = apply_detours(args.landxml[0], [(p, float(a), float(b)) for p, a, b in args.detour], merged, name=args.name); args.landxml = [str(merged)]
            for d in detours: log(f'자선 분기 {d.name} {d.start:.2f}~{d.end:.2f}: 최대 {d.max_offset:+.2f} m, 본선 길이 {d.length_change:+.3f} m, 도면과 어긋남 {abs(d.gaps[0])*1000:.0f}/{abs(d.gaps[1])*1000:.0f} mm')
        r = convert(args.landxml, args.output, use_turn=args.turn, cant=args.cant, alignment_name=args.name, offset=args.offset, progress=log)
        layout = None
        if detours: r.files['main'] = args.landxml[0]
        if args.layout:
            rails = {}
            for item in args.rail:
                name, sep, number = item.rpartition('=')
                if not sep or not number.strip().isdigit(): raise ValueError(f'--rail 은 이름=번호 로 씁니다: {item}')
                rails[name.strip()] = int(number)
            layout = convert_layout(r, args.layout, Path(args.output).parent/'배선.txt' if args.output else None, first_rail=args.first_rail, rails=rails, rail_type=args.rail_type, progress=log)
            r.warnings += layout.warnings
            if layout.path: r.files['layout'] = layout.path
        elif args.rail: raise ValueError('--rail 은 --layout 과 함께 씁니다')
    except (ValueError, RuntimeError, OSError) as e:
        print(f'오류: {e}', file=sys.stderr); return 1
    if args.json:
        print(json.dumps({'validation': r.final, 'offset': r.offset, 'first_track_position': r.blocks[0].track_position, 'warnings': r.warnings, 'files': r.files,
                          'layout': [{'name': s.name, 'rail': s.rail, 'start': s.points[0].track_position, 'end': s.points[-1].track_position, **s.final} for s in layout.sidings] if layout else None}, default=lambda x: x.item()))
    else:
        print(r.summary())
        if layout: print(layout.summary())
        for path in r.files.values(): print(path)
        for w in r.warnings: print('경고: '+w, file=sys.stderr)
    return 0

if __name__ == '__main__': sys.exit(main())
