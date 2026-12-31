# Catenary AutoPlacer C03-2-FIX1
Python 독립 카탈로그 감사 도구. 원본 XLSX 및 ZIP은 수정하지 않습니다.

설치: `python -m pip install -r requirements.txt`

실행: `python catalog_extractor.py "오브젝트인덱스(1).xlsx" --objects-zip "전철전력0328.zip" -o results`

- audit.csv: 분리형 분류 후보 전체 및 미등록 항목.
- beam_proposals.csv: 공통/빔 폴더에서 3차분류 및 4차분류 숫자와 파일명 규격이 유일하게 일치한 제안. 승인 전 사용 금지.
- path_matched.csv: 전철전력 이후 상대경로가 유일하게 일치한 기존 등록. 실제 형상/설치점 검증 전 배치 금지.
- summary.json: 상태별 집계.

전주조립체/빔조립체 제외. 주석에 조립체가 있으면 별도 검토. 브래킷은 1차분류 브래킷 및 2차분류에 브래킷 포함 조건으로 확장(금구류 등 제외). 기존 인덱스 유지. 파일명만 일치하면 검토 대상으로 분리. 빔 규격은 파일명 기준이며 실측 길이 아님. 전주 빈 슬롯은 자동 할당하지 않음.

검증: 실제 입력 실행 완료, 후보 251건, 빔 제안 22건, 조립체 분류 제외 확인. Windows 및 OpenBVE 검증 미실시.

FIX1: XLSX reader changed to openpyxl; matching rules unchanged.
