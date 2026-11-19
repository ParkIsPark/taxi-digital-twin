# GPS 호출 데이터 전처리

작업 폴더에서 Python 3으로 실행합니다. 예제에는 시연용 GPS 호출 3건과 NOAA 센트럴파크 기상 관측, NYC 맨해튼 교통 속도와 행사 허가 자료가 들어 있습니다. 기상, 교통, 행사는 예제 격자 전체에 공통으로 적용합니다.

```powershell
python taxi-preprocessor/noaa_daily_to_features.py taxi-preprocessor/module2_output/noaa_example_raw.csv taxi-preprocessor/module2_output/noaa_example.csv
./taxi-preprocessor/fetch_nyc_example.ps1
python taxi-preprocessor/feature_engineering.py `
  --calls taxi-preprocessor/example_gps_calls.csv `
  --start 2025-01-01T00:00 --end 2025-01-03T00:00 `
  --bounds=40.70,-74.02,40.80,-73.92 `
  --weather taxi-preprocessor/module2_output/noaa_example.csv `
  --traffic taxi-preprocessor/module2_output/nyc_traffic_example.csv `
  --events taxi-preprocessor/module2_output/nyc_events_example.csv `
  --mapped-calls taxi-preprocessor/module2_output/gps_mapped_calls.csv `
  --output taxi-preprocessor/module2_output/gps_example.csv
```

## 호출과 학습용 표

- 호출 CSV는 `timestamp,origin_lat,origin_lon,destination_lat,destination_lon`을 받습니다. 하나의 현지 시간대에 맞춰 입력하고 관측 시작과 끝은 정시로 지정합니다. 시작은 포함하고 종료는 제외합니다. 서머타임으로 시간이 중복되는 구간은 입력 전에 하나의 시간 기준으로 정규화합니다.
- 기본 3×3 격자는 남·서·북·동 경계를 받습니다. 북쪽과 동쪽 경계선은 제외합니다. 격자 번호는 남서쪽에서 동쪽으로, 이어서 북쪽으로 증가합니다. 출발·도착 중 범위 안에 있는 쪽을 각각 집계합니다. `gps_mapped_calls.csv`에서 각 호출의 출발·도착 격자를 볼 수 있습니다. 범위 밖 지점은 빈 칸입니다.
- `gps_example.csv` 한 행은 격자 1개와 1시간에 해당합니다. `calls`는 그 시간에 발생한 출발 호출 수이고 `destination_requests`는 그 시간에 접수된 호출이 향하는 격자의 건수입니다. 두 열은 관측 결과이므로 예측 입력에는 과거 행을 사용합니다. 현재 시간대·요일·월·계절과 직전 1시간·24시간 시차, 직전 24시간 이동평균이 있습니다. 호출 건수 0은 지정한 시간 범위의 수집이 완전하다는 가정입니다.

## 외부 자료

`--weather`, `--traffic`, `--events`는 모두 정시 `timestamp`, 선택 `zone`과 값 열을 받습니다. 격자별 행이 있으면 우선 적용하고 격자가 빈 입력 행은 모든 격자에 적용합니다. 결측은 빈 칸입니다. 각 자료는 예측 시점에 열람할 수 있었던 값을 사용하고, 학습과 평가 데이터는 시간 순서로 나눕니다.

- **기상** — 전날 NOAA 센트럴파크 강수량과 최저·최고 기온입니다. 예측에 사용할 때는 공개 시각을 기준으로 합니다. [예제 원본 API](https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&stations=USW00094728&startDate=2024-12-31&endDate=2025-01-01&dataTypes=PRCP,TMIN,TMAX&units=metric&format=csv)
- **교통** — 직전 완료 시간의 맨해튼 도로 속도 평균입니다. 측정 속도와 통행 시간 모두 양수인 기록을 집계했습니다. 예제 기간의 맨해튼 자동 교통량 조사에 관측 행이 없어 교통 속도를 대리 지표로 사용했습니다. 실제 차 수 자료도 `--traffic` 형식으로 결합할 수 있습니다. [NYC DOT 속도](https://data.cityofnewyork.us/Transportation/DOT-Traffic-Speeds/i4gi-tjb9) · [NYC DOT 교통량](https://data.cityofnewyork.us/Transportation/Automated-Traffic-Volume-Counts/7ym2-wayt/data)
- **행사** — 정시 기준으로 활성 상태인 맨해튼 행사 허가 ID의 개수입니다. 같은 허가 ID가 여러 행에 있어도 시간당 한 번만 셉니다. 과거 자료는 나중에 정정될 수 있으므로 예측에는 당시 보존된 스냅샷을 씁니다. [NYC 행사 허가 이력](https://data.cityofnewyork.us/City-Government/NYC-Permitted-Event-Information-Historical/bkfu-528j/data)
