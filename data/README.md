# 데이터 출처와 로드 방법

명령은 **저장소 루트**에서 실행합니다. 먼저 [루트 README의 Python 환경 준비](../README.md#환경-준비)를 완료하세요. 대용량 TLC 원본은 기본 실습에 필요하지 않습니다.

## 바로 사용할 수 있는 입력

| 입력 | 내용 | 어디에 사용하나요? |
| --- | --- | --- |
| [`data/gps_calls_sample.csv`](gps_calls_sample.csv) | 출발·도착 좌표와 호출 시각이 있는 소형 시연용 CSV. 실제 카카오모빌리티 호출 기록이 아닙니다. | [GPS/H3 전처리 안내](../module2_preprocessing/GPS_FEATURES.md)의 호출 CSV 입력으로 지정합니다. 외부 자료의 출처 URL, 날짜 범위, 입력 형식과 전체 실행 명령은 해당 안내를 따릅니다. |
| [`module2_preprocessing/module2_output/observed_features.csv`](../module2_preprocessing/module2_output/observed_features.csv) | 2025년 1월 TLC 호출을 9개 구역의 5분 구간에 집계한 **80,352행**(9 × 31 × 288). 호출량, 달력 변수, 직전 호출량·이동평균, 전날 기상을 포함합니다. | 모듈 3의 학습 입력과 Unity 정책 서비스의 `--observations` 입력입니다. GPS/H3 샘플이나 GPS 결합 결과로 대체하지 않습니다. |

다음 명령은 각 CSV를 로드해 행·열 수와 앞 세 행을 출력합니다.

```powershell
.\.venv\Scripts\python.exe -c "import pandas as pd; x = pd.read_csv('data/gps_calls_sample.csv'); print(x.shape); print(x.head(3).to_string(index=False))"
.\.venv\Scripts\python.exe -c "import pandas as pd; x = pd.read_csv('module2_preprocessing/module2_output/observed_features.csv'); print(x.shape); print(x.head(3).to_string(index=False))"
```

## TLC 원본에서 집계 다시 만들기

원천은 [NYC TLC Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)와 NOAA NCEI 일별 관측입니다. 집계를 다시 만들 때만 필요한 자료입니다. 브라우저로 아래 파일을 내려받고 오른쪽 이름으로 `data/`에 저장합니다.

| 원천 | 기간과 특성 | 로컬 경로 |
| --- | --- | --- |
| [HVFHV Parquet](https://d37ci6vzurychx.cloudfront.net/trip-data/fhvhv_tripdata_2025-01.parquet) | **2025년 1월** 고빈도 호출차량 기록. `request_datetime`과 출발·도착 TLC 구역 ID를 사용합니다. | `data/fhvhv_tripdata_2025-01.parquet` |
| [Yellow Taxi Parquet](https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2025-01.parquet) | **2025년 1월** 옐로 택시 운행. 승객 1–6명 관측으로 Unity에 적용할 별도 인원 분포를 만듭니다. | `data/yellow_tripdata_2025-01.parquet` |
| [NOAA Daily Summaries CSV](https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&stations=USW00094728&startDate=2024-12-31&endDate=2025-01-31&dataTypes=PRCP,TMIN,TMAX,SNOW&units=metric&format=csv) | 센트럴파크 `USW00094728`, **2024-12-31~2025-01-31**. 강수량·최저/최고 기온·강설량을 미터법 단위로 받으며, 각 호출 구간에는 전날 값을 결합합니다. | `data/weather.csv` |
| [Taxi Zone Lookup](https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv) | 구역 ID 참조표. 아래 명령의 직접 입력은 아니며, 9개 지점과 구역의 매핑은 `city_points.csv`를 사용합니다. | `data/taxi_zone_lookup.csv` (선택) |

스크립트는 `point_distributions.csv`와 `point_statistics.csv`를 `--points`로 지정한 파일과 같은 디렉터리에 씁니다. Unity 원본 데이터를 덮어쓰지 않도록 `city_points.csv`를 먼저 복사한 뒤 복사본을 `--points`로 지정합니다. 두 CSV와 재생성한 `observed_features.csv`는 모두 `output/sdlc/tlc-rebuild/`에 생성됩니다. 각 파일의 정의는 [TLC 전처리 명세](../module2_preprocessing/MODULE2.md)를 참고하세요.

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

`request_count`는 출발지가 A1–C3인 모든 호출, `network_request_count`는 그중 도착지도 이 9개 구역에 속하는 호출입니다. 호출이 없는 구간은 0이며, 관측 시작 전의 시차와 원천에 없는 기상값은 빈 칸입니다. 이 경로는 TLC 구역 ID를 사용하며 H3로 변환하지 않습니다.

## GPS/H3 예제 다시 실행하기

[GPS 호출 전처리 안내](../module2_preprocessing/GPS_FEATURES.md)에 있는 실행 예제를 루트에서 실행하되, 호출 CSV는 `data/gps_calls_sample.csv`로 지정합니다. 예제에서 요구하는 기상·도로 속도·행사 입력은 같은 문서의 출처와 형식에 맞춰 준비합니다. 이 경로에서는 출발·도착 GPS를 H3 셀에 매핑하고 시간별 수요와 과거 호출 피처를 생성합니다. 전체 H3 결과는 **7,440행**이며, 저장소의 [`gps_example.csv`](../module2_preprocessing/module2_output/gps_example.csv)는 직사각형 격자로 만든 별도의 **432행** 결합 예제입니다. 두 결과는 전처리 예제이며 TLC 예측 모델이나 Unity 정책 실험의 학습 데이터가 아닙니다.
