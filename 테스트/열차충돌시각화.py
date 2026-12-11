from bisect import bisect_right
import json
from pathlib import Path
import webbrowser
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from pyproj import Transformer

# 수학 계산용 Horizontal 클래스 임포트 (XML 파싱 기능은 미사용)
from landxml import Horizontal

# ---------------------------------------------------------
# 0. 기준 경로 설정 및 상대 경로 해석 (.resolve())
# ---------------------------------------------------------
WORLD_FILE_DIRECTORY = Path(r'C:/Users/KDB/Downloads/Seoul-SeoulStation-400/')  # 월드맵 경로
ALIGNMENT_DIRECTORY = (WORLD_FILE_DIRECTORY / 'routes').resolve()
SERVICE_FILE = (WORLD_FILE_DIRECTORY / 'timetable.json').resolve()
NETWORK_FILE = (WORLD_FILE_DIRECTORY / 'network.json').resolve()

COLLISION_PATH = Path(r'c:/temp/')  # 충돌 로그 파일 경로
COLLISION_CSV = (COLLISION_PATH / 'collision_data.csv').resolve()
OUTPUT_HTML = (COLLISION_PATH / 'seoul_station_400_integrated_map.html').resolve()  # 저장될 HTML 경로

print(f"[경로 확인] 월드 폴더: {WORLD_FILE_DIRECTORY}")
print(f"[경로 확인] 선형 폴더: {ALIGNMENT_DIRECTORY}")
print(f"[경로 확인] 충돌 로그: {COLLISION_CSV}")
print(f"[경로 확인] 시간표 파일: {SERVICE_FILE}")
print(f"[경로 확인] 네트워크 파일: {NETWORK_FILE}")
print(f"[경로 확인] 결과 저장: {OUTPUT_HTML}\n")

# .alignment 파일을 .json으로 자동 일괄 리네이밍
renamed_count = 0
for align_path in sorted(ALIGNMENT_DIRECTORY.rglob('*.alignment')):
    target_json = align_path.with_suffix('.json')
    align_path.replace(target_json)
    renamed_count += 1

if renamed_count > 0:
    print(f"[자동 변환] .alignment 파일 {renamed_count}개를 .json으로 리네이밍했습니다.")

# ---------------------------------------------------------
# 1. 개별 선형 JSON 일괄 자동 로드 (파일명 = 선로 ID)
# ---------------------------------------------------------
tracks_registry = {}

for json_path in sorted(ALIGNMENT_DIRECTORY.rglob('*.json')):
    try:
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        if isinstance(data, dict) and 'horizontal' in data:
            horiz_spans = []
            for item in data['horizontal']:
                shape = {k: v for k, v in item.items() if k not in ('start', 'end', 'first', 'last')}
                horiz_spans.append(Horizontal(
                    item['start'], item['end'],
                    tuple(item['first']), tuple(item['last']), shape
                ))
            tracks_registry[json_path.stem] = horiz_spans
    except Exception as e:
        print(f"[건너뜀] {json_path.name} -> {e}")

print(f"[로드 완료] 총 {len(tracks_registry)}개 선형 데이터 로드 완료!")

# ---------------------------------------------------------
# 2. timetable.json 로드 및 열차별 실제 제원/운행 정보 매핑
# ---------------------------------------------------------
TRAIN_INFO_MAP = {}
if SERVICE_FILE.exists():
    with open(SERVICE_FILE, 'r', encoding='utf-8') as f:
        service_data = json.load(f)

    for svc in service_data.get('services', []):
        t_num = str(svc['train_number']).upper()
        TRAIN_INFO_MAP[t_num] = {
            'train_type': svc.get('train_type', '').lower(),
            'origin_name': svc.get('origin_name', ''),
            'destination_name': svc.get('destination_name', ''),
            'departure_kst': svc.get('departure_kst', ''),
        }
    print(f"[로드 완료] timetable.json 열차 {len(TRAIN_INFO_MAP)}편 정보 로드 완료!")


