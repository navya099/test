from bisect import bisect_right
from pathlib import Path
from html import escape
import json
import numpy as np
import plotly.graph_objects as go
from pyproj import Transformer

TRANSFORMER = Transformer.from_crs("EPSG:5186", "EPSG:4326", always_xy=True)


def get_train_specs(train_id: str, train_info_map: dict):
  tid = str(train_id).upper()
  info = train_info_map.get(tid)
  if info:
    t_type = info["train_type"]
    desc = f"{info['origin_name']}→{info['destination_name']} ({info['departure_kst']}발, {t_type})"
    if t_type == "ktx":
      return 388.0, 2.97, desc
    if t_type == "emu":
      return 200.0, 2.95, desc
    if t_type == "mugunghwa":
      return 210.0, 2.90, desc
  if tid.startswith("KTX"):
    return 388.0, 2.97, "KTX 편성(추정)"
  return 200.0, 2.95, "전동/일반 편성(추정)"


def sta_to_latlon(tracks_registry: dict, route_id: str, sta_m: float):
  spans = tracks_registry.get(route_id)
  if not spans:
    return None, None
  ends = [s.end for s in spans]
  s_val = max(spans[0].start, min(spans[-1].end, float(sta_m)))
  idx = min(bisect_right(ends, s_val), len(spans) - 1)
  try:
    e, n = spans[idx].evaluate(s_val)
    lon, lat = TRANSFORMER.transform(e, n)
    if np.isfinite(lat) and np.isfinite(lon):
      return lat, lon
  except Exception:
    pass
  return None, None


