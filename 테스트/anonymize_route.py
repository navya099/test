import argparse
import os
import re
import shutil
from pathlib import Path

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


class RouteAnonymizer:
    # Structure 오브젝트를 참조하지 않는 명령어 (레일/전차선 등 설치 명령어)
    EXCLUDED_STRUCTS = {"pole", "crack", "beacon", "signal", "station",
                        "texture", "cycle", "variable", "repeater",
                        "pretrain", "train", "form"}

    def __init__(self, route_file: Path, object_dir: Path, sound_dir: Path,
                 out_dir: Path, strip_comments: bool = True):
        self.route_file = route_file.resolve()
        self.route_base_dir = self.route_file.parent
        self.object_dir = object_dir.resolve()
        self.sound_dir = sound_dir.resolve()
        self.out_dir = out_dir.resolve()
        self.strip_comments = strip_comments

        self.out_route_dir = self.out_dir / "Route"
        self.out_obj_dir = self.out_dir / "Object"
        self.out_snd_dir = self.out_dir / "Sound"

        for d in [
            self.out_route_dir / "data",
            self.out_obj_dir / "terrain",
            self.out_obj_dir / "assets",
            self.out_snd_dir / "announce",
        ]:
            d.mkdir(parents=True, exist_ok=True)

        self.obj_map = {}
        self.tex_map = {}
        self.inc_map = {}
        self.snd_map = {}

        # 진단용
        self.missing_objects = []
        self.unknown_struct_cmds = set()

        self.counters = {
            "terrain": 1,
            "asset": 1,
            "tex": 1,
            "inc": 1,
            "snd": 1,
            "removed_faces": 0,
        }

    # ------------------------------------------------------------------
    # 인코딩 감지
    # ------------------------------------------------------------------
    def _detect_encoding(self, path: Path) -> str:
        """원본 파일의 인코딩을 감지. OpenBVE는 UTF-8 / CP949 / Shift-JIS 혼용."""
        try:
            raw = path.read_bytes()
        except Exception:
            return "utf-8"

        # BOM 우선 확인
        if raw.startswith(b"\xef\xbb\xbf"):
            return "utf-8-sig"
        if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
            return "utf-16"

        # 순차 시도
        for enc in ("utf-8", "cp949", "euc-kr", "shift_jis"):
            try:
                raw.decode(enc)
                return enc
            except UnicodeDecodeError:
                continue
        return "utf-8"

    # ------------------------------------------------------------------
    # 지형 여부 판별
    # ------------------------------------------------------------------
    def _is_terrain(self, path_str: str) -> bool:
        norm = path_str.replace("/", "\\").lower()
        return ("지형" in norm) or bool(re.search(r"\b\d{7,8}\.csv$", norm))

    # ------------------------------------------------------------------
    # 텍스처 메타데이터 제거 복사
    # ------------------------------------------------------------------
    def _copy_clean_texture(self, src_tex: Path, dst_tex: Path):
        if not src_tex.exists() or dst_tex.exists():
            return
        if HAS_PIL:
            try:
                with Image.open(src_tex) as img:
                    clean_img = Image.new(img.mode, img.size)
                    # Pillow 11.3+ 호환
                    if hasattr(img, "get_flattened_data"):
                        data = list(img.get_flattened_data())
                    else:
                        data = list(img.getdata())
                    clean_img.putdata(data)
                    clean_img.save(dst_tex, optimize=True)
                    return
            except Exception:
                pass
        shutil.copy2(src_tex, dst_tex)

    # ------------------------------------------------------------------
    # 오브젝트 처리
    # ------------------------------------------------------------------
    def process_object(self, rel_obj_path: str) -> str | None:
        # 절대경로 처리
        if Path(rel_obj_path).is_absolute():
            try:
                rel_norm = str(
                    Path(rel_obj_path).resolve().relative_to(self.object_dir)
                )
            except ValueError:
                # object_dir 밖 → 처리 불가
                self.missing_objects.append(rel_obj_path)
                return None
        else:
            rel_norm = rel_obj_path.strip().replace("/", "\\").lstrip("\\").rstrip(",")

        if not rel_norm or rel_norm == ".csv" or rel_norm.lower() == "nan":
            return None

        if rel_norm in self.obj_map:
            return self.obj_map[rel_norm]

        # 확장자 처리
        ext = Path(rel_norm).suffix.lower() or ".csv"
        if rel_norm.lower().endswith(".animated.csv"):
            ext = ".animated.csv"
        elif rel_norm.lower().endswith(".animated"):
            ext = ".animated"

        if self._is_terrain(rel_norm):
            new_rel = f"terrain\\mesh_{self.counters['terrain']:04d}{ext}"
            self.counters["terrain"] += 1
        else:
            new_rel = f"assets\\obj_{self.counters['asset']:04d}{ext}"
            self.counters["asset"] += 1

        self.obj_map[rel_norm] = new_rel

        src_full = self.object_dir / Path(rel_norm.replace("\\", "/"))
        dst_full = self.out_obj_dir / Path(new_rel.replace("\\", "/"))

        if not src_full.exists():
            self.missing_objects.append(rel_norm)
            return new_rel

        encoding = self._detect_encoding(src_full)

        with open(src_full, "r", encoding=encoding, errors="ignore") as f:
            lines = f.readlines()

        out_lines = []
        seen_faces = set()

        for line in lines:
            s = line.strip()
            if not s or (self.strip_comments and s.startswith(";")):
                continue

            low = s.lower()

            if low.startswith("createmeshbuilder"):
                seen_faces.clear()
                out_lines.append("CreateMeshBuilder,\n")
                continue

            if low.startswith("addface"):
                fkey = re.sub(r"\s+", "", low).rstrip(",")
                if fkey in seen_faces:
                    self.counters["removed_faces"] += 1
                    continue
                seen_faces.add(fkey)
                out_lines.append(s + "\n")
                continue

            if low.startswith("loadtexture"):
                parts = s.split(",", 1)
                if len(parts) > 1:
                    orig_tex_rel = parts[1].split(",")[0].strip()
                    orig_tex_name = Path(orig_tex_rel.replace("\\", "/")).name
                    if orig_tex_name not in self.tex_map:
                        t_ext = Path(orig_tex_name).suffix.lower() or ".png"
                        self.tex_map[orig_tex_name] = f"tex_{self.counters['tex']:04d}{t_ext}"
                        self.counters["tex"] += 1
                    new_tex_name = self.tex_map[orig_tex_name]

                    # 절대경로/상대경로 모두 처리
                    if Path(orig_tex_rel).is_absolute():
                        src_tex = Path(orig_tex_rel)
                    else:
                        src_tex = src_full.parent / Path(orig_tex_rel.replace("\\", "/"))
                    dst_tex = dst_full.parent / new_tex_name
                    self._copy_clean_texture(src_tex, dst_tex)

                    out_lines.append(f"LoadTexture, {new_tex_name},\n")
                continue

            # .animated 내부 Object = 처리
            m_anim = re.match(r"^(Object\s*=\s*)(.+)$", s, re.IGNORECASE)
            if m_anim:
                prefix, sub_obj = m_anim.groups()
                sub_obj_clean = sub_obj.split(";")[0].strip()

                cand = src_full.parent / Path(sub_obj_clean.replace("\\", "/"))
                if cand.exists():
                    try:
                        sub_rel = str(cand.resolve().relative_to(self.object_dir))
                    except ValueError:
                        sub_rel = sub_obj_clean
                else:
                    sub_rel = sub_obj_clean

                new_sub = self.process_object(sub_rel)
                if new_sub:
                    rel_from_assets = os.path.relpath(
                        self.out_obj_dir / Path(new_sub.replace("\\", "/")),
                        dst_full.parent,
                    )
                    rel_from_assets_win = rel_from_assets.replace("/", "\\")
                    out_lines.append(f"{prefix}{rel_from_assets_win}\n")
                continue

            out_lines.append(s + "\n")

        with open(dst_full, "w", encoding=encoding, errors="replace") as f:
            f.writelines(out_lines)

        return new_rel

    # ------------------------------------------------------------------
    # 사운드 처리
    # ------------------------------------------------------------------
    def process_sound(self, rel_snd_path: str) -> str | None:
        rel_norm = rel_snd_path.strip().replace("/", "\\").lstrip("\\").rstrip(",")
        if not rel_norm:
            return None
        if rel_norm in self.snd_map:
            return self.snd_map[rel_norm]

        ext = Path(rel_norm).suffix.lower() or ".wav"
        new_rel = f"announce\\snd_{self.counters['snd']:03d}{ext}"
        self.counters["snd"] += 1
        self.snd_map[rel_norm] = new_rel

        if Path(rel_norm).is_absolute():
            src_full = Path(rel_norm)
        else:
            src_full = self.sound_dir / Path(rel_norm.replace("\\", "/"))
        dst_full = self.out_snd_dir / Path(new_rel.replace("\\", "/"))
        if src_full.exists() and not dst_full.exists():
            shutil.copy2(src_full, dst_full)

        return new_rel

    # ------------------------------------------------------------------
    # 루트 파일 처리
    # ------------------------------------------------------------------
    def process_route_file(self, src_file: Path, dst_file: Path):
        if not src_file.exists():
            print(f"[경고] 파일을 찾을 수 없음: {src_file}")
            return

        # 원본 인코딩 유지
        encoding = self._detect_encoding(src_file)
        is_main = (src_file.resolve() == self.route_file)

        with open(src_file, "r", encoding=encoding, errors="ignore") as f:
            lines = f.readlines()

        # 모든 ".명령어(인자)" 형태를 처리. 인자 없는 명령어(.PositionX 0 등)는 별도 처리.
        # 수정: 한 단계 중첩 괄호 허용
        struct_pattern = re.compile(
            r"^(\.\w+\((?:[^()]|\([^()]*\))*\)\s*)([^\s;,]+)(.*)$",
            re.IGNORECASE,
        )

        out_lines = []
        for line in lines:
            s = line.strip()
            low = s.lower()

            # 1. 주석 제거 옵션
            if self.strip_comments and (s.startswith(";") or s.startswith(",;")):
                continue

            # 2. Position/Direction: 메인 루트에서는 삭제, 섹션에서는 0으로 초기화
            if low.startswith(".positionx"):
                if not is_main:
                    out_lines.append(".PositionX 0\n")
                continue
            if low.startswith(".positiony"):
                if not is_main:
                    out_lines.append(".PositionY 0\n")
                continue
            if low.startswith(".direction"):
                if not is_main:
                    out_lines.append(".Direction 0\n")
                continue

            # 3. nan / 빈 경로 오류 줄
            if low == "nan" or s.endswith("\\.csv") or s.endswith("/.csv"):
                continue

            # 4. Structure 오브젝트 등록 구문 치환
            m_st = struct_pattern.match(s)
            if m_st:
                cmd_name = s.split("(")[0].lstrip(".").lower()
                prefix, obj_path, rest = m_st.groups()

                # Pole/Crack/Beacon 등은 오브젝트 참조가 아님 → 원본 유지
                if cmd_name in self.EXCLUDED_STRUCTS:
                    out_lines.append(line)
                    continue

                obj_clean = obj_path.split(";")[0].strip()
                new_obj = self.process_object(obj_clean)
                if new_obj:
                    out_lines.append(f"{prefix}{new_obj}{rest}\n")
                else:
                    # 변환 실패 → 원본 유지
                    out_lines.append(line)
                continue

            # 5. 안내방송(.announce) 경로 치환
            m_ann = re.match(r"^([^,]+,\s*\.announce\s+)(.+)$", s, re.IGNORECASE)
            if m_ann:
                prefix, snd_path = m_ann.groups()
                snd_clean = snd_path.split(";")[0].strip()
                new_snd = self.process_sound(snd_clean)
                if new_snd:
                    out_lines.append(f"{prefix}{new_snd}\n")
                else:
                    out_lines.append(line)
                continue

            # 6. $Include(...) 재귀 처리
            m_inc = re.match(r"^(\$Include\()([^):]+)(:\d+)?(\).*)$", s, re.IGNORECASE)
            if m_inc:
                p1, inc_path, offset_part, p2 = m_inc.groups()
                inc_norm = inc_path.strip().replace("/", "\\")
                if inc_norm not in self.inc_map:
                    self.inc_map[inc_norm] = f"data\\sec_{self.counters['inc']:03d}.txt"
                    self.counters["inc"] += 1
                new_inc_rel = self.inc_map[inc_norm]

                src_inc_full = src_file.parent / Path(inc_norm.replace("\\", "/"))
                dst_inc_full = self.out_route_dir / Path(new_inc_rel.replace("\\", "/"))
                self.process_route_file(src_inc_full, dst_inc_full)

                offset_str = offset_part if offset_part else ""
                out_lines.append(f"{p1}{new_inc_rel}{offset_str}{p2}\n")
                continue

            out_lines.append(line)

        with open(dst_file, "w", encoding=encoding, errors="replace") as f:
            f.writelines(out_lines)

    # ------------------------------------------------------------------
    # 실행
    # ------------------------------------------------------------------
    def run(self, output_route_name: str = "MainRoute.csv"):
        dst_main = self.out_route_dir / output_route_name
        self.process_route_file(self.route_file, dst_main)

        print("=== OpenBVE 루트 비식별화 패키징 완료 ===")
        print(f"출력 경로       : {self.out_dir}")
        print(f"메인 루트       : {dst_main.name}")
        print(f"Include 파일    : {len(self.inc_map)}개 변환")
        print(f"지형 메쉬       : {self.counters['terrain'] - 1}개 변환 (terrain/)")
        print(f"일반 오브젝트   : {self.counters['asset'] - 1}개 변환 (assets/)")
        print(f"텍스처 파일     : {len(self.tex_map)}개 변환 (메타데이터 삭제: {'적용' if HAS_PIL else '미적용-Pillow필요'})")
        print(f"안내방송        : {self.counters['snd'] - 1}개 변환 (announce/)")
        print(f"중복 면 제거    : {self.counters['removed_faces']}개 정제")

        if self.missing_objects:
            print(f"\n⚠️  누락 오브젝트: {len(self.missing_objects)}개")
            for p in self.missing_objects[:10]:
                print(f"   - {p}")
            if len(self.missing_objects) > 10:
                print(f"   ... 외 {len(self.missing_objects) - 10}개")

        if self.unknown_struct_cmds:
            print(f"\n⚠️  미지원 Structure 명령어: {sorted(self.unknown_struct_cmds)}")


