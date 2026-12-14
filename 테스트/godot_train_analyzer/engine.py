MIN_OVERLAP_M = 0.01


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
    all_trains: list[dict],
    stations_meta: dict,
    station_query: str,
    radius_m: float = 250.0,
) -> tuple[list[dict], list[str]]:
  clean_name = (
      station_query[:-1]
      if station_query.endswith("역") and len(station_query) > 2
      else station_query
  )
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
    status = tr.get("status", "")
    track = tr.get("track_id", "")
    lo, hi = tr.get("low_m", 0.0), tr.get("high_m", 0.0)
    is_stopped_here = any(
        f"Stopped: {name}" in status for name in matched_station_names
    ) or (f"Stopped: {clean_name}" in status)
    is_near_coord = any(
        c["track_id"] == track
        and hi >= (c["pos_m"] - radius_m)
        and lo <= (c["pos_m"] + radius_m)
        for c in target_coords
    )
    if is_stopped_here or is_near_coord:
      matched_trains.append(tr)

  matched_trains.sort(key=lambda x: (x["track_id"], x["low_m"]))
  return matched_trains, matched_station_names


def detect_overlaps(
    trains: list[dict], min_overlap_m: float = MIN_OVERLAP_M
) -> list[dict]:
  by_track = {}
  for tr in trains:
    by_track.setdefault(tr.get("track_id", ""), []).append(tr)

  overlaps = []
  for tid, items in by_track.items():
    ordered = sorted(items, key=lambda x: (x["low_m"], x["high_m"], x["train"]))
    for i in range(len(ordered)):
      a = ordered[i]
      for j in range(i + 1, len(ordered)):
        b = ordered[j]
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