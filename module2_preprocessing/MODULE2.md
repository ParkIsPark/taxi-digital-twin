# 3×3 택시 호출 데이터 전처리

출발·도착 GPS가 있는 호출 CSV의 격자화와 기상·교통·행사 결합 예제는 [GPS 호출 데이터 전처리](GPS_FEATURES.md)를 참고하세요. 전체 H3 결과는 **7,440행**이며, 저장소의 [`gps_example.csv`](module2_output/gps_example.csv)는 직사각형 격자로 만든 별도의 **432행** 결합 예제입니다. 아래 TLC 전처리는 H3 대신 TLC 구역 ID를 사용합니다.

2025년 1월 NYC TLC 고빈도 호출차량(HVFHV)의 `request_datetime`, `PULocationID`, `DOLocationID`를 사용합니다. 출발지가 지정된 9개 구역인 호출은 5분 피처에 집계합니다. 출발지와 목적지가 모두 9개 구역에 있는 호출로 Unity의 시간·목적지·일간 호출량 분포를 산출합니다. 원본의 TLC 구역 ID를 공간 인덱스로 사용한 뒤 3D 도시 포인트로 매핑합니다. [TLC 데이터 안내](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page) · [HVFHV 데이터 사전](https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_hvfhs.pdf)

승객 수는 같은 달 옐로 택시 기록에서 1–6명인 운행으로 구했습니다. HVFHV 호출 시각과 목적지에 독립적으로 적용하는 보조 분포입니다. 분포는 현지 시간으로 토·일요일과 그 외 요일을 구분하며 월~금 공휴일도 평일에 포함됩니다. 3D 지도에서 NYC 구역 대응과 교통 경로는 시연용입니다. [옐로 택시 데이터 사전](https://www.nyc.gov/assets/tlc/downloads/pdf/data_dictionary_trip_records_yellow.pdf)

## 원천 파일

원천 파일은 집계를 다시 만들 때만 필요합니다. [데이터 출처와 로드 방법](../data/README.md#tlc-원본에서-집계-다시-만들기)에 따라 내려받아 `data/`에 아래 이름으로 저장하세요.

- [HVFHV 2025-01 Parquet](https://d37ci6vzurychx.cloudfront.net/trip-data/fhvhv_tripdata_2025-01.parquet) — `data/fhvhv_tripdata_2025-01.parquet`
- [옐로 택시 2025-01 Parquet](https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2025-01.parquet) — `data/yellow_tripdata_2025-01.parquet`
- [NOAA 센트럴파크 일별 기상 CSV](https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&stations=USW00094728&startDate=2024-12-31&endDate=2025-01-31&dataTypes=PRCP,TMIN,TMAX,SNOW&units=metric&format=csv) — `data/weather.csv`
- [Taxi Zone Lookup](https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv) — `data/taxi_zone_lookup.csv` (선택 참조 자료이며 명령의 입력은 아닙니다)

## 생성 명령

[루트 README의 Python 환경 준비](../README.md#환경-준비)를 마친 뒤 **저장소 루트**에서 실행합니다. 스크립트는 `point_distributions.csv`와 `point_statistics.csv`를 `--points`로 지정한 파일과 같은 디렉터리에 씁니다. Unity 원본 데이터를 덮어쓰지 않도록 `city_points.csv`를 먼저 복사한 뒤 복사본을 `--points`로 지정합니다. 두 CSV와 재생성한 `observed_features.csv`는 모두 `output/sdlc/tlc-rebuild/`에 생성됩니다.

```powershell
New-Item -ItemType Directory -Force output/sdlc/tlc-rebuild | Out-Null
Copy-Item module1_simulation/Assets/DemandData/city_points.csv output/sdlc/tlc-rebuild/city_points.csv
.\.venv\Scripts\python.exe module2_preprocessing/calibrate_city_demand.py `
    --fhv data/fhvhv_tripdata_2025-01.parquet `
    --yellow data/yellow_tripdata_2025-01.parquet `
    --weather data/weather.csv `
    --points output/sdlc/tlc-rebuild/city_points.csv `
    --features output/sdlc/tlc-rebuild/observed_features.csv
```

`observed_features.csv`에는 9개 지점과 모든 5분 구간의 호출 건수, 달력 정보, 직전 5·30·60분 호출 수, 직전 한 시간 이동평균과 전날 NOAA 관측치가 있습니다. 호출이 없던 구간은 0입니다. 관측 시작 전에 해당하는 시차와 원천에 없는 기상값은 빈 칸입니다. `request_count`는 해당 지점 전체 호출량이고 `network_request_count`는 9개 구역 안에서 종료된 호출량입니다.

`point_distributions.csv`의 `observed_frequency`는 일간 호출량 분포에서는 일수이고, 시각·도착지·인원 분포에서는 관측 운행 수입니다. `probability`는 각 지점·요일 유형·분포 종류에서 합이 1입니다. `point_statistics.csv`의 첨도는 정규분포가 0인 초과첨도입니다.
