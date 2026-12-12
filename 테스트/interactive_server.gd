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

	# 파이썬에게 준비 완료 신호 전송
	print("[READY]")

	# 표준 입력(stdin) 대기 루프
	while true:
		var line := OS.read_string_from_stdin().strip_edges()
		if line == "" or line == "EXIT":
			break

		var req = JSON.parse_string(line)
		if typeof(req) != TYPE_DICTIONARY:
			print("[RES]" + JSON.stringify({"error": "Invalid JSON"}))
			continue

		var weekday: int = req.get("weekday", 1)
		var kst: String = req.get("kst", "08:00:00")
		var filter_track: String = req.get("track_id", "")
		var min_m: float = req.get("min_m", -INF) if req.get("min_m") != null else -INF
		var max_m: float = req.get("max_m", INF) if req.get("max_m") != null else INF

		var target_now := (weekday - 1) * DAY + Schedule.clock_seconds(kst)
		_sync_simulation_to(target_now)
		var trains := _collect_trains(target_now, filter_track, min_m, max_m)
		trains.sort_custom(func(a, b): return a.low_m < b.low_m)

		# 결과 전송 (버퍼 밀림 방지를 위해 한 줄로 출력)
		print("[RES]" + JSON.stringify(trains))

	quit()

func _collect_trains(now: float, filter_track: String, min_m: float, max_m: float) -> Array[Dictionary]:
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
				service.advance(now - due)
				_append_if_match(service, legs, train_no, filter_track, min_m, max_m, result)
			departure += 1

	for slot: int in _sim._managed:
		for departure: int in _sim._trips[slot]:
			var trip: SurveyService = _sim._trips[slot][departure]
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
	# 이전 조회 시각이 현재 목표 시각보다 미래라면 시뮬레이터 상태를 초기 리빌드
	if _sim._service_time > target or _sim._service_time == 0.0:
		_sim._rebuild_traffic(target)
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
