from bisect import bisect_right
import json
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from pyproj import Transformer

from landxml import Horizontal

# 수학 계산용 Horizontal 클래스 임포트 (XML 파싱 기능은 미사용)

# ---------------------------------------------------------
# 0. .alignment 파일을 .json으로 자동 일괄 리네이밍
# ---------------------------------------------------------
json_dir = Path(r'C:\Temp\railway_survey_alignment')  # 선형 파일들이 모여있는 폴더 경로로 수정하세요

renamed_count = 0
for align_path in sorted(json_dir.rglob('*.alignment')):
    target_json = align_path.with_suffix('.json')
    # 동일 이름의 .json이 이미 있으면 덮어쓰기 (replace 사용)
    align_path.replace(target_json)
    renamed_count += 1

if renamed_count > 0:
    print(f"[자동 변환] .alignment 파일 {renamed_count}개를 .json으로 리네이밍했습니다.")

# ---------------------------------------------------------
# 1. 개별 선형 JSON 폴더 일괄 자동 로드 (파일명 = 선로 ID)
# ---------------------------------------------------------
tracks_registry = {}

for json_path in sorted(json_dir.rglob('*.json')):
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
            print(f"[로드 완료] {json_path.stem} (구간 {len(horiz_spans)}개)")
    except Exception as e:
        print(f"[건너뜀] {json_path.name} -> {e}")

print(f"\n총 {len(tracks_registry)}개 선형 자동 매칭 완료!\n")

# 좌표계 변환기: 한국 중부원점(EPSG:5186) -> 위경도(EPSG:4326)
transformer = Transformer.from_crs("EPSG:5186", "EPSG:4326", always_xy=True)


# ---------------------------------------------------------
# 2. 열차 편성별 제원 및 2D 차체 폴리곤 생성 함수
# ---------------------------------------------------------
def get_train_specs(train_id):
    """열차 번호에 따른 실제 편성 길이(m)와 차체 폭(m) 반환"""
    tid = str(train_id).upper()
    if tid.startswith('KTX'):
        return 388.0, 2.97  # KTX-1 20량 1편성 (길이 388m, 폭 2.97m)
    elif tid.startswith('K7'):
        return 200.0, 2.95  # KTX-산천 / 이음 급 10량 편성 (약 200m)
    else:
        return 210.0, 2.90  # 일반열차(ITX/무궁화 등) 편성 (약 210m)


