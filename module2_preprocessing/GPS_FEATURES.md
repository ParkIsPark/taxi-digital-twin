# GPS 호출 데이터 전처리

작업 폴더에서 Python 3으로 실행합니다. 예제에는 시연용 GPS 호출 3건과 변환된 NOAA 센트럴파크 기상 관측, NYC 맨해튼 교통 속도와 행사 허가 CSV가 포함되어 있습니다. 기상, 교통, 행사는 예제 격자 전체에 공통으로 적용합니다. 아래 명령은 포함된 CSV를 바로 사용합니다.

```powershell
python module2_preprocessing/feature_engineering.py `
  --calls module2_preprocessing/example_gps_calls.csv `
  --start 2025-01-01T00:00 --end 2025-01-03T00:00 `
  --bounds=40.70,-74.02,40.80,-73.92 `
  --weather module2_preprocessing/module2_output/noaa_example.csv `
  --traffic module2_preprocessing/module2_output/nyc_traffic_example.csv `
  --events module2_preprocessing/module2_output/nyc_events_example.csv `
  --mapped-calls module2_preprocessing/module2_output/gps_mapped_calls.csv `
  --output module2_preprocessing/module2_output/gps_example.csv
```

원본 자료에서 외부 입력을 다시 만들 때만 다음 준비 명령을 실행합니다. NYC 자료 수집에는 네트워크가 필요합니다.

```powershell
python module2_preprocessing/noaa_daily_to_features.py module2_preprocessing/module2_output/noaa_example_raw.csv module2_preprocessing/module2_output/noaa_example.csv
./module2_preprocessing/fetch_nyc_example.ps1
```

## H3 격자 예제

H3는 선택 기능입니다. 다음 명령은 저장소 루트의 PowerShell에서 실행하며, 포함된 세 외부 입력 CSV를 바로 사용하고 기존 직사각형 결과와 별도의 경로에 출력합니다. 원본에서 입력을 다시 만들지 않는 한 위 준비 명령은 필요하지 않습니다.

```powershell
python -m pip install h3==4.5.1
python module2_preprocessing/feature_engineering.py `
  --calls module2_preprocessing/example_gps_calls.csv `
  --start 2025-01-01T00:00 --end 2025-01-03T00:00 `
  --bounds=40.70,-74.02,40.80,-73.92 `
  --h3-resolution 8 `
  --holidays module2_preprocessing/example_holidays.csv `
  --weather module2_preprocessing/module2_output/noaa_example.csv `
  --traffic module2_preprocessing/module2_output/nyc_traffic_example.csv `
  --events module2_preprocessing/module2_output/nyc_events_example.csv `
  --mapped-calls output/sdlc/preprocessing/gps_h3_mapped_calls.csv `
  --output output/sdlc/preprocessing/gps_h3_features.csv
```

