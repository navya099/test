import argparse
import re
from pathlib import Path
import pyperclip


def extract_number_after_keyword(head: str, keyword: str) -> int | None:
    """명령어 키워드 뒤에 오는 정수(레일 인덱스)를 추출합니다."""
    match = re.search(rf"{keyword}\s+(-?\d+)", head, re.IGNORECASE)
    return int(match.group(1)) if match else None


def parse_distance(line: str, current_dist: float | None) -> float | None:
    """줄 맨 앞의 거리(Track Position)를 추출하고, 없으면 이전 줄의 거리를 유지합니다."""
    if "," not in line:
        return current_dist
    prefix = line.split(",", 1)[0].strip()
    if not prefix:
        return current_dist
    try:
        return float(prefix)
    except ValueError:
        return current_dist


def process_lines(
    text: str,
    start_dist: float | None = None,
    end_dist: float | None = None,
    target_rails: set[int] | None = None,
    target_objs: set[int] | None = None,
    replace_obj: dict[int, int] | None = None,
) -> str:
    output_lines = []
    current_dist: float | None = None

    for line in text.splitlines():
        current_dist = parse_distance(line, current_dist)

        # 1. 거리 구간 필터링 확인
        in_range = True
        if start_dist is not None and (current_dist is None or current_dist < start_dist):
            in_range = False
        if end_dist is not None and (current_dist is None or current_dist > end_dist):
            in_range = False

        if not in_range:
            output_lines.append(line)
            continue

        parts = line.split(";")
        head = parts[0].lower()

        # 2. Rail 또는 RailEnd 처리 (Y좌표인 parts[2]만 0.0으로 변경하고 parts[3] RailType은 유지)
        if len(parts) > 2 and ("rail" in head or "railend" in head):
            kw = "railend" if "railend" in head else "rail"
            rail_idx = extract_number_after_keyword(head, kw)

            if target_rails is None or (rail_idx is not None and rail_idx in target_rails):
                parts[2] = "0.0"

        # 3. Freeobj 처리
        elif len(parts) > 3 and "freeobj" in head:
            rail_idx = extract_number_after_keyword(head, "freeobj")

            if target_rails is None or (rail_idx is not None and rail_idx in target_rails):
                try:
                    obj_idx = int(parts[1].strip())
                except ValueError:
                    obj_idx = None

                # 특정 오브젝트 필터가 없으면 전체 대상, 있으면 해당 인덱스만 대상
                if target_objs is None or (obj_idx is not None and obj_idx in target_objs):
                    parts[3] = "0.0"

                # 오브젝트 인덱스 교체 옵션 적용 (--replace-obj)
                if replace_obj and obj_idx is not None and obj_idx in replace_obj:
                    parts[1] = str(replace_obj[obj_idx])

        output_lines.append(";".join(parts))

    return "\n".join(output_lines)


def parse_replace_map(pairs: list[str] | None) -> dict[int, int]:
    """'449:500' 형태의 문자열 리스트를 {449: 500} 딕셔너리로 변환합니다."""
    mapping = {}
    if not pairs:
        return mapping
    for pair in pairs:
        if ":" not in pair:
            raise argparse.ArgumentTypeError(
                f"교체 형식 오류('{pair}'): '기존번호:새번호' 형태로 입력하세요. 예: 449:500"
            )
        old_s, new_s = pair.split(":", 1)
        mapping[int(old_s.strip())] = int(new_s.strip())
    return mapping


def main():
    parser = argparse.ArgumentParser(
        description="OpenBVE CSV 노선의 특정 구간/레일/오브젝트를 필터링하여 Y좌표 평탄화 및 오브젝트 교체를 수행합니다."
    )
    parser.add_argument("input", type=Path, help="입력 CSV 파일 경로")
    parser.add_argument("-o", "--output", type=Path, help="출력 파일 경로 (미지정 시 *_flat.csv)")
    parser.add_argument("-i", "--inplace", action="store_true", help="원본 파일 직접 덮어쓰기")
    parser.add_argument("-c", "--clipboard", action="store_true", help="변환 결과 클립보드 복사")
    parser.add_argument("--encoding", default="utf-8-sig", help="파일 인코딩 (기본값: utf-8-sig)")

    # 필터링 및 교체 옵션
    parser.add_argument("--start", type=float, help="시작 거리(m) 이상만 처리 (예: 850)")
    parser.add_argument("--end", type=float, help="종료 거리(m) 이하만 처리 (예: 2250)")
    parser.add_argument(
        "--rails",
        type=int,
        nargs="+",
        help="처리할 레일 번호 목록 (예: --rails 0 1 21 52)",
    )
    parser.add_argument(
        "--objs",
        type=int,
        nargs="+",
        help="Y좌표를 0으로 만들 Freeobj 인덱스 목록 (미지정 시 전체 Freeobj 대상)",
    )
    parser.add_argument(
        "--replace-obj",
        nargs="+",
        help="오브젝트 인덱스 교체 매핑 '기존:새번호' (예: --replace-obj 449:500 120:125)",
    )

    args = parser.parse_args()

    if not args.input.exists():
        parser.error(f"입력 파일을 찾을 수 없습니다: {args.input}")

    try:
        replace_map = parse_replace_map(args.replace_obj)
    except (argparse.ArgumentTypeError, ValueError) as e:
        parser.error(str(e))

    input_text = args.input.read_text(encoding=args.encoding)
    result = process_lines(
        input_text,
        start_dist=args.start,
        end_dist=args.end,
        target_rails=set(args.rails) if args.rails else None,
        target_objs=set(args.objs) if args.objs else None,
        replace_obj=replace_map,
    )

    if args.inplace:
        out_path = args.input
    elif args.output:
        out_path = args.output
    else:
        out_path = args.input.with_name(f"{args.input.stem}_flat{args.input.suffix}")

    out_path.write_text(result + "\n", encoding=args.encoding)
    print(f"✅ 저장 완료: {out_path}")

    if args.clipboard:
        pyperclip.copy(result)
        print("📋 클립보드 복사 완료")


if __name__ == "__main__":
    main()