def get_train_specs(train_id):
    """timetable.json의 실제 train_type을 조회하여 정확한 전장(m)과 전폭(m) 및 설명 반환"""
    tid = str(train_id).upper()
    info = TRAIN_INFO_MAP.get(tid)

    if info:
        t_type = info['train_type']
        desc = f"{info['origin_name']}→{info['destination_name']} ({info['departure_kst']}발, {t_type})"
        if t_type == 'ktx':
            return 388.0, 2.97, desc
        elif t_type == 'emu':
            return 200.0, 2.95, desc
        elif t_type == 'mugunghwa':
            return 210.0, 2.90, desc

    # timetable.json에 없는 경우 Fallback
    if tid.startswith('KTX'):
        return 388.0, 2.97, "KTX 편성(추정)"
    return 200.0, 2.95, "전동/일반 편성(추정)"


# ---------------------------------------------------------
# 3. 좌표 변환기 및 2D 차체 폴리곤 생성 함수
# ---------------------------------------------------------
transformer = Transformer.from_crs("EPSG:5186", "EPSG:4326", always_xy=True)


def build_train_polygon_latlon(spans, center_sta, length_m, width_m):
    """선형 곡률을 따라 휘어지는 실제 열차 차체(직사각형 폴리곤) 위경도 좌표 생성"""
    ends = [s.end for s in spans]
    half_len = length_m / 2.0
    half_w = width_m / 2.0

    stas = np.linspace(center_sta - half_len, center_sta + half_len, max(3, int(length_m // 5) + 1))
    left_e, left_n = [], []
    right_e, right_n = [], []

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

    poly_lon, poly_lat = transformer.transform(poly_e, poly_n)
    return list(poly_lat), list(poly_lon)

# ---------------------------------------------------------
# 3-1. 겹침 구간(실제 충돌 영역) 폴리곤 생성
# ---------------------------------------------------------
def build_overlap_band_latlon(spans, center_sta, overlap_m, width_m):
    """겹침 구간(center_sta ± overlap/2)을 따라 폭 width_m 의 띠 폴리곤 위경도 생성"""
    half_len = overlap_m / 2.0
    half_w = width_m / 2.0

    # 겹침이 매우 짧아도 최소 3점 확보
    n_pts = max(3, int(overlap_m // 2) + 1)
    stas = np.linspace(center_sta - half_len, center_sta + half_len, n_pts)

    ends = [s.end for s in spans]
    left_e, left_n = [], []
    right_e, right_n = [], []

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
    poly_lon, poly_lat = transformer.transform(poly_e, poly_n)
    return list(poly_lat), list(poly_lon)


def classify_severity(overlap_m, len1, len2):
    """겹침률(짧은 열차 대비 겹침 길이) 기준 심각도 분류"""
    ratio = overlap_m / max(1.0, min(len1, len2))
    if ratio >= 0.6:
        return 'critical', ratio      # 심각
    elif ratio >= 0.3:
        return 'moderate', ratio      # 중간
    else:
        return 'minor', ratio         # 경미

# ---------------------------------------------------------
# 4. Plotly 지도 시각화 (선형 + 분기기 + 승강장 + 열차 차체)
# ---------------------------------------------------------
fig = go.Figure()

# (A) 전 노선 선형 중심선 그리기 (단일 트레이스로 병합하여 HTML 파일 용량 및 렌더링 속도 최적화)
track_lats, track_lons = [], []
for track_id, spans in tracks_registry.items():
    pts = []
    for sp in spans:
        steps = max(2, int((sp.end - sp.start) // 10))
        for i in range(steps + 1):
            s = sp.start + (sp.end - sp.start) * i / steps
            pts.append(sp.evaluate(s))
    easts, norths = zip(*pts)
    t_lons, t_lats = transformer.transform(easts, norths)
    track_lats.extend(list(t_lats) + [None])
    track_lons.extend(list(t_lons) + [None])

fig.add_trace(go.Scattermap(
    lat=track_lats, lon=track_lons,
    mode='lines',
    line=dict(width=1.8, color='#444444'),
    name=f'전체 궤도 선형 ({len(tracks_registry)}개)',
    hoverinfo='skip'
))

# (B) network.json 분기기 접점 및 역사 승강장 레이어 추가
if NETWORK_FILE.exists():
    with open(NETWORK_FILE, 'r', encoding='utf-8') as f:
        net_data = json.load(f)

    # 분기기(connections) 접점
    conn_lats, conn_lons, conn_texts = [], [], []
    for conn_id, info in net_data.get('connections', {}).items():
        if conn_id.endswith('_reverse') or '_reverse_' in conn_id:
            continue
        r_from = info['from']['route']
        s_from = float(info['from']['station_m'])
        if r_from in tracks_registry:
            spans = tracks_registry[r_from]
            idx = min(bisect_right([s.end for s in spans], s_from), len(spans) - 1)
            e, n = spans[idx].evaluate(s_from)
            lon, lat = transformer.transform(e, n)
            conn_lats.append(lat)
            conn_lons.append(lon)
            conn_texts.append(
                f"<b>[분기기: {conn_id}]</b><br>"
                f"From: {r_from} ({s_from:.2f}m)<br>"
                f"To: {info['to']['route']} ({info['to']['station_m']:.2f}m)"
            )

    fig.add_trace(go.Scattermap(
        lat=conn_lats, lon=conn_lons,
        mode='markers',
        marker=dict(size=6, color='#F39C12', opacity=0.85),
        text=conn_texts,
        hoverinfo='text',
        name='분기기/연결 접점'
    ))

    # 승강장(platform) 구간
    plat_lats, plat_lons = [], []
    for st_id, st_info in net_data.get('stations', {}).items():
        for rt in st_info.get('routes', []):
            plat = rt.get('platform')
            if plat and plat['route'] in tracks_registry:
                spans = tracks_registry[plat['route']]
                stas = np.linspace(float(plat['start_m']), float(plat['end_m']), 10)
                for s in stas:
                    idx = min(bisect_right([sp.end for sp in spans], s), len(spans) - 1)
                    e, n = spans[idx].evaluate(s)
                    lon, lat = transformer.transform(e, n)
                    plat_lats.append(lat)
                    plat_lons.append(lon)
                plat_lats.append(None)
                plat_lons.append(None)

    fig.add_trace(go.Scattermap(
        lat=plat_lats, lon=plat_lons,
        mode='lines',
        line=dict(width=6, color='#9B59B6'),
        name='역사 승강장 구간'
    ))
    print(f"[로드 완료] network.json 분기기 {len(conn_lats)}개 및 승강장 레이어 적용 완료!")

# ---------------------------------------------------------
# (C) 충돌 시점 열차 1, 열차 2 실제 2D 차체 폴리곤 및 상세 핀
#     - 심각도별 색상 구분
#     - 겹침 구간(빨간 띠) 하이라이트
# ---------------------------------------------------------
df = pd.read_csv(COLLISION_CSV)
target_df = df[df['선로 ID'].isin(tracks_registry.keys())].copy()
target_df = target_df.drop_duplicates(
    subset=['선로 ID', '열차 1', '열차 2', '최대 겹침 중심 측점 (m)']
)

# 심각도별 스타일 정의
SEVERITY_STYLE = {
    'critical': dict(fill='rgba(231, 76, 60, 0.55)',  line='rgb(192, 57, 43)',
                     label='심각 (겹침 ≥ 60%)',    order=0),
    'moderate': dict(fill='rgba(243, 156, 18, 0.45)', line='rgb(211, 126, 0)',
                     label='중간 (30~60%)',        order=1),
    'minor':    dict(fill='rgba(241, 196, 15, 0.40)', line='rgb(183, 149, 11)',
                     label='경미 (< 30%)',         order=2),
}

# 심각도별로 열차1/열차2/겹침띠 폴리곤 좌표를 누적
bucket = {sev: dict(
    t1_lats=[], t1_lons=[],
    t2_lats=[], t2_lons=[],
    ov_lats=[], ov_lons=[],
) for sev in SEVERITY_STYLE}

info_lats, info_lons, info_texts = [], [], []

for _, row in target_df.iterrows():
    tid = row['선로 ID']
    spans = tracks_registry[tid]
    c_sta = float(row['최대 겹침 중심 측점 (m)'])
    overlap = float(row['최대 겹침 (m)'])

    len1, wid1, desc1 = get_train_specs(row['열차 1'])
    len2, wid2, desc2 = get_train_specs(row['열차 2'])

    # 열차 중심 측점
    t1_center = c_sta - (len1 / 2.0) + (overlap / 2.0)
    t2_center = c_sta + (len2 / 2.0) - (overlap / 2.0)

    # 열차 차체 폴리곤
    lat1, lon1 = build_train_polygon_latlon(spans, t1_center, len1, wid1)
    lat2, lon2 = build_train_polygon_latlon(spans, t2_center, len2, wid2)

    # 겹침 띠 폴리곤 (폭은 두 열차 중 좁은 쪽 사용 → 실제 접촉 영역에 가깝게)
    band_width = min(wid1, wid2)
    ov_lat, ov_lon = build_overlap_band_latlon(spans, c_sta, overlap, band_width)

    # 심각도 분류 후 버킷에 누적
    sev, ratio = classify_severity(overlap, len1, len2)
    b = bucket[sev]
    b['t1_lats'].extend(lat1 + [None]); b['t1_lons'].extend(lon1 + [None])
    b['t2_lats'].extend(lat2 + [None]); b['t2_lons'].extend(lon2 + [None])
    b['ov_lats'].extend(ov_lat + [None]); b['ov_lons'].extend(ov_lon + [None])

    # 상세 핀
    idx = min(bisect_right([s.end for s in spans], c_sta), len(spans) - 1)
    ce, cn = spans[idx].evaluate(c_sta)
    clon, clat = transformer.transform(ce, cn)
    info_lats.append(clat)
    info_lons.append(clon)
    info_texts.append(
        f"<b>[{row['선로']}] ({tid})</b><br>"
        f"발생 시각: {row['시작 (KST)']} ~ {row['마지막 감지 (KST)']}<br>"
        f"<b>열차 1:</b> {row['열차 1']} [{desc1}, {len1}m]<br>"
        f"<b>열차 2:</b> {row['열차 2']} [{desc2}, {len2}m]<br>"
        f"실제 겹침: <b>{overlap:.1f}m</b> "
        f"(겹침률 <b>{ratio*100:.1f}%</b>, 중심 측점: {c_sta}m)<br>"
        f"<b>심각도: {SEVERITY_STYLE[sev]['label']}</b>"
    )

# ---- 심각도별 폴리곤 trace 추가 (열차1 → 열차2 → 겹침 띠 순으로 겹치도록) ----
for sev, style in sorted(SEVERITY_STYLE.items(), key=lambda kv: kv[1]['order']):
    b = bucket[sev]
    if not any(b['t1_lats']):
        continue

    # 열차 1 차체 (채움)
    fig.add_trace(go.Scattermap(
        lat=b['t1_lats'], lon=b['t1_lons'],
        mode='lines', fill='toself',
        fillcolor=style['fill'],
        line=dict(width=1.2, color=style['line']),
        name=f'열차 1 차체 · {style["label"]}',
        legendgroup=f'sev_{sev}',
        hoverinfo='skip',
    ))
    # 열차 2 차체 (외곽선만)
    fig.add_trace(go.Scattermap(
        lat=b['t2_lats'], lon=b['t2_lons'],
        mode='lines',
        line=dict(width=2.0, color=style['line']),
        name=f'열차 2 차체(외곽) · {style["label"]}',
        legendgroup=f'sev_{sev}',
        hoverinfo='skip',
    ))
    # 겹침 띠 (가장 위)
    fig.add_trace(go.Scattermap(
        lat=b['ov_lats'], lon=b['ov_lons'],
        mode='lines', fill='toself',
        fillcolor='rgba(255, 0, 0, 0.75)',
        line=dict(width=1.5, color='rgb(139, 0, 0)'),
        name=f'겹침 구간 · {style["label"]}',
        legendgroup=f'sev_{sev}',
        hoverinfo='skip',
    ))

# ---- 상세 핀 (겹침 띠 위에 표시) ----
fig.add_trace(go.Scattermap(
    lat=info_lats, lon=info_lons,
    mode='markers',
    marker=dict(size=13, color='#C0392B', opacity=0.95),
    text=info_texts,
    hoverinfo='text',
    name='충돌 지점 상세',
))

fig.update_layout(
map=dict(
style="open-street-map",
center=dict(
lat=np.mean(info_lats) if info_lats else 37.51,
lon=np.mean(info_lons) if info_lons else 126.94
),
zoom=14
),
title=f'통합 철도망({len(tracks_registry)}개 선형 · 분기기 · 승강장) 및 실제 열차 차체 충돌 분석 지도',
margin=dict(r=0, t=40, l=0, b=0),
height=900
)
fig.write_html(str(OUTPUT_HTML), include_plotlyjs='cdn')
print(f"\n[저장 완료] 지도 파일이 성공적으로 저장되었습니다: {OUTPUT_HTML}")

fig.show()