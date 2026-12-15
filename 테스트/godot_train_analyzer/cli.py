import argparse
from pathlib import Path
import time
from uuid import uuid4

from godot_train_analyzer.engine import detect_overlaps, filter_by_station_auto, format_headway
from godot_train_analyzer.parser import (
    current_kst_now,
    load_railmap_zip_assets,
    parse_kst_token,
    parse_query_tokens,
    parse_weekday_token,
)
from godot_train_analyzer.plot import render_live_query_map
from godot_train_analyzer.server import GodotTrainQueryClient, LiveMapHub

DEFAULT_GODOT_EXE = r"F:\program\Godot_v4.7.2-stable_win64_console.exe"
DEFAULT_PROJECT_DIR = r"F:\DOCUMENT\GitHub\railwaysurvey"
DEFAULT_MAP_PATH = r"F:\DOCUMENT\RAILWAY_SURVEY_MAP\Seoul-KTX217-Gyeongui-Departure-CTC.railmap"
DEFAULT_OUTPUT_HTML = r"c:/temp/godott_live_query_map.html"


def build_arg_parser() -> argparse.ArgumentParser:
  parser = argparse.ArgumentParser(
      prog="rail-analyzer",
      description="Godot 열차 시뮬레이터 조회 및 라이브 지도 분석 CLI",
  )
  parser.add_argument(
      "-m",
      "--map",
      dest="map_path",
      default=DEFAULT_MAP_PATH,
      help="대상 .railmap 파일 경로",
  )
  parser.add_argument(
      "-g",
      "--godot",
      dest="godot_exe",
      default=DEFAULT_GODOT_EXE,
      help="Godot 실행 파일(.exe) 경로",
  )
  parser.add_argument(
      "-p",
      "--project",
      dest="project_dir",
      default=DEFAULT_PROJECT_DIR,
      help="Godot 프로젝트 루트 디렉터리 경로",
  )
  parser.add_argument(
      "-o",
      "--out-html",
      dest="output_html",
      default=DEFAULT_OUTPUT_HTML,
      help="라이브 지도 HTML 출력 경로",
  )
  parser.add_argument(
      "--no-browser",
      action="store_true",
      help="map 명령 시 브라우저 자동 실행 생략",
  )
  return parser


def print_help():
  print("=" * 72)
  print(" [명령어 사용법] (요일: 1=월~7=일 / 날짜: 26-12-15 / now | 시각: HH:MM / now)")
  print("  1. 전체 조회              : 1 11:34 [map]")
  print("  2. 역 조회 (자동좌표매칭) : 26-12-15 now s:서울 [map]")
  print("  3. 열차 번호 조회         : 1 11:34 t:KTX020 [map]")
  print("  4. 선로 조회 (+간격 계산) : 1 11:34 r:landxml_2 [map]")
  print("  5. 선로 구간 조회         : 1 11:34 r:landxml_2 0 5000 [map]")
  print("  6. 등록된 역/선로 목록    : stations / tracks")
  print("  7. 다이어조회            : 26-12-15 d:KTX020")
  print("  8. 시간대 충돌 조회        : 1 11:34 check [r:landxml_2] [map]")
  print("  9. 실시간 지도 갱신(1초)  : realtime [s:서울|r:landxml_2|t:KTX020|check]")
  print("  0. 도움말 / 종료          : help / q")
  print("=" * 72)


