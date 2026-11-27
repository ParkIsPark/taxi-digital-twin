# Loop 18 샤드 B 최종 결과물 대조 대장

- 대상은 `docs/ASSIGNMENT_SOURCE.md` 99–142줄이며, 빈 줄 100·102·104·112·114·142는 행에서 제외했다.
- 판정은 기능 판정과 제출 경로 판정을 분리했다. 기능 판정은 로컬 작업 트리 기준이고, 제출 경로 판정은 Git HEAD `cd99b39` 기준이다.
- HEAD `cd99b39`의 최상위에는 `.gitignore`, `README.md`, `WORK_LOG.md`, `scripts`, `taxi-preprocessor`, `taxi-simulation`만 있어 요청된 7개 디렉터리 제출 구조를 갖추지 못했다. 요청 경로의 현재 내용은 로컬 작업 트리에만 있다. 캐시된 `origin/main`은 같은 커밋이며 이번 루프에 fetch하지 않았으므로 실제 GitHub 원격은 unproven이다.
- `fresh`는 Loop 18 스모크(`output/sdlc/loop18/`), `hist`는 과거 실행 증거, `unproven`은 이번에 확인하지 못한 범위다.

| 원문 줄 | 유형 | 판정 | 대조 항목 | 근거와 범위 |
|---|---|---|---|---|
| 99 | 맥락 | 해당 없음 | 2장 제목 최종 결과물 | 구조 제목이며 독립 요건이 없다. |
| 101 | 필수 | 부분 충족 | 아래 내용을 모두 담은 GitHub Repository 제출 | 요청 경로별 대조 결과 HEAD `cd99b39`에는 `data/`·`module1_simulation/`·`module2_preprocessing/`·`module3_prediction/`·`module4_dispatch/`·`notebooks/`·`docs/` 7개 디렉터리와 `REPORT.md`가 모두 없고 `README.md`만 있어 제출 구조 미달; 현재 작업 트리에는 요청 경로가 모두 로컬로 존재; 캐시 `origin/main`은 HEAD와 같은 커밋이고 실제 원격은 unproven. |
| 103 | 맥락 | 해당 없음 | 레포지토리 구조 안내 문구 | 105–111줄의 머리말이다. |
| 105 | 필수 | 부분 충족 | `data/` 샘플 데이터 또는 로드 스크립트, 대용량 제외 | 기능 면에서 작업 트리 `data/`에 샘플 GPS 데이터와 로드 방법을 안내하는 data README가 있고, 대용량 원본 TLC Parquet는 `output/sdlc/` 아래에 있으며 Git 무시 대상; 제출 경로 면에서 `data/`는 미추적이고 HEAD에 없음. |
| 106 | 필수 | 부분 충족 | `module1_simulation/` 3D 도시 교통 시뮬레이션 | 기능 면에서 현재 로컬 프로젝트로 `TaxiSceneSmoke.Run` fresh 통과; 원본 에셋 아카이브(ZIP) 복원은 과거에 수행한 hist이고, 깨끗한 상태에서 복원부터 렌더링까지 새로 재현하는 검증은 unproven(`README.md`의 ZIP 복원 안내); 제출 경로 면에서 미추적이며 HEAD에 없음. |
| 107 | 필수 | 부분 충족 | `module2_preprocessing/` 전처리·피처 코드 | 기능 면에서 작업 트리에 존재하고 GPS 예제 fresh 실행(`output/sdlc/loop18/m2-checks.log`); 제출 경로 면에서 미추적이며 HEAD에 없음. |
| 108 | 필수 | 부분 충족 | `module3_prediction/` 학습·평가 코드 | 기능 면에서 작업 트리에 존재하고 `module3_prediction/forecast.py` fresh 스모크 통과; 제출 경로 면에서 미추적이며 HEAD에 없음. |
| 109 | 필수 | 부분 충족 | `module4_dispatch/` 배차·인센티브 코드 | 기능 면에서 작업 트리에 존재하고 `module4_dispatch/dispatch.py` CLI fresh 통과; 제출 경로 면에서 미추적이며 HEAD에 없음. |
| 110 | 필수 | 부분 충족 | `notebooks/` 탐색·모델링 노트북 | 기능 면에서 `notebooks/taxi_demand_analysis.ipynb`의 코드 셀 7개 문법 컴파일은 fresh, 전체 실행은 Loop 6 hist; 제출 경로 면에서 미추적이며 HEAD에 없음. |
| 111 | 필수 | 부분 충족 | `docs/` 보고서와 실행 가이드 | 기능 면에서 `docs/`가 작업 트리에 존재하고 보고서와 가이드 본문은 루트 `REPORT.md`·`README.md`에 있음; 제출 경로 면에서 `docs/`는 미추적이고 HEAD에 없음. |
| 113 | 맥락 | 해당 없음 | 필수 포함 내용 안내 문구 | 115–141줄의 머리말이다. |
| 115 | 필수 | 충족 | Module 1 최소 구성 | 고정 씬 `module1_simulation/Assets/Scenes/TaxiCity.unity` 기준이며 수치는 116–121줄에서 하나씩 판정; HEAD에는 없음. |
| 116 | 필수 | 충족 | 도시 크기 3x3 블럭 | `module1_simulation/Assets/Editor/TaxiCityBuilder.cs`의 A1–C3 격자와 `output/sdlc/unity/demand-camera.png`(hist); fresh 스모크는 크기를 검사하지 않음. |
| 117 | 필수 | 충족 | 탑승자 5명 | `TaxiCity.unity` 직렬화 이름 집계 5; 동적 `TaxiDemandCity`는 일정대로 승객을 생성하므로 이 수치의 대상이 아님. |
| 118 | 필수 | 충족 | 택시 3대 | `TaxiCity.unity` 이름 집계 3; fresh 스모크는 Taxi01 1대의 승하차만 확인했고 객체 수는 검사하지 않음. |
| 119 | 필수 | 충족 | 일반 차량 4종 각 5대 | `TaxiCity.unity` 이름 집계 세단·SUV·밴·픽업 각 5; 런타임 주행 검사는 unproven. |
| 120 | 필수 | 충족 | 자율주행 차량 1대 | `TaxiCity.unity` 이름 집계 1; 자율주행 동작 자체의 검사는 unproven. |
| 121 | 필수 | 충족 | 장애물 2개 | `TaxiCity.unity` 이름 집계 2; 장애물 상호작용 테스트는 unproven. |
| 122 | 필수 | 충족 | Module 2 전처리 파이프라인 코드 | `module2_preprocessing/`가 작업 트리에 있고 하위 항목은 123–125줄에서 판정; HEAD에는 없음. |
| 123 | 필수 | 충족 | GPS 좌표 매핑과 시공간 격자화 | `module2_preprocessing/feature_engineering.py` fresh 실행에서 픽스처 3건이 직사각형 432행·H3 7,440행·155셀; 시연 픽스처 경로이며 TLC 학습 경로는 구역 ID를 쓴다. |
| 124 | 필수 | 충족 | 외부 데이터 결합과 결측치 처리 | 기상·교통·행사 외부 열 6개 생성은 fresh; 결측 처리 규칙은 `REPORT.md` §2 서술이며 전용 테스트는 unproven. |
| 125 | 필수 | 충족 | 시계열 피처와 파생 변수 생성 | H3 예제에서 24시간 시차·이동평균이 각 3,720행 비결측(fresh), 공휴일 값 0·1 확인; 픽스처 입력이다. |
| 126 | 필수 | 충족 | Module 3 수요 예측 모델 코드 | `module3_prediction/`가 작업 트리에 있고 하위 항목은 127–129줄에서 판정; HEAD에는 없음. |
| 127 | 필수 | 충족 | 모델 구조 정의·학습 코드, 딥러닝 프레임워크 권장 | `module3_prediction/forecast.py` HGB 스모크 fresh; 권장인 딥러닝은 Transformer 계약 테스트 5건 fresh, GPU 학습 E1 선택은 Loop 7 hist. |
| 128 | 필수 | 충족 | 성능 평가(RMSE, MAE, MAPE 등)와 시각화 코드 | HGB 스모크 fresh 테스트 MAE 4.2487·RMSE 5.9149(n=77,490); `actual_vs_predicted.png`를 `output/sdlc/loop18/prediction`에 fresh 생성하고 육안으로 확인; 지표 범위는 HGB 스모크의 MAE·RMSE이며 MAPE는 0건 구간 때문에 미산출(`REPORT.md` §3). |
| 129 | 필수 | 충족 | 시간대별·지역별 성능 차이 분석 | `REPORT.md` §3에 HGB의 지역별·시간대별 오차 분석이 이미 있고 `docs/results/forecast_metrics.csv`(hist)가 뒷받침; 수치는 과거 실행 값; 표 형식 산출물은 실제 결과가 빠진 경우가 아니면 요건 밖의 선택 사항; 이후 선택된 E1의 분석은 `REPORT.md` §3이 아닌 별도 문서에서 다룬다. |
| 130 | 필수 | 충족 | Module 4 동적 배차 알고리즘 코드 | `module4_dispatch/`가 작업 트리에 있고 하위 항목은 131–133줄에서 판정; HEAD에는 없음. |
| 131 | 필수 | 충족 | 수급 불균형 지표 계산 로직 | `module4_dispatch/dispatch.py` 손계산 예(수요 6, 유휴 2, 부족 4) fresh PASS. |
| 132 | 필수 | 충족 | 동적 인센티브 결정 알고리즘 | 같은 예의 배수 1.4와 CLI 배수 1·1.5·1.2619 fresh; 상한 1.5 적용. |
| 133 | 선택 | 충족 | 배차 시뮬레이션 코드 또는 동작 예시 | `module4_dispatch/sample_supply.csv` CLI 예시 fresh 실행만으로 이 선택 항목을 충족; Unity 쌍 재생 기록은 Loop 17 hist이고, 이번 루프에는 그 기록과 Python의 일치 비교를 fresh로 수행(4건 각 180틱, CSV 11개씩 일치); 새 정책 쌍 실행은 없음. |
| 134 | 필수 | 충족 | 통합 분석 보고서 | `REPORT.md`와 `notebooks/taxi_demand_analysis.ipynb`가 작업 트리에 존재하며 135–137줄의 항목을 담고 있음; 최신성 격차 1건으로 루트 `REPORT.md`의 절은 Loop 12까지이고 Loop 7은 다른 문서로 연결되며 Loop 17·18 결과는 별도 문서에 있음(내용 판정과 분리해 기록); `REPORT.md`는 HEAD에 없음. |
| 135 | 필수 | 충족 | 시공간 EDA와 시각화 결과 | `REPORT.md` §2와 `docs/figures/eda_hour_zone.png`(hist); 노트북 EDA 셀은 문법만 fresh, 전체 실행은 Loop 6 hist; 최신성 격차는 134줄에 기록. |
| 136 | 필수 | 충족 | 모델 선정 근거와 성능 평가 결과 | `REPORT.md` §3에 HGB 선정 근거와 성능 평가 결과가 있어 항목 내용을 충족; Loop 7 Transformer 비교는 이 절에 통합되지 않고 다른 문서로 연결되며, 이는 134줄의 최신성 격차에 속하고 내용 판정과 분리. |
| 137 | 필수 | 충족 | 배차 알고리즘 설계 논리와 기대 효과 | `REPORT.md` §4·§6–§9에 설계 논리와 목적 서술; 실험에서는 ON의 대기 증가 등 불리한 효과가 관측됐고(hist) 효과 검증과는 별개; Loop 17·18 결과는 별도 문서(134줄의 최신성 격차). |
| 138 | 필수 | 충족 | 실행 가이드 `README.md` | 루트 `README.md`는 작업 트리에서 수정된 상태(git status 수정 표시)이고 HEAD `cd99b39`에는 이전 판본이 있음; 판정은 작업 트리 판본 기준이며 현재 본문은 커밋되지 않음. |
| 139 | 필수 | 충족 | 프로젝트 개요와 환경 설정 방법 | `README.md` 서두와 환경 준비 절(Python 3.13, `requirements.txt`)에 로컬 안내가 있음; 깨끗한 새 클론에서의 설치 재현은 unproven. |
| 140 | 필수 | 충족 | 모듈별 실행 방법과 예시 | `README.md` 모듈 1–4 절에 로컬 실행 명령이 있음; 모듈 3·4와 고정 씬 스모크는 유사 명령으로 fresh; 깨끗한 새 클론에서 전체 파이프라인을 처음부터 fresh로 완주한 실행은 없음(unproven). |
| 141 | 필수 | 충족 | 데이터셋 설명(소스, 기간, 특성) | `README.md` 모듈 2 표에 NYC TLC 2025년 1월 HVFHV, NOAA 기상, GPS 예제 출처와 80,352행 구성 기재; 이 가이드는 1월 기준이고 최신 2월 입력은 이후의 별도 문서에서 설명하며 README의 경로 제목과 일치하지 않는 판본 격차가 있음; 참조 문서가 있으면 현재 데이터 전부가 README 본문에 있어야 하는 요건은 아님. |