def build_train_polygon_latlon(spans, center_sta, length_m, width_m):
    """선형 곡률을 따라 휘어지는 실제 열차 차체(직사각형 폴리곤) 위경도 좌표 생성"""
    ends = [s.end for s in spans]
    half_len = length_m / 2.0
    half_w = width_m / 2.0

    stas = np.linspace(center_sta - half_len, center_sta + half_len, max(3, int(length_m // 5) + 1))
    left_e, left_n = [], []
    right_e, right_n = [], []

    for s in stas:
        idx = bisect_right(ends, s)
        if idx >= len(spans):
            idx = len(spans) - 1
        span = spans[idx]

        e, n = span.evaluate(s)
        te, tn = span.tangent(s)
        ne, nn = -tn, te  # 진행 방향 좌/우 법선 벡터

        left_e.append(e + ne * half_w)
        left_n.append(n + nn * half_w)
        right_e.append(e - ne * half_w)
        right_n.append(n - nn * half_w)

    poly_e = left_e + right_e[::-1] + [left_e[0]]
    poly_n = left_n + right_n[::-1] + [left_n[0]]

    poly_lon, poly_lat = transformer.transform(poly_e, poly_n)
    return list(poly_lat), list(poly_lon)


# ---------------------------------------------------------
# 3. 충돌 데이터 로드 및 매칭 검증
# ---------------------------------------------------------
df = pd.read_csv('c:/temp/collision_data.csv')

unmatched = set(df['선로 ID'].unique()) - set(tracks_registry.keys())
if unmatched:
    print(f"[참고] 폴더에 없는 선로 ID: {unmatched}")

target_df = df[df['선로 ID'].isin(tracks_registry.keys())].copy()
# 동일 선로·열차쌍·위치 기준 대표 패턴 추출 (전체 요일 표시 원할 시 주석 처리)
target_df = target_df.drop_duplicates(subset=['선로 ID', '열차 1', '열차 2', '최대 겹침 중심 측점 (m)'])

# ---------------------------------------------------------
# 4. Plotly 지도 시각화 (선형 중심선 + 실제 차체 폴리곤 + 상세 핀)
# ---------------------------------------------------------
fig = go.Figure()

# (A) 로드된 모든 선형 중심선 그리기
for track_id, spans in tracks_registry.items():
    pts = []
    for sp in spans:
        steps = max(2, int((sp.end - sp.start) // 10))
        for i in range(steps + 1):
            s = sp.start + (sp.end - sp.start) * i / steps
            pts.append(sp.evaluate(s))
    easts, norths = zip(*pts)
    t_lons, t_lats = transformer.transform(easts, norths)

    fig.add_trace(go.Scattermap(
        lat=t_lats, lon=t_lons,
        mode='lines',
        line=dict(width=2, color='#333333'),
        name=f"선형: {track_id}"
    ))

# (B) 충돌 시점 열차 1, 열차 2 실제 차체 폴리곤 및 중심점 계산
t1_lats, t1_lons = [], []
t2_lats, t2_lons = [], []
info_lats, info_lons, info_texts = [], [], []

for _, row in target_df.iterrows():
    tid = row['선로 ID']
    spans = tracks_registry[tid]
    c_sta = float(row['최대 겹침 중심 측점 (m)'])
    overlap = float(row['최대 겹침 (m)'])

    len1, wid1 = get_train_specs(row['열차 1'])
    len2, wid2 = get_train_specs(row['열차 2'])

    t1_center = c_sta - (len1 / 2.0) + (overlap / 2.0)
    t2_center = c_sta + (len2 / 2.0) - (overlap / 2.0)

    lat1, lon1 = build_train_polygon_latlon(spans, t1_center, len1, wid1)
    lat2, lon2 = build_train_polygon_latlon(spans, t2_center, len2, wid2)

    t1_lats.extend(lat1 + [None])
    t1_lons.extend(lon1 + [None])
    t2_lats.extend(lat2 + [None])
    t2_lons.extend(lon2 + [None])

    idx = min(bisect_right([s.end for s in spans], c_sta), len(spans) - 1)
    ce, cn = spans[idx].evaluate(c_sta)
    clon, clat = transformer.transform(ce, cn)
    info_lats.append(clat)
    info_lons.append(clon)
    info_texts.append(
        f"<b>[{row['선로']}] ({tid})</b><br>"
        f"시각: {row['시작 (KST)']} ~ {row['마지막 감지 (KST)']}<br>"
        f"열차 1 (파랑): {row['열차 1']} ({len1}m)<br>"
        f"열차 2 (초록): {row['열차 2']} ({len2}m)<br>"
        f"겹침 길이: <b>{overlap}m</b> (중심 측점: {c_sta}m)<br>"
        f"이전 맵 감지: {row['이전 맵에서도 감지']}"
    )

# 열차 1 차체 (파란색 반투명)
fig.add_trace(go.Scattermap(
    lat=t1_lats, lon=t1_lons,
    mode='lines', fill='toself',
    fillcolor='rgba(0, 114, 189, 0.45)',
    line=dict(width=1.5, color='rgb(0, 114, 189)'),
    name='열차 1 실제 차체',
    hoverinfo='skip'
))

# 열차 2 차체 (초록색 반투명)
fig.add_trace(go.Scattermap(
    lat=t2_lats, lon=t2_lons,
    mode='lines', fill='toself',
    fillcolor='rgba(46, 204, 113, 0.45)',
    line=dict(width=1.5, color='rgb(39, 174, 96)'),
    name='열차 2 실제 차체',
    hoverinfo='skip'
))

# 충돌 중심점 마커
fig.add_trace(go.Scattermap(
    lat=info_lats, lon=info_lons,
    mode='markers',
    marker=dict(size=10, color='#EF553B'),
    text=info_texts,
    hoverinfo='text',
    name='충돌 지점 상세'
))

fig.update_layout(
    map=dict(
        style="open-street-map",
        center=dict(
            lat=np.mean(info_lats) if info_lats else 37.45,
            lon=np.mean(info_lons) if info_lons else 126.88
        ),
        zoom=14
    ),
    title=f'전 노선 선형({len(tracks_registry)}개) 및 실제 열차 차체 충돌 지도',
    margin=dict(r=0, t=40, l=0, b=0),
    height=850
)

fig.show()
# 단독 HTML 저장 시 아래 주석 해제
# fig.write_html("full_network_train_collision_map.html", include_plotlyjs='cdn')
