# civil3d-bve

Civil 3D 에서 내보낸 LandXML 선형을 openBVE 구문(`.curve` / `.pitch`)으로 변환한다.
계산(`core`), 명령줄(`cli`), 화면(`gui`)이 나뉘어 있어 화면 없이도 쓸 수 있다. Python 3.10 이상, `numpy`, `scipy` 가 필요하다.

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
| `<이름>.csv` | 블록별 값. 도면 측점은 `DisplayStation` 열 |

## 지원 범위

- 평면: 직선, 원곡선, 완화곡선(`japaneseCubic`, `cubicParabola`, `clothoid`). 원곡선 사이 완화곡선은 지원하지 않는다.
- 종단: `PVI`, `ParaCurve`. 측점 파정(`StaEquation`)을 반영한다.

## 테스트

```bash
python -m unittest discover -s tests
```