def main():
    parser = argparse.ArgumentParser(
        description="OpenBVE 루트 및 오브젝트의 도엽번호·공구명·좌표 등 출처 추적 정보를 일괄 비식별화합니다."
    )
    parser.add_argument(
        "-r", "--route",
        required=True,
        type=Path,
        help="원본 메인 루트 파일 경로 (예: ./Railway/Route/경부고속철도.csv)",
    )
    parser.add_argument(
        "-obj", "--object-dir",
        required=True,
        type=Path,
        help="원본 OpenBVE Object 폴더 경로 (예: ./Railway/Object)",
    )
    parser.add_argument(
        "-snd", "--sound-dir",
        type=Path,
        default=None,
        help="원본 OpenBVE Sound 폴더 경로 (생략 시 Object 상위 폴더의 Sound 자동 탐색)",
    )
    parser.add_argument(
        "-o", "--output",
        type=Path,
        default=Path("./release_package"),
        help="비식별화된 배포본이 저장될 출력 폴더 경로 (기본값: ./release_package)",
    )
    parser.add_argument(
        "--out-name",
        type=str,
        default="MainRoute.csv",
        help="출력 폴더 내 메인 루트 파일명 (기본값: MainRoute.csv)",
    )
    parser.add_argument(
        "--keep-comments",
        action="store_true",
        help="이 옵션을 주면 루트 및 CSV 파일 내 기존 주석(;)을 삭제하지 않고 유지합니다.",
    )
    args = parser.parse_args()

    sound_dir = args.sound_dir if args.sound_dir else (args.object_dir.parent / "Sound")

    anonymizer = RouteAnonymizer(
        route_file=args.route,
        object_dir=args.object_dir,
        sound_dir=sound_dir,
        out_dir=args.output,
        strip_comments=not args.keep_comments,
    )
    anonymizer.run(output_route_name=args.out_name)


if __name__ == "__main__":
    main()