from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import subprocess
import threading
import webbrowser
from urllib.parse import urlsplit, parse_qs
from plotly.offline import get_plotlyjs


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
        rc = self.proc.poll()
        out_rest = self.proc.stdout.read()
        err_rest = self.proc.stderr.read()
        raise RuntimeError(
            f"Godot 시작 실패 (returncode={rc})\n"
            f"[STDOUT]\n{out_rest}\n[STDERR]\n{err_rest}"
        )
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
    if self.proc.poll() is not None:
      raise RuntimeError(
          f"Godot 프로세스가 이미 종료되었습니다 (code={self.proc.returncode})."
      )
    payload = {
        "weekday": weekday,
        "kst": kst,
        "train": train,
        "track_id": track_id,
        "min_m": min_m,
        "max_m": max_m,
    }
    self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
    self.proc.stdin.flush()
    while True:
      line = self.proc.stdout.readline()
      if not line:
        err_rest = self.proc.stderr.read()
        raise RuntimeError(
            f"Godot 프로세스가 예기치 않게 종료되었습니다.\n{err_rest}"
        )
      if line.startswith("[RES]"):
        return json.loads(line[5:])

  def get_diagram(self, weekday: int, train: str) -> dict:
    if self.proc.poll() is not None:
      raise RuntimeError(
          f"Godot 프로세스가 이미 종료되었습니다 (code={self.proc.returncode})."
      )
    payload = {"mode": "diagram", "weekday": weekday, "train": train}
    self.proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
    self.proc.stdin.flush()
    while True:
      line = self.proc.stdout.readline()
      if not line:
        err_rest = self.proc.stderr.read()
        raise RuntimeError(
            f"Godot 프로세스가 예기치 않게 종료되었습니다.\n{err_rest}"
        )
      if line.startswith("[RES]"):
        return json.loads(line[5:])

  def close(self):
    if self.proc and self.proc.poll() is None:
      try:
        self.proc.stdin.write("EXIT\n")
        self.proc.stdin.flush()
        self.proc.wait(timeout=3)
      except Exception:
        self.proc.kill()


class LiveMapHub:

  def __init__(self):
    self.lock = threading.Lock()
    self.version = 0
    self.static_revision = 0
    self.static_trace = None
    self.motion = None
    self.traces = []
    self.layout = {}
    self.html = ""
    self.server = None
    self.port = None
    self.browser_opened = False
    self.plotly_js = None

  def update_fig_dict(self, fig_dict: dict, *, static_trace=None, motion=None):
    # The producer supplies a cached, immutable static trace and three
    # dynamic traces. Keep the original full-figure call compatible.
    data = fig_dict.get("data", [])
    if static_trace is not None:
      data = [static_trace, *data]
    first = data[0] if data else None
    with self.lock:
      if first is not self.static_trace:
        self.static_revision += 1
        self.static_trace = first
      self.version += 1
      self.traces = data
      self.layout = fig_dict.get("layout", {})
      self.motion = motion

  def get_payload(self, static_revision=None) -> dict:
    with self.lock:
      full = str(self.static_revision) != static_revision
      return {
          "version": self.version,
          "static_revision": self.static_revision,
          "full": full,
          "motion": self.motion,
          "data": self.traces if full else self.traces[1:],
          "layout": self.layout if full else {"title": self.layout.get("title", {})},
      }

  def set_html(self, html_str: str):
    with self.lock:
      self.html = html_str

  def get_html(self) -> str:
    with self.lock:
      return self.html

  def ensure_server(self) -> int:
    with self.lock:
      if self.server is not None:
        return self.port

      hub = self

      class Handler(BaseHTTPRequestHandler):

        def do_GET(self):
          request = urlsplit(self.path)
          path = request.path
          if path in ("/", "/index.html"):
            body = hub.get_html().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
          elif path == "/plotly.js":
            body = hub.plotly_js
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
          elif path == "/state.json":
            params = parse_qs(request.query)
            payload = hub.get_payload(params.get("static_revision", [None])[0])
            since = params.get("since", [""])[0]
            if since == str(payload["version"]) or payload["version"] == 0:
              self.send_response(204)
              self.send_header("Cache-Control", "no-store")
              self.send_header("Access-Control-Allow-Origin", "*")
              self.end_headers()
              return
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
          else:
            self.send_response(404)
            self.end_headers()

        def log_message(self, format, *args):
          return

      self.plotly_js = get_plotlyjs().encode("utf-8")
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
      server = self.server
      self.server = None
      self.port = None
      self.browser_opened = False
    if server is not None:
      server.shutdown()
      server.server_close()