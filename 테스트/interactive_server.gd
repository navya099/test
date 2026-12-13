extends SceneTree

const Schedule := preload("res://scripts/network_schedule.gd")
const DAY := 86400

var _sim
var _monday: float

func _initialize() -> void:
	call_deferred("_start_server")

func _start_server() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() < 1:
		printerr("Missing MAP.railmap argument")
		quit(1)
		return

	print("[LOG] 1/3 메인 씬 및 맵 데이터 로드 중...")
	var scene := load("res://main.tscn") as PackedScene
	_sim = scene.instantiate()
	root.add_child(_sim)
	_sim.set_process(false)
	_sim.set_physics_process(false)

	if _sim.route == null:
		printerr("Failed to load map")
		quit(1)
		return

	_monday = posmod(-_sim._clock_weekday, 7) * float(DAY)
	_sim._legacy_origin = _monday - DAY

	print("[LOG] 2/3 선로 및 역 정보 추출 중...")
	var meta := _extract_map_metadata()
	print("[META]" + JSON.stringify(meta))

	print("[LOG] 3/3 서버 대기 루프 시작")
	print("[READY]")

	while true:
		var line := OS.read_string_from_stdin().strip_edges()
		if line == "" or line == "EXIT":
			break

		var req = JSON.parse_string(line)
		if typeof(req) != TYPE_DICTIONARY:
			print("[RES]" + JSON.stringify({"error": "Invalid JSON"}))
			continue

		var mode: String = req.get("mode", "snapshot")
		var weekday: int = req.get("weekday", 1)

		if mode == "diagram":
			var target_train: String = req.get("train", "").strip_edges().to_upper()
			var diagram := _get_train_diagram(weekday, target_train)
			print("[RES]" + JSON.stringify(diagram))
			continue

		var kst: String = req.get("kst", "08:00:00")
		var filter_train: String = req.get("train", "").strip_edges().to_upper()
		var filter_track: String = req.get("track_id", "").strip_edges()
		var min_m: float = req.get("min_m", -INF) if req.get("min_m") != null else -INF
		var max_m: float = req.get("max_m", INF) if req.get("max_m") != null else INF

		var target_now := (weekday - 1) * DAY + Schedule.clock_seconds(kst)
		_sync_simulation_to(target_now)
		var trains := _collect_trains(target_now, filter_train, filter_track, min_m, max_m)
		trains.sort_custom(func(a, b): return a.low_m < b.low_m)

		print("[RES]" + JSON.stringify(trains))

	quit()

func _extract_map_metadata() -> Dictionary:
	var tracks := []
	for r in _sim.world.routes:
		tracks.append({"id": str(r.get("id", "")), "name": str(r.get("name", ""))})

	var stations := {}
	if "stations" in _sim.world and typeof(_sim.world.stations) == TYPE_ARRAY:
		for st in _sim.world.stations:
			var s_name := str(st.get("name", "")).strip_edges()
			if s_name == "":
				continue
			var r_idx: int = st.get("route_index", -1)
			var pos: float = float(st.get("station", st.get("position", 0.0)))
			var t_id := str(_sim.world.routes[r_idx].id) if r_idx >= 0 and r_idx < _sim.world.routes.size() else ""
			if not stations.has(s_name):
				stations[s_name] = []
			stations[s_name].append({"track_id": t_id, "pos_m": snapped(pos, 0.1)})

	if stations.is_empty():
		for slot in range(_sim._templates.size()):
			var service: SurveyService = _sim._templates[slot]
			if service == null or not ("stops" in service):
				continue
			for stop in service.stops:
				var s_name := str(stop.get("name", stop.get("station_name", ""))).strip_edges()
				if s_name != "" and not stations.has(s_name):
					stations[s_name] = []

	return {"tracks": tracks, "stations": stations}

func _get_train_diagram(weekday: int, target_train: String) -> Dictionary:
	var day_start := _monday + (weekday - 1) * DAY
	var day_end := day_start + DAY

	for slot in range(_sim._templates.size()):
		var service: SurveyService = _sim._templates[slot]
		if service == null:
			continue

		var duration := service.trip_end(_sim.TERMINAL_HOLD_S)
		var dep_idx: int = _sim._latest_departure(slot, day_start - duration) + 1 if duration < INF else 0

		while true:
			var dep_abs: float = _sim._departure_at(slot, dep_idx)
			if dep_abs >= day_end:
				break
			var train_no: String = _sim._scheduled_train_number(slot, dep_idx)
			if train_no.to_upper() == target_train:
				var stops_list := []
				for i in range(service.stops.size()):
					var stop: Dictionary = service.stops[i]
					var s_name := str(stop.get("name", stop.get("station_name", ""))).strip_edges()
					if s_name == "" or "entry" in s_name.to_lower() or "exit" in s_name.to_lower():
						continue

					# 가능한 도착 시간 오프셋 키 후보들 자동 탐색
					var arr_offset := 0.0
					for k in ["arrive_s", "arrival_s", "arrive", "arrival", "time_s", "time", "offset_s"]:
						if stop.has(k):
							arr_offset = float(stop[k])
							break

					# 가능한 출발 시간 오프셋 키 후보들 자동 탐색
					var dep_offset := arr_offset
					var found_dep := false
					for k in ["depart_s", "departure_s", "depart", "departure"]:
						if stop.has(k):
							dep_offset = float(stop[k])
							found_dep = true
							break

					# 출발 시각 키 대신 정차 시간(dwell_s / dwell / hold_s) 키만 있는 경우 보정
					if not found_dep:
						for k in ["dwell_s", "dwell", "hold_s", "stop_s"]:
							if stop.has(k):
								dep_offset = arr_offset + float(stop[k])
								break

					stops_list.append({
						"station": s_name,
						"arrival": _kst(dep_abs - _monday + arr_offset),
						"departure": _kst(dep_abs - _monday + dep_offset),
						"dwell_s": roundi(dep_offset - arr_offset),
						"raw_keys": stop.keys() # 디버깅용 키 확인
					})
				return {
					"train": train_no,
					"type": service.train_type,
					"stops": stops_list
				}
			dep_idx += 1

	return {}