이 범위와 해상도 8에서는 사각형과 겹치는 셀이 155개이며 `(40.75, -73.98)`의 셀 ID는 `882a100d29fffff`입니다. 셀 목록은 호출 위치와 무관하게 겹침 기준으로 고정하고 ID 문자열 순으로 출력합니다. 범위는 남·서 포함, 북·동 제외이며 일반적인 유효 위도·경도의 날짜 변경선에 걸치지 않는 사각형을 사용합니다. 출발과 도착은 서로 다른 셀일 수 있고 한쪽만 범위 안이면 그쪽만 집계합니다. 자세한 API는 [h3-py](https://uber.github.io/h3-py/api_quick.html)와 [H3 regions](https://h3geo.org/docs/api/regions/)를 참고하세요.

H3 출력은 `year`, `month`, `day`, `hour`, `minute`, `day_of_week` (월요일 0), `season`, `is_holiday`를 포함합니다. 정시 버킷의 `minute`은 0입니다. `--holidays` CSV는 `date` 열에 `YYYY-MM-DD` 날짜를 사용하며, 지정된 관측 기간의 공휴일 전체 목록이어야 합니다. 예제 목록은 2025-01-01만 포함하므로 1월 1일은 `1`, 1월 2일은 `0`입니다. 목록을 제공하지 않은 H3 출력의 `is_holiday`는 빈 칸입니다. 직사각형 모드에서도 이 옵션을 주면 달력 열이 추가됩니다.

## 호출과 학습용 표

- 호출 CSV는 `timestamp,origin_lat,origin_lon,destination_lat,destination_lon`을 받습니다. 하나의 현지 시간대에 맞춰 입력하고 관측 시작과 끝은 정시로 지정합니다. 시작은 포함하고 종료는 제외합니다. 서머타임으로 시간이 중복되는 구간은 입력 전에 하나의 시간 기준으로 정규화합니다. 예제는 뉴욕 현지 시간의 2025-01-01 및 2025-01-02 전체를 관측한다고 가정합니다. 타임스탬프에는 시간대 정보가 없습니다.
- 기본 3×3 격자는 남·서·북·동 경계를 받습니다. 북쪽과 동쪽 경계선은 제외합니다. 격자 번호는 남서쪽에서 동쪽으로, 이어서 북쪽으로 증가합니다. 출발·도착 중 범위 안에 있는 쪽을 각각 집계합니다. `gps_mapped_calls.csv`에서 각 호출의 출발·도착 격자를 볼 수 있습니다. 범위 밖 지점은 빈 칸입니다.
- `gps_example.csv` 한 행은 격자 1개와 1시간에 해당합니다. `calls`는 그 시간에 발생한 출발 호출 수이고 `destination_requests`는 그 시간에 접수된 호출이 향하는 격자의 건수입니다. 두 열은 관측 결과이므로 예측 입력에는 과거 행을 사용합니다. 현재 시간대·요일·월·계절과 직전 1시간·24시간 시차, 직전 24시간 이동평균이 있습니다. 호출 건수 0은 지정한 시간 범위의 수집이 완전하다는 가정입니다.
- 시차와 이동평균은 완료된 과거 시간의 출발 건수만 사용합니다. 범위 내 관측된 시간에 호출이 없으면 `0`이고, 범위 시작 전 이력이 없어 1시간 또는 24시간 이력이 부족하면 해당 시차나 이동평균은 빈 칸입니다. 24시간 이동평균은 완료된 24개 시간이 모두 있을 때만 계산합니다. 예제 호출은 시연용이므로 실제 완전한 수집 자료를 뜻하지 않습니다.

## 외부 자료

`--weather`, `--traffic`, `--events`는 모두 정시 `timestamp`, 선택 `zone`과 값 열을 받습니다. 격자별 행이 있으면 우선 적용하고 격자가 빈 입력 행은 모든 격자에 적용합니다. 명시된 `zone`은 현재 격자에 속해야 하며 같은 시간·격자 키의 중복은 허용하지 않습니다. H3 모드의 `zone`은 H3 셀 ID 문자열입니다. 격자별 행에 값이 비어 있으면 그 빈 칸을 유지하며 전역 행의 값으로 채우지 않습니다. 행이나 값의 결측은 빈 칸입니다. 각 자료는 예측 시점에 열람할 수 있었던 값을 사용하고, 학습과 평가 데이터는 시간 순서로 나눕니다.

- **기상** — 전날 NOAA 센트럴파크 강수량과 최저·최고 기온입니다. 예측에 사용할 때는 공개 시각을 기준으로 합니다. [예제 원본 API](https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&stations=USW00094728&startDate=2024-12-31&endDate=2025-01-01&dataTypes=PRCP,TMIN,TMAX&units=metric&format=csv)
- **교통** — 직전 완료 시간의 맨해튼 도로 속도 평균입니다. 측정 속도와 통행 시간 모두 양수인 기록을 집계했습니다. 예제 기간의 맨해튼 자동 교통량 조사에 관측 행이 없어 교통 속도를 대리 지표로 사용했습니다. 실제 차 수 자료도 `--traffic` 형식으로 결합할 수 있습니다. [NYC DOT 속도](https://data.cityofnewyork.us/Transportation/DOT-Traffic-Speeds/i4gi-tjb9) · [NYC DOT 교통량](https://data.cityofnewyork.us/Transportation/Automated-Traffic-Volume-Counts/7ym2-wayt/data)
- **행사** — 정시 기준으로 활성 상태인 맨해튼 행사 허가 ID의 개수입니다. 같은 허가 ID가 여러 행에 있어도 시간당 한 번만 셉니다. 과거 자료는 나중에 정정될 수 있으므로 예측에는 당시 보존된 스냅샷을 씁니다. [NYC 행사 허가 이력](https://data.cityofnewyork.us/City-Government/NYC-Permitted-Event-Information-Historical/bkfu-528j/data)

예측은 TLC 존 ID를 사용하는 NYC TLC 5분 단위 택시 존 특성을 Module 3 입력으로 사용합니다. 이 입력은 GPS 시간별 H3/직사각형 출력과 별개이며 H3 셀 ID를 TLC 존 ID로 취급하지 않습니다.
