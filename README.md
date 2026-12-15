# 택시 디지털 트윈의 수요 예측과 동적 배차

## 프로젝트 정보

| 항목 | 내용 |
| --- | --- |
| 교과목명 | 전공심화프로젝트 |
| 소속 학과 | 건국대학교 컴퓨터공학부 |
| 팀 구성 및 팀장 | 4조 · 팀장 김호경 · 팀원 박준건, 한상훈 |
| 해당년도 및 학기 | 2026년 2학기 |
| GitHub 저장소 | https://github.com/ParkIsPark/taxi-digital-twin |

### 감사의 글

멘토링과 AI Agent 사용료를 지원해 주신 것에 대해 ANCHOR 사업단에 감사드립니다.

## 프로젝트 소개

### 목적

택시 호출은 시간대와 지역에 따라 몰리고, 빈 택시는 수요가 생긴 뒤에야 움직이는 경우가 많습니다. 이 프로젝트는 Unity로 만든 3×3 격자 도시(A1–C3)에서 호출·배차·승하차를 재현하고, 공개 운행 기록으로 학습한 30분 수요 예측을 빈 택시 재배치에 활용했을 때의 효과와 한계를 분석합니다.

| 목표 | 평가 관점 |
| --- | --- |
| 배차 효율성 | 미승차 호출, 평균 대기, 구역별 차량 분포와 공차 거리 |
| 택시 수익성 | 운임 − 이동 비용 − 보너스(모의 정산 단위) |
| 승객 편의성 | 승차 대기, 취소율(취소/전체 요청), 견적 요금과 예상 픽업 시간 |

세 목표를 함께 개선하거나 허용 범위 안에 유지하는 것을 지향합니다. 실제 카카오모빌리티 호출 자료나 실제 도로를 사용하지 않은 교육용 시뮬레이션입니다.

| 구성 | 기능 | 경로 |
| --- | --- | --- |
| 모듈 1 | Unity 6.3 HDRP 도시, 호출·배정·픽업·하차와 이벤트 로그 | `module1_simulation/` |
| 모듈 2 | 5분 수요 집계, 시차·이동평균·달력·기상 피처, GPS→H3 예제 | `module2_preprocessing/` |
| 모듈 3 | 기준선·Poisson HGB 평가, Transformer 예측 | `module3_prediction/` |
| 모듈 4 | 수급 격차, 인센티브, 재배치 결정 | `module4_dispatch/`, `scripts/taxi_policy_service.py` |
| 검증 | TLA+ 추상 모델, 이벤트 로그 검증과 분석 | `formal/`, `scripts/`, `notebooks/` |

### 결과

**수요 예측.** 2025년 1월 TLC HVFHV 성사 운행 중 출발과 도착이 모두 9개 구역에 속한 운행을 구역별 5분 단위로 집계했습니다(80,352행). 1–21일 학습, 22–26일 검증, 27–31일 테스트로 나눠 5–30분 뒤 각 5분 구간의 호출을 예측했습니다(테스트 77,490쌍, 단위 건/구역/5분).

| 모델 | 테스트 MAE | 테스트 RMSE |
| --- | --- | --- |
| 직전 관측 기준선 | 5.297 | 7.396 |
| 전주 동일 시각 기준선 | 5.855 | 8.449 |
| Poisson HGB | **4.249** | **5.915** |

HGB의 MAE는 가장 좋은 기준선보다 19.8% 낮았습니다. 후속 Transformer V2는 2025년 3월 시험에서 구역별 30분 누적 호출 MAE를 3.9677에서 3.8031로(4.15%), 출퇴근 시간대에는 5.3255에서 5.0253으로(5.64%) 줄였습니다.

**재배치 정책.** 사전 고정한 Loop11/30 정책을 학습에 쓰지 않은 2025년 2월 15·16일 실측 호출 38건에 적용했습니다(시드 1907).

| 지표 | OFF | ON(Loop11/30) |
| --- | --- | --- |
| 미승차 호출 | 0건 | 0건 |
| 전체 호출 평균 대기 | 15.75분 | 15.53분 |
| 공차 이동거리(Unity 단위) | 20,595.8 | 20,343.6 |

같은 정책을 2월 1–7일 실측 155호출에 적용한 Loop12에서는 평균 대기가 14.654분에서 14.769분으로, 공차 거리가 10.19% 늘어 채택 기준을 통과하지 못했습니다. 후속 P3-filter 정책을 2월 3일간 62호출에 적용한 모의 정산에서는 평균 대기가 21.58분에서 20.65분으로 줄었지만, 비수익 이동은 0.98% 늘고 모의 순액은 43,754센트에서 42,227센트로 3.49% 줄었습니다.

**차량 비율.** 3월 8일과 19일의 같은 39호출에서 일반·블루 차량 비율만 바꿨습니다. 일반 1 : 블루 2에서 일반 2 : 블루 1로 바꾸자 승차는 6건에서 9건으로, 모의 순수익은 −3,676센트에서 4,169센트로 늘었고 전체 호출 평균 대기는 51.6분에서 48.1분으로 줄었습니다. 반면 실제 탑승 승객의 평균 대기는 5.1분에서 8.4분으로 늘었습니다.

Transformer V2, P3-filter 모의 정산, 차량 비율 실험은 공개 저장소 이후의 후속 구현이며, 그 코드와 원시 결과는 이 저장소에 포함되어 있지 않습니다.

### 평가

**성과.** 공개 데이터 수집부터 전처리, 수요 예측, 정책, Unity 시뮬레이션과 분석까지 하나로 연결했습니다. 예측은 기준선 대비 오차 감소를 확인했고, 같은 호출 조건에서 여러 정책을 비교해 대기·비용·수익 사이의 상충관계를 수치로 확인했습니다. 배차 규칙은 TLA+ 추상 모델로 검증했고, 이 README의 명령으로 모듈별 실행을 재현할 수 있습니다.

