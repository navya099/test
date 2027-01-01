# civil3d-bve

Civil 3D 에서 내보낸 LandXML 선형을 openBVE 구문(`.curve` / `.pitch`)으로, 부본선은 `.rail` 로 변환한다.
계산(`core`, 배선은 `layout`), 명령줄(`cli`), 화면(`gui`)이 나뉘어 있어 화면 없이도 쓸 수 있다. Python 3.10 이상, `numpy`, `scipy` 가 필요하다.

## 설치

```bash
pip install "git+https://github.com/navya099/test.git#subdirectory=civil3d_bve_converter"
```

저장소를 받아 둔 경우 `pip install -e civil3d_bve_converter` 로 설치하면 수정한 코드가 바로 반영된다.

## 다른 프로젝트에서 불러오기

```python
from civil3d_bve import convert, load_alignment

r = convert('선형.xml')                                   # 파일을 쓰지 않는다
r = convert(['8공구.xml', '9공구.xml'], 'out/평면선형')     # 이어 붙여 변환하고 저장
r = convert('4호선.xml', alignment_name='하선', offset=15487)

r.blocks        # 25 m 블록: track_position, c3d_station, radius, pitch, turn
r.nodes         # openBVE 가 지나는 블록 시작점: northing, easting, elevation, bearing_deg
r.final         # 검증 수치: max_xy_m, straight_max_bearing_deg ...
r.warnings      # 사용자에게 보여 줄 경고
r.curve_text, r.pitch_text, r.header_text                # 루트에 넣을 구문
r.save('out/평면선형')                                    # 나중에 저장

al = load_alignment('선형.xml')                           # 변환 없이 설계 선형만
n, e, bearing = al.plan(1234.5)                          # 측점의 좌표와 방위각 [rad]
z = al.elevation(1234.5)
```

잘못된 입력은 `ValueError`, 계산 실패는 `RuntimeError`, 파일 문제는 `OSError` 로 알린다.
`progress=함수` 를 넘기면 진행 상황을 문자열로 받는다.

## 명령줄

```bash
civil3d-bve 선형.xml -o out/평면선형
civil3d-bve 8공구.xml 9공구.xml -o out/평면선형     # 이어 붙이기
civil3d-bve 4호선.xml --list                      # 선형 이름 보기
civil3d-bve 4호선.xml -n 하선 --offset 15487 -o out/평면선형
civil3d-bve 선형.xml --json -q                    # 저장 없이 검증 결과만 JSON 으로
```

`python -m civil3d_bve ...` 도 같다. 종료 코드는 0 성공, 1 변환 실패, 2 인자 오류다.

## 구간 구성 (도면 여러 개에서 본선 고르기)

본선이 여러 노선을 지나면 달리는 순서대로 한 줄에 한 구간씩 적은 구성 파일(.txt)을 LandXML 대신 준다.

```
# LandXML ; 선형 이름 ; 옆으로 띄울 거리[m] (오른쪽 +) ; 종단 LandXML ; 종단 선형 이름
송도오이도.xml ; 수인선-상선
안산선.xml ; 안산선 ; -2.15
한대앞수원.xml ; 상선 ; 0 ; 임시.xml ; 인천발KTX
```

```bash
civil3d-bve 본선구성.txt --offset -20 -o out/평면선형
```

- 파일 경로는 구성 파일이 있는 폴더를 기준으로 찾는다.
- 셋째 칸을 적으면 중심선을 그만큼 평행하게 띄운다. 완화곡선도 근사하지 않는다.
- 다음 구간이 이 구간의 중간에서 시작하거나, 앞 구간이 다음 구간의 중간에서 끝나면 만나는 점에서 자른다.
- 종단이 없는 선형은 넷째, 다섯째 칸에 적은 선형의 종단을 빌려 쓴다. 종단점을 그 선형의 직각 방향으로 옮긴다.
- 이음부의 표고가 다르고 앞뒤 구배가 같으면, 바로 앞 종단점을 옮겨 구배를 바꾸지 않고 맞춘다. 옮긴 종단점은 경고로 알린다. 구배가 다르면 고치지 않고 경고만 한다.
- 분기기처럼 짧은 곡선은 블록 경계의 위치에 따라 오차가 크게 달라진다. `--offset` 을 1 m 씩 바꿔 작은 값을 고른다.

## 배선 (부본선을 .rail 로)

부본선을 선로마다 선형 하나로 그려 LandXML 로 내보낸다. 한 파일에 여러 선로가 있어도 되고, 본선이 섞여 있으면 건너뛴다.