def run_realtime_loop(
    client: GodotTrainQueryClient,
    hub: LiveMapHub,
    assets: dict,
    q: dict,
    output_html: Path,
    open_browser: bool,
    interval_sec: float = 1.0,
) -> bool:
  """실시간 루프를 실행합니다. 정상 중단 시 True, 전체 종료 시 False를 반환합니다."""
  print(f"▶ 실시간 지도 모드 시작 ({interval_sec:.0f}초 간격) — 중단하려면 Ctrl+C를 누르세요.")
  first_tick = True
  motion_session = uuid4().hex
  try:
    while True:
      tick_started = time.monotonic()
      now_dt = current_kst_now()
      weekday, date_label = parse_weekday_token(q["weekday_tok"], now_dt)
      # Realtime snapshots must advance at second resolution; preserve explicit times.
      kst = (
          now_dt.strftime("%H:%M:%S")
          if q["kst_tok"].strip().lower() == "now"
          else parse_kst_token(q["kst_tok"], now_dt)
      )

      sample_s = (weekday - 1) * 86400 + sum(float(v) * scale for v, scale in zip(kst.split(":"), (3600, 60, 1)))
      query_started = time.monotonic()
      results = client.query(
          weekday=weekday,
          kst=kst,
          train=q["train"],
          track_id=q["track_id"],
          min_m=q["min_m"],
          max_m=q["max_m"],
      )

      query_elapsed = time.monotonic() - query_started

      overlaps = None
      st_trains = None
      if q["check_overlap"]:
        overlaps = detect_overlaps(results)
        print(f"[{kst}] 충돌/점유 겹침 {len(overlaps)}건 ({date_label})")
      elif q["station"]:
        st_trains, matched = filter_by_station_auto(results, client.stations, q["station"])
        print(f"[{kst}] 역 '{q['station']}' ({', '.join(matched)}) - {len(st_trains)}대")
      elif q["train"]:
        print(f"[{kst}] 열차 '{q['train']}' - {len(results)}건")
      elif q["track_id"]:
        print(f"[{kst}] 선로 '{q['track_id']}' - {len(results)}대")
      else:
        print(f"[{kst}] 전체 노선 - {len(results)}대")

      map_started = time.monotonic()
      if q["open_map"]:
        map_trains = st_trains if st_trains is not None else results
        suffix = (
            f"{date_label} {kst} · 실시간({interval_sec:.0f}s)"
            + (f" · s:{q['station']}" if q["station"] else "")
            + (f" · r:{q['track_id']}" if q["track_id"] else "")
            + (f" · t:{q['train']}" if q["train"] else "")
            + (" · check" if q["check_overlap"] else "")
        )
        out_path = render_live_query_map(
            hub=hub,
            assets=assets,
            trains=map_trains,
            overlaps=overlaps,
            title_suffix=suffix,
            output_html=output_html,
            open_browser=(open_browser and first_tick),
            motion={"session": motion_session, "sample_s": sample_s, "interval_s": interval_sec},
        )
        if first_tick:
          print(f"🗺 실시간 지도 출력: {out_path}")

      elapsed = time.monotonic() - tick_started
      map_elapsed = time.monotonic() - map_started
      print(f"  [PERF] Godot={query_elapsed * 1000:.0f}ms | 지도={map_elapsed * 1000:.0f}ms | 처리={elapsed * 1000:.0f}ms")
      first_tick = False
      # Account for processing time; never run concurrent queries or catch-up bursts.
      time.sleep(max(0.0, interval_sec - elapsed))
  except KeyboardInterrupt:
    print("\n▶ 실시간 지도 모드 중단 (Ctrl+C)")
    return True


