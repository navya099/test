"""명령줄 실행: python -m civil3d_bve 선형.xml -o out/평면선형"""
from __future__ import annotations
import argparse, json, sys

from .core import alignment_names, convert

def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='civil3d-bve', description='Civil 3D LandXML 선형을 openBVE 구문(.curve/.pitch)으로 변환합니다.')
    p.add_argument('landxml', nargs='+', help='LandXML 파일. 여러 개면 끝점이 맞는 순서로 이어 붙인다')
    p.add_argument('-o', '--output', metavar='PREFIX', help='출력 이름 (예: out/평면선형). 생략하면 파일을 쓰지 않고 검증만 한다')
    p.add_argument('-n', '--name', help='파일에 선형이 여러 개일 때 변환할 선형 이름')
    p.add_argument('--offset', type=float, help='측점에 더할 값 (TrackPosition = 측점 + 값)')
    p.add_argument('--turn', action='store_true', help='.turn 보정 사용 (.switch 가 있는 루트에는 쓸 수 없음)')
    p.add_argument('--cant', type=float, default=0.0, help='.curve 에 쓸 캔트 [mm] (기본 0)')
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
        r = convert(args.landxml, args.output, use_turn=args.turn, cant=args.cant, alignment_name=args.name, offset=args.offset, progress=log)
    except (ValueError, RuntimeError, OSError) as e:
        print(f'오류: {e}', file=sys.stderr); return 1
    if args.json:
        print(json.dumps({'validation': r.final, 'offset': r.offset, 'first_track_position': r.blocks[0].track_position, 'warnings': r.warnings, 'files': r.files}, default=lambda x: x.item()))
    else:
        print(r.summary())
        for path in r.files.values(): print(path)
        for w in r.warnings: print('경고: '+w, file=sys.stderr)
    return 0

if __name__ == '__main__': sys.exit(main())