func _collect_trains(now: float, filter_train: String, filter_track: String, min_m: float, max_m: float) -> Array[Dictionary]:
	var result: Array[Dictionary] = []
	for slot in range(_sim._templates.size()):
		var service: SurveyService = _sim._templates[slot]
		if service == null or _sim._managed.has(slot):
			continue
		var pattern: Dictionary = _sim._patterns[slot]
		var duration := service.trip_end(_sim.TERMINAL_HOLD_S)
		if int(pattern.get("daily_count", 0)) == 0 and float(pattern.get("spawn_interval_s", 0.0)) == 0.0 \
				and not service.stops[-1].has("boundary_kmh"):
			duration = INF
		var departure: int = _sim._latest_departure(slot, _monday + now - duration) + 1 if duration < INF else 0
		var legs: Array[SurveyTrainPath.Leg] = service.route.legs() if service.route is SurveyTrainPath else _fallback_leg(slot, service)

		while true:
			var due: float = _sim._departure_at(slot, departure) - _monday
			if due > now:
				break
			if due + duration > now:
				var train_no: String = _sim._scheduled_train_number(slot, departure)
				if filter_train == "" or train_no.to_upper() == filter_train:
					service.advance(now - due)
					_append_if_match(service, legs, train_no, filter_track, min_m, max_m, result)
			departure += 1

	for slot: int in _sim._managed:
		for departure: int in _sim._trips[slot]:
			var trip: SurveyService = _sim._trips[slot][departure]
			if filter_train == "" or trip.train_number.to_upper() == filter_train:
				_append_if_match(trip, trip.route.legs(), trip.train_number, filter_track, min_m, max_m, result)

	return result

func _append_if_match(trip: SurveyService, legs: Array[SurveyTrainPath.Leg], number: String,
		filter_track: String, min_m: float, max_m: float, result: Array[Dictionary]) -> void:
	var nose := Schedule.car_half_length(trip.train_type, 0)
	var has_formation := Schedule.FORMATION_GEOMETRY.has(trip.train_type)
	var rear := Schedule.rear_extent(trip.train_type) if has_formation else nose
	if has_formation and trip.reversed_consist():
		var last := int(Schedule.FORMATION_GEOMETRY[trip.train_type][0]) - 1
		var rear_cab := Schedule.car_half_length(trip.train_type, last)
		rear += nose - rear_cab
		nose = rear_cab

	for leg in legs:
		var track_id: String = _sim.world.routes[leg.track_index].id
		if filter_track != "" and track_id != filter_track:
			continue
		var first := maxf(leg.origin, trip.station - rear)
		var last := minf(leg.origin + leg.length, trip.station + nose)
		if first >= last:
			continue
		var a := leg.station(first)
		var b := leg.station(last)
		var lo := minf(a, b)
		var hi := maxf(a, b)
		if hi < min_m or lo > max_m:
			continue

		result.append({
			"train": number,
			"type": trip.train_type,
			"speed_kmh": snapped(trip.speed * 3.6, 0.01),
			"status": trip.status,
			"track_id": track_id,
			"low_m": snapped(lo, 0.01),
			"high_m": snapped(hi, 0.01)
		})

func _sync_simulation_to(target_now: float) -> void:
	var target := _monday + target_now
	var warmup_start := maxf(_monday, target - 7200.0)

	if _sim._service_time > target or _sim._service_time < warmup_start:
		_sim._rebuild_traffic(warmup_start)
		if _sim._service_time < warmup_start:
			_sim._service_time = warmup_start

	var next_due := _next_managed_departure()
	var ctc_step := 0.5
	while _sim._service_time < target:
		var next: float = minf(target, _sim._service_time + ctc_step)
		if _sim._station_dispatch.is_idle():
			next = minf(target, maxf(next, next_due))
		_sim._service_time = next
		if not _sim._station_dispatch.is_idle() or next >= next_due:
			for slot: int in _sim._managed:
				_sim._advance_station_trips(slot)
			_sim._spawn_station_trips()
			next_due = _next_managed_departure()

func _fallback_leg(slot: int, service: SurveyService) -> Array[SurveyTrainPath.Leg]:
	var leg := SurveyTrainPath.Leg.new()
	leg.track_index = _sim._pattern_origins[slot]
	leg.first = service.route.start_distance()
	leg.last = service.route.end_distance()
	leg.origin = leg.first
	leg.length = leg.last - leg.first
	return [leg]

func _next_managed_departure() -> float:
	var due := INF
	for slot: int in _sim._managed:
		due = minf(due, _sim._departure_at(slot, _sim._managed[slot].next))
	return due

func _kst(seconds: float) -> String:
	var total_s := posmod(roundi(seconds), DAY)
	return "%02d:%02d:%02d" % [total_s / 3600, (total_s % 3600) / 60, total_s % 60]
