# 재배치 ETA 가드 검증 재현

## pstack 재실행

저장소 루트에서 아래 명령을 실행한다. `<installed pstack>`을 실제 설치 경로로 바꾸고 아직 존재하지 않는 출력 디렉터리를 지정한다. 재실행할 때도 새 `-OutPrefix`를 사용한다. (`formal/reposition_eta/verify.ps1`)

```powershell
pwsh -File formal/reposition_eta/verify.ps1 -Runner "<installed pstack>/statechart/scripts/statechart.ts" -OutPrefix output/sdlc/loop9/formal-replay
```

`node`는 PATH에서 찾으며 스크립트는 `--disable-warning=ExperimentalWarning`을 전달한다. Java는 `JAVA` 환경 변수 또는 PATH에서 찾는다. JAR 기본값은 `output/sdlc/tools/tla2tools-1.7.4.jar`이며 다른 파일은 `-TlaToolsJar`로 지정한다. 스크립트는 선택한 JAR 경로를 `TLA2TOOLS`로 전달한다. TLC 로그의 `-XX:+UseParallelGC`는 처리량을 위한 JVM 권고 옵션이다. (`formal/reposition_eta/verify.ps1`, `output/sdlc/loop9/formal-verified/Normal/tlc.out`)

## 결과 확인

`Normal`은 고유 상태 3001개, `Boundary30`은 고유 상태 4개에서 오류 없이 완료됐으며 두 실행 모두 탐색 큐가 비었다. 전체 검사 그래프는 pstack의 500 상태 제한으로 생략한다. `Normal`은 OFF, 대기열 있음, 적격 후보 없음에서 시작하지 않는 결정과 재배치 중인 택시를 후속 배차에서 제외하는 결정을 포함한다. (`formal/reposition_eta/RepositionETA.tla`, `formal/reposition_eta/verify.ps1`, `output/sdlc/loop9/formal-verified/Normal/tlc.out`, `output/sdlc/loop9/formal-verified/Boundary30/tlc.out`)

### Boundary30

ON, 대기열 없음, 두 후보 모두 적격, 남은 예산 30에서 **pair 1 = ETA 31**, **pair 2 = ETA 30**이다. 가드는 pair 1을 제외하고 pair 2를 시작한다. 후속 배차는 pair 1 또는 없음이다. (`formal/reposition_eta/RepositionETA.tla`, `output/sdlc/loop9/formal-verified/Boundary30/chart.mmd`)

```mermaid
stateDiagram-v2
  [*] --> ready
  ready --> decided: Tick · pair 2 시작
  decided --> assigned: 후속 배차 · pair 1
  decided --> unassigned: 후속 배차 · 없음
```

### NoGate

같은 입력에서 ETA 가드를 제거하면 첫 `PolicyTick`에 pair 1이 시작되어 한 단계 만에 `EtaStartWithinBudget`을 위반한다. 차트의 후속 배차 분기는 모델 전이이며 TLC 반례는 위반이 발생한 결정 상태에서 끝난다. (`output/sdlc/loop9/formal-verified/NoGate/chart.mmd`, `output/sdlc/loop9/formal-verified/NoGate/tlc.out`)

```mermaid
stateDiagram-v2
  [*] --> ready
  ready --> violation: Tick · pair 1 시작 · 예산 위반
  violation --> assigned: 후속 배차 · pair 2
  violation --> unassigned: 후속 배차 · 없음
```

이 재현의 범위는 추상 ETA 입력에 대한 시작과 배차 결정이다. Unity 경로 리플레이와 실제 교통은 검증 범위에 포함되지 않는다. 모델은 이동 완료와 실제 주행 시간을 다루지 않는다. (`formal/reposition_eta/RepositionETA.tla`, `formal/reposition_eta/verify.ps1`)
