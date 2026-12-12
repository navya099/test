import json
import re
import subprocess

GODOT_EXE = r"F:\program\Godot_v4.7.2-stable_win64_console.exe"
PROJECT_DIR = r"F:\DOCUMENT\GitHub\railwaysurvey"  # project.godot이 있는 실제 폴더 경로로 수정
MAP_PATH = r"C:\Temp\Seoul-Gyeongjeon-Regular-Track3-K1945.railmap"  # 실제 .railmap 경로로 수정
import json
import subprocess

class GodotTrainQueryClient:

  def __init__(self):
    print("Godot 시뮬레이터 초기화 중 (최초 1회)...")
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
        bufsize=1,  # 줄 단위 버퍼링 필수
    )

    # [READY] 신호가 올 때까지 대기
    while True:
      line = self.proc.stdout.readline()
      if not line:
        raise RuntimeError(f"Godot 시작 실패:\n{self.proc.stderr.read()}")
      if "[READY]" in line:
        print("시뮬레이터 준비 완료!\n")
        break

  def query(
      self,
      weekday: int,
      kst: str,
      track_id: str = "",
      min_m: float = None,
      max_m: float = None,
  ):
    payload = {
        "weekday": weekday,
        "kst": kst,
        "track_id": track_id,
        "min_m": min_m,
        "max_m": max_m,
    }
    # Godot으로 한 줄 전송
    self.proc.stdin.write(json.dumps(payload) + "\n")
    self.proc.stdin.flush()

    # [RES] 응답이 올 때까지 읽기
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


if __name__ == "__main__":
  client = GodotTrainQueryClient()
  try:
    while True:
      user_input = input(
          "조회할 요일(1~7)과 시간 입력 (예: 1 08:30:00 / 종료: q): "
      ).strip()
      if user_input.lower() == "q":
        break

      parts = user_input.split()
      if len(parts) < 2:
        print("형식 오류! '요일 시간' 형태로 입력하세요. (예: 1 09:15:00)")
        continue

      w = int(parts[0])
      t = parts[1]
      # 선택적으로 선로 ID까지 입력 가능 (예: 1 08:30:00 landxml_3)
      track = parts[2] if len(parts) >= 3 else ""

      trains = client.query(weekday=w, kst=t, track_id=track)
      print(f"▶ 조회 결과: 총 {len(trains)}대")
      for tr in trains[:10]:  # 화면이 너무 길어지지 않게 상위 10대만 예시 출력
        print(
            f"  - {tr['train']:8s} | {tr['track_id']:25s} |"
            f" {tr['low_m']:7.1f}m~{tr['high_m']:7.1f}m |"
            f" {tr['speed_kmh']:5.1f}km/h"
        )
      if len(trains) > 10:
        print(f"  ... 외 {len(trains) - 10}대 생략")
      print("-" * 60)

  finally:
    client.close()
    print("시뮬레이터 정상 종료.")