def main(argv: list[str] | None = None):
  args = build_arg_parser().parse_args(argv)

  map_path = str(Path(args.map_path).resolve())
  godot_exe = str(Path(args.godot_exe).resolve())
  project_dir = str(Path(args.project_dir).resolve())
  output_html = Path(args.output_html).resolve()
  open_browser = not args.no_browser

  print(f"[설정] 맵 파일 : {map_path}")
  print(f"[설정] 출력 HTML: {output_html}")

  assets = load_railmap_zip_assets(Path(map_path))
  client = GodotTrainQueryClient(godot_exe, project_dir, map_path)
  hub = LiveMapHub()

  try:
    while True:
      print_help()
      try:
        raw_cmd = input("\n명령어 입력 > ").strip()
      except KeyboardInterrupt:
        print("\n▶ 입력 중단 — 종료하려면 q를 입력하세요.")
        continue

      if not raw_cmd:
        continue
      low_cmd = raw_cmd.lower()
      if low_cmd == "q":
        break
      if low_cmd == "help":
        continue
      if low_cmd == "stations":
        names = sorted(client.stations.keys())
        print(f"▶ 인식된 전체 역 목록 ({len(names)}개):\n  " + ", ".join(names))
        continue
      if low_cmd == "tracks":
        print(f"▶ 인식된 전체 선로 목록 ({len(client.tracks)}개):")
        for tk in client.tracks:
          print(f"  - {tk['id']:32s} ({tk['name']})")
        continue

      try:
        q = parse_query_tokens(raw_cmd.split(), current_kst_now())
      except ValueError as e:
        print(f"⚠ {e}")
        continue

      if q["mode"] == "realtime":
        for unk in q["unknown_tokens"]:
          print(f"⚠ 알 수 없는 옵션 무시됨: {unk}")
        run_realtime_loop(
            client=client,
            hub=hub,
            assets=assets,
            q=q,
            output_html=output_html,
            open_browser=open_browser,
            interval_sec=1.0,
        )
        continue

      if q["mode"] == "diagram":
        diag = client.get_diagram(weekday=q["weekday"], train=q["diagram_train"])
        stops = diag.get("stops") if diag else None
        if not stops:
          print(f"▶ [{q['diagram_train']}] {q['date_label']} 다이어가 없습니다.")
        else:
          print(f"▶ 열차 [{diag['train']}] ({diag['type']}) {q['date_label']} 다이어:")
          for st in stops:
            dwell = f"{st['dwell_s']}초" if st["dwell_s"] > 0 else "통과/시발"
            print(f"  {st['station']:16s} | {st['arrival']:10s} | {st['departure']:10s} | {dwell}")
        continue

      for unk in q["unknown_tokens"]:
        print(f"⚠ 알 수 없는 옵션 무시됨: {unk}")

      results = client.query(
          weekday=q["weekday"],
          kst=q["kst"],
          train=q["train"],
          track_id=q["track_id"],
          min_m=q["min_m"],
          max_m=q["max_m"],
      )

      overlaps = None
      st_trains = None

      if q["check_overlap"]:
        overlaps = detect_overlaps(results)
        print(f"▶ 충돌/점유 겹침 점검 ({q['date_label']} {q['kst']}) - 총 {len(overlaps)}건:")
        for idx, ov in enumerate(overlaps, start=1):
          print(f"  [{idx}] {ov['track_id']} @ {ov['position_m']}m (겹침 {ov['overlap_m']}m): {ov['train_a']} vs {ov['train_b']}")
      elif q["station"]:
        st_trains, matched = filter_by_station_auto(results, client.stations, q["station"])
        print(f"▶ [{q['station']}] 역 현황 ({q['date_label']} {q['kst']}) - 총 {len(st_trains)}대 (매칭: {', '.join(matched)})")
        for tr in st_trains:
          print(f"  - {tr['train']:9s} | {tr['track_id']:24s} | {tr['low_m']:7.1f}m | {tr['speed_kmh']:5.1f}km/h | {tr['status']}")
      elif q["train"]:
        if not results:
          print(f"▶ [{q['train']}] {q['date_label']} {q['kst']} 운행 정보 없음")
        else:
          first = results[0]
          print(f"▶ [{first['train']}] ({first['type']}) {q['date_label']} {q['kst']} | {first['speed_kmh']}km/h | {first['status']}")
      elif q["track_id"]:
        print(f"▶ 선로 [{q['track_id']}] ({q['date_label']} {q['kst']}) - 총 {len(results)}대:")
        for i, tr in enumerate(results):
          print(f"  [{i+1}] {tr['low_m']:7.1f}m~{tr['high_m']:7.1f}m | {tr['train']:8s} | {tr['speed_kmh']:5.1f}km/h")
          if i < len(results) - 1:
            nxt = results[i + 1]
            gap_m = nxt["low_m"] - tr["high_m"]
            print(f"       ↕ 간격: {gap_m:,.1f}m | 시격: {format_headway(gap_m, max(tr['speed_kmh'], nxt['speed_kmh']))}")
      else:
        print(f"▶ 전체 노선 운행 현황 ({q['date_label']} {q['kst']}) - 총 {len(results)}대:")
        for tr in results[:15]:
          print(f"  - {tr['train']:8s} | {tr['track_id']:28s} | {tr['low_m']:7.1f}m~{tr['high_m']:7.1f}m | {tr['speed_kmh']:5.1f}km/h")

      if q["open_map"]:
        map_trains = st_trains if st_trains is not None else results
        suffix = f"{q['date_label']} {q['kst']}" + (f" · s:{q['station']}" if q["station"] else "") + (f" · r:{q['track_id']}" if q["track_id"] else "") + (" · check" if q["check_overlap"] else "")
        out_path = render_live_query_map(
            hub=hub,
            assets=assets,
            trains=map_trains,
            overlaps=overlaps,
            title_suffix=suffix,
            output_html=output_html,
            open_browser=open_browser,
        )
        print(f"🗺 라이브 지도 업데이트 완료: {out_path}")
  finally:
    hub.shutdown()
    client.close()
    print("시뮬레이터 및 라이브 서버 정상 종료.")


if __name__ == "__main__":
  main()