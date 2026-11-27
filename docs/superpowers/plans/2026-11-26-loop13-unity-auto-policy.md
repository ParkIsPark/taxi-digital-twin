# Loop 13 Unity Auto Policy Implementation Plan

> **에이전트 작업자:** 승인된 범위에서 아래 체크박스를 순서대로 수행한다. Pleum Sol 구현은 분리 가능한 세션으로 나누고, 계약을 먼저 맞춘 뒤 통합한다. 검증은 실행 후에만 체크하고 실제 명령·종료 코드·산출물을 남긴다. 이 문서는 실행 결과가 아니다.

**Goal:** `TaxiDemandCity`에서 플래그 없이 평소처럼 Editor Play를 누르면 라이브 수요 서비스가 자동 연결된다. 정책 버튼을 누르면 선택과 상세가 즉시 보이고, 적용까지 남은 시뮬레이션 시간이 표시된다. 실제 적용은 다음 5분 경계의 검증된 응답으로만 확정한다.

**Architecture:** Fable 설계를 기준으로 Astra의 검증 후 커밋·Play 세대 소유권과 Carbon의 4요소 상단 패널을 채택한다. 동결 예측 실행과 formal 유예는 채택하지 않는다. Editor 호스트 → Python 준비 계약 → Unity 경계 틱·검증 → 적용 상태와 결정 요약의 동시 게시 순으로 연결한다. 기존 Loop SDLC 흐름으로 구현 → 실제 실행·formal 확인 → 독립 검토 → 사용자 인계를 진행한다.

**Tech Stack:** Unity Editor/C#, 프로젝트 Python 및 `scripts/taxi_policy_service.py`, loopback HTTP/JSON, CSV 실행 로그, TLA+/TLC.

**Spec:**

- **진입·입력:** 일반 비배치 Editor Play, `TaxiDemandCity`, `-taxiLoop*` 플래그 없음인 경우만 자동화한다. 추적된 `observed_features.csv`, 날짜 `2025-01-27`, 씬 자체 호출 생성 seed `1907`·fraction `0.002`를 사용한다. 기존 온라인 예측기를 사용하며 `--forecasts`를 넘기거나 동결 Transformer 산출물을 읽지 않는다. P3 ETA 상한은 `30`, 시뮬레이션 속도는 `0.23251647577353432`로 맞춘다.
- **준비·소유권:** Play마다 `output/editor_play/<UTC stamp>-<generation>/` 새 경로와 소유 자식 프로세스를 만든다. 비차단 준비 대기 중 07:00에 시계를 고정하고 시작 경과 초와 상태를 보인다. Python은 세션·입력 해시 및 Python 설정표의 프리셋별 step/cap을 담은 `selection.json`을 원자적으로 게시한 후 `port.txt`를 게시한다. Unity는 현재 세대의 새 경로에서만 읽고 loopback과 세션/해시를 바인딩한다. 60초 초과, 조기 종료, 잘못된 준비 정보에는 원인·stderr 끝부분(있으면)·실행 경로·Stop 후 재시도 안내를 표시한다. Stop·재Play·도메인 리로드는 세대를 무효화하고 그 세대가 소유한 자식과 대기 작업만 정리한다. 늦은 완료는 새 실행에 붙지 못한다.
- **선택·지연:** 상단은 ① `OFF/P1/P2/P3` 버튼(적용은 채움, 대기는 테두리/점) ② 선택 상세(Python 매니페스트 기반 step/cap, 실제 의사결정 함수와 공유하는 Unity 순부족 기준 P1 `.22`, P2 `.15`, P3 `.08`; OFF는 신규 재배치 없음) ③ 적용 상태·다음 경계 시각·남은 시뮬레이션 분과 `다음 5분 경계에 적용` 안내 ④ 씬 생성 호출·온라인 예측·Transformer 재생 아님 및 세션 짧은 ID를 표시한다. 클릭은 다음 repaint에 반영하고 경계 직전 마지막 클릭이 이긴다. 적용 중인 버튼을 누르면 아직 캡처되지 않은 변경을 취소한다. 이미 캡처한 요청은 바꾸지 않고 이후 클릭은 다음 경계 대상으로 보존한다. 첫 확정 전에는 적용 미확정으로 표기한다. 07:05부터 22:00까지 5분 경계(425, 430, …, 1320)에 후보를 캡처하고 틱을 보내며 별도 인위 지연을 넣지 않는다.
- **확정·실패:** 자동 모드 요청만 `confirm_preset: true`를 보낸다. Python은 설정표에서 `policy_preset`, `step`, `cap`을 반환하고 OFF(0)는 step/cap 없이 예측한다. Unity는 HTTP 200, 해당 분, 유효한 9개 포인트, 바인딩된 세션/해시, 캡처한 프리셋 및 해당 파라미터(OFF의 필드 부재 포함), 현재 세대/틱을 모두 검사한 뒤 적용 프리셋과 요약을 한 번에 게시한다. OFF 확정부터 신규 재배치 이동을 만들지 않으며 어떤 전환도 이미 진행 중인 이동을 돌리지 않는다. 타임아웃/불일치 시 직전 확정 상태를 보존하고 제어·카운트다운·시뮬레이션을 정지한다. 실패한 시도는 `미확정(서비스에 기록됐을 수 있음)`과 원인을 표시한다.

