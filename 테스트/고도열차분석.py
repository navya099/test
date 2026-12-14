import csv
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

GODOT_EXE = r"F:\program\Godot_v4.7.2-stable_win64_console.exe"
PROJECT_DIR = r"F:\DOCUMENT\GitHub\railwaysurvey"  # project.godot이 있는 실제 폴더 경로로 수정
MAP_PATH = r"F:\DOCUMENT\RAILWAY_SURVEY_MAP\Seoul-KTX217-Gyeongui-Departure-CTC.railmap"  # 실제 .railmap 경로로 수정

WEEKDAY_NAMES = {1: "월", 2: "화", 3: "수", 4: "목", 5: "금", 6: "토", 7: "일"}


def parse_weekday_token(token: str, now_dt: datetime) -> tuple[int, str]:
  """
    반환: (weekday 1~7, 표시용 날짜/요일 문자열)
    지원: 1~7, now, 26-12-15 / 2026-12-15 / 26.12.15 / 261215 / 20261215
    """
  low = token.strip().lower()
  if low == "now":
    wd = now_dt.isoweekday()
    return wd, f"오늘({now_dt.strftime('%Y-%m-%d')} {WEEKDAY_NAMES[wd]})"

  if low in {"1", "2", "3", "4", "5", "6", "7"}:
    wd = int(low)
    return wd, f"{WEEKDAY_NAMES[wd]}요일({wd})"

  normalized = low.replace(".", "-").replace("/", "-")
  for fmt in ("%y-%m-%d", "%Y-%m-%d", "%y%m%d", "%Y%m%d"):
    try:
      dt = datetime.strptime(normalized, fmt)
      wd = dt.isoweekday()
      return wd, f"{dt.strftime('%Y-%m-%d')} {WEEKDAY_NAMES[wd]}"
    except ValueError:
      continue

  raise ValueError(f"지원하지 않는 날짜/요일 형식입니다: {token}")


def parse_kst_token(token: str, now_dt: datetime) -> str:
  """지원: HH:MM, HH:MM:SS, now"""
  if token.strip().lower() == "now":
    return now_dt.strftime("%H:%M")
  return token.strip()

