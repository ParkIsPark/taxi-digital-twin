# Loop 18 샤드 A 대장 · 미션 소개와 Module 1–4

- 범위는 원문 1–98줄이며, 줄 번호는 `output/sdlc/loop18/numbered-source.txt` 기준이다.
- 판정은 로컬 작업 트리 기준이다. `output/sdlc/loop18/baseline.json`에 따르면 HEAD `cd99b39`에는 `module1_simulation` 등 모듈 경로가 없다.
- 원격은 로컬 캐시 참조(`cd99b39`)만 확인했고 이번 루프에서 fetch하지 않았다.
- fresh는 이번 루프의 스모크, hist는 과거 실행 증거, unproven은 제공 증거로 확인하지 못한 항목이다.

| 원문 줄 | 유형 | 판정 | 대조 항목 | 근거와 범위 |
|---|---|---|---|---|
| 1 | 맥락 | 해당 없음 | 과제 제목 | 문서 제목이며 판정 대상이 아니다. |
| 3 | 맥락 | 해당 없음 | Notion 원문 링크 | 출처 메타데이터다. |
| 5 | 맥락 | 해당 없음 | 웹 뷰어 확인일 2026-11-26 | 스냅샷 메타데이터다. |
| 7 | 맥락 | 해당 없음 | HTML 본문 시작 마커 | 구조 표식이다. |
| 9 | 맥락 | 해당 없음 | §1 미션 소개 제목 | 구조 제목이다. |
| 11 | 필수 | 부분 충족 | 급증 수요 예측과 동적 배차 구현 | `module3_prediction/forecast.py`, `module4_dispatch/dispatch.py`로 구현됐고 HGB 스모크는 fresh다. "강남역 금요일 저녁"은 원문의 예시이며 원문 §7이 공개 데이터 사용을 허용하므로 NYC TLC 9지점 대체는 결함이 아니다. 부분 충족인 이유는 급증 구간 예측과 운영 성과가 독립적으로 입증되지 않았기 때문이다. 과거 희소 연동 검증에서 0 기준선에 뒤진 기록(hist)은 그 실행에 한정되며 fresh 단독 HGB 결과로 일반화하지 않는다. |
| 13 | 맥락 | 해당 없음 | 교육 개요 및 목표 제목 | 구조 제목이다. |
| 15 | 맥락 | 해당 없음 | 수급 불균형과 디지털 트윈 필요성 | 배경 설명이다. |
| 17 | 맥락 | 해당 없음 | 호출 흐름 시각화, 선제 예측, 가상 검증의 기대 효과 | 배경 설명이며 세부 의무는 57줄 이하에서 판정한다. |
| 19 | 맥락 | 해당 없음 | 핵심 기술 영역 도입문 | 나열의 도입문이다. |
| 21 | 맥락 | 해당 없음 | 대용량 GPS·HD Map 처리 영역 | 범용 기술 소개다. `REPORT.md` §2에 TLC 1,541,710건 집계가 있고 HD Map 처리는 unproven이다. |
| 22 | 맥락 | 해당 없음 | 최적화 기반 매칭 영역 | 범용 기술 소개다. 관련 구현은 `module4_dispatch/dispatch.py`의 규칙 기반 로직이다. |
| 23 | 맥락 | 해당 없음 | 도심 협곡 위치 추정·경로 탐색 영역 | 범용 기술 소개다. 위치 추정 구현은 unproven이고 차량은 웨이포인트로 주행한다. |
| 25 | 필수 | 충족 | 디지털 트윈 구축과 예측·배차의 설계·검증 | `module1_simulation/Assets/Scenes/TaxiCity.unity`와 `REPORT.md` §4–§9의 쌍 비교(hist)가 근거다. 범위는 과제용 3×3 도로망과 택시 3대다. |
| 27 | 맥락 | 해당 없음 | 제공 3D Asset 세트 안내 | 제공물 설명이며 활용 여부는 63–68줄에서 판정한다. |
| 29 | 맥락 | 해당 없음 | 계층 구조 도입문 | 나열의 도입문이다. |
| 31 | 필수 | 충족 | Physical Layer 실제·유사 호출 데이터 | `module2_preprocessing/module2_output/observed_features.csv`(해시 고정)가 TLC 2025-01의 9지점 80,352행이다. GPS 좌표 호출은 시연 픽스처 3건이다. |
| 32 | 필수 | 충족 | Digital Layer 3D 시뮬레이션 | `module1_simulation/Assets/Scenes/TaxiCity.unity`. 고정 장면 헤드리스 스모크 통과(fresh)이며 화면 재검증은 하지 않았다. |
| 33 | 필수 | 충족 | Analytics Layer 예측·시공간 분석 | `module3_prediction/forecast.py`. 테스트 MAE 4.2487, RMSE 5.9149(n=77490, fresh). |
| 34 | 필수 | 부분 충족 | Decision Layer 배차·인센티브 최적화 | `module4_dispatch/dispatch.py`의 상한 있는 규칙이며 손계산 예 PASS(fresh). 정책 비교 근거는 `REPORT.md` §9의 다중 프로파일 시험과 과거 실행 트레이스(hist)다. 초기 실행의 탐색 미수행 기록은 그 시점에 한정된다. 비교 범위는 시험한 프로파일들 사이이며 그 밖의 최적성은 unproven이다. |
| 36 | 맥락 | 해당 없음 | 분석·예측·검증 경험 서술 | 학습 효과 서술이다. |
| 38 | 맥락 | 해당 없음 | 개발 및 실습 환경 제목 | 구조 제목이다. |
| 40 | 맥락 | 해당 없음 | 시뮬레이션 환경 필요성 | 배경 설명이다. |
| 42 | 맥락 | 해당 없음 | 언어 Python | 환경 나열이다. 모듈 2–4는 Python이고 Module 1은 Unity C#이다. |
| 43 | 맥락 | 해당 없음 | Frameworks 소제목 | 구조 줄이다. |
| 44 | 맥락 | 해당 없음 | SUMO, Carla | 환경 나열이며 세부 의무가 아니다. 시뮬레이션은 Unity 6000.3.27f1을 썼고 SUMO·Carla 사용은 unproven이다. |
| 45 | 맥락 | 해당 없음 | gl, OSM, PostGIS | 환경 나열이다. H3 4.5.1은 시연 경로에서 썼고(fresh) 세 도구 사용은 unproven이다. |
| 46 | 맥락 | 해당 없음 | PyTorch, NetworkX, Kalman Filter | 환경 나열이다. PyTorch 2.10.0은 `docs/GPU_TRANSFORMER_EXPERIMENT.md`(hist)에 있고 NetworkX·Kalman은 unproven이다. |
| 47 | 맥락 | 해당 없음 | Kafka, Redis | 환경 나열이다. 연동은 `scripts/taxi_policy_service.py`의 로컬 HTTP tick이며 Kafka·Redis는 unproven이다. |
| 48 | 맥락 | 해당 없음 | 3D Simulation Assets 소제목 | 구조 줄이다. |
| 49 | 맥락 | 해당 없음 | Map 에셋 설명 | 제공물 설명이다. 가져온 맵 이름의 장면 직렬화는 fresh로 확인됐다. |
| 50 | 맥락 | 해당 없음 | Object 에셋 설명 | 제공물 설명이다. 장면에 택시 3, SUV 5, 장애물 2가 있고(fresh) 킥보드 이용자 배치는 unproven이다. |
| 51 | 맥락 | 해당 없음 | 킥보드 넘어짐 Animation | 제공물 설명이다. 해당 모션 사용은 unproven이다. |
| 52-53 | 맥락 | 해당 없음 | 에셋 패키지 다운로드 URL | 출처 정보이며 외부 호출은 하지 않았다. |
| 55 | 필수 | 충족 | 에셋으로 환경 구성 후 알고리즘 가상 검증 | `module1_simulation/Assets/Editor/TaxiCityBuilder.cs`와 `REPORT.md` §4–§9의 Unity 쌍 실행(hist)이 근거다. |
| 57 | 맥락 | 해당 없음 | 세부 시나리오 및 수행 과제 제목 | 구조 제목이다. |
| 59 | 맥락 | 해당 없음 | 4개 모듈 구성 안내 | 구성 설명이다. |
| 61 | 맥락 | 해당 없음 | Module 1 제목 | 구조 제목이다. |
| 63 | 필수 | 부분 충족 | Map·Object·Effect·Animation으로 택시·승객 환경 구축 | `module1_simulation/Assets/Scenes/TaxiCity.unity`에 승객 5, 택시 3이 있고 승하차 스모크가 통과했다(fresh). 원문 §1의 제공 에셋 목록은 Map, Object, 킥보드 넘어짐 클립이다. Map과 Object 활용은 확인됐고 움직임은 스크립트 이동으로 보인다. Effect 활용과 제공 애니메이션 클립의 실제 사용은 unproven이다. |
| 64 | 맥락 | 해당 없음 | 수행 과제 소제목 | 구조 줄이다. |
| 65 | 필수 | 충족 | 3D Map 기반 도시 환경 구성 | `module1_simulation/Assets/Editor/TaxiCityBuilder.cs`의 A1–C3 격자, 맵 이름 직렬화 fresh, 렌더 `output/sdlc/unity/demand-camera.png`는 hist. 범위는 3×3 블록이다. |
| 66 | 필수 | 충족 | 택시·일반 차량 배치 | 장면 이름 집계가 택시 3, 세단·SUV·밴·픽업 각 5, 자율주행 1이다(fresh). |
| 67 | 필수 | 부분 충족 | 차량 이동으로 교통 흐름 표현 | fresh 증거는 헤드리스 스모크의 스크립트 주행 1회(Taxi01)다. 일반 교통 흐름은 `REPORT.md` §1의 웨이포인트 주행과 과거 화면 기록(hist)이 근거다. 제공 클립 사용은 unproven이다. 이 판정은 원문 164줄 판정과 맞춘 것이며 숨은 에셋 요건을 더한 것이 아니다. |
| 68 | 필수 | 충족 | 차량 이동·호출 상황 재현 | Taxi01 승차·하차 스모크 통과(fresh). `TaxiDemandCity`의 호출 일정 재생과 이벤트 로그는 hist다. |
| 70 | 맥락 | 해당 없음 | Module 2 제목 | 구조 제목이다. |
| 72 | 필수 | 부분 충족 | 호출 로그를 학습 가능 형태로 가공 | GPS 경로는 `module2_preprocessing/example_gps_calls.csv` 시연 3건이다(fresh). 학습 입력은 GPS가 아닌 TLC 존 집계이며 실시간 스트림 처리는 unproven이다. |
| 73 | 맥락 | 해당 없음 | 수행 과제 소제목 | 구조 줄이다. |
| 74 | 필수 | 충족 | GPS의 격자 매핑과 시간 단위 변환 | `module2_preprocessing/feature_engineering.py`가 직사각형 432행, H3 7,440행·155셀을 냈고(fresh) 시·요일·계절·공휴일 열이 있다. 시연 픽스처 경로이며 실제 TLC 경로는 존을 A1–C3에 매핑한다. |
| 75 | 필수 | 부분 충족 | 날씨·교통·이벤트 외부 데이터 결합 | 시연 픽스처 경로에서 외부 열 6개(전일 기상 3, 교통 2, 이벤트 1)의 결합이 확인됐다(fresh, 교통은 속도 대리 지표). 실제 TLC 산출물에는 전일 기상 열이 덧붙어 있다. HGB와 Transformer E1 모두 외부 열 묶음 전체를 입력으로 쓰지 않는다. 부분 충족인 이유는 교통·이벤트 결합이 시연 경로에만 있기 때문이며, 모델 입력 스키마가 외부 열을 써야 한다는 뜻은 아니다. |
| 76 | 필수 | 충족 | 평균 호출 수·이동 평균·Lag 피처 | 시연 경로의 24시간 시차·이동평균 비결측이 각 3,720행이다(fresh). 실제 산출물의 `lag_5min` 등은 `REPORT.md` §2 기록이다. |
| 78 | 맥락 | 해당 없음 | Module 3 제목 | 구조 제목이다. |
| 80 | 필수 | 충족 | t+1–t+6 5분 단위 30분 역삼동 호출 수 예측 | `module3_prediction/forecast.py`가 5–30분 6개 구간을 예측한다(fresh). 원문 §7이 공개 데이터 대체를 허용하므로 대상은 NYC TLC 9지점이다. 2025-01 한 달은 입력 범위이고 테스트는 그 일부인 1월 27–31일이다. 역삼동이라는 특정 지점 자체는 범위 밖이다. |
| 81 | 맥락 | 해당 없음 | 수행 과제 소제목 | 구조 줄이다. |
| 82 | 필수 | 충족 | 딥러닝 또는 시계열 모델 선택·학습 | Poisson HGB는 fresh다. `module3_prediction/train_transformer.py`의 Transformer는 RTX 5060 Ti 학습 hist이며 계약 테스트 5건이 fresh다. GPU 재학습은 하지 않았다. |
| 83 | 필수 | 충족 | RMSE·MAE 등 평가와 시간대·지역별 검증 | `REPORT.md` §3에 지점·시각·시차별 MAE와 RMSE가 있다(n=77,490). MAPE는 0건 구간 때문에 쓰지 않았고 범위는 1월 27–31일 테스트다. |
| 84 | 필수 | 충족 | 하이퍼파라미터 튜닝 | HGB 15/100 대 31/120을 검증 MAE로 선택했다(fresh). Transformer E0–E3 검증 비교는 `output/sdlc/loop7/gpu-training.log`(hist)다. 탐색 폭은 두 조합과 네 후보다. |
| 86 | 맥락 | 해당 없음 | Module 4 제목 | 구조 제목이다. |
| 88 | 필수 | 충족 | 불균형 지역으로 유도하는 동적 가격·인센티브 알고리즘 | `module4_dispatch/dispatch.py`와 `scripts/taxi_policy_service.py`. CLI 배수 1, 1.5, 1.2619(fresh). 배수는 재배치 신호이며 금전 거래는 없다. |
| 89 | 맥락 | 해당 없음 | 수행 과제 소제목 | 구조 줄이다. |
| 90 | 필수 | 충족 | 수급 불균형 지표 정의 | 30분 예측 합 D와 빈차 idle의 차로 정의한다(`REPORT.md` §6). 손계산 예 수요 6, 빈차 2, 부족 4 PASS(fresh). |
| 91 | 필수 | 충족 | 심각도별 인센티브 수준 결정 로직 | `p = min(cap, 1 + step × max(D − idle, 0))`이며 손계산 1.4배 PASS(fresh). Loop17 Python 대조는 4사례 각 180틱이다. |
| 92 | 필수 | 충족 | 디지털 트윈 적용과 효과 검증 | `REPORT.md` §4–§9의 OFF/ON 쌍 실행(hist)이며 이번 루프의 새 쌍 실행은 없다. 프리셋 1–3 비교는 정책 탐색이고 Loop 10 주행시간 환산은 입력 보정이다. |
| 93 | 필수 | 충족 | 수요 집중 지역의 차량 이동 변화 | 실제 재배치 출발·도착이 `docs/results/loop12_daily.csv`에 P3/30 301건, Loop11/30 37건으로 기록됐다(hist). 범위는 7일, 3대, 시드 1907이다. 이 수치는 정책 적용 실행의 기록이며 OFF 실행에 대한 추론은 하지 않는다. |
| 94 | 필수 | 충족 | 승객 대기 시간 감소 효과 | 효과 검증이 시행됐고(hist) 범위는 Loop 15의 실제 대응 평가까지다. 요건은 효과의 확인이며 개선 달성이 아니다. 결과는 혼재와 악화로 나뉜다. 혼재는 Loop 11 변형의 두 날 −0.35, −0.54분이고, 악화는 Loop 12 풀링에서 세 정책 모두 OFF 14.654분을 넘은 것과 §4의 +11.06분이다. |
| 95 | 필수 | 충족 | 차량 분포 변화 | `docs/results/policy_comparison.csv` 기준 1,620개 구역×틱 중 78개에서 공급값이 달랐다(hist). 단일 시드의 한 쌍 실행이다. 분포 변화의 관측이며 대기 시간 감소와는 별개 항목이다. |
| 97 | 필수 | 부분 충족 | 적용 전후 교통 흐름의 시각적 확인 | 산출 담당의 실제 PNG는 fresh이고, 과거 스크린샷 `docs/figures/policy_comparison.png`와 `output/sdlc/gpu-transformer/visual/dashboard.png`(hist)는 이번 루프에서 둘 다 열람했다. 근거는 기존 차트와 화면이며 3D 장면의 전후 대조 화면은 unproven이다. 별도 영상 제작을 독립 요건으로 보지 않는다. |
