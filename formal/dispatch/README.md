# 배차 상태 정형 검증

정상 설정은 택시 2대와 호출 3건을 검사한다. 도착 시각과 이동은 추상화하고, 호출은 일정에 부여된 ID 순으로 접수한다. 현재 Unity의 선입선출 대기열과 빈 택시 제약을 모델에 옮겼다. 가능한 빈 택시를 선택하는 단계에는 주행 거리의 우선순위가 없다.

| 모델 전이 | Unity의 대응 지점 |
| --- | --- |
| `Request` | `Spawn`이 호출을 큐에 넣고 `requested`를 기록한다. |
| `Assign` | `Update`가 큐의 첫 호출을 꺼내 빈 택시를 지정하고 `assigned`를 기록한다. |
| `ArriveAtPickup` | `Advance`가 승차 지점에 도착한 택시의 `BoardingTime`을 설정한다. |
| `Pickup` | 승차 시간이 끝나면 `Carrying`을 켜고 `picked_up`을 기록한다. |
| `Dropoff` | 도착지에서 `Call`을 비우고 `dropped_off`를 기록한다. |

[Unity 코드](../../module1_simulation/Assets/Scripts/TaxiDemandSimulation.cs) · [정상 상태 그래프](graphs/normal.svg) · [중복 배정 반례 그래프](graphs/counterexample.svg)

모델은 Unity의 프레임 순서를 완화해 사건들이 여러 순서로 일어나게 한다. 안전 규칙, FIFO 대기열, 정상 종료 외 교착을 검사한다. 이동 거리, 대기 시간, 교통 흐름, 서비스 완료 시각은 실제 실행에서 확인할 사항이다. 빨간 반례 노드는 빈 택시 확인을 의도적으로 해제한 설정에서 도달한다.

## 검사 실행

프로젝트 루트에서 Java와 [TLC 1.7.4 배포본](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4)을 사용한다. 아래 경로에는 루프 1에서 받은 JAR가 저장돼 있다. 새 체크아웃에서는 같은 배포본의 `tla2tools.jar`를 내려받아 경로를 바꾼다.

```powershell
$jar = (Resolve-Path 'output/sdlc/tools/tla2tools-1.7.4.jar').Path
$results = (New-Item -ItemType Directory -Force 'output/sdlc/dispatch-rerun').FullName
Push-Location 'formal/dispatch'
try {
    foreach ($case in 'TaxiDispatch','BusyTaxi','QueuedCall','SkipPickup','HoldTaxi') {
        java '-XX:+UseParallelGC' -cp $jar tlc2.TLC -workers 1 `
            -metadir (Join-Path $results $case) -config "$case.cfg" TaxiDispatch.tla
        "$case exit=$LASTEXITCODE"
    }
} finally {
    Pop-Location
}
```

기본 설정은 종료 코드 `0`과 고유 상태 `142`개를 낸다. 나머지 네 설정은 지정한 안전 규칙을 각각 위배하고 종료 코드 `12`와 반례를 낸다. 검사 결과는 [검증 기록](../../docs/VERIFICATION_LOG.md)에 있다.

## 그래프 다시 생성

`$statechart`에 설치한 pstack `statechart` 스킬의 `scripts/statechart.ts` 경로를 지정한다. 같은 JAR과 Java로 정상과 반례를 검사하며, 출력 경로는 비어 있어야 한다.

```powershell
$env:TLA2TOOLS = $jar
$env:JAVA = (Get-Command java).Source
node $statechart formal/dispatch/TaxiDispatch.tla --view formal/dispatch/statechart.mjs `
    --out output/sdlc/dispatch-rerun/normal-chart
node $statechart formal/dispatch/TaxiDispatch.tla --config formal/dispatch/BusyTaxi.cfg `
    --view formal/dispatch/statechart.mjs --out output/sdlc/dispatch-rerun/busy-taxi-chart
```

그래프는 첫 번째 호출의 상태에 초점을 맞춰, 그 상태가 그대로인 다른 호출의 동작을 대부분 생략한다. 반례에 필요한 동일 상태 전이는 남긴다. 전체 탐색 결과는 TLC 로그와 `report.md`에 나온다. [정상 Mermaid](graphs/normal.mmd) · [반례 Mermaid](graphs/counterexample.mmd)
