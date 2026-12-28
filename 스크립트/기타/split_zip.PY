import argparse
import os
import shutil
import tempfile
import zipfile


def extract_safe(zip_path, extract_dir):
    """한글/특수문자 깨짐 없이 안전하게 임시 폴더에 압축 해제"""
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            try:
                filename = info.filename.encode("cp437").decode("cp949")
            except Exception:
                filename = info.filename

            for ch in '<>:"|?*':
                filename = filename.replace(ch, "_")

            target_path = os.path.join(extract_dir, filename)
            if info.is_dir():
                os.makedirs(target_path, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                with zf.open(info) as src, open(target_path, "wb") as dst:
                    shutil.copyfileobj(src, dst)


def create_clean_zip(source_dir, output_zip):
    """임시 폴더의 내용을 표준 UTF-8 ZIP으로 재압축"""
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(source_dir):
            for file in files:
                full_path = os.path.join(root, file)
                rel_path = os.path.relpath(full_path, source_dir)
                zf.write(full_path, arcname=rel_path)


def split_file_to_chunks(file_path, out_prefix, size_mb):
    """ZIP 파일을 지정한 MB 단위의 청크(.zip.001, .zip.002...)로 분할"""
    chunk_size = size_mb * 1024 * 1024
    created_files = []

    with open(file_path, "rb") as f:
        idx = 1
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            part_name = f"{out_prefix}.zip.{idx:03d}"
            with open(part_name, "wb") as out:
                out.write(chunk)
            created_files.append(part_name)
            print(f"  - 생성 완료: {part_name} ({len(chunk) / (1024 * 1024):.2f} MB)")
            idx += 1

    return created_files


def parse_args():
    parser = argparse.ArgumentParser(
        description="반디집 없이 파이썬 표준 라이브러리만으로 임시 폴더에서 재압축 후 지정 폴더에 분할 저장합니다."
    )
    parser.add_argument(
        "src_zip",
        help="분할할 원본 ZIP 파일 경로",
    )
    parser.add_argument(
        "-d", "--out-dir",
        default=None,
        help="분할 파일이 저장될 출력 폴더 경로 (미지정 시 원본 파일과 같은 폴더에 저장)",
    )
    parser.add_argument(
        "-s", "--size",
        type=int,
        default=28,
        help="분할 단위 용량 (MB 단위, 기본값: 28)",
    )
    parser.add_argument(
        "-o", "--output",
        default=None,
        help="출력 파일 접두사 (미지정 시 '<원본파일명>_split'으로 자동 생성)",
    )
    parser.add_argument(
        "--no-repack",
        action="store_true",
        help="임시 폴더 압축 해제 및 재압축을 생략하고 원본 ZIP 파일을 즉시 분할",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    src_zip = os.path.abspath(args.src_zip)

    if not os.path.exists(src_zip):
        print(f"오류: '{src_zip}' 파일을 찾을 수 없습니다.")
        return

    src_dir = os.path.dirname(src_zip)
    src_stem = os.path.splitext(os.path.basename(src_zip))[0]

    # 출력 폴더 결정 및 자동 생성
    if args.out_dir:
        out_dir = os.path.abspath(args.out_dir)
    elif args.output and os.path.dirname(args.output):
        out_dir = os.path.abspath(os.path.dirname(args.output))
    else:
        out_dir = src_dir

    os.makedirs(out_dir, exist_ok=True)

    # 출력 파일 접두사 결정
    out_name = os.path.splitext(os.path.basename(args.output))[0] if args.output else f"{src_stem}_split"
    out_prefix = os.path.join(out_dir, out_name)

    if args.no_repack:
        print(f"[1/1] 재압축 없이 원본 ZIP을 '{out_dir}' 폴더에 {args.size}MB 단위로 즉시 분할 중...")
        split_file_to_chunks(src_zip, out_prefix, args.size)
        print("완료: 원본 ZIP 분할이 끝났습니다.")
        return

    with tempfile.TemporaryDirectory() as temp_dir:
        extract_dir = os.path.join(temp_dir, "extracted")
        os.makedirs(extract_dir, exist_ok=True)

        print(f"[1/3] 임시 폴더에 압축 해제 중... ({extract_dir})")
        extract_safe(src_zip, extract_dir)

        if not os.listdir(extract_dir):
            print("오류: 압축 해제된 파일이 없습니다.")
            return

        repacked_zip = os.path.join(temp_dir, "repacked.zip")
        print("[2/3] 표준 UTF-8 ZIP으로 재압축 중...")
        create_clean_zip(extract_dir, repacked_zip)

        print(f"[3/3] '{out_dir}' 폴더에 {args.size}MB 단위로 분할 저장 중...")
        split_file_to_chunks(repacked_zip, out_prefix, args.size)

    print("완료: 임시 폴더가 자동 삭제되었습니다.")


if __name__ == "__main__":
    main()
