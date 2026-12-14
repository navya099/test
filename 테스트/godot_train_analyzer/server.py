from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import subprocess
import threading
import webbrowser


class GodotTrainQueryClient:

  def __init__(self, godot_exe: str, project_dir: str, map_path: str):
    self.proc = subprocess.Popen(
        [
            godot_exe,
            "--headless",
            "--path",
            project_dir,
            "-s",
            "res://tools/interactive_server.gd",
            "--",
            map_path,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        bufsize=1,
    )
    self.tracks = []
    self.stations = {}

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
        break

  def query(
      self,
      weekday: int,
      kst: str,
      train: str = "",
      track_id: str = "",
      min_m: float = None,
      max_m: float = None,
  ) -> list[dict]:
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

  def get_diagram(self, weekday: int, train: str) -> dict:
    payload = {"mode": "diagram", "weekday": weekday, "train": train}
    self.proc.stdin.write(json.dumps(payload) + "\n")
    self.proc.stdin.flush()
    while True:
      line = self.proc.stdout.readline()
      if not line:
        raise RuntimeError("Godot 프로세스가 예기치 않게 종료되었습니다.")
      if line.startswith("[RES]"):
        return json.loads(line[5:])

  def close(self):
    if self.proc and self.proc.poll() is None:
      self.proc.stdin.write("EXIT\n")
      self.proc.stdin.flush()
      self.proc.wait()


class LiveMapHub:

  def __init__(self):
    self.lock = threading.Lock()
    self.version = 0
    self.traces = []
    self.layout = {}
    self.server = None
    self.port = None
    self.browser_opened = False

  def update_fig_dict(self, fig_dict: dict):
    with self.lock:
      self.version += 1
      self.traces = fig_dict.get("data", [])
      self.layout = fig_dict.get("layout", {})

  def get_payload(self) -> dict:
    with self.lock:
      return {
          "version": self.version,
          "data": self.traces,
          "layout": self.layout,
      }

  def ensure_server(self) -> int:
    with self.lock:
      if self.server is not None:
        return self.port
      hub = self

      class Handler(BaseHTTPRequestHandler):

        def do_GET(self):
          if self.path.split("?", 1)[0] == "/state.json":
            body = json.dumps(hub.get_payload(), ensure_ascii=False).encode(
                "utf-8"
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
          else:
            self.send_response(404)
            self.end_headers()

        def log_message(self, format, *args):
          return

      httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
      self.port = httpd.server_address[1]
      self.server = httpd
      threading.Thread(target=httpd.serve_forever, daemon=True).start()
      return self.port

  def open_once(self, uri: str):
    with self.lock:
      if not self.browser_opened:
        webbrowser.open(uri)
        self.browser_opened = True

  def shutdown(self):
    with self.lock:
      if self.server is not None:
        self.server.shutdown()
        self.server.server_close()
        self.server = None
        self.port = None