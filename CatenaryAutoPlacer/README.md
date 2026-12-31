# Catenary AutoPlacer — C03-1

XLSX `freeobj` 시트의 **기존 FreeObj 인덱스와 상세 분류를 보존**하여 분리형 카탈로그 CSV를 추출합니다. `.Pole` 방식은 사용하지 않습니다.

## 설치

```powershell
python -m pip install artifact-tool
```

## 실행

```powershell
python catalog_extractor.py "오브젝트인덱스(1).xlsx" -o "C:\Temp\C03-1" --objects-zip "전철전력0328.zip"
```

ZIP 인수는 선택 사항입니다. 출력: `catenary_catalog.csv`, `pole_catalog.csv`, `beam_catalog.csv`, `bracket_catalog.csv`, `summary.json`, `validation.log`.

## 분류 규칙

- 전주: `분야=전차선`, `1차분류=지지물`, `2차분류=전주`
- 빔: `분야=전차선`, `1차분류=지지물`, `2차분류=빔`
- 브래킷: `분야=전차선`, `1차분류=브래킷`, `2차분류=브래킷`
- `전주조립체`, `빔조립체`는 제외.

ZIP 경로가 원본 인덱스 경로와 다를 수 있어 `EXACT`만 완전한 경로 검증입니다. `FILENAME_ONLY`는 동일 이름 객체가 하나 발견된 것일 뿐 **동일 객체라는 보장은 없습니다**. `NOT_FOUND`는 해당 ZIP에서 발견되지 않았다는 의미이며 인덱스 오류라고 단정할 수 없습니다. CSV 내부 형상·치수·설치 기준점은 C03-2 이후에 검증합니다.

원본 XLSX는 수정하지 않습니다. 인덱스 재할당 및 OpenBVE 배치 구문 생성은 이 단계에 포함하지 않습니다.
