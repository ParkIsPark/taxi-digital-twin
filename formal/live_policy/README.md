# Unity 실시간 정책의 정형 검증

5분 의사결정 한 회를 유한 상태로 모델링합니다. 현재 버킷과 완료 버킷, 현재와 이전 틱의 공급 및 응답, 대기 호출 유무, 기준과 정책 모드, 택시의 유휴·배정·운행 상태를 탐색합니다. 이 모델의 검증 범위는 의사결정의 안전 규칙입니다. 운행 경로와 대기시간은 실제 Unity 두 운행에서 확인합니다.

| 설정 | 예상 검사 결과 | 상태 그래프 |
| --- | --- | --- |
| `LivePolicy.cfg` | 안전 규칙 5개와 교착 검사 통과 | [정상](graphs/normal.svg) |
| `FutureInput.cfg` | 미완료 구간으로 예측하여 `ForecastUsesCompleted` 위반 | [미래 입력](graphs/future-input.svg) |
| `StaleTick.cfg` | 이전 틱의 공급 또는 응답을 승인하여 `IncentiveUsesCurrentTick` 위반 | [이전 틱](graphs/stale-tick.svg) |
| `BusyTaxi.cfg` | 배정 또는 운행 중 택시를 재배치하여 `RelocationRequiresIdle` 위반 | [사용 중 택시](graphs/busy-taxi.svg) |

## TLC 직접 실행

PowerShell에서 `java`를 실행할 수 있어야 합니다. [공식 TLA+ Tools 1.7.4 GitHub 릴리스](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4)에서 `tla2tools.jar`를 직접 내려받으세요. 아래 명령은 저장소 루트에서 시작합니다. `$tlcJar`에는 내려받은 파일의 실제 경로를 지정하세요. 작업 디렉터리를 바꾸기 전에 이 경로를 절대 경로로 변환합니다. Node.js나 statechart 래퍼는 필요하지 않습니다.

```powershell
$tlcJar = (Resolve-Path "$HOME/Downloads/tla2tools.jar").Path
Set-Location formal/live_policy
foreach ($case in @('LivePolicy', 'FutureInput', 'StaleTick', 'BusyTaxi')) {
    java -cp "$tlcJar" tlc2.TLC -config "$case.cfg" LivePolicy.tla
    Write-Output "$case exit $LASTEXITCODE"
}
Set-Location ../..
```

TLC를 직접 실행하면 정상 설정인 `LivePolicy.cfg`의 예상 종료 코드는 `0`입니다. 다른 세 설정의 예상 종료 코드는 불변식 위반을 뜻하는 `12`입니다. TLC가 출력한 위반 불변식 이름을 위 표와 대조하세요.

## 선택 사항인 statechart 래퍼

상태 그래프를 다시 생성하려면 저장소 루트에서 Node.js와 설치된 pstack statechart를 사용합니다. `$tlcJar`에는 위에서 설정한 JAR 경로를 사용하고, `$statechart`는 실제 설치 경로에 맞추세요. `--out`에는 기존 결과와 겹치지 않는 새 출력 디렉터리를 지정합니다. 래퍼의 예상 종료 코드는 정상 설정에서 `0`, 반례가 있는 설정에서 `1`입니다. 반례의 종료 코드는 TLC를 직접 실행했을 때의 `12`와 다릅니다.

```powershell
$env:TLA2TOOLS = $tlcJar
$env:JAVA = (Get-Command java).Source
$statechart = Join-Path $env:USERPROFILE '.codex/plugins/cache/pstack-claude/pstack/0.9.157/skills/statechart/scripts/statechart.ts'
foreach ($case in @('LivePolicy', 'FutureInput', 'StaleTick', 'BusyTaxi')) {
    node --disable-warning=ExperimentalWarning $statechart formal/live_policy/LivePolicy.tla `
        --config "formal/live_policy/$case.cfg" --view formal/live_policy/statechart.mjs `
        --out "output/sdlc/loop5-formal-rerun/$case"
    Write-Output "$case exit $LASTEXITCODE"
}
```

`statechart.mjs`는 TLC에서 도달한 상태를 검토하기 쉽게 일곱 가지 기본 표시 상태로 묶습니다. 판정에는 TLC의 전체 상태를 사용합니다.