**한계.** 실험은 소규모 도시, 차량 3대, 제한된 날짜와 단일 시드에 의존합니다. 일부 조건에서 대기와 공차 거리가 줄었지만 다른 조건에서는 비용과 수익성이 나빠졌으므로, 예측 정확도만으로 운영 개선을 보장할 수 없습니다. 성사 운행 자료와 가정한 기사·승객 계수도 실제 운영과 차이가 있습니다. 앞으로 더 다양한 날짜·시드·차량 수를 비교하고, 수요 희소성과 이동 시간에 맞춘 평가와 정책 설계를 보완해야 합니다.

**AI Agent 활용.** 사람이 실험 목표, 합격 기준, 변경 범위와 최종 채택을 정하고 AI Agent는 설계·구현·실행·독립 검수를 맡았습니다. 코드를 이해하지 못한 상태의 장애 대응, AI에 대한 신뢰, 외부 모델 비용에 대한 의존, 결과 책임의 귀속은 남은 과제이며, 독립 검수와 재현 가능한 실험 기록, 사람의 최종 판단으로 보완해야 합니다.

자세한 내용은 [통합 분석 보고서](REPORT.md)에 있습니다.

## 채점자를 위한 안내

- [Loop20 제출 체크리스트](docs/LOOP20_SUBMISSION_CHECKLIST.md)와 [발표 자료](docs/loop20/Taxi_Digital_Twin_Walkthrough.pptx)를 확인하세요. 필수 7개 디렉터리 점검은 체크리스트에서 확인합니다.
- [통합 보고서](REPORT.md) · [EDA 그림](docs/figures/eda_hour_zone.png) · [분석 노트북](notebooks/taxi_demand_analysis.ipynb) · [예측 성능 지표](docs/results/forecast_metrics.csv) · [정책 비교](docs/results/policy_comparison.csv) · [로컬 클린 클론 증거](docs/results/loop19/clean-clone-proof.json)

Unity 6.3 HDRP의 3×3 도시에서 택시 호출과 승하차를 재현하고, 공개 NYC TLC 데이터로 학습한 30분 수요 예측을 빈 택시 재배치에 적용합니다. 실제 카카오모빌리티 호출 데이터는 사용하지 않습니다. 뉴욕의 택시 구역을 A1–C3에 대응시킨 교육용 시뮬레이션이며, 실제 NYC 도로를 재현한 것은 아닙니다.

Python 환경을 준비한 뒤 Unity 씬 확인(모듈 1) → 입력과 피처 확인(모듈 2) → 예측 학습·평가(모듈 3) → 인센티브 계산(모듈 4) → Unity에서 정책 OFF/ON 비교 → 노트북과 보고서에서 결과 확인 순서로 진행합니다. Python만 실습한다면 Unity 설치와 에셋 복원을 건너뛸 수 있습니다.

## 환경 준비

모든 PowerShell 명령은 **저장소 루트**에서 실행합니다. Windows Python **3.13** 환경의 패키지 버전을 [`requirements.txt`](requirements.txt)에 고정했습니다.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