def build_train_polygon_latlon(spans, center_sta, length_m, width_m):
  ends = [s.end for s in spans]
  half_len = length_m / 2.0
  half_w = width_m / 2.0
  stas = np.linspace(
      center_sta - half_len,
      center_sta + half_len,
      max(3, int(length_m // 5) + 1),
  )
  left_e, left_n, right_e, right_n = [], [], [], []
  for s in stas:
    idx = min(bisect_right(ends, s), len(spans) - 1)
    span = spans[idx]
    e, n = span.evaluate(s)
    te, tn = span.tangent(s)
    ne, nn = -tn, te
    left_e.append(e + ne * half_w)
    left_n.append(n + nn * half_w)
    right_e.append(e - ne * half_w)
    right_n.append(n - nn * half_w)
  poly_e = left_e + right_e[::-1] + [left_e[0]]
  poly_n = left_n + right_n[::-1] + [left_n[0]]
  poly_lon, poly_lat = TRANSFORMER.transform(poly_e, poly_n)
  return list(poly_lat), list(poly_lon)


def build_live_html(port: int, title: str = "열차 조회 지도") -> str:
  return f"""<!DOCTYPE html>
<html lang="ko">
<head>
  <meta charset="utf-8" />
  <title>{escape(title)}</title>
  <script src="http://127.0.0.1:{port}/plotly.js"></script>
  <style>
    html, body, #map-container {{
      margin: 0; padding: 0; width: 100%; height: 100%; background: #111;
    }}
    #live-status {{
      position: fixed; bottom: 12px; left: 12px; z-index: 1000;
      background: #222; color: #fff; padding: 6px 10px;
      font: 13px sans-serif; border-radius: 4px;
    }}
  </style>
</head>
<body>
  <div id="map-container"></div>
  <div id="live-status" role="status">서버 연결 중…</div>
  <script>
    const STATE_URL = location.protocol === "file:"
      ? "http://127.0.0.1:{port}/state.json" : "/state.json";
    let currentVersion = -1;
    let staticRevision = -1;
    let initialized = false;
    const container = document.getElementById("map-container");
    const status = document.getElementById("live-status");

    async function pollState() {{
      try {{
        const res = await fetch(STATE_URL + "?since=" + currentVersion + "&static_revision=" + staticRevision, {{ cache: "no-store" }});
        if (res.status === 204) return;
        if (!res.ok) throw new Error("HTTP " + res.status);
        const payload = await res.json();
        if (payload.version === currentVersion) return;
        if (typeof Plotly === "undefined") throw new Error("Plotly 로드 실패");

        if (!initialized || payload.full) {{
          const nextLayout = Object.assign({{}}, payload.layout || {{}});
          nextLayout.uirevision = "live-map";
          nextLayout.map = Object.assign({{}}, nextLayout.map || {{}}, {{
            uirevision: "live-map"
          }});
          await Plotly.newPlot(container, payload.data, nextLayout, {{ responsive: true }});
          initialized = true;
        }} else {{
          // Trace 0 is the static railway alignment. Traces 1–3 are
          // train bodies, train markers and overlap markers respectively.
          // Never reapply server map.center/zoom/bearing/pitch after initialization.
          const dynamicIndices = [1, 2, 3];
          const dynamicTraces = payload.data;
          await Plotly.update(container, {{
            lat: dynamicTraces.map(trace => trace.lat || []),
            lon: dynamicTraces.map(trace => trace.lon || []),
            text: dynamicTraces.map(trace => trace.text || [])
          }}, {{
            "title.text": payload.layout?.title?.text || ""
          }}, dynamicIndices);
        }}
        // A failed render must be retried with the same version.
        staticRevision = payload.static_revision;
        currentVersion = payload.version;
        status.textContent = "갱신 #" + currentVersion + " · " +
          new Date().toLocaleTimeString("ko-KR");
        status.style.color = "#9fe8a8";
      }} catch (err) {{
        console.error("Live map update failed", err);
        status.textContent = "갱신 오류 (재시도 중): " + err.message;
        status.style.color = "#ff9b9b";
      }} finally {{
        // Do not overlap fetches or asynchronous Plotly renders.
        setTimeout(pollState, 500);
      }}
    }}

    pollState();
  </script>
</body>
</html>
"""


def build_static_track_trace(tracks_registry: dict) -> dict:
  track_lats, track_lons, track_hover = [], [], []
  for track_id, spans in tracks_registry.items():
    for sp in spans:
      steps = max(2, int((sp.end - sp.start) // 10))
      for i in range(steps + 1):
        s = sp.start + (sp.end - sp.start) * i / steps
        try:
          e, n = sp.evaluate(s)
          lon, lat = TRANSFORMER.transform(e, n)
          if np.isfinite(lat) and np.isfinite(lon):
            track_lats.append(lat)
            track_lons.append(lon)
            track_hover.append(f"선로: <b>{track_id}</b>")
        except Exception:
          pass
      track_lats.append(None)
      track_lons.append(None)
      track_hover.append(None)

  trace = go.Scattermap(
          lat=track_lats,
          lon=track_lons,
          mode="lines",
          line=dict(width=1.8, color="#666666"),
          text=track_hover,
          hoverinfo="text",
          name="전체 궤도 선형",
      )
  # Normalize once, not on every snapshot.
  return json.loads(go.Figure(data=[trace]).to_json())["data"][0]


def render_live_query_map(
    hub,
    assets: dict,
    trains: list[dict],
    overlaps: list[dict] | None = None,
    title_suffix: str = "",
    output_html: Path = Path(r"c:/temp/godott_live_query_map.html"),
    open_browser: bool = True,
) -> Path:
  tracks_registry = assets.get("tracks_registry", {})
  train_info_map = assets.get("train_info_map", {})
  fig = go.Figure()

  # Assets are loaded once per CLI session and treated as immutable.
  cached = assets.get("_live_static_trace")
  if cached is None or cached[0] is not tracks_registry:
    cached = (tracks_registry, build_static_track_trace(tracks_registry))
    assets["_live_static_trace"] = cached

  poly_lats, poly_lons = [], []
  pin_lats, pin_lons, pin_texts = [], [], []

  for tr in trains:
    tid = tr.get("track_id", "")
    spans = tracks_registry.get(tid)
    if not spans:
      continue
    low_m = float(tr.get("low_m", 0.0))
    high_m = float(tr.get("high_m", low_m))
    center_sta = (low_m + high_m) * 0.5
    spec_len, wid_m, desc = get_train_specs(tr.get("train", ""), train_info_map)
    seg_len = high_m - low_m
    draw_len = seg_len if seg_len > 1.0 else spec_len

    lat_p, lon_p = build_train_polygon_latlon(spans, center_sta, draw_len, wid_m)
    if lat_p and lon_p:
      poly_lats.extend(lat_p + [None])
      poly_lons.extend(lon_p + [None])

    plat, plon = sta_to_latlon(tracks_registry, tid, center_sta)
    if plat is not None and plon is not None:
      pin_lats.append(plat)
      pin_lons.append(plon)
      pin_texts.append(
          f"<b>[열차: {tr.get('train', '')}]</b> ({tr.get('type', '')})<br>"
          f"선로: <b>{tid}</b> ({low_m:.1f}m ~ {high_m:.1f}m)<br>"
          f"편성: {desc} (차체 {draw_len:.1f}m × {wid_m:.2f}m)<br>"
          f"속도: <b>{float(tr.get('speed_kmh', 0.0)):.1f} km/h</b> | 상태:"
          f" {tr.get('status', '')}"
      )

  fig.add_trace(
      go.Scattermap(
          lat=poly_lats,
          lon=poly_lons,
          mode="lines",
          fill="toself",
          fillcolor="rgba(46, 204, 113, 0.50)",
          line=dict(width=1.5, color="rgb(39, 174, 96)"),
          name="조회 열차 차체",
          hoverinfo="skip",
      )
  )

  fig.add_trace(
      go.Scattermap(
          lat=pin_lats,
          lon=pin_lons,
          mode="markers",
          marker=dict(size=10, color="#2ECC71", opacity=0.95),
          text=pin_texts,
          hoverinfo="text",
          name="조회 열차 위치",
      )
  )

  ov_lats, ov_lons, ov_texts = [], [], []
  if overlaps:
    for ov in overlaps:
      tid = ov.get("track_id", "")
      c_sta = float(ov.get("position_m", 0.0))
      olat, olon = sta_to_latlon(tracks_registry, tid, c_sta)
      if olat is not None and olon is not None:
        ov_lats.append(olat)
        ov_lons.append(olon)
        ov_texts.append(
            f"<b>[충돌/겹침: {tid}]</b> 위치 {c_sta:.1f}m (겹침"
            f" {ov.get('overlap_m', 0):.2f}m)<br>"
            f"열차 A: {ov.get('train_a', '')} | 열차 B: {ov.get('train_b', '')}"
        )

  fig.add_trace(
      go.Scattermap(
          lat=ov_lats,
          lon=ov_lons,
          mode="markers",
          marker=dict(size=13, color="#E74C3C", opacity=0.95),
          text=ov_texts,
          hoverinfo="text",
          name="충돌/겹침 지점",
      )
  )

  center_lat = float(np.mean(pin_lats)) if pin_lats else 37.55
  center_lon = float(np.mean(pin_lons)) if pin_lons else 126.97
  title_text = (
      f"열차 조회 지도{' · ' + title_suffix if title_suffix else ''}"
  )

  fig.update_layout(
      map=dict(
          style="carto-darkmatter",
          center=dict(lat=center_lat, lon=center_lon),
          zoom=13,
      ),
      title=title_text,
      margin=dict(r=0, t=60, l=0, b=0),
      height=880,
  )

  port = hub.ensure_server()
  # Plotly's encoder normalizes NumPy values and non-finite coordinates.
  hub.update_fig_dict(json.loads(fig.to_json()), static_trace=cached[1])

  page = build_live_html(port=port)
  hub.set_html(page)
  out_file = Path(output_html).resolve()
  out_file.parent.mkdir(parents=True, exist_ok=True)
  if not out_file.exists() or out_file.read_text(encoding="utf-8") != page:
    out_file.write_text(page, encoding="utf-8")

  if open_browser:
    hub.open_once(f"http://127.0.0.1:{port}/")

  return out_file