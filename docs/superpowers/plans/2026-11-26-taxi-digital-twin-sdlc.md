# 택시 디지털 트윈 SDLC 실행 계획

> 작업자는 `superpowers:subagent-driven-development` 또는 `superpowers:executing-plans`를 사용하고, 작업 단위와 검수 시점은 프로젝트에 적용된 사용자 지침을 따른다.

**목표** 3D 운행과 전처리를 실제로 재현하고, 30분 수요 예측과 인센티브 정책을 연결하며, 배차 상태 모델과 Unity 실행 증거를 제출 문서에 남긴다.

**구조** Python 전처리와 예측은 5분 단위 NYC TLC 시계열을 사용한다. 예측 결과와 빈 택시 스냅샷을 `point_id`와 결정 시각으로 결합한다. 기존 Unity 코드의 호출 수명주기를 먼저 TLA+로 검사한 뒤 정책 변경이 도입한 상태 전이를 반영한다.

**환경** Unity 6000.3.27f1, Python 3, pandas, scikit-learn, matplotlib, H3, Java 및 TLC 1.7.4.

**명세** 28_DT 카카오모빌리티 미션 및 2026-11-26 대화에서 승인한 모듈별 SDLC 설계. [과제 원문](https://nimble-ceder-40b.notion.site/28_DT_-c2b17efd202c8264a17e0121e23f412d)

## 공통 조건

- 전체 호출 기록과 Codyssey 배포 에셋은 Git에 넣지 않는다. 재현에 필요한 명령, 작은 예제, 출시 보고서를 추적한다.
- 기존 GPS 직사각 격자 사용법과 Unity의 최근접 배차를 비교 기준으로 사용할 수 있어야 한다.
- 모듈 2의 TLC 구역과 Unity의 A1–C3 대응, 시뮬레이션에 쓰는 수요와 공급의 규모 가정을 보고서에 밝힌다.
- 새로운 테스트는 실제 실패를 발견할 수 있는 사례에 한정한다. 실행 명령, 기대값과 결과, 실패 시 원인과 재실행 결과를 기록한다.
- 작업 1–6을 각각 검증 루프로 운영한다. 수용기준을 확인하고 실제 실행 결과를 `docs/VERIFICATION_LOG.md`에 그때마다 추가한다. 통과, 반례, 미확인은 각각 실제 증거에 근거해 표기한다.
- 각 루프의 순서는 요구사항 확인 → 설계 → 구현 → 자체 실행 및 검수 → 사용자 검증이다. 사용자에게 재현 명령, 기대 결과, 실제 증거와 확인할 지점을 넘긴 뒤 승인 또는 수정 요청을 기다린다. 승인 전에는 다음 루프에 착수하지 않는다.
- 모듈별로 pstack 방식의 실제 실행 검증과 정형 검사 결과를 둘 다 보고한다. 상태 그래프는 검사한 모델의 도달 가능한 상태를 요약하고, 모델 가정·반례·실제 코드와의 대응을 Markdown에 적는다.
- 역할과 모델 선택은 [프로젝트 AGENTS.md](../../../AGENTS.md)를 따른다.

## 묶음 1 · 배차 상태 모델과 모듈 1·2의 기준선

### 작업 1 · 배차 상태 명세를 먼저 실행한다

- 파일 범위 `formal/dispatch/TaxiDispatch.tla`, `formal/dispatch/TaxiDispatch.cfg`, 반례 설정, 재현 안내.
- [x] `TaxiDemandSimulation.Update`와 `Advance`의 호출 접수, 큐에서 배정, 승차, 하차와 택시 반환을 명세에 연결한다. 택시 2대, 호출 3건으로 시작하며, 배정 가능한 빈 택시의 선택은 공급 제약만 검사할 수 있도록 추상화한다.
- [x] 호출·택시 양쪽 중복 배정, 단계 선행 관계, 완료 후 택시 반환을 검사한다. 빈 택시 방어를 끈 설정으로 중복 배정 반례를 확인하고, 기본 설정의 상태 수와 결과를 보관한다.
- [x] TLC 실행은 `java -cp <tla2tools.jar> tlc2.TLC -config TaxiDispatch.cfg TaxiDispatch.tla` 기준으로 문서화한다. TLA+ 모델과 Unity에서 비교할 범위를 명시한다.
- [x] 그래프와 반례를 사용자에게 인계하고 다음 루프 진행 지시를 받았다.

### 작업 2 · Unity 기준 운행을 재현한다

- 파일 범위 `module1_simulation/Assets/Editor/TaxiSceneSmoke.cs`, `TaxiDemandSmoke.cs`, `scripts/verify_unity_dispatch_log.py`, 증거 `output/sdlc/unity/`. Pleum 작업자가 검증 스크립트를 편집하는 동안 지휘자가 기존 Unity 실행 경로를 검증할 수 있다.
- [x] `TaxiSceneSmoke.Run`으로 고정 씬의 승차·하차를 실행한다. 배정 ID가 같은 시각에 중첩돼도 오류 검사기는 CSV의 실제 행 순서를 사용한다.
- [x] 실제 6000.3.27f1에서 `-batchmode -projectPath <module1_simulation> -executeMethod TaxiDemandSmoke.Run`을 실행한다. 기존 에셋과 씬을 사용하고 `-quit`은 Play Mode 진입 전에 종료될 수 있어 전달하지 않는다.
- [x] 루프 1의 배차 상태 그래프를 실제 Unity 운행 로그의 상태와 대조한다. 차이가 있으면 상태 매핑을 고치고 두 검사를 다시 실행한다.
- [x] Unity 로그의 이벤트 CSV를 읽어 실제 한 운행의 전체 호출 순서를 확인한다. 전체 캡처 구간에서 활성 배정 중복과 잘못된 이벤트 순서를 검사한다.
- [x] 수요 씬 실행에 `-taxiEvidenceImage <절대 PNG 경로>`를 전달한다. 지점 간 이동이 끝난 시점에 HDRP 도시 카메라를 렌더링하고, 같은 실행에서 만든 운행 CSV와 그림을 같이 보관한다.
- [x] `py -3 scripts/verify_unity_dispatch_log.py output/sdlc/unity/taxi-events.csv`를 실행한다. 모델의 빈 택시 확인을 제거한 반례를 CSV로 투영해 같은 검사기가 중복 배정을 검출하는지 확인한다.
- [x] Pleum `gpt-6.1-terra`의 읽기 전용 검수를 받는다.
- [x] 실제 실행 로그·화면과 정형 그래프를 인계했다. 사용자의 조건부 진행 지시에 따라 원문을 다시 대조하고 루프 3에 착수했다.

### 작업 3 · 기존 전처리를 실행하고 GPS 공간 인덱스를 보완한다

- 파일 범위 `module2_preprocessing/feature_engineering.py`, `GPS_FEATURES.md`, `example_holidays.csv` 및 `formal/preprocessing/`. GPS CLI 작업자와 정형 모델 작업자는 담당 파일이 겹치지 않아 병렬로 진행할 수 있다. 에디터는 사용하지 않는다.
- [x] 기존 GPS 예제 명령의 출력만 `output/sdlc/`로 돌려 432행, 격자 9개, 외부 데이터 결합과 시차를 확인한다.
- [x] `--h3-resolution 8` 예제에서 경계 안 GPS를 H3 셀에 매핑한다. 보고 범위는 좌표 경계를 덮는 H3 셀로 입력 호출에서 독립적으로 고정한다. 현재 기본 직사각 모드와 외부 전역 키를 유지하고, 셀별 외부 자료를 우선한다. 실제 CLI에서 예상 셀 ID, 호출 수 합계와 시차를 확인한다.
- [x] H3 결과에 연·월·일·시·분·요일과 `is_holiday`를 포함한다. 공휴일은 `--holidays`의 날짜 목록을 기준으로 분류하고, 목록이 없을 때는 공휴일 여부를 결측으로 남긴다.
- [x] TLC 5분 테이블의 9개 지역 연속성, `(point_id, timestamp_nyc)` 중복 여부, `lag_5min`, `lag_30min`, `lag_1hour`의 지역별 정합성을 검사한다. 제공 CSV와 소형 가상 Parquet를 사용한 실제 CLI 실행 범위를 기록한다.
- [x] 모듈 2의 정형 모델은 시간대별 피처 발행과 현재 건수를 시차 이력에 추가하는 순서를 표현한다. 이전 관측이 없는 첫 구간은 시차 결측을, 관측이 완료된 0건은 숫자 0을 보존하는 규칙을 검사한다. 현재 건수를 먼저 사용한 변형에서 미래 정보 유입 반례를 얻고 상태 그래프를 남긴다.
- [x] Pleum Terra가 실제 구현을 맡고, 별도 Pleum Terra가 모듈 2 변경과 실행 증거를 읽기 전용으로 검수한다.
- [x] H3 결과와 시차 모델의 정상·반례 그래프를 인계하고 다음 단계 진행 지시를 받았다.

**검수 범위** 상태 모델의 코드 대응과 반례, 실제 Unity 증거, 기존 GPS 명령 호환성과 H3 예제.

## 묶음 2 · 모듈 3 예측과 평가

### 작업 4 · 기준선과 후보 모델을 같은 시간 구간에서 실행한다

- 파일 범위 `module3_prediction/forecast.py`, `module3_prediction/README.md`, `formal/prediction/`. 예측 CLI와 정형 모델 구현은 파일이 겹치지 않아 Pleum Terra 작업자에게 병렬로 맡긴다. 데이터는 `module2_preprocessing/module2_output/observed_features.csv`에서 읽는다.
- [x] 마지막 완료 구간의 시작 라벨을 `t`로 두면 예측 발행 시각 `forecast_at`은 `t+5분`이다. `target_time`은 각 예측 구간의 시작 `t+5, …, t+30분`이다. `horizon_minutes`는 발행부터 대상 구간 끝까지의 `5, …, 30분`이며 `target_time = forecast_at + (horizon_minutes - 5분)`이다. 분할 경계를 넘는 6구간 창은 통째로 제외한다. 검증 기간만 변경해도 학습 입력과 정답이 유지되어야 한다.
- [x] NYC 현지 2025-01-22 00시를 검증 시작, 2025-01-27 00시를 테스트 시작으로 정한다. 마지막 관측값 반복과 지난주 같은 시각을 기준선으로 삼는다. 후보는 Poisson 손실을 사용하는 `HistGradientBoostingRegressor`의 두 복잡도 설정이다. 후보와 기준선을 검증 MAE로 비교하고 선택을 고정한 뒤 테스트를 평가한다.
- [x] `py -3 module3_prediction/forecast.py --input module2_preprocessing/module2_output/observed_features.csv --output-dir output/sdlc/prediction`으로 선택 모델 예측 CSV, 전체·지역·시간대·시차별 MAE/RMSE, 실제값 비교 그래프를 생성한다. 모듈 4 인계 CSV는 `point_id,forecast_at,target_time,horizon_minutes,predicted_calls`를 제공한다. 실제값은 별도 평가 파일에서 사용한다.
- [x] 정형 모델은 정수 5분 단위의 예측 발행, 여섯 정답 시각과 데이터 분할을 표현한다. 경계를 넘는 표본을 제외하는 규칙을 검사하고, 경계 검사 제거 설정의 반례와 정상 상태 그래프를 남긴다.
- [x] 별도 Pleum `gpt-6.1-terra`의 읽기 전용 검수를 받는다.
- [x] 그래프·평가 결과와 시간 계약을 인계하고 다음 루프 진행 지시를 받았다.

**검수 범위** 시간순 분리, 6개 타깃 정렬, 데이터 누수 차단, 모델 선택과 테스트 보고, 모듈 4 인계 계약.

## 묶음 3 · 모듈 4와 통합 제출물

### 작업 5 · 불균형·인센티브 정책을 예측에 연결한다

- 파일 범위 `module4_dispatch/dispatch.py`, `module4_dispatch/README.md`, `module4_dispatch/sample_supply.csv`, `formal/policy/`. 정책 CLI와 정형 모델은 Pleum Terra가 병렬 구현한다.
- [x] 예측 CSV와 `point_id,decision_at,idle_taxis` 공급 CSV를 같은 지역·시각으로 결합한다. 각 요청에 5–30분의 서로 다른 시차 여섯 개와 맞는 `target_time`을 요구한다. `gap = max(0, sum(predicted_calls) - idle_taxis)`와 `multiplier = 1 + min(cap - 1, step * gap)`을 적용한다. 기본값은 `step=0.1`, `cap=1.5`다. 전체 입력을 확인한 뒤 결과를 작성한다.
- [x] 손계산 예에서 30분 예측 6건, 빈 택시 2대, 증가폭 0.1, 상한 1.5이면 부족 4건과 1.4배가 나온다. 충분한 공급은 1.0배, 큰 부족은 상한을 내며 6개 시차가 빠진 예측은 거부한다. 실측 TLC 출력과 샘플 공급으로 CLI 전체 경로를 확인한다.
- [x] 모듈 4의 정형 모델은 예측과 공급의 지역·시각 일치, 6개 시차 완결, 배수 상한을 표현한다. 이전 시각의 공급을 받아들이는 변형과 상한을 제거하는 변형에서 반례를 찾아 상태 그래프를 남긴다.
- [x] 백테스트 예측과 시나리오 공급 스냅샷으로 인센티브를 계산한다. 검증 범위는 해당 스냅샷의 정책 산출이다.
- [x] 별도 Pleum `gpt-6.1-terra`의 읽기 전용 검수를 받는다.
- [ ] 인센티브 계산 예시와 정형 모델의 두 반례를 사용자에게 검증받는다.

사용자 지시에 따라 작업 5에 [Unity 정책 적용 전후 실험](2026-11-26-loop5-unity-policy.md)을 추가했다. 두 운행의 비교 결과와 통합 정형 검증을 함께 인계한 뒤 작업 6으로 넘어간다.

### 작업 6 · 제출물과 검증 기록을 통합한다

- 파일 범위 루트 `README.md`, `REPORT.md`, `notebooks/`의 재현 가능한 분석, 데이터 로드 안내 및 모듈 안내. 기존 Unity·전처리 경로는 실행 가이드에서 명세의 모듈과 직접 연결한다.
- [ ] 명세의 필수 산출물, 실행 명령, EDA, 모델 선택 근거, 시간대·지역별 오차, 정책과 모델 검사 결과를 보고서에 연결한다. 코드와 명세를 함께 추적하고 검증 결과의 적용 범위를 밝힌다.
- [ ] 권한이 필요한 외부 게시나 PR은 별도 작업으로 둔다. 재현 가능한 로컬 제출 경로를 확인하고 이 계획의 실제 완료 항목을 업데이트한다.
- [ ] 사용자 확인이 끝난 검증 기록을 바탕으로 PowerPoint 발표 자료를 만든다. 기존 동작, 데이터 검사, 예측 지표, 인센티브 계산과 정형 검증 범위를 담고 렌더에서 슬라이드 누락·넘침·숫자 오류를 확인한다. 마지막 검증을 사용자에게 인계한다.

**검수 범위** 수요·공급 계약, 인센티브 특성, Unity 연동 여부, 최종 과제 명세와 제출 파일.