이 README에서는 가상환경의 Python을 직접 호출합니다. 연결된 문서에서 `py -3`을 사용한 명령도 `.\.venv\Scripts\python.exe`로 바꿔 실행하세요. Unity 정책 실험에서는 PowerShell 창을 두 개 사용하므로 Python 명령을 실행하는 창마다 같은 환경을 사용합니다. JupyterLab 설치는 [결과 확인](#결과-확인)에서 선택적으로 진행합니다.

## Unity 실행

### 모듈 1 화면 확인

1. 별도로 제공되는 [Codyssey 강의 에셋 ZIP](https://download.codyssey.kr/Kakaomobility.zip)을 내려받아 저장소 루트에 `Kakaomobility.zip`으로 둡니다. 이 강의 압축파일은 저장소와 별도이며, Unity를 처음 열기 **전에** 원본 ZIP에서 에셋과 Unity GUID를 함께 복원합니다.

   ```powershell
   .\.venv\Scripts\python.exe scripts/import_course_assets.py Kakaomobility.zip
   ```

2. Unity Hub에 `module1_simulation` 폴더를 추가하고 에디터 **6000.3.27f1**로 엽니다.
3. Project 창에서 `Assets/Scenes/TaxiDemandCity.unity`를 열고 **Play**를 누릅니다. **City overview**에서 A1–C3의 호출과 대기열을, **Follow taxi**에서 택시의 승차·하차 이동을 확인합니다. 고정 승하차 시연은 `Assets/Scenes/TaxiCity.unity`에서 볼 수 있습니다.

`TaxiDemandCity`의 일반 에디터 **Play**는 동결된 Transformer 예측을 사용하지 않습니다. 먼저 [환경 준비](#환경-준비)에서 `requirements.txt`의 Python 패키지를 설치하세요. 일반 Play의 `auto` 모드는 저장소에 포함된 `observed_features.csv`를 입력으로 기존 온라인 예측기를 사용합니다. [모듈 1 안내](module1_simulation/README.md)의 **CSV·Transformer 실험** 절은 별도 실험을 구분합니다. 모듈 3의 HGB 평가는 오프라인 평가이며 Unity 동결 E1 재생과 별개입니다. 동결 E1 홀드아웃 재생에는 제공된 가중치만으로 충분하지 않고 원래 홀드아웃 중간 입력을 생성하거나 불러와야 합니다. 입력과 인계 범위는 [Loop19 인계 문서](docs/results/loop19/handoff.md)를 참고하세요.

### 모듈 1 배치 스모크 테스트

Unity 설치 위치에 맞게 `$unity`를 조정합니다. 고정 씬과 동적 수요 씬을 각각 검사하며, 동적 씬에서는 검사 통과 시점의 HDRP 프레임도 저장합니다.

```powershell
$unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe'
$project = (Resolve-Path 'module1_simulation').Path
$evidence = (New-Item -ItemType Directory -Force 'output/sdlc/unity').FullName
& $unity -batchmode -projectPath $project -executeMethod TaxiSceneSmoke.Run `
    -logFile (Join-Path $evidence 'fixed-scene.log')
& $unity -batchmode -projectPath $project -executeMethod TaxiDemandSmoke.Run `
    -logFile (Join-Path $evidence 'demand-evidence.log') `
    -taxiEvidenceImage (Join-Path $evidence 'demand-camera.png')
```

`demand-evidence.log`의 `Event CSV:`에 표시된 파일 경로를 검증기에 넘기면 FIFO, 중복 배정, 승차·하차 순서, 하차한 택시 재사용을 확인할 수 있습니다. 이 스모크 테스트는 첫 지점 간 운행이 끝나면 종료되므로 전체 호출이 완료되는지 확인하는 테스트와는 다릅니다. 자세한 옵션은 [모듈 1 안내](module1_simulation/README.md)를 참고하세요.

```powershell
.\.venv\Scripts\python.exe scripts/verify_unity_dispatch_log.py '<Event CSV에 표시된 경로>'
```

## 모듈 2 데이터와 피처 확인

| 경로 | 출처·기간 | 쓰임 |
| --- | --- | --- |
| **TLC 구역 경로** | [NYC TLC Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page), **2025년 1월** HVFHV(고빈도 호출차량) | `request_datetime`, `PULocationID`, `DOLocationID`로 A1–C3 지점의 5분 호출량, 시차·이동평균, Unity 호출 시각·목적지 분포를 계산합니다. |
| TLC 보조 입력 | 같은 출처의 **2025년 1월** 옐로 택시와 [Taxi Zone Lookup](https://d37ci6vzurychx.cloudfront.net/misc/taxi_zone_lookup.csv) | 옐로 택시의 1–6명 운행은 Unity 승객 수 분포에만 사용합니다. Lookup은 구역 ID를 확인할 때 사용합니다. |
| TLC 기상 입력 | [NOAA NCEI 센트럴파크 관측소 `USW00094728`](https://www.ncei.noaa.gov/access/services/data/v1?dataset=daily-summaries&stations=USW00094728&startDate=2024-12-31&endDate=2025-01-31&dataTypes=PRCP,TMIN,TMAX,SNOW&units=metric&format=csv), **2024-12-31~2025-01-31** | 일별 강수량·최저/최고 기온·강설량 중 전날 관측치를 호출 피처에 결합합니다. |
| **GPS/H3 예제 경로** | 시연용 [GPS 호출 샘플](data/gps_calls_sample.csv)과 [GPS 예제 문서](module2_preprocessing/GPS_FEATURES.md)에 명시된 공개 기상·도로 속도·행사 자료 | 출발·도착 좌표를 H3 셀에 매핑하고, 시간 집계·시차·이동평균·외부 데이터 결합을 시연합니다. |

GPS 예제의 표준 H3 전처리 결과는 **7,440행**입니다. 저장소에 있는 [`gps_example.csv`](module2_preprocessing/module2_output/gps_example.csv)는 이전 직사각형 격자 방식의 **432행** 예제이며, 표준 H3 결과와는 다릅니다. 둘 다 모듈 3 학습 입력으로 사용하지 않습니다. 표준 결과를 재현하려면 [GPS/H3 전처리 전체 실행 명령](module2_preprocessing/GPS_FEATURES.md)을 참고하세요.

별도 다운로드 없이 모듈 3과 Unity 정책 서비스에 사용할 수 있는 입력은 [`module2_preprocessing/module2_output/observed_features.csv`](module2_preprocessing/module2_output/observed_features.csv)입니다. 9개 지점 × 31일 × 하루 288개 5분 구간, 총 **80,352행**입니다. TLC 자료에는 이 파이프라인에 사용할 출발·도착 GPS 대신 구역 ID가 들어 있어 **TLC 학습 경로에는 H3를 적용하지 않습니다**.

```powershell
# TLC 집계 확인
.\.venv\Scripts\python.exe -c "import pandas as pd; x = pd.read_csv('module2_preprocessing/module2_output/observed_features.csv'); print(x.shape); print(x.head(3).to_string(index=False))"
# GPS 입력 미리 보기 및 H3 변환 예시 (위도, 경도, 해상도 순서)
Get-Content data/gps_calls_sample.csv -TotalCount 4
.\.venv\Scripts\python.exe -c "import h3; print(h3.latlng_to_cell(40.7580, -73.9855, 8))"
```

대용량 원본을 받아 TLC 집계를 다시 만들려면 [데이터 로드 안내](data/README.md)와 [TLC 전처리 명세](module2_preprocessing/MODULE2.md)를 참고하세요.

## 모듈 3 수요 예측

[모듈 3](module3_prediction/)은 TLC 집계에서 이후 30분의 호출 수를 5분 단위로 예측합니다. 아래 명령은 Unity나 실시간 서비스 없이 학습과 평가를 실행하고, `output/sdlc/prediction`에 모듈 4에서 사용할 `predictions.csv`를 저장합니다. 예측 오차는 **MAE와 RMSE만** 측정합니다. 시간순 데이터 분할과 지역·시간대별 분석은 [보고서](REPORT.md)와 [분석 노트북](notebooks/taxi_demand_analysis.ipynb)을 참고하세요.

```powershell
.\.venv\Scripts\python.exe -m module3_prediction.forecast `
    --input module2_preprocessing/module2_output/observed_features.csv `
    --output-dir output/sdlc/prediction
```

아래 명령은 독립 평가와 별개로 **Unity 연동용 실시간 서비스**를 실행합니다. 서비스는 시작할 때 관측 데이터를 시뮬레이션의 호출 표본 비율에 맞춰 학습한 뒤, Unity가 보낸 5분 단위 요청에 응답합니다. Unity 통합 실험을 진행할 때만 실행하고, 실험이 끝날 때까지 이 창을 열어 둡니다.

```powershell
.\.venv\Scripts\python.exe scripts/taxi_policy_service.py `
    --observations module2_preprocessing/module2_output/observed_features.csv `
    --output-dir output/sdlc/loop5-rerun
```

## 모듈 4 수급 불균형과 인센티브

[모듈 4](module4_dispatch/)는 모듈 3의 지점별 예측 수요와 현재 유휴 택시 공급을 비교해 부족 지점에 인센티브를 부여합니다. 오프라인 실습에서는 앞에서 생성한 `predictions.csv`와 [공급 샘플](module4_dispatch/sample_supply.csv)을 사용해 `output/sdlc/policy/incentives.csv`를 만듭니다.

```powershell
.\.venv\Scripts\python.exe -m module4_dispatch.dispatch `
    --predictions output/sdlc/prediction/predictions.csv `
    --supply module4_dispatch/sample_supply.csv `
    --output output/sdlc/policy/incentives.csv
```

Unity에서는 대기 호출을 먼저 배차한 뒤 예측 수요에 비해 유휴 택시가 부족한 지점 가운데 인센티브가 높은 곳으로 빈 택시를 보냅니다. 이 정책은 시뮬레이션 재배치에 쓰이며 실제 요금을 청구하지 않습니다. 아래 통합 실행에서 정책 ON일 때의 재배치 내역을 `policy/reposition.csv`에서 확인할 수 있습니다.

## Unity 정책 OFF/ON 통합 비교

1. 앞의 Python 서비스를 `output/sdlc/loop5-rerun`으로 시작하고 `port.txt`가 생성될 때까지 기다립니다.
2. **두 번째 PowerShell 창**에서 [모듈 1의 정책 비교 절차](module1_simulation/README.md#루프-5-정책-적용-비교)에 따라 `TaxiPolicySmoke.Run`을 `baseline`(OFF)과 `policy`(ON) 모드로 차례로 실행합니다. 두 모드가 하나의 서비스와 같은 실행 디렉터리를 사용하도록 합니다. Unity가 5분마다 직전 호출 수와 유휴 택시 수를 보내면 Python이 수요 예측과 인센티브를 계산합니다. ON에서만 그 결과를 빈 택시 재배치에 적용합니다.
3. Unity 두 실행을 마친 뒤 루트에서 결과를 집계합니다. 비교 스크립트는 `selection.json`의 날짜, 시드, 표본 비율, 서비스 세션 ID, 관측 데이터 SHA-256이 두 Unity 실행의 각 `run.csv`와 모두 일치해야 결과를 비교하며, 원본의 SHA-256도 기록합니다. 모듈 1 문서의 비교 명령까지 이미 실행했다면 다시 실행할 필요는 없습니다.

   ```powershell
   .\.venv\Scripts\python.exe scripts/compare_taxi_policy.py --run-dir output/sdlc/loop5-rerun
   ```

4. `comparison.csv`와 `comparison.png`는 전체 지표를 표와 그림으로 보여 줍니다. `comparison_by_zone.csv`는 지점별 비교를, `paired_calls.csv`는 동일 호출의 모드별 비교를 담습니다. `objective_summary.json`에는 목표 판정과 실행 설정의 출처가 기록됩니다. 지점별 공급 분포를 분석할 때는 각 모드의 `ticks.csv`에 담긴 5분 단위 유휴 택시 수를 사용합니다. 모드별 `predictions.csv`, `events.csv`, `reposition.csv`, `fleet.csv`도 비교의 근거입니다. 비교가 끝나면 첫 번째 창의 서비스를 `Ctrl+C`로 종료합니다.

정책 평가는 **미승차 건수가 적은 쪽**을 우선하고, 같으면 **전체 호출의 평균 관측 대기시간이 짧은 쪽**을 선택합니다. 관측 대기시간은 호출부터 승차까지의 시간이며, 미승차 호출은 22시 30분 종료 시각까지 계산합니다. 빈 택시의 비영업 이동거리는 별도 비용 지표로 표시합니다. 승차 호출의 대기시간 중앙값과 P90은 분포를 설명하는 지표입니다. 검증된 실행에서 미승차는 OFF와 ON 모두 19건이었고, ON의 전체 호출 평균 관측 대기시간은 약 11.06 시뮬레이션 분 길었습니다. 현재 기본 정책 설정인 `step=0.1`, `cap=1.5`, `min_gap=0.15`에서 ON의 결과가 더 나빴습니다. 정책 매개변수 탐색은 하지 않았습니다.

노트북에서 Unity 결과까지 함께 보고 싶다면 처음부터 `output/sdlc/loop6-unity`를 사용하세요. 이 경우 서비스의 `--output-dir`, 모듈 1 절차의 `$run`, 비교 스크립트의 `--run-dir`을 **모두 같은 경로**로 바꿉니다. `output/`은 로컬 실행 산출물용이며, 새로 내려받은 저장소에는 이 CSV나 그림이 없으므로 먼저 실행해 생성합니다.

## 루프 19 · 결과와 범위

사전 고정한 활성 후보 **Loop11/30**은 홀드아웃의 사전등록 기준을 충족했다. OFF → 후보 순으로 2월 15일은 21호출, 미승차 0 → 0, 전체 대기 합 373.111 → 364.965분이고, 2월 16일은 17호출, 미승차 0 → 0, 225.334 → 225.334분이다. 38호출 풀링 평균 대기는 15.748553 → 15.534184분, 비영업 이동거리는 20595.804149 → 20343.581288 시뮬레이션 거리 단위였다. 보정 단계에서는 OFF가 우세했다. 이 판정은 재생 2일·표본 38호출에 한정되며 기본 동작 변경이나 현재 일반화의 근거가 아니다. [정책 요약](docs/results/loop19/loop19_policy_summary.json)

별도의 2월 12일 시각화 OFF/P3 비교에서는 재배치가 있었지만 대기와 거리가 증가했다. 별도 피크 예측 평가에서 HGB의 30분 MAE는 28.62, 직전 관측 기준선은 42.54였다(서로 겹치는 예측 발행 1,716건). 이는 Unity를 구동한 동결 E1 Transformer와 다른 평가이며 정책 효과를 뜻하지 않는다. [피크 평가 메타데이터](docs/results/loop19/peak-metadata.json)

Module 2의 [공개 결합 표본과 매니페스트](data/loop19/tlc-exogenous-sample.csv.manifest.json)는 시차를 둔 기상·교통 프록시를 사용한다. 시차는 실제 공표·수정 시각을 입증하지 않으며 허가 행사는 기술용 별도 파일에만 두어 인과 학습 입력으로 사용하지 않는다. 원본 컬럼도 자동으로 안전한 예측변수가 아니다. 아래는 저장소 루트에서 매니페스트의 입력으로 결합을 재생성하는 명령이다. 결측과 출처·가용성 제약은 매니페스트를 확인한다.

```powershell
.\.venv\Scripts\python.exe module2_preprocessing/join_loop19_exogenous.py `
    --observations module2_preprocessing/module2_output/observed_features.csv `
    --weather module2_preprocessing/module2_output/noaa_example.csv `
    --traffic module2_preprocessing/module2_output/nyc_traffic_example.csv `
    --events module2_preprocessing/module2_output/nyc_events_example.csv `
    --output output/sdlc/loop19/data/tlc-exogenous-sample.csv
```

예측 재실행은 [모듈 3 명령](#모듈-3-수요-예측)을 참고한다. 결합·예측·피크 평가 인계 문서는 [`docs/results/loop19/handoff.md`](docs/results/loop19/handoff.md)에 있다. 새 로컬 Git 클론 `4774fb8`에서 에셋 703개 경로 복원, 고정·동적 Unity 씬과 HDRP 캡처 확인, H3 7,440행, Jupyter 코드 셀 7개의 실행 및 M3/M4 출력 생성을 검증했다. [클린 클론 검증 기록](docs/results/loop19/clean-clone-proof.json)

## 결과 확인

- [통합 보고서](REPORT.md)에서 데이터 탐색, 모델 선정과 평가, 정책 설계와 비교 결과 및 해석 범위를 확인할 수 있습니다.
- [보고서 그림](docs/figures/)은 실습을 다시 실행하지 않아도 볼 수 있습니다.
- [분석 노트북](notebooks/taxi_demand_analysis.ipynb)에서 호출량 탐색, 예측 평가와 정책 비교를 다시 확인할 수 있습니다.
- [검증 기록](docs/VERIFICATION_LOG.md)에서 루프별 실행·검증 범위와 증거를 확인하는 방법을 안내합니다.

노트북을 대화형으로 실행할 때만 같은 가상환경에 JupyterLab을 추가로 설치합니다. 저장소 루트에서 아래 명령으로 열고, `.venv`의 Python 커널로 셀을 위에서부터 실행합니다.

```powershell
.\.venv\Scripts\python.exe -m pip install jupyterlab
.\.venv\Scripts\python.exe -m jupyterlab notebooks/taxi_demand_analysis.ipynb
```

## 루프 9 재현 · 30분 재배치 제한

Unity 씬의 차량 최고 속도는 Unity 1초당 16 Unity 단위이며, 시뮬레이션 시계는 Unity 1초당 5분씩 진행한다. 러너는 양쪽 실험군에 `-taxiLoopSimDate`로 날짜를 지정하고, ON 실험군에 `-taxiLoopEtaDiagnostics true`를 전달한다. 제한 실험의 ON에만 `-taxiLoopMaxRepositionMinutes 30`을 명시적으로 전달한다. 이 옵션을 지정하면 동일 경로의 무교통 ETA가 시뮬레이션 시간으로 30분 이하일 때만 재배치를 시작할 수 있다. 기존 동작을 재현하는 진단 실행은 ETA를 기록하되 시간 제한을 적용하지 않는다. 실제 도착 건수와 출발부터 도착까지 걸린 시간은 별도 지표로 집계한다.

- **1월 27일 기존 무제한 재현** — 이벤트·재배치·차량 집계 산출물이 기존 실행과 바이트 단위로 일치했다. 재배치 2건은 모두 도착했고 실제 소요 시간은 308.334분과 533.834분이었다. 판정은 기준선 승리였다.
- **30분 제한 적용** — 1월 27일 재검증과 1월 28~29일 신규 평가에서 시작과 도착은 모두 0건이었다. 날짜순으로 46·60·45건을 거절했고, 유한한 거절 ETA의 최솟값은 매일 83.5분이었다. 세 날짜 모두 기준선과 정책의 이벤트 파일이 바이트 단위로 일치했고 판정은 동률이었다. 재배치가 한 건도 시작되지 않아 관측한 세 날짜에는 ON이 OFF와 동일하게 동작했다. 비교기는 두 실행의 호출 일정, 수요 예측, 관측 데이터 SHA-256이 각각 해당 날짜의 재현용 호출 일정, 고정 예측, 지정 관측 데이터와 일치하는지 확인했다.
- **30분 경계** — 이번 검증에서 ETA 30분 후보의 시작은 TLA+ `Boundary30`에서만 확인했다. 이 모델은 31분 후보를 제외한다. 30분 제한은 교통을 반영하지 않은 ETA로 출발 여부를 판단하는 기준이며, 교통이 있는 상황에서 30분 이내 도착을 보장하지 않는다. 관측한 세 날짜의 결과만으로 정책 효과를 일반화할 수 없다.

저장소 루트에서 로컬 CUDA 환경, 검증된 루프 7 카운트와 체크포인트, TLC 1월 원자료를 준비한다. `-OutputRoot`에는 아직 존재하지 않는 디렉터리를 지정한다.

```powershell
pwsh -File scripts/run_loop9_eta.ps1 -OutputRoot output/sdlc/loop9/replay
py -3 scripts/summarize_loop9_eta.py output/sdlc/loop9/replay
```

단계별 실행에는 같은 출력 경로를 유지하고 `-Phase Inputs`, `-Phase Unity`, `-Phase Compare`를 순서대로 지정한다. `Inputs`는 입력을 준비하고, `Unity`는 기준선과 정책 조합을 실행하며, `Compare`는 실행 산출물을 비교한다. `Inputs` 러너와 `Compare`를 검증했고, Unity 8개 실험군은 동일한 서비스 플래그로 직접 배치 실행해 검증했다.

[보고서](REPORT.md) · [정형 모델](formal/reposition_eta/README.md) · [결과표](docs/results/loop9_eta_comparison.csv)

## 루프 10 재현 · Unity 주행시간 보정

Fable이 설계하고 Sol이 실행을 맡았습니다. Pleum 최종 검수에서 Fable은 조건부 통과로 판정했고 Astra는 날짜별 비교가 기록으로 뒷받침된다고 확인했습니다. 두 검수 모두 차단급 구현 결함을 발견하지 않았습니다. [계획](docs/superpowers/plans/2026-11-26-loop10-unity-time-calibration.md) · [TLA+ 그래프](formal/reposition_eta/README.md) · 독립 검수 `output/sdlc/loop10/fable-review.md` (재실행 시 생성되는 로컬 기록) · Astra 검수 `output/sdlc/loop10/astra-review.md` (재실행 시 생성되는 로컬 기록)

저장소 루트에서 프로젝트의 CUDA 환경과 지정된 Unity 실행 환경을 준비합니다. Unity 실행 전 기존 외부 잠금 규약에 따라 동시 실행을 막습니다. 2025년 1월 TLC 원본 Parquet와 동결된 Loop7 카운트·체크포인트를 그대로 사용합니다. 재생 호출은 1월 30일 24건, 31일 23건이며 동결 예측은 날짜별 9,720행입니다. 코드와 설정은 수정하지 않습니다. 입력 메타데이터 `output/sdlc/loop10/od/od_durations.json` (재실행 시 생성되는 로컬 기록) · 검증 로그 `output/sdlc/loop10/calibration-check.txt` (재실행 시 생성되는 로컬 기록)

PowerShell에서 각 명령이 성공한 뒤 다음 줄을 실행합니다. Unity 승객 탑승 경로 프로브를 먼저 수집하고 로컬 OD 집계와 보정을 마친 뒤 재생과 요약을 진행합니다.

```powershell
$r='output/sdlc/loop10-replay'
pwsh -File scripts/run_loop10_scale.ps1 -Phase Probe -OutputRoot "$r/probe"
py -3 -m module2_preprocessing.build_od_durations --raw output/sdlc/gpu-transformer/raw/fhvhv_tripdata_2025-01.parquet --output-dir "$r/od"
py -3 scripts/fit_loop10_time_scale.py --probe "$r/probe/probe_routes.csv" --od "$r/od/od_durations.csv" --output-dir "$r"
pwsh -File scripts/run_loop10_scale.ps1 -Phase All -ScaleFile "$r/scale.json" -OutputRoot "$r/run" -RepeatBaseline
py -3 scripts/summarize_loop10_scale.py "$r/run" --scale-file "$r/scale.json" --output-dir "$r/summary"
```

`-ScaleFile`을 전달한 실행에만 `minutes_per_second` 값 `0.23251647577353432`를 적용합니다. Unity 씬의 기본값 `5.0`은 유지됩니다. 보정 보고서 `output/sdlc/loop10/scale.json` (재실행 시 생성되는 로컬 기록)

1월 30일 OFF만 반복했으며 `events.csv`, `ticks.csv`, `predictions.csv`, `fleet.csv`가 원 실행과 바이트 단위로 일치했습니다. 재확인 기록 `output/sdlc/loop10/review-recheck.txt` (재실행 시 생성되는 로컬 기록)은 k 파일의 SHA-256과 평가 명령보다 앞선 UTC 최종 기록 시각, 동결 예측 선택 파일과 E1 체크포인트의 SHA-256을 담고 있습니다. 당시 작업 트리는 `dirty` 상태였으므로 기준 커밋만으로 동일 재현을 보장하지 않습니다.

보정 재생에서 재배치 105건이 시작됐고 관측된 105건 모두 30분 이내에 도착했습니다. 두 날짜를 합친 수락 후보의 최대 ETA는 21.59분이었고, 최대 실제 도착 소요시간은 1월 30일 28.271분, 31일 28.581분이었습니다. 보정한 두 날짜 모두 30분 상한으로 거절된 후보는 없었습니다. 별도로 수행한 1월 27일 기존 기본값 재생에서는 Unity ETA가 30분을 초과한 후보 46건이 거절됐으며 재배치는 시작되지 않았습니다. [휴대용 비교 데이터](docs/results/loop10_comparison.csv) · 기존 게이트 검증 로그 `output/sdlc/loop10/legacy-gate-check.txt` (재실행 시 생성되는 로컬 기록)

1월 30일은 정책이, 31일은 기준선이 평균 대기시간에서 이겼습니다. 양일 모두 미픽업은 0건이었고 정책의 공차 이동 비용은 증가했습니다. [날짜별 비교 결과](docs/results/loop10_comparison.csv)

## 루프 11 재현 · 도착 후 잔여 수요

저장소 루트에서 PowerShell로 실행한다. 프로젝트에 맞는 Unity Editor와 빌드 지원 모듈, Python 3 환경을 준비하고, 외부 Unity Editor에서 같은 프로젝트를 열었다면 종료해 프로젝트 잠금을 해제한다. 루프 10의 스케일과 동결 입력은 읽기 전용으로 재사용하며, `output/sdlc/loop11-replay`가 없는 상태에서 시작해 2025년 1월 30일과 31일의 대조군과 변형 산출물을 새로 만든다. [재현 계획](docs/superpowers/plans/2026-11-26-loop11-remaining-demand.md)

같은 PowerShell 세션에서 아래 명령을 한 줄씩 순서대로 실행한다.

```powershell
$case='output/sdlc/loop11-replay'; $ref='output/sdlc/loop10/input-build'; $in="$ref/inputs"; $scale='output/sdlc/loop10/scale.json'
& scripts/run_loop10_scale.ps1 -Phase Unity -InputsRoot $in -ScaleFile $scale -OutputRoot "$case/control"
& scripts/run_loop10_scale.ps1 -Phase Unity -InputsRoot $in -ScaleFile $scale -OutputRoot "$case/variant" -RemainingDemandFilter
& scripts/run_loop10_scale.ps1 -Phase Compare -InputsRoot $in -ScaleFile $scale -OutputRoot "$case/control"
py -3 scripts/summarize_loop11_remaining.py --control "$case/control" --variant "$case/variant" --reference $ref --inputs $in --observations output/sdlc/loop7/counts.csv --scale-file $scale --output-dir "$case/summary"
```

Unity에 직접 `-taxiLoopRemainingDemandFilter true`를 넘기는 비대화형 시작에는 고정 P3(임계값 `0.08`)와 ETA 상한 30분이 모두 필요하다. 산출물 재확인에서는 진단 옵션을 `false`로 지정해도 상한 설정이 ETA 진단과 필터 경로를 초기화하며, 두 날짜의 런타임 `eta_settings.csv`에 `max_eta_minutes=30`이 기록되고 진단 CSV가 생성됐음을 확인했다. 정책 서비스의 `/tick`은 선택 요청 필드 `forecast_buckets`가 `true`일 때만 지점별 `predicted_calls_5m`에 5분부터 30분까지 각 구간 끝에 대응하는 비누적 예측값 여섯 개를 반환한다. 필터는 도착 시각과 시작점이 같거나 도착 이후에 시작하는 온전한 구간만 합산하며, ETA가 30분이면 포함되는 구간은 없다. [구현 계약](docs/superpowers/plans/2026-11-26-loop11-remaining-demand.md) · [형식 검증](formal/reposition_remaining/README.md)

변형은 날짜당 한 번 실행했고 두 날짜 모두 사전등록 기준을 충족했다. 1월 30일과 31일 모두 OFF와 미승차 수가 같았고, 평균 대기는 OFF 대비 각각 0.35분과 0.54분 줄었다. 이는 재생에서 측정한 차이이며 일반적인 인과 효과를 보장하지 않는다. 공차거리는 기존 P3 대비 각각 69.75%와 71.10% 줄었으나 OFF 대비 각각 4.45%와 2.60% 늘었다. 1월 30일에는 기존 P3의 평균 대기가 변형보다 짧았다. 비교 CSV의 `day_verdict`는 해당 날짜의 변형 판정을 같은 날짜의 모든 행(OFF·P3·변형)에 반복한 값이며, 개별 실험군의 통과를 뜻하지 않는다.

Editor 단위 테스트는 운영 코드의 잔여 수요 합산 함수에서 버킷·ETA 및 잔여 임계값 경계와 유휴·유입 공급의 각 1회 차감을 검사했다. 후보 폴백과 틱당 최대 한 건 출발은 실제 후보·이벤트 기록과 TLA+ 모델에서 확인했다. Fable 최종 독립 검수는 차단급 결함을 발견하지 않았으며, 명시적으로 켜는 후보와 두 날짜의 사전등록 기준 통과에 한해 결론을 지지했다. 기본값 변경이나 기본 정책 채택을 뒷받침하는 결론은 아니다. Fable 최종 검수 `output/sdlc/loop11/fable-final-review.md` (재실행 시 생성되는 로컬 기록) · 검수 재확인 `output/sdlc/loop11/review-recheck.txt` (재실행 시 생성되는 로컬 기록) 현재 실행 보고 `output/sdlc/loop11/artifact-check.txt` (재실행 시 생성되는 로컬 기록) · [날짜별 비교](docs/results/loop11_comparison.csv) · 지표 차이 `output/sdlc/loop11/metric-deltas.txt` (재실행 시 생성되는 로컬 기록)

## 루프 12 재현 · 대표 인센티브 정책 3종

공식 NYC TLC의 2025년 2월 High Volume For-Hire Vehicle(HVFHV) 월별 Parquet에서 뉴욕 현지 시각 **2025-02-01~07**만 평가한다. 출발과 도착이 모두 기존 9개 지점에 속하는 호출을 seed `1907`, 표본율 `0.002`로 재현한다. 차량 3대, 동결 scale `0.23251647577353432`, 기존 E1 가중치와 `t−5`까지의 관측을 사용하며 재학습하지 않는다. [NYC TLC Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)

| 구분 | 프리셋 | 재배치 ETA 상한 | 도착 후 잔여 수요 필터 |
| --- | --- | --- | --- |
| P3/30 · 기본 정책 | 3 | 30분 | 끔 |
| Loop11/30 · 잔여 수요 옵션 | 3 | 30분 | 명시적으로 켬, 임계값 `0.08` 이상 |
| P3/15 · 상한만 변경 | 3 | 15분 | 끔 |
| OFF · 별도 대조군 | 0 | 재배치 없음 | 해당 없음 |

저장소 루트에서 아래 블록을 **같은 PowerShell 7 세션**에서 순서대로 실행한다. `py -3` 환경의 `pyarrow`, 러너 기본값의 예측용 CUDA Python 환경과 E1 체크포인트, 기존 1월 counts와 동결 scale 파일이 필요하다. 기존 입력은 읽기만 하며 새 파일은 모두 재현 출력 루트 아래에 만든다. 새 루트가 이미 있으면 덮어쓰지 않는다.

```powershell
$ErrorActionPreference = 'Stop'
$c='output/sdlc/loop12-replay'
$dates=1..7 | ForEach-Object {'2025-02-{0:D2}' -f $_}
if (Test-Path -LiteralPath $c) { throw "Output already exists: $c" }
New-Item -ItemType Directory -Path $c | Out-Null
$raw = "$c/fhvhv_tripdata_2025-02.parquet"
$counts = "$c/counts.csv"
$inputs = "$c/inputs"
$scale = 'output/sdlc/loop10/scale.json'
$runner = './scripts/run_loop10_scale.ps1'
Invoke-WebRequest -Uri 'https://d37ci6vzurychx.cloudfront.net/trip-data/fhvhv_tripdata_2025-02.parquet' -OutFile $raw
& py -3 scripts/prepare_loop12_counts.py --raw $raw --history output/sdlc/loop7/counts.csv --output $counts
if ($LASTEXITCODE -ne 0) { throw 'Counts preparation failed.' }
& $runner -Phase Inputs -Dates $dates -Counts $counts -Raw $raw -OutputRoot $c
```

`counts.csv`는 기존 관측을 보존한 채 2월 첫 7일의 5분 집계를 추가한다. 날짜별 호출과 예측도 한 번만 준비한다. Unity Editor를 닫고 프로젝트의 외부 `unity-editor` 락을 확보한 뒤 아래 Unity 단계가 끝날 때까지 유지한다. 세 출력 경로는 같은 `$inputs`와 `$counts`를 사용하며 실제 Unity 실행은 날짜당 4건씩 **총 28건**을 직렬로 처리한다.

```powershell
& $runner -Phase Unity -Dates $dates -Counts $counts -InputsRoot $inputs -ScaleFile $scale -OutputRoot "$c/control"
& $runner -Phase Unity -Dates $dates -Counts $counts -InputsRoot $inputs -ScaleFile $scale -OutputRoot "$c/remaining" -RemainingDemandFilter
& $runner -Phase Unity -Dates $dates -Counts $counts -InputsRoot $inputs -ScaleFile $scale -OutputRoot "$c/short" -PolicyOnly -MaxRepositionMinutes 15
& $runner -Phase Compare -Dates $dates -Counts $counts -InputsRoot $inputs -ScaleFile $scale -OutputRoot "$c/control"
& py -3 scripts/summarize_loop12_profiles.py --control "$c/control" --remaining "$c/remaining" --short "$c/short" --inputs $inputs --observations $counts --scale-file $scale --output-dir "$c/report"
if ($LASTEXITCODE -ne 0) { throw 'Loop12 validation failed; verdict withheld.' }
```

판정 기준 시각은 매일 **22:30 (`EndMinute=1350`)**이다. 전체 호출 평균 대기에는 승차 호출의 실제 대기와 미승차 호출의 `1350−요청분`을 포함한다. 각 변형은 7일 모두 `(미승차 수, 전체 호출 평균 대기)`가 같은 날 OFF 이하로 사전식 비교되고 공차거리 `PickupUnits + RepositionUnits`가 같은 날 P3/30보다 엄격히 작아야 한다. 여기에 7일 합산 서비스 `(미승차 총수, 전체 대기 합 ÷ 전체 호출 수)`도 OFF보다 사전식으로 엄격히 작아야 권고 대상이 된다. 둘 다 충족하면 P3/15를 우선하고, 하나만 충족하면 해당 정책을 권고하며, 둘 다 미충족이면 변경하지 않는다. 증거가 불완전하면 판정을 보류한다. [동결 계획 및 판정 명세](docs/superpowers/plans/2026-11-26-loop12-incentive-profiles.md) · [형식 검증](formal/incentive_profiles/README.md)

2025년 2월 1~7일의 Unity 실행 28건을 검증했다. Loop11/30과 P3/15는 모두 7일 평가의 채택 기준을 충족하지 못해 기본 정책 변경을 권고하지 않는다. [일별 결과](docs/results/loop12_daily.csv) · [시간대별 결과](docs/results/loop12_cohorts.csv) · 판정 요약 `output/sdlc/loop12/summary/loop12_summary.json` (재실행 시 생성되는 로컬 기록) · [보고서](REPORT.md)