```python
from civil3d_bve import convert, convert_layout

r = convert('본선.xml', 'out/평면선형')
y = convert_layout(r, '제천역.xml', 'out/배선.txt', first_rail=11, rails={'하부본선': 1})
y.text          # .rail / .railend 구문
y.sidings       # 선로별 name, rail, points(track_position, x, y), final(오차)
```

```bash
civil3d-bve 본선.xml -o out/평면선형 --layout 제천역.xml --first-rail 11 --rail 하부본선=1
```

- 설계 본선이 아니라 BVE 로 옮긴 본선의 노드에서 재므로, 본선의 위치 오차가 부본선으로 옮겨 가지 않는다. **본선을 다시 변환하면 배선도 다시 만들어야 한다.**
- openBVE 는 `.rail` 을 25 m 노드 사이에서 직선으로 잇는다. 리드곡선처럼 급한 곳은 노드 사이가 수십 cm 벗어나며, 값은 결과의 `노드 사이` 에 나온다.
- 분기점이 노드에 맞지 않으면 바로 앞 노드에서 시작하고 바로 뒤 노드에서 끝낸다. 선형 끝이 본선이나 다른 부본선에 0.5 m 안으로 붙어 있으면 그 끝 노드를 그 선로 위에 놓고, 아니면 접선을 연장한다. 도면이 본선과 조금 어긋나 합류한 뒤에도 나란히 가는 부분은 합류점에서 잘라 레일이 겹치지 않게 한다.
- 부본선에 종단이 없으면 높이는 본선과 같게(Y=0) 둔다.
- 선로는 본선과 반대 방향으로 그려도 된다.
- 첫 `.rail` 에만 레일 오브젝트 번호(`rail_type`, 기본 0)를 쓴다.
- 분기기 오브젝트, `.switch`, 승강장은 만들지 않는다.

## 자선 분기 (본선이 역에서 옆 선로로 들어가는 경우)

열차가 부본선으로 지나가는 역은, 역 도면에 그 경로로 그린 본선에서 필요한 구간만 원래 본선에 끼워 넣는다.

```python
from civil3d_bve import apply_detours, convert

apply_detours('본선.xml', [('반곡역.xml', 117085, 117900)], 'out/본선.xml', name='선형1')
r = convert('out/본선.xml', 'out/평면선형')
```

```bash
civil3d-bve 본선.xml -n 선형1 -o out/평면선형 --detour 반곡역.xml 117085 117900
```

- 두 숫자는 갈라지기 직전과 돌아온 직후 **직선 위**의 측점이다. 원래 본선의 시점부터 이어 센 측점(`C3DStation`)으로 적는다.
- 역 도면의 본선은 이름이 원래 본선과 달라도 찾는다. 지정한 구간 밖은 달라도 쓰지 않는다.
- 갈라지고 돌아오는 부분은 원곡선이어야 한다. 도면의 직선이 본선과 0.5 m, 0.3° 안에서 어긋나 있으면 같은 반경으로 다시 접하게 맞춘다. 도면이 본선과 정확히(0.1 mm) 이어져 있으면 완화곡선 중간에서 갈라져도 되며 형상을 그대로 쓴다. 이때 도면의 직선이 본선 직선보다 길게 이어져도 된다.
- 본선 길이가 조금 바뀌므로 그 뒤 역의 배선도 다시 만든다. 도면 측점은 파정을 넣어 유지한다.
- 분기 곡선은 한 블록보다 짧아 오차가 크게 나올 수 있다. 측점에 더할 값(`offset`)을 1 m 씩 바꿔 보면 줄어드는 자리가 있다.
- 화면에는 아직 이 기능이 없다.

## 화면

```bash
civil3d-bve-gui
```

설치하지 않았으면 `테스트/bvecivil3d실제선형구현테스트.py` 를 실행한다.

## 출력 파일

| 파일 | 내용 |
|---|---|
| `<이름>.txt` | `.curve` (`--turn` 이면 `.turn` 포함) |
| `종단선형.txt` | `.pitch` |
| `시작좌표.txt` | `With Route` 에 넣을 시작 좌표, 방위각, 표고 |
| `배선.txt` | `.rail`, `.railend` (배선을 지정했을 때) |
| `<이름>.csv` | 블록별 값. 도면 측점은 `DisplayStation` 열 |

## 지원 범위

- 평면: 직선, 원곡선, 완화곡선(`japaneseCubic`, `cubicParabola`, `clothoid`). 원곡선 사이 완화곡선은 지원하지 않는다.
- 종단: `PVI`, `ParaCurve`. 측점 파정(`StaEquation`)을 반영한다.

## 테스트

```bash
python -m unittest discover -s tests
```
