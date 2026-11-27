# 재배치 시작 전 잔여 수요 검증

[RemainingDemand.tla](RemainingDemand.tla)는 이미 실행 가능성 검토와 정렬을 마친 후보 두 쌍을 대상으로 정책 틱 한 번의 결정을 검증한다. `ready`에서 `decided`로 넘어가며 재배치를 시작할 후보를 최대 하나 선택한다.

## 재현

저장소 루트에서 TypeScript를 직접 실행할 수 있는 Node.js 22.18 이상과 TLC가 들어 있는 `tla2tools.jar`를 준비한다. `JAVA`에 Java 실행 파일 경로를 지정하거나 `java`를 `PATH`에 둔다. 아래는 Bash 예시다. JAR 경로를 실제 값으로 바꾸고 `statechart.ts`는 저장소에서 찾은 경로를 사용한다. 각 호출은 새 임시 디렉터리 아래 별도의 `--out`을 받으므로 기존 산출물을 덮어쓰지 않는다.

```bash
export TLA2TOOLS=/absolute/path/to/tla2tools.jar
# export JAVA=/absolute/path/to/java
chart=$(find . -name statechart.ts -not -path '*/node_modules/*' -print -quit)
out=$(mktemp -d)
model=formal/reposition_remaining
for case in Normal Boundary NoRemainingGuard; do
  node "$chart" "$model/RemainingDemand.tla" --config "$model/$case.cfg" --out "$out/$case"
done
```

## 관측 결과

| 구성 | 초기 상태 | 생성 상태 | 서로 다른 상태 | TLC 결과 |
| --- | ---: | ---: | ---: | --- |
| [Normal](../../output/sdlc/loop11/formal/Normal/tlc.out) | 12 | 36 | 24 | 오류 없음 |
| [Boundary](../../output/sdlc/loop11/formal/Boundary/tlc.out) | 41 | 123 | 82 | 오류 없음 |

두 TLC 로그 모두 탐색 깊이 2와 대기열에 남은 상태 0개를 기록했다. Normal은 세 입력 프로필과 기능 켜짐 및 대기열 여부의 모든 조합을 검사한다. Boundary는 기능이 켜지고 대기열이 없는 상태에서 ETA 0·5·6·10·11·24·25·26·30·31분과 남은 시간 24·25·30·31분의 조합에 대체 후보 프로필을 더한다.

## 확인한 가드

- `OffOrQueueBlocks`는 정책이 꺼져 있거나 대기열이 있으면 시작을 막는다. Boundary에서는 두 플래그가 고정되어 있어 실제 차단 조합은 Normal에서 확인한다.
- `EtaStartWithinBudget`은 시작한 후보의 ETA가 30분 이하이고 남은 시간 이하인지 확인한다. 두 조건은 별개이며 상한과 같은 값도 허용한다.
- `RemainingDemandRequired`는 시작한 후보의 잔여 수요가 8 이상인지 확인한다. ETA가 버킷 시작 시각 `5 × (j − 1)` 이하면 그 버킷 전체를 더하고, 이미 시작한 버킷은 제외한다. 합계에서 목적지 유휴 택시와 유입 예정 택시를 뺀다. 단위는 택시 1대당 100이며 `208 − 100 − 100 = 8`은 통과하고 `207 − 100 − 100 = 7`은 탈락한다.
- `AtMostOneStart`와 `FirstAcceptedOrNone`은 통과 후보 중 순서가 가장 앞선 한 쌍만 시작하고 통과 후보가 없으면 시작하지 않는지 확인한다. `FallbackDecision`은 활성 상태에서 대기열이 없을 때 대체 후보 프로필의 첫 쌍을 건너뛰고 두 번째 쌍을 시작하는지 확인한다.

## 잔여 수요 가드를 끈 최단 반례

[NoRemainingGuard 보고서](../../output/sdlc/loop11/formal/NoRemainingGuard/report.md)는 `Gate = FALSE`에서 `RemainingDemandRequired`를 깨는 최단 경로를 1틱으로 기록한다. 실제 [상태 차트](../../output/sdlc/loop11/formal/NoRemainingGuard/chart.mmd)의 `s8`에서 `s20`으로 가는 전이를 발췌했다.

```mermaid
stateDiagram-v2
  state "ready · 시작 없음" as s8
  state "decided · pair 1 시작 · 불변식 위반" as s20
  s8 --> s20: Tick: start pair 1
```

두 상태 모두 정책이 켜져 있고 대기열이 없다. 남은 시간은 30분, ETA는 후보 순서대로 1분과 25분이며 목적지 유휴 및 유입 예정은 각각 100이다. 첫 후보의 수요 500은 시작 시각이 0분인 첫 버킷에만 있다. ETA가 1분이라 해당 버킷이 제외되어 잔여 수요는 `0 − 100 − 100 = −200`이다. 두 번째 후보는 25분 버킷의 207이 포함되지만 잔여 수요는 7이다. 잔여 수요 가드만 제거하면 ETA 조건을 만족하는 첫 후보가 선택되어 불변식을 위반한다. 같은 입력에서 가드를 켜면 두 후보 모두 시작하지 않는다.

## 검증 범위

이 결과는 열거한 입력과 정수 단위로 추상화한 단일 틱 정책에 한정된다. 후보 생성과 정렬, Unity 런타임의 실제 경로 탐색 및 ETA 산출, 프레임 간 대기열과 차량 상태 갱신, 실제 차량 이동은 검증하지 않는다. Unity 구현이 추상 모델과 같은 결정을 내리는지는 별도 통합 테스트에서 확인해야 한다.
