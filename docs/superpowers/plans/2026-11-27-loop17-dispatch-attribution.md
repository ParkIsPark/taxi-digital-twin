# Loop 17 배차 차이 귀인 계획

작성일 2026-11-27. 상태는 승인된 계획이며 구현은 아직 시작하지 않는다. 역할은 [AGENTS.md](../../../AGENTS.md)를 따른다.

**목표** 2025-02-08과 2025-02-12에서 원본 E1과 loop16 보정 후보의 실제 재배치 시작이 처음 갈라지는 틱을 찾는다. 그 뒤의 배정·픽업·대기 차이는 고유 호출 단위로 대조한다.

**비범위** 정책과 예측은 고치지 않는다. 기본 예측은 E1으로 둔다. 후속 대기 차이를 첫 분기의 단독 원인으로 주장하지 않는다.

## 고정 조건

- 사례는 `{E1,candidate} × {2025-02-08, 2025-02-12}`의 4건이다.
- 과거 캡처는 `output/sdlc/loop16/unity/<군>/<날짜>`, 동결 입력은 `output/sdlc/loop16/inputs/<군>/<날짜>`에 있다. 둘 다 읽기 전용이다.
- seed 1907, 0.002, P3/ETA30, scale, cutoff 1350, 호출 집합, 동결 행 수는 loop16 값과 정확히 같아야 한다. 러너가 실행 전에 확인하고, 하나라도 다르면 중단한다.

## 후보 파일 (착수 시 실제 경로 확인)

| 묶음 | 담당 | 파일 |
|---|---|---|
| A 계측·러너 | Terra-1 | `module1_simulation/Assets/Scripts/TaxiDemandSimulation.cs`, `module1_simulation/Assets/Editor/TaxiDemandSmoke.cs`, `scripts/run_loop17_trace.py` |
| B 오프라인 검증·귀인 | Terra-2 | `scripts/verify_loop17_parity.py`, `scripts/attribute_loop17_divergence.py` |
| C 정형 | Terra-3 | `formal/loop17/DecisionTrace.tla`, `.cfg`, 변이 cfg, `docs/results/loop17/formal-statechart.mmd` |

세 묶음은 파일이 겹치지 않아 병렬로 구현한다. 새 실행 증거는 `output/sdlc/loop17/{off,on}/<군>/<날짜>`, 결과 문서는 `docs/results/loop17/`에 둔다.

## 작업 1 · 프로그램 근거 읽기

- [ ] `CommitPolicyTick`의 큐 조기 종료, 구역 적격성과 순서, 차량 게이트와 ETA 판정, 틱당 커밋 수를 C#에서 읽어 기록한다. 틱당 시작이 최대 1건인지 코드로 확인한다.
- [ ] 기존 eta·tick·events 출력의 열과, 세션 ID가 들어가는 위치를 정리한다.

## 작업 2 · 선택적 결정 트레이스 (A)

- [ ] 배치 플래그 `-taxiLoopDecisionTrace <절대 경로>`를 추가한다. 기본값은 OFF다.
- [ ] `CommitPolicyTick`에서 틱 425부터 1320까지 5 간격으로 180행을 빠짐없이 남긴다. 결정이 없는 틱도 포함한다.
- [ ] 각 행에는 큐 조기 종료 여부, 구역별 적격성과 평가 순서, 차량별 게이트와 ETA 결과, 커밋된 시작(0건 또는 1건)을 담는다.
- [ ] 트레이스는 읽기만 한다. 난수 소비, 순회 순서, 상태 쓰기를 바꾸지 않는다.
- [ ] 러너는 배치 에디터 잠금을 잡고, 종료나 실패 시 이전 에디터 상태를 복원한다. `-quit`은 넘기지 않는다.

## 작업 3 · 패리티와 귀인 (B)

- [ ] 같은 빌드에서 4건을 각각 OFF와 ON으로 새로 실행한다. 총 8회다.
- [ ] OFF와 ON 사이에서 effects, events, repositions, ETA, ticks, predictions, fleet, run을 바이트 단위로 비교한다. 제외하는 것은 세션 ID뿐이다.
- [ ] 과거 loop16 캡처는 별도 기준으로 새 OFF와 같은 규칙으로 비교하고, 결과를 따로 보고한다.
- [ ] 트레이스 정확성을 확인한다. 180행이 완결돼야 하고, 커밋된 시작은 repositions 출력과, ETA는 기존 eta 출력과 일치해야 한다.
- [ ] 날짜별로 E1과 후보의 트레이스를 틱 순으로 대조해 실제 첫 분기 틱을 찾는다. 직전 공통 상태를 기록하고, 원인이 목표 하한인지, 순위인지, 게이트·ETA인지는 트레이스 근거로만 분류한다. 근거가 모자라면 미확인으로 적는다.
- [ ] 분기 이후의 배정 택시, 픽업 시각, 대기를 고유 호출 ID로 결합해 차이 표를 만든다. 이 표는 상관 관찰로만 표기한다.

## 작업 4 · 정형 검증 (C)

- [ ] 유계 2-실행 모델로 비간섭을 검사한다. 트레이스 ON 실행과 OFF 실행의 정책 상태와 출력이 같아야 한다.
- [ ] 결정 순서의 결정성과 트레이스 정확성(기록된 커밋이 실제 커밋과 같고 틱당 최대 1건)을 불변식으로 둔다.
- [ ] 변이 세 개에서 반례를 얻는다. 트레이스가 상태를 쓰는 변이, 순서가 비결정적인 변이, 커밋을 누락하거나 틱당 2건을 커밋하는 변이다.
- [ ] pstack 방식의 상태 그래프와 모델–코드 대응, 가정을 Markdown에 남긴다.

## 검수와 게이트

- 검수 1조는 계측·러너와 패리티를, 검수 2조는 귀인과 정형을 본다. Sol과 Opus가 서로 독립으로, 읽기 전용으로 검토한다.
- G1: 고정 조건 확인이 4건 모두 통과해야 한다.
- G2: OFF/ON 바이트 패리티가 4건 모두 통과해야 한다. 실패하면 귀인을 중단한다.
- G3: 트레이스 정확성 검사와 TLC 정상 설정이 통과하고, 변이 반례 세 개가 재현돼야 한다.
- G4: 두 검수 조에 미해결 지적이 없어야 한다.
- G1~G4를 모두 통과하면 Fable이 `docs/results/loop17/record.md`와 인계문을 작성하고 `docs/VERIFICATION_LOG.md`를 갱신한다. 그 뒤 사용자 확인을 기다린다.

## 실행 명령 (안)

- `py -3 scripts/run_loop17_trace.py --case <군>/<날짜> --trace {off,on}`
- `py -3 scripts/verify_loop17_parity.py output/sdlc/loop17 --reference output/sdlc/loop16/unity`
- `py -3 scripts/attribute_loop17_divergence.py --date <날짜>`
- `java -cp <tla2tools.jar> tlc2.TLC -config DecisionTrace.cfg DecisionTrace.tla`

## 한계

결과는 2일, 3대, 동결 scale 범위다. 일반화하지 않는다. `output/`은 git 제외 대상이다.
