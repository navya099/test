extends SceneTree

const Schedule := preload("res://scripts/network_schedule.gd")
const DAY := 86400

var _sim
var _monday: float

func _initialize() -> void:
	call_deferred("_run")

func _run() -> void:
	# 인자 형식: MAP.railmap WEEKDAY(1~7) TARGET_KST(HH:MM:SS) [선택: OUTPUT.csv]
	var args := OS.get_cmdline_user_args()
	if args.size() < 3:
		printerr("Usage: godot --headless -s res://scripts/snapshot.gd -- MAP.railmap WEEKDAY TARGET_KST [OUTPUT.csv]")
		quit(1)
		return

	var map_path := args[0]
	var weekday := args[1].to_int()
	var target_s := Schedule.clock_seconds(args[2])
	var target_now := (weekday - 1) * DAY + target_s

	# 메인 씬 로드 및 초기화 (렌더링 비활성화)
	var scene := load("res://main.tscn") as PackedScene
	_sim = scene.instantiate()
	root.add_child(_sim)
	_sim.set_process(false)
	_sim.set_physics_process(false)

	if _sim.route == null:
		printerr("Failed to load map.")
		quit(1)
		return

	_monday = posmod(-_sim._clock_weekday, 7) * float(DAY)
	_sim._legacy_origin = _monday - DAY

	# 해당 시점까지 시뮬레이션 및 CTC 상태 동기화
	_sync_simulation_to(target_now)

	# 출력 준비 (CSV 파일 지정 시 파일로, 아니면 콘솔 출력)
	var out_file: FileAccess = null
	if args.size() >= 4:
		out_file = FileAccess.open(args[3], FileAccess.WRITE)
		out_file.store_csv_line(["kst", "train", "train_type", "speed_kmh", "status", "track_id", "low_m", "high_m"])

	print("=== Snapshot at Weekday %d, %s ===" % [weekday, args[2]])
	_dump_all_trains(target_now, out_file)

	if out_file != null:
		out_file.close()
	quit()


func _sync_simulation_to(target_now: float) -> void:
	var target := _monday + target_now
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


func _dump_all_trains(now: float, out_file: FileAccess) -> void:
	# 1. 일반 스케줄 열차 조회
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
				_print_or_save(service, legs, train_no, now, out_file)
			departure += 1

	# 2. CTC/역 관제 관리 열차 조회
	for slot: int in _sim._managed:
		for departure: int in _sim._trips[slot]:
			var trip: SurveyService = _sim._trips[slot][departure]
			_print_or_save(trip, trip.route.legs(), trip.train_number, now, out_file)


func _print_or_save(trip: SurveyService, legs: Array[SurveyTrainPath.Leg], number: String, now: float, out_file: FileAccess) -> void:
	var nose := Schedule.car_half_length(trip.train_type, 0)
	var has_formation := Schedule.FORMATION_GEOMETRY.has(trip.train_type)
	var rear := Schedule.rear_extent(trip.train_type) if has_formation else nose
	if has_formation and trip.reversed_consist():
		var last := int(Schedule.FORMATION_GEOMETRY[trip.train_type][0]) - 1
		var rear_cab := Schedule.car_half_length(trip.train_type, last)
		rear += nose - rear_cab
		nose = rear_cab

	for leg in legs:
		var first := maxf(leg.origin, trip.station - rear)
		var last := minf(leg.origin + leg.length, trip.station + nose)
		if first >= last:
			continue
		var a := leg.station(first)
		var b := leg.station(last)
		var lo := minf(a, b)
		var hi := maxf(a, b)
		var track_id: String = _sim.world.routes[leg.track_index].id
		var speed_kmh := trip.speed * 3.6

		if out_file != null:
			out_file.store_csv_line([_kst(now), number, trip.train_type, "%.2f" % speed_kmh, trip.status, track_id, "%.2f" % lo, "%.2f" % hi])
		else:
			print("[%s] 열차:%s (%s) | 속도:%.1f km/h | 상태:%s | 노선:%s | 위치:%.1fm ~ %.1fm" % [
				_kst(now), number, trip.train_type, speed_kmh, trip.status, track_id, lo, hi
			])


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
	var ms := posmod(roundi(seconds * 1000.0), DAY * 1000)
	return "%02d:%02d:%02d.%03d" % [ms / 3600000, ms / 60000 % 60, ms / 1000 % 60, ms % 1000]
