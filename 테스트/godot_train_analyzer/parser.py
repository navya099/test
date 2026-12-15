from datetime import datetime
import json
from pathlib import Path
import zipfile
from zoneinfo import ZoneInfo

from landxml import Horizontal

WEEKDAY_NAMES = {1: "월", 2: "화", 3: "수", 4: "목", 5: "금", 6: "토", 7: "일"}


def parse_weekday_token(token: str, now_dt: datetime) -> tuple[int, str]:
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
  if token.strip().lower() == "now":
    return now_dt.strftime("%H:%M")
  return token.strip()


def _parse_realtime_from_tokens(
    tokens: list[str], now_dt: datetime, default_weekday_tok: str = "now"
) -> dict:
  weekday_tok = default_weekday_tok
  kst_tok = "now"
  rest = list(tokens)

  if (
      len(rest) >= 2
      and not rest[0].lower().startswith(("t:", "r:", "s:", "d:"))
      and rest[0].lower()
      not in ("map", "nomap", "c", "check", "overlap", "overlaps")
  ):
    try:
      parse_weekday_token(rest[0], now_dt)
      weekday_tok = rest[0]
      kst_tok = rest[1]
      rest = rest[2:]
    except ValueError:
      pass

  parsed = {
      "mode": "realtime",
      "weekday_tok": weekday_tok,
      "kst_tok": kst_tok,
      "train": "",
      "track_id": "",
      "station": "",
      "check_overlap": False,
      "open_map": True,
      "min_m": None,
      "max_m": None,
      "unknown_tokens": [],
  }
  nums = []
  for tok in rest:
    low = tok.lower()
    if low == "map":
      parsed["open_map"] = True
    elif low == "nomap":
      parsed["open_map"] = False
    elif low in ("c", "check", "overlap", "overlaps"):
      parsed["check_overlap"] = True
    elif low.startswith("t:"):
      parsed["train"] = tok[2:]
    elif low.startswith("r:"):
      parsed["track_id"] = tok[2:]
    elif low.startswith("s:"):
      parsed["station"] = tok[2:]
    else:
      try:
        nums.append(float(tok))
      except ValueError:
        parsed["unknown_tokens"].append(tok)
  if len(nums) >= 2:
    parsed["min_m"], parsed["max_m"] = nums[0], nums[1]
  return parsed


def parse_query_tokens(tokens: list[str], now_dt: datetime) -> dict:
  if not tokens:
    raise ValueError("명령어를 입력하세요.")

  first_low = tokens[0].strip().lower()
  if first_low == "realtime":
    return _parse_realtime_from_tokens(
        tokens[1:], now_dt, default_weekday_tok="now"
    )

  if len(tokens) >= 2 and tokens[1].strip().lower() == "realtime":
    return _parse_realtime_from_tokens(
        tokens[2:], now_dt, default_weekday_tok=tokens[0].strip()
    )

  if len(tokens) < 2:
    raise ValueError("최소 '요일/날짜 시각(또는 now)' 또는 '요일/날짜 d:열차번호'를 입력하세요.")

  weekday, date_label = parse_weekday_token(tokens[0], now_dt)

  if tokens[1].lower().startswith("d:"):
    return {
        "mode": "diagram",
        "weekday": weekday,
        "date_label": date_label,
        "diagram_train": tokens[1][2:],
    }

  kst = parse_kst_token(tokens[1], now_dt)
  parsed = {
      "mode": "query",
      "weekday": weekday,
      "date_label": date_label,
      "kst": kst,
      "train": "",
      "track_id": "",
      "station": "",
      "check_overlap": False,
      "open_map": False,
      "min_m": None,
      "max_m": None,
      "unknown_tokens": [],
  }
  nums = []
  for tok in tokens[2:]:
    low = tok.lower()
    if low == "map":
      parsed["open_map"] = True
    elif low in ("c", "check", "overlap", "overlaps"):
      parsed["check_overlap"] = True
    elif low.startswith("t:"):
      parsed["train"] = tok[2:]
    elif low.startswith("r:"):
      parsed["track_id"] = tok[2:]
    elif low.startswith("s:"):
      parsed["station"] = tok[2:]
    else:
      try:
        nums.append(float(tok))
      except ValueError:
        parsed["unknown_tokens"].append(tok)

  if len(nums) >= 2:
    parsed["min_m"], parsed["max_m"] = nums[0], nums[1]
  return parsed


def load_railmap_zip_assets(railmap_path: Path) -> dict:
  rm_path = Path(railmap_path).resolve()
  tracks_registry = {}
  train_info_map = {}
  net_data = {}

  if not rm_path.exists():
    return {
        "tracks_registry": tracks_registry,
        "train_info_map": train_info_map,
        "net_data": net_data,
    }

  with zipfile.ZipFile(rm_path, "r") as zf:
    names = [n for n in zf.namelist() if not n.endswith("/")]

    for name in sorted(names):
      low = name.lower()
      base_low = Path(name).name.lower()
      if base_low in {"timetable.json", "network.json"}:
        continue
      if low.endswith(".json") or low.endswith(".alignment"):
        try:
          data = json.loads(zf.read(name).decode("utf-8"))
          if isinstance(data, dict) and "horizontal" in data:
            spans = []
            for item in data["horizontal"]:
              shape = {
                  k: v
                  for k, v in item.items()
                  if k not in ("start", "end", "first", "last")
              }
              spans.append(
                  Horizontal(
                      item["start"],
                      item["end"],
                      tuple(item["first"]),
                      tuple(item["last"]),
                      shape,
                  )
              )
            tracks_registry[Path(name).stem] = spans
        except Exception:
          pass

    tt_entries = [n for n in names if Path(n).name.lower() == "timetable.json"]
    if tt_entries:
      svc_data = json.loads(zf.read(tt_entries[0]).decode("utf-8"))
      for svc in svc_data.get("services", []):
        t_num = str(svc.get("train_number", "")).upper()
        if t_num:
          train_info_map[t_num] = {
              "train_type": str(svc.get("train_type", "")).lower(),
              "origin_name": svc.get("origin_name", ""),
              "destination_name": svc.get("destination_name", ""),
              "departure_kst": svc.get("departure_kst", ""),
          }

    net_entries = [n for n in names if Path(n).name.lower() == "network.json"]
    if net_entries:
      net_data = json.loads(zf.read(net_entries[0]).decode("utf-8"))

  return {
      "tracks_registry": tracks_registry,
      "train_info_map": train_info_map,
      "net_data": net_data,
  }


def current_kst_now() -> datetime:
  return datetime.now(ZoneInfo("Asia/Seoul"))