**전역 제약:** 명시적 CLI baseline/policy 및 기존 smoke 경로·호출·응답 스키마를 변경하지 않는다. Player와 다른 씬/배치 실행에는 자동 부팅을 추가하지 않는다. 오류 시 조용히 baseline으로 전환하지 않는다. Python 파라미터를 UI에 복제하지 않고 Unity 순부족 기준을 HUD와 dispatch에 중복 정의하지 않는다. 테스트용 fault 주입은 정상 Play의 추가 요구사항이 아니다.

## 구현 단계

- [ ] **Sol A — 서비스 계약:** `scripts/taxi_policy_service.py`에서 기존 준비·틱 계약을 확인하고 매니페스트 선게시와 opt-in echo를 구현한다. 기존 요청의 4개 응답 필드 및 로그 스키마를 유지한다. 저장소 루트 기준 실행 가능한 독립 테스트 `scripts/verify_loop13_service.py`를 작성한다. 이 테스트가 추적 관측 파일로 실제 CLI 자식을 임시 출력 경로에서 실행하고, 제한 시간 내 준비 및 게시 순서, 매니페스트 바인딩, loopback POST의 legacy/opt-in/OFF 계약을 확인하며 `finally`로 종료한다.
- [ ] **Sol B — Editor 수명주기/전송:** Unity의 정책 스크립트 위치에 `TaxiPolicyServiceHost.cs`를 추가하고 `TaxiPolicyLoop.cs`를 수정한다. 프로젝트 Python·관측 경로 확인, 로그 수집, 세대 무효화/정리, 준비 검증과 요청 응답 검증을 담당한다. 기존 `FromArguments()` 경로를 우선 보존한다. 준비 지연·조기 종료·잘못된 응답·Stop 경쟁을 재현할 테스트 전용 입력을 마련한다.
- [ ] **Sol C — 시뮬레이션/HUD:** `TaxiDemandSimulation.cs`에서 시계 홀드, 경계 캡처 및 검증 후 단일 커밋, 공용 순부족 기준, OFF 이동 억제를 연결한다. `TaxiPolicyDashboard.cs`에 즉시 선택, 상세, 지연, 출처, 오류를 연결한다. 진행 중 틱과 이후 선택을 분리하고 중복 완료는 무시한다. A/B의 스키마·세대·틱 식별 계약이 합의되면 통합한다.
- [ ] **Sol D — 필수 formal 게이트:** `formal/policy_autoconnect/PolicyAutoconnect.tla`, `Normal.cfg`, `Early.cfg`, `Stale.cfg`, `README.md`를 추가한다. 유한 상태 차트로 Start/Ready/StartupFail/Stop/Replay, Select/Boundary/Confirm/Fail, 표시 상태를 모델링한다. README에 각 액션·가드·불변식을 실제 파일의 핸들러/테스트 심볼과 상대 링크로 연결한다(예: Ready/Stop → Host, Boundary/Confirm → Loop·Simulation, Select/표시 → Dashboard). 정상 모델은 준비 전 진행 금지, 경계+검증 전 적용/표시 금지, 틱당 최대 한 번 커밋, 실패 시 직전 확정 보존, 이전 세대의 준비/응답 차단을 확인한다. 두 변이는 각각 조기 적용과 이전 세대 완료 수락 가드만 우회한다. 반례가 의도한 불변식 위반인지 확인한다.