class GodotTrainQueryClient:

  def __init__(self):
    print("Godot 시뮬레이터 초기화 및 맵 메타데이터 분석 중...")
    self.proc = subprocess.Popen(
        [
            GODOT_EXE,
            "--headless",
            "--path",
            PROJECT_DIR,
            "-s",
            "res://tools/interactive_server.gd",
            "--",
            MAP_PATH,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )

    self.tracks = []
    self.stations = {}  # { "서울": [{"track_id": "...", "pos_m": 450.0}, ...], ... }

    while True:
      line = self.proc.stdout.readline()
      if not line:
        raise RuntimeError(f"Godot 시작 실패:\n{self.proc.stderr.read()}")
      if line.startswith("[LOG]"):
          print(" ", line.strip())
      elif line.startswith("[META]"):
        meta = json.loads(line[6:])
        self.tracks = meta.get("tracks", [])
        self.stations = meta.get("stations", {})
      elif "[READY]" in line:
        print(
            f"시뮬레이터 준비 완료! (선로 {len(self.tracks)}개, 역"
            f" {len(self.stations)}개 자동 인식됨)\n"
        )
        break

  def query(
      self,
      weekday: int,
      kst: str,
      train: str = "",
      track_id: str = "",
      min_m: float = None,
      max_m: float = None,
  ):
    payload = {
        "weekday": weekday,
        "kst": kst,
        "train": train,
        "track_id": track_id,
        "min_m": min_m,
        "max_m": max_m,
    }
    self.proc.stdin.write(json.dumps(payload) + "\n")
    self.proc.stdin.flush()

    while True:
      line = self.proc.stdout.readline()
      if not line:
        raise RuntimeError("Godot 프로세스가 예기치 않게 종료되었습니다.")
      if line.startswith("[RES]"):
        return json.loads(line[5:])

  def close(self):
    if self.proc.poll() is None:
      self.proc.stdin.write("EXIT\n")
      self.proc.stdin.flush()
      self.proc.wait()

  def get_diagram(self, weekday: int, train: str):
      payload = {"mode": "diagram", "weekday": weekday, "train": train}
      self.proc.stdin.write(json.dumps(payload) + "\n")
      self.proc.stdin.flush()

      while True:
        line = self.proc.stdout.readline()
        if not line:
          raise RuntimeError("Godot 프로세스가 예기치 않게 종료되었습니다.")
        if line.startswith("[RES]"):
          return json.loads(line[5:])

def format_headway(gap_m: float, speed_kmh: float) -> str:
  if gap_m <= 0:
    return "0.0초 (점유 겹침!)"
  if speed_kmh <= 0.1:
    return "정차 중 (산출 불가)"
  sec = gap_m / (speed_kmh / 3.6)
  if sec >= 60:
    return f"{int(sec // 60)}분 {sec % 60:.1f}초 ({sec:.1f}초)"
  return f"{sec:.1f}초"


def filter_by_station_auto(
    all_trains: list,
    stations_meta: dict,
    station_query: str,
    radius_m: float = 250.0,
) -> tuple[list, list]:
  """
    자동 추출된 역 좌표 반경(기본 ±250m) + 정차 상태(Stopped)를 결합하여
    해당 역 구내 및 승강장 부근 열차를 모두 반환
    """
  clean_name = (
      station_query[:-1]
      if station_query.endswith("역") and len(station_query) > 2
      else station_query
  )

  # 후보 역명 매칭 ('서울' 입력 시 '서울', '서울역' 모두 후보로 탐색)
  target_coords = []
  matched_station_names = []
  for s_name, coords in stations_meta.items():
    if (
        s_name == clean_name
        or s_name == station_query
        or s_name.startswith(clean_name)
    ):
      matched_station_names.append(s_name)
      target_coords.extend(coords)

  matched_trains = []
  for tr in all_trains:
    status = tr["status"]
    track = tr["track_id"]
    lo, hi = tr["low_m"], tr["high_m"]

    # 1. 상태 메시지에 정차 표시가 있는 경우
    is_stopped_here = any(
        f"Stopped: {name}" in status for name in matched_station_names
    ) or (f"Stopped: {clean_name}" in status)

    # 2. 자동 추출된 역 좌표 반경(±radius_m) 내에 열차가 걸쳐 있는 경우
    is_near_coord = False
    for c in target_coords:
      if c["track_id"] == track:
        if hi >= (c["pos_m"] - radius_m) and lo <= (c["pos_m"] + radius_m):
          is_near_coord = True
          break

    if is_stopped_here or is_near_coord:
      matched_trains.append(tr)

  matched_trains.sort(key=lambda x: (x["track_id"], x["low_m"]))
  return matched_trains, matched_station_names

MIN_OVERLAP_M = 0.01


def detect_overlaps(trains: list, min_overlap_m: float = MIN_OVERLAP_M) -> list:
  """
    선로(track_id)별로 열차 점유 구간 [low_m, high_m]의 겹침(충돌)을 탐지합니다.
    """
  by_track = {}
  for tr in trains:
    tid = tr.get("track_id", "")
    by_track.setdefault(tid, []).append(tr)

  overlaps = []
  for tid, items in by_track.items():
    ordered = sorted(items, key=lambda x: (x["low_m"], x["high_m"], x["train"]))
    for i in range(len(ordered)):
      a = ordered[i]
      for j in range(i + 1, len(ordered)):
        b = ordered[j]
        # ordered[j]["low_m"] >= ordered[i]["low_m"] 이므로 더 이상 겹칠 수 없으면 조기 종료
        if b["low_m"] >= a["high_m"]:
          break
        ov_start = max(a["low_m"], b["low_m"])
        ov_end = min(a["high_m"], b["high_m"])
        ov_len = ov_end - ov_start
        if ov_len > min_overlap_m:
          overlaps.append({
              "track_id": tid,
              "overlap_m": round(ov_len, 2),
              "position_m": round((ov_start + ov_end) * 0.5, 2),
              "low_m": round(ov_start, 2),
              "high_m": round(ov_end, 2),
              "train_a": a["train"],
              "type_a": a["type"],
              "speed_a": a["speed_kmh"],
              "status_a": a["status"],
              "train_b": b["train"],
              "type_b": b["type"],
              "speed_b": b["speed_kmh"],
              "status_b": b["status"],
          })

  overlaps.sort(key=lambda x: (x["track_id"], x["position_m"], -x["overlap_m"]))
  return overlaps


def print_overlap_report(
    overlaps: list,
    weekday: int,
    kst: str,
    track_id: str = "",
    min_m: float = None,
    max_m: float = None,
):
  scope = f"선로 [{track_id}]" if track_id else "전체 선로"
  if min_m is not None and max_m is not None:
    scope += f" [{min_m:.0f}m ~ {max_m:.0f}m]"

  print(
      f"▶ {scope} 충돌/점유 겹침 점검 ({weekday}요일 {kst}) - 총"
      f" {len(overlaps)}건:"
  )
  if not overlaps:
    print("  - 점유 겹침(충돌)이 감지되지 않았습니다.")
    return

  for idx, ov in enumerate(overlaps, start=1):
    print(
        f"  [{idx}] 선로: {ov['track_id']} | 위치: {ov['position_m']:7.1f}m"
        f" ({ov['low_m']:.1f}m~{ov['high_m']:.1f}m) | 겹침: {ov['overlap_m']:.2f}m"
    )
    print(
        f"       - {ov['train_a']} ({ov['type_a']}, {ov['speed_a']:.1f}km/h,"
        f" {ov['status_a']})"
    )
    print(
        f"       - {ov['train_b']} ({ov['type_b']}, {ov['speed_b']:.1f}km/h,"
        f" {ov['status_b']})"
    )

def print_help():
  print("=" * 72)
  print(" [명령어 사용법] (요일: 1=월 ~ 7=일)")
  print("  1. 전체 조회              : 1 11:34")
  print("  2. 역 조회 (자동좌표매칭) : 1 11:34 s:서울   (또는 s:동대문, s:영등포 등)")
  print("  3. 열차 번호 조회         : 1 11:34 t:KTX020")
  print("  4. 선로 조회 (+간격 계산) : 1 11:34 r:landxml_2")
  print("  5. 선로 구간 조회         : 1 11:34 r:landxml_2 0 5000")
  print("  6. 등록된 역/선로 목록    : stations / tracks")
  print("  7. 다이어조회            : 1 d:KTX020")
  print("  8. 시간대 충돌 조회(선로별 가능) : 1 11:34 check or 1 11:34 check r:landxml_2")
  print("  0. 도움말 / 종료          : help / q")
  print("=" * 72)


if __name__ == "__main__":
  client = GodotTrainQueryClient()

  try:
    while True:
      print_help()
      user_input = input("\n명령어 입력 > ").strip()
      if not user_input:
        continue
      cmd_lower = user_input.lower()
      if cmd_lower == "q":
        break
      if cmd_lower == "help":
        continue
      if cmd_lower == "stations":
        names = sorted(client.stations.keys())
        print(f"▶ 인식된 전체 역 목록 ({len(names)}개):")
        print("  " + ", ".join(names))
        continue
      if cmd_lower == "tracks":
        print(f"▶ 인식된 전체 선로 목록 ({len(client.tracks)}개):")
        for tk in client.tracks:
          print(f"  - {tk['id']:32s} ({tk['name']})")
        continue

      parts = user_input.split()
      if len(parts) < 2:
        print(
            "⚠ 형식 오류: '요일/날짜 시각(또는 now)' 또는 '요일/날짜 d:열차번호'를 입력하세요."
        )
        continue

      now_dt = datetime.now(ZoneInfo("Asia/Seoul"))
      try:
        weekday, date_label = parse_weekday_token(parts[0], now_dt)
      except ValueError as e:
        print(f"⚠ {e}")
        continue

      # 7) 다이어 조회 명령 (예: 1 d:KTX020, 26-12-15 d:KTX020, now d:KTX020)
      if parts[1].lower().startswith("d:"):
        target_train = parts[1][2:]
        diag = client.get_diagram(weekday=weekday, train=target_train)

        if not diag or not diag.get("stops"):
          print(
              f"▶ [{target_train}] 열차의 {date_label} (weekday={weekday}) 운행"
              " 다이어를 찾을 수 없습니다."
          )
        else:
          print(
              f"▶ 열차 [{diag['train']}] ({diag['type']}) {date_label}"
              f" (weekday={weekday}) 운행 다이어:"
          )
          print(
              f"  {'정차역':16s} | {'도착 시각':10s} | {'출발 시각':10s} | {'정차시간'}"
          )
          print("  " + "-" * 54)
          for st in diag["stops"]:
            dwell = f"{st['dwell_s']}초" if st["dwell_s"] > 0 else "통과/시발"
            print(
                f"  {st['station']:16s} | {st['arrival']:10s} |"
                f" {st['departure']:10s} | {dwell}"
            )
        continue

      kst = parse_kst_token(parts[1], now_dt)

      train_no = ""
      track_id = ""
      station_name = ""
      check_overlap = False
      min_m = None
      max_m = None
      nums = []

      for token in parts[2:]:
        lower_tok = token.lower()
        if lower_tok in ("c", "check", "overlap", "overlaps"):
          check_overlap = True
        elif lower_tok.startswith("t:"):
          train_no = token[2:]
        elif lower_tok.startswith("r:"):
          track_id = token[2:]
        elif lower_tok.startswith("s:"):
          station_name = token[2:]
        else:
          try:
            nums.append(float(token))
          except ValueError:
            print(f"⚠ 알 수 없는 옵션 무시됨: {token}")

      if len(nums) >= 2:
        min_m, max_m = nums[0], nums[1]

      results = client.query(
          weekday=weekday,
          kst=kst,
          train=train_no,
          track_id=track_id,
          min_m=min_m,
          max_m=max_m,
      )

      if check_overlap:
        overlaps = detect_overlaps(results)
        print_overlap_report(
            overlaps,
            weekday=weekday,
            kst=kst,
            track_id=track_id,
            min_m=min_m,
            max_m=max_m,
        )
        continue

      if station_name:
        st_trains, matched_names = filter_by_station_auto(
            results, client.stations, station_name
        )
        name_info = f" (매칭 역명: {', '.join(matched_names)})" if matched_names else ""
        print(
            f"▶ [{station_name}] 역 현황{name_info} ({date_label} {kst}) - 총"
            f" {len(st_trains)}대:"
        )
        if not st_trains:
          print("  - 현재 해당 역 승강장 및 반경 내에 열차가 없습니다.")
        for tr in st_trains:
          print(
              f"  - 열차: {tr['train']:9s} ({tr['type']:14s}) | 선로:"
              f" {tr['track_id']:26s} | 위치: {tr['low_m']:7.1f}m | 속도:"
              f" {tr['speed_kmh']:5.1f}km/h | {tr['status']}"
          )

      elif train_no:
        if not results:
          print(
              f"▶ 열차 [{train_no}]는 {date_label} {kst} 시점에 운행 중이지"
              " 않습니다."
          )
        else:
          first = results[0]
          print(
              f"▶ 열차 [{first['train']}] ({first['type']}) 상세 정보"
              f" ({date_label} {kst}):"
          )
          print(
              f"  - 속도: {first['speed_kmh']} km/h | 상태: {first['status']}"
          )
          for seg in results:
            print(
                f"  - 점유 선로: {seg['track_id']} ({seg['low_m']:.1f}m ~"
                f" {seg['high_m']:.1f}m)"
            )

      elif track_id:
        range_str = (
            f" [{min_m:.0f}m ~ {max_m:.0f}m]" if min_m is not None else ""
        )
        print(
            f"▶ 선로 [{track_id}]{range_str} 현황 ({date_label} {kst}) - 총"
            f" {len(results)}대:"
        )
        if not results:
          print("  - 해당 구간에 열차가 없습니다.")
        else:
          for i, tr in enumerate(results):
            print(
                f"  [{i+1}] {tr['low_m']:7.1f}m ~ {tr['high_m']:7.1f}m | 열차:"
                f" {tr['train']:8s} ({tr['type']}) | 속도:"
                f" {tr['speed_kmh']:5.1f}km/h | {tr['status']}"
            )
            if i < len(results) - 1:
              nxt = results[i + 1]
              gap_m = nxt["low_m"] - tr["high_m"]
              ref_speed = max(tr["speed_kmh"], nxt["speed_kmh"])
              print(
                  f"       ↕ 간격: {gap_m:,.1f}m ({gap_m / 1000:.2f}km) | 시격:"
                  f" 약 {format_headway(gap_m, ref_speed)}"
              )

      else:
        print(
            f"▶ 전체 노선 운행 현황 ({date_label} {kst}) - 총 {len(results)}대:"
        )
        for tr in results[:15]:
          print(
              f"  - {tr['train']:8s} | {tr['track_id']:28s} |"
              f" {tr['low_m']:7.1f}m~{tr['high_m']:7.1f}m |"
              f" {tr['speed_kmh']:5.1f}km/h"
          )
        if len(results) > 15:
          print(
              f"  ... 외 {len(results) - 15}대 생략 (선로별 조회는 r:선로ID, 역별"
              " 조회는 s:역이름)"
          )

  finally:
    client.close()
    print("시뮬레이터 정상 종료.")
