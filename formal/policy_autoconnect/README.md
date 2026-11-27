# Editor Play 자동 연결과 정책 확정 검증

[`PolicyAutoconnect.tla`](PolicyAutoconnect.tla)는 자동 연결 대상 씬에서 일반 **Editor Play**를 시작한 뒤, 현재 실행의 준비 신호를 받아 정책을 선택하고 다음 5분 경계의 응답으로 확정하는 흐름을 모델링한다. TLC가 검사한 것은 이 유한 모델이다. Unity/C# 구현 전체를 탐색하거나 증명한 것이 아니며, 아래 결과는 Unity 테스트 결과가 아니다.

## 구현 동작과 모델 액션의 대응

| 구현에서 관찰하는 동작 | TLA+ 모델 |
| --- | --- |
| Editor Play로 새 실행을 시작하고, 그 실행 전용 디렉터리와 자식 프로세스를 소유한다. | `Play`가 `phase`를 `Starting`으로 바꾸고 `generation`을 증가시킨다. `Stop`은 실행 상태를 초기화하고 세대 번호는 남겨 두므로 다음 Play가 그 번호를 재사용하지 않는다. |
| 매니페스트가 먼저 게시되고, 이후 준비된 루프백 엔드포인트와 입력 해시를 확인한다. | `PortReady(owner)`는 이 검사가 끝난 준비 이벤트를 나타낸다. 정상 설정에서는 현재 `generation`의 이벤트만 `Ready`로 전환하며, 그 소유자를 `readyGeneration`에 기록한다. 시작 실패는 `StartupFail`로 `Fault`에 들어간다. |
| 정책 버튼을 눌러 다음 요청에 사용할 정책을 선택한다. | `Select(preset)`은 정상 설정에서 `pending`만 바꾸고 `active`는 바꾸지 않는다. `DisplayedSelection`은 대기 선택, 활성 정책, 기본 `On` 순으로 값을 고른다. 최초 확정 전에는 기본 선택이 표시되어도 `DisplayedActive`는 `None`이다. |
| 다음 5분 경계에서 그 시점의 선택으로 요청을 보낸다. | `BoundaryTick`은 `inFlight = None`일 때만 `tick`을 증가시키고 `DisplayedSelection`을 `inFlight`에 캡처한다. 이후 클릭은 `pending`에 반영되지만 이미 보낸 요청은 바꾸지 않는다. |
| 응답을 현재 요청과 대조하고, 일치하는 성공 응답만 적용한다. | `BoundaryResult(owner, serial, ok, session, preset, minute)`는 소유 세대나 요청 번호(`tick`)가 다르면 무시한다. 둘 다 맞으면 성공 여부, 세션(`readyGeneration`), 요청 정책(`inFlight`), 경계 시각(`ClockMinute`)을 확인한다. 성공하면 `confirmed`와 `active`를 함께 갱신하고, 캡처를 해제하며, 대기 선택이 확정값과 같을 때만 그 선택을 지운다. |
| 현재 요청이 실패하거나 응답 내용이 일치하지 않으면 진행을 중단한다. | `BoundaryResult`는 `Fault`로 전환하고 마지막 확정값과 활성값을 그대로 유지한다. 확정된 값이 없었다면 `None`으로 남으며, 대체 정책을 적용하지 않는다. `Stop`은 이 상태를 명시적으로 폐기한다. |

모델은 동시 진행 요청이 최대 하나이고, 실행 세대가 고유 세션에 대응하며, 세대와 경계 번호의 조합으로 요청을 식별할 수 있다고 가정한다. `PortReady`는 시작 환경의 검사 결과를 추상화하고, `BoundaryResult`는 이미 식별 가능한 응답 이벤트를 받는다. 시작 플랫폼의 동작과 실제 응답 I/O 의미(수신·파싱과 요청 귀속 등)는 이 모델의 결과로 보장하지 않으며, 실행 시 별도로 확인한다.

탐색 범위는 `MaxPlays = 2`인 두 실행 세대와 설정의 `MaxSteps`로 제한된다. `steps`는 `Select`와 `BoundaryTick`의 횟수이며 모든 전이의 개수가 아니다. 실제 UI에는 버튼이 네 개 있지만 모델의 `Presets`는 `Off`와 대표 `On` 하나만 구분한다. `OffBlocksNewMove`도 `lastCommitMove`가 나타내는 **해당 확정에서의 새 출발**만 다룬다. 고정 CLI 실행 경로, 이미 진행 중인 운행, 실제 차량의 물리적 동작은 이 검증 범위 밖이다.

## 검증 결과