## 실행 및 합격 조건

- [ ] 루트에서 `py -3 scripts/verify_loop13_service.py --output-dir output/sdlc/loop13/service-retest` 실행: 독립 서비스 CLI 계약 통과 기대. 기존 baseline/policy CLI와 기타 smoke는 저장소의 기존 명령을 그대로 실행하고 사용한 명령 및 스키마 비교를 기록한다.
- [ ] 루트에서 `cd formal/policy_autoconnect` 후 각 `cfg`를 `Normal`, `Early`, `Stale`로 바꿔 `java -cp "$TLA2TOOLS_JAR" tlc2.TLC -config "$cfg.cfg" PolicyAutoconnect.tla` 실행(`TLA2TOOLS_JAR`는 절대경로). Normal은 종료 코드 0과 불변식 위반 없음, Early/Stale은 각각 비정상 종료와 조기 적용/세대 위반 반례가 기대값이다. 설정·파싱 오류는 합격으로 치지 않는다.
- [ ] 실제 일반 Unity Editor에서 플래그 없이 `TaxiDemandCity`를 열고 Play: 07:00 시작 대기·준비 후 진행을 캡처한다. 네 버튼, 동일 버튼 반복, 활성 버튼으로 취소, 경계 직전 연속 클릭, 경계 캡처 후 클릭을 실행한다. 클릭 직후/경계 직전/확정 직후 Game View 스크린샷에 상세·카운트다운·적용 상태·출처를 남긴다. `selection.json`, `policies.csv`, 틱/재배치 CSV를 세션·분 기준으로 대조해 5분 경계, 최종 캡처값과 P3 설정, OFF 신규 이동 없음과 기존 이동 유지, 실행 인자에 `--forecasts` 없음, 실제 ETA 상한·시뮬레이션 속도 설정을 확인한다.
- [ ] 시작 지연으로 07:00 홀드를 확인하고, 별도 실행에서 시작 실패/타임아웃을 재현해 조치 가능한 오류와 baseline 미전환을 확인한다. 준비 중 Stop → 즉시 Play를 도메인 리로드 켜짐/꺼짐 각각 실행하고, 실행 중 리로드 정리도 확인한다. 전후 PID·출력 경로·세션으로 자식 종료·새 경로·오래된 완료 무시를 확인한다. 실행 중 자식 종료 및 잘못된 프리셋/세션/해시 응답을 각기 주입해 확정 보존·잠금·미확정 표기를 확인하고, 서비스 CSV에 남을 수 있는 행과 UI 확정을 구별한다.
- [ ] **독립 검토·인계:** Fable과 Astra에 구현·formal 연결·실행 증거를 독립 검토로 요청하고, 프로젝트 Sol/Opus 검토가 해당되면 별도 기록한다. Loop 13 SDLC 증거에 변경 파일, 명령/종료 코드, TLC 정상 로그·두 반례, 실제 Play 스크린샷, CSV 대조, 수명주기 PID/세션, 검토 결과와 미해결 사항을 연결한다. 필수 게이트 누락은 미완료로 표시하고 Loop 13 종료 시 재현 절차와 증거 위치를 사용자에게 인계한다.
