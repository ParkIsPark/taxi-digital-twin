# 루프 5 Unity 인센티브 통합 검증 계획

> **작업자:** `subagent-driven-development`의 구현·검수 단계를 프로젝트 `AGENTS.md`에 따라 Pleum `gpt-6.1-terra` 작업자와 독립 검수자로 수행한다.

**목표** Unity의 발생 호출로 5분마다 수요를 예측하고 실시간 유휴 공급으로 인센티브를 계산한 뒤, 정책 적용 여부에 따른 운행 결과를 비교한다.

**구조** Unity가 시뮬레이션 시각을 관리한다. 로컬 Python 서비스가 완료된 버킷을 받아 모듈 2 전처리, 모듈 3 추론, 모듈 4 정책 계산을 한 번에 실행한다. Unity는 같은 틱의 전체 응답을 검증한 뒤 선택적으로 공차를 이동한다.

**도구** Unity 6000.3.27f1, Python scikit-learn, 배치 실행, TLC와 pstack statechart.

**승인한 설계** 루프 5를 확장한다. 제출물 정리와 PPT는 이 루프 결과를 사용자가 확인한 다음 진행한다.

## 공통 계약

- 날짜는 뉴욕 현지 가상 평일 2025-01-27로 고정한다. 양쪽 Unity 실행은 동일한 3대, seed 1907, `sampleFraction=0.002`, 07:00~22:00 발생 호출, 22:30까지 관측하는 동일 장면과 고정 프레임 시간으로 실행한다. 비교기는 `requested`의 ID·예약 시각·출발/도착·승객수와 종료 시각 일치부터 검사한다.
- 모듈 2는 과거 A1–C3 호출 수를 `Binomial(관측 건수, 0.002)`로 축소하고 시드 1907 하나로 재현한다. 학습·검증·시험의 시간순 분할을 유지한다. Unity는 현재 실험에 실제 발생한 마지막 완료 버킷의 정수 호출 수를 내려준다. 전주 관측은 축소한 과거 데이터에서 읽는다. 이 실험의 학습 가정은 실측 구간별 무작위 축소와 Unity의 분포 기반 합성에 같은 샘플 비율을 적용하는 것이다.
- `POST /tick` JSON은 `mode`, `decision_minute`, `points`를 보낸다. `points`의 지점별 키는 `point_id,request_count,idle_taxis,inbound_taxis`다. 응답은 `decision_minute`, `points`와 지점별 `point_id,predicted_demand_30m,idle_taxis,gap,multiplier`다. 9지점과 현재 5분 경계를 보내고, `[t-5,t)` 호출만 집계한다. `t`에 생기는 호출은 다음 버킷이다. 07:05부터 22:00까지 180회 요청한다.
- 정책은 FIFO 배차 직후 대기열이 비어 있을 때 틱당 최대 한 대를 옮긴다. 도착지가 높은 배수와 최소 0.15건의 인바운드 반영 부족량을 가져야 하고 출발지에는 축소 예측 건수보다 많은 유휴 공급이 있어야 한다. 이동 중 택시는 빈 차 이동 중으로 따로 추적하고 도착하면 유휴 공급으로 반환한다. 배수는 실험의 이동 규칙에 작용한다.

## 묶음 1 · 실시간 경로

### 작업 A · 전처리·추론·정책 서비스

**파일** `module2_preprocessing/live_demand.py`, `module3_prediction/forecast.py`, `scripts/taxi_policy_service.py`.

- [x] 서비스 진입점의 첫 틱 및 미래 관측 변경 시 첫 틱 불변 검증을 준비한다.
- [x] 축소 관측에서 기존 모듈 3의 학습·분할·모델 선택을 재사용하고, 실행 시 선택 모델을 한 번 학습해서 보관한다. 학습과 온라인 추론은 예측 특성 생성 함수를 공유한다. 9지점 × 6개 양수 또는 0 예측을 같은 시각의 실제 공급으로 모듈 4 `calculate`에 넘긴다.
- [x] `py -3 scripts/taxi_policy_service.py --observations module2_preprocessing/module2_output/observed_features.csv --output-dir <run-root>`가 루프백 임의 포트에 바인딩하고 학습 후 `port.txt`를 쓴다. 모드별 `ticks.csv`에 9지점의 관측, 공급, 예측과 배수를 기록한다. 잘못된 시각·지점·수치 입력은 거부한다.

### 작업 B · 실제 Unity 제어

**파일** `module1_simulation/Assets/Scripts/TaxiDemandSimulation.cs`, `TaxiPolicyLoop.cs`, `Assets/Editor/TaxiPolicySmoke.cs`, 기존 렌더 함수 접근만 `Assets/Editor/TaxiDemandSmoke.cs`.

- [x] `TaxiPolicySmoke.Run -taxiLoopMode baseline|policy -taxiLoopUrl http://127.0.0.1:<port>/tick -taxiLoopOut <abs-mode-dir>`로 기존 장면의 배치 실행을 열고 고정 1/30초 프레임을 쓴다. 정책 모드의 이동 도중 `-taxiLoopImage <abs.png>`로 장면을 캡처한다.
- [x] 5분 경계의 호출 순서와 공급 스냅샷을 고정하고, 동일 시각의 전체 응답을 검증한다. 모드별 `events.csv`, `reposition.csv`, `fleet.csv`, `run.csv`를 기록한다. 공차 픽업 접근과 재배치 거리를 분리해 실제 프레임 이동에 따라 누적한다. 기존 실행의 옵션 미지정 경로를 유지한다.

## 묶음 2 · 실험과 검증

### 작업 C · 두 Unity 실행과 데이터 비교

**파일** `scripts/compare_taxi_policy.py`, 모드별 CSV와 그래프 `output/sdlc/loop5-unity/`.

- [x] 서비스와 Unity를 각각 시작하고 양 모드로 실행한다. 에디터 잠금을 사용하고 실행 종료 뒤 해제한다.
- [x] 같은 요청 코호트와 관측 종료, 모드당 180개 의사결정, 일치하는 예측 입력/출력, 양 모드의 정상 이벤트 수명주기를 확인한다. 정책 모드에서 실제 재배치가 발생하고 기본 모드 재배치가 0건이어야 한다. 비교표와 그래프에 호출→탑승 대기 중앙값·90백분위수, 미탑승, 완료, 픽업 접근과 재배치 거리의 합을 기록한다. 대기 통계의 분모는 탑승 완료이며 미탑승은 따로 센다.

### 작업 D · 정형 모델과 독립 검수

**파일** `formal/live_policy/`, `docs/VERIFICATION_LOG.md`.

- [x] TLA+의 유한 상태에서 완료 버킷만 예측에 사용, 동일 틱 공급과 인센티브 사용, 대기 호출 우선 및 유휴 택시만 재배치를 확인한다. 안전 가드를 제거한 설정의 반례와 정상 그래프를 pstack statechart로 생성한다.
- [x] 구현자와 별개의 Pleum 검수 세션이 실시간 경계와 두 운행의 비교 근거를 확인한다. 정상·반례 시나리오, Unity 실행 증거와 효과의 실험 범위를 검증 MD에 기록하고 사용자에게 인계한다.

- [ ] 사용자에게 실제 비교 CSV와 정형 검증 결과를 확인받는다.