| 설정 | TLC 결과 | pstack statechart 증거 |
| --- | --- | --- |
| Normal (`EarlyApply = FALSE`, `AcceptStaleReady = FALSE`) | 서로 다른 상태 **195개**, 규칙 **8개** 통과 | **195 states / 544 steps** — [차트와 보고서](../../output/sdlc/loop13/chart-Normal/), [보고서 본문](../../output/sdlc/loop13/chart-Normal/report.md) |
| Early (`EarlyApply = TRUE`) | `ConfirmBeforeApply` 위반. 최단 **3전이**: `Play` → `PortReady(1)` → 경계 전 `Select(preset)`. 확정 응답 없이 `active`가 바뀐다. | 종료 코드 **1**, 반례 차트 생성 — [chart-Early-retry](../../output/sdlc/loop13/chart-Early-retry/) |
| Stale (`AcceptStaleReady = TRUE`) | `CurrentGenerationOnly` 위반. **4전이**: 1세대 `Play` → `Stop` → 2세대 `Play` → 1세대의 `PortReady(1)` 수락. `readyGeneration`과 `generation`이 달라진다. | 종료 코드 **1**, 반례 차트 생성 — [chart-Stale](../../output/sdlc/loop13/chart-Stale/) |

Normal의 여덟 규칙은 `TypeOK`, `CurrentGenerationOnly`, `HeldUntilReady`, `ConfirmBeforeApply`, `DisplayAgrees`, `OffBlocksNewMove`, `NoDeadlock`, `CommitAndFailure`다. 반례의 전이 수는 초기 상태 자체를 세지 않는다. 차트의 `544 steps`는 pstack 보고서의 집계이며, 서로 다른 상태 수나 반례 길이와는 다른 지표다.

## PowerShell에서 재현

저장소 루트에서 실행한다. `TLA2TOOLS` 환경 변수는 `tla2tools.jar` 파일 경로로 설정해 둔다. 다음 명령은 모델 디렉터리의 TLC 설정에서 두 결함 스위치 값으로 설정 파일을 찾으므로 파일 이름에 의존하지 않는다.

```powershell
$env:TLC_JAR = (Resolve-Path -LiteralPath $env:TLA2TOOLS).Path
$env:JAVA = (Get-Command java -CommandType Application -ErrorAction Stop).Source
$spec = (Resolve-Path 'formal/policy_autoconnect/PolicyAutoconnect.tla').Path
$matrix = [ordered]@{ Normal = @('FALSE','FALSE'); Early = @('TRUE','FALSE'); Stale = @('FALSE','TRUE') }
$config = @{}
foreach ($name in $matrix.Keys) {
    $early, $stale = $matrix[$name]
    $matchesForRun = @(Get-ChildItem (Split-Path $spec) -Filter '*.cfg' | Where-Object {
        $text = Get-Content -Raw -LiteralPath $_.FullName
        $text -match "\bEarlyApply\s*=\s*$early\b" -and
        $text -match "\bAcceptStaleReady\s*=\s*$stale\b"
    })
    if ($matchesForRun.Count -ne 1) { throw "Expected one TLC config for $name" }
    $config[$name] = $matchesForRun[0].FullName
    & $env:JAVA -cp $env:TLC_JAR tlc2.TLC -workers 1 -config $config[$name] $spec
    "$name TLC exit: $LASTEXITCODE"
}
```

차트는 설치된 pstack의 `statechart.ts`를 사용한다. 아래 예에서는 `bun`으로 실행하며, `PSTACK_STATECHART`에는 설치된 `statechart.ts`의 실제 경로를 지정한다. 설치본의 `--help`에서 모델·TLC 설정·출력 디렉터리 인자 형식을 확인하고, 각 실행에 같은 `$spec`과 `$config`를 전달한다. 아래 표는 전달할 값과 저장된 결과 경로의 대응이다. 저장된 증거를 덮어쓰지 않으려면 출력 루트를 별도로 둔다.

```powershell
$statechart = (Resolve-Path -LiteralPath $env:PSTACK_STATECHART).Path
& bun $statechart --help
$chartRoot = Join-Path $PWD 'output/sdlc/loop13-replay'
New-Item -ItemType Directory -Force -Path $chartRoot | Out-Null
[ordered]@{ Normal = 'chart-Normal'; Early = 'chart-Early-retry'; Stale = 'chart-Stale' }.GetEnumerator() |
    ForEach-Object {
        [pscustomobject]@{ Model = $spec; Config = $config[$_.Key]; Output = (Join-Path $chartRoot $_.Value) }
    } | Format-List
```

`TLC_JAR`와 `JAVA`는 같은 PowerShell 세션에서 pstack 실행에도 상속된다. Early와 Stale의 종료 코드 `1`은 이 두 결함 설정에서 예상한 결과다. 종료 코드만으로 판정하지 말고, 생성된 차트에서 각각 `ConfirmBeforeApply`, `CurrentGenerationOnly` 위반과 위 전이 순서를 확인한다.
