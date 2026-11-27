# loop12 프로필 가드 유한 검증 WIP

[IncentiveProfiles.tla](IncentiveProfiles.tla)는 이미 실행 가능성 검토와 정렬을 마친 후보 두 쌍에 대해 정책 틱 한 번의 결정을 검증한다. 프로필 선택, ETA 상한의 경계값 포함 여부, 잔여 수요 가드, 대기열 차단만을 다루는 작업 중인 유한 모델이다.

- `OFF`이거나 대기열이 있으면 시작하지 않는다.
- `P3/30`과 `Loop11/30`의 ETA 상한은 30분이며 정상 구성에서 `P3/15`의 상한은 15분이다. ETA가 프로필 상한과 운영 종료까지 남은 시간 중 작은 값 이하면 시간 조건을 통과한다. 경계값과 같은 ETA도 허용한다.
- `Loop11/30`은 ETA가 시작 시각 이하인 수요 버킷만 합산하고 목적지 유휴분과 유입 예정분을 뺀 잔여 수요가 8 이상이어야 한다. 단위는 택시 1대당 100이며 잔여 수요 8은 통과하고 7은 탈락한다.
- 통과한 후보 중 순서가 가장 앞선 하나만 시작한다. 통과 후보가 없으면 시작하지 않는다.

## 정상 구성의 관측 결과

[pstack 상태 차트와 TLC 검증 보고서](../../output/sdlc/loop12/formal/Normal/report.md)는 정상 구성에서 도달 상태 144개와 전이 144개를 기록했다. 프로필 4개, 입력 9개, 대기열 여부 2개의 조합이 초기 상태 72개를 만들고 각 조합에서 결정 완료 상태가 하나씩 생긴다. [상태 차트](../../output/sdlc/loop12/formal/Normal/chart.mmd)는 상태 144개와 결정 전이 72개를 그리며 같은 상태에 머무는 전이 72개는 그리지 않는다.

정상 구성에서 `AtMostOneStart`, `OffOrQueueBlocks`, `ShortCapSafety`, `LongCapSafety`, `RemainingSafety`, `DecisionExamples`, `ReportingExamples`, `NoDeadlock`이 모두 성립했다.

## 짧은 상한을 30분으로 바꾼 변이

[NoShortCap 보고서](../../output/sdlc/loop12/formal/NoShortCap/report.md)는 `ShortCap`을 15에서 30으로 바꾸고 불변식의 15분 기준은 그대로 두었을 때 `ShortCapSafety`가 깨지는 최단 경로를 1틱으로 기록한다. `short just after` 입력은 `P3/15` 프로필에 대기열이 없고 남은 시간이 31분이며 후보 ETA는 순서대로 16분과 15분이다. 정상 구성은 첫 후보를 건너뛰고 경계값에 있는 두 번째 후보를 시작한다. 변이 구성은 16분인 첫 후보를 시작해 불변식을 위반한다.

```mermaid
stateDiagram-v2
  state "결정 전 · 시작 없음" as Ready
  state "정상 · 후보 2 시작 · ETA 15분" as Normal
  state "변이 · 후보 1 시작 · ETA 16분 · ShortCapSafety 위반" as Mutant
  Ready --> Normal: 1틱 · 상한 15분
  Ready --> Mutant: 1틱 · 상한 30분
```

## 재현

저장소 루트에서 TypeScript를 직접 실행할 수 있는 Node.js 22.18 이상과 TLC가 들어 있는 `tla2tools.jar`를 준비한다. `JAVA`에 Java 실행 파일 경로를 지정하거나 `java`를 `PATH`에 둔다. 아래 Bash 예시에서 JAR 경로를 실제 값으로 바꾼다. 저장소의 로컬 `statechart.ts` 러너에 구성별로 새 출력 경로를 전달해 기존 산출물을 덮어쓰지 않는다.

```bash
export TLA2TOOLS=/absolute/path/to/tla2tools.jar
# export JAVA=/absolute/path/to/java
chart=$(find . -name statechart.ts -not -path '*/node_modules/*' -print -quit)
out=$(mktemp -d)
model=formal/incentive_profiles
for case in Normal NoShortCap; do
  node "$chart" "$model/IncentiveProfiles.tla" --config "$model/$case.cfg" --out "$out/$case"
done
```

## 검증 범위

결과는 열거한 입력과 단일 정책 틱에 한정된다. 보고용 시간대와 미탑승 대기시간 예시는 정의의 경계를 확인할 뿐 관측 성과를 보여 주지 않는다. 후보 생성과 정렬, 런타임 ETA 산출, 여러 틱에 걸친 대기열 변화는 검증하지 않는다. 서비스 수준, 대기시간, 주행거리 개선을 증명하는 성능 검증이 아니다.
