import argparse
import glob
import os


def eog_to_ogg(in_dir, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    files = glob.glob(os.path.join(in_dir, "*.eog"))
    count = 0
    for path in files:
        with open(path, "rb") as f:
            data = f.read()
        idx = data.find(b"OggS")
        if idx != -1:
            base = os.path.splitext(os.path.basename(path))[0]
            out_path = os.path.join(out_dir, base + ".ogg")
            with open(out_path, "wb") as out:
                out.write(data[idx:])
            count += 1
    print(f"완료: {count}개 파일이 '{out_dir}' 폴더에 .ogg로 변환되었습니다.")


def ogg_to_eog(orig_dir, dub_dir, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    files = glob.glob(os.path.join(orig_dir, "*.eog"))
    count = 0
    for orig_path in files:
        base = os.path.splitext(os.path.basename(orig_path))[0]
        dub_path = os.path.join(dub_dir, base + ".ogg")
        if os.path.exists(dub_path):
            with open(orig_path, "rb") as f:
                orig_data = f.read()
            idx = orig_data.find(b"OggS")
            if idx != -1:
                header = orig_data[:idx]
                with open(dub_path, "rb") as f:
                    dub_data = f.read()
                out_path = os.path.join(out_dir, base + ".eog")
                with open(out_path, "wb") as out:
                    out.write(header + dub_data)
                count += 1
    print(f"완료: {count}개 파일이 '{out_dir}' 폴더에 .eog로 복원되었습니다.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ANIM 엔진 .eog <-> .ogg 일괄 변환 툴")
    subparsers = parser.add_subparsers(dest="mode", required=True)

    # 1. 디코딩 모드 (.eog -> .ogg)
    p_dec = subparsers.add_parser("decode", help=".eog 파일을 .ogg로 추출")
    p_dec.add_argument("-i", "--input", required=True, help="원본 .eog 폴더 경로")
    p_dec.add_argument("-o", "--output", default="ogg_out", help="출력 .ogg 폴더 경로 (기본: ogg_out)")

    # 2. 인코딩 모드 (.ogg -> .eog)
    p_enc = subparsers.add_parser("encode", help="더빙된 .ogg 파일을 원본 헤더와 합쳐 .eog로 복원")
    p_enc.add_argument("-r", "--orig", required=True, help="원본 .eog 폴더 경로 (헤더 참조용)")
    p_enc.add_argument("-i", "--input", required=True, help="AI 더빙된 .ogg 폴더 경로")
    p_enc.add_argument("-o", "--output", default="eog_new", help="출력 .eog 폴더 경로 (기본: eog_new)")

    args = parser.parse_args()

    if args.mode == "decode":
        eog_to_ogg(args.input, args.output)
    elif args.mode == "encode":
        ogg_to_eog(args.orig, args.input, args.output)
