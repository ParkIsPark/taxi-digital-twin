# 예측 구간과 데이터 분할 정형 검사

`ForecastWindow.tla`는 5분 단위 21개 대상 구간에서 예측을 발행한다. 분할 경계는 구간 번호 7과 14에 있다. 구간 `i`에서 발행하면 대상 구간의 시작은 `i`부터 `i+5`까지다. 모델은 각 발행 시점에 직전 구간의 관측이 이미 완료됐다고 가정한다.

| 모델 전이 | Python 코드의 대응 |
| --- | --- |
| `ChooseIssue` | 각 완료 관측의 끝을 `forecast_at`으로 지정한다. |
| `AcceptIssue` | 여섯 대상 구간 전체가 관측 범위와 발행 시점의 분할에 들어가면 표본을 유지한다. |
| `RejectIssue` | 분할을 넘거나 여섯 관측값을 모두 구할 수 없으면 해당 발행 시점의 표본을 제외한다. |

정상 설정은 고유 상태 43개에서 정답 구간 수와 순서, 분할 일치, 유효 표본 승인 규칙을 통과했다. 분할 검사를 뺀 결함 설정에서는 학습 발행의 정답 창이 검증 구간까지 걸치는 반례를 두 단계 만에 찾았다. 모델은 구간 계약을 검사한다. 실제 입력에서의 미래값 혼입 여부와 예측 오차는 CLI 실행과 출력 비교로 확인한다. [구현](../../module3_prediction/forecast.py) · [검증 기록](../../docs/VERIFICATION_LOG.md)

## 재현

저장소 루트에서 [TLC 1.7.4](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4)와 설치된 pstack `statechart`를 사용한다. `$statechart`에는 스킬의 `scripts/statechart.ts` 경로를 지정하고 새 출력 경로를 사용한다.

```powershell
$env:TLA2TOOLS = (Resolve-Path 'output/sdlc/tools/tla2tools-1.7.4.jar').Path
$env:JAVA = (Get-Command java).Source
node $statechart formal/prediction/ForecastWindow.tla --view formal/prediction/statechart.mjs `
    --out output/sdlc/prediction/rerun-normal
node $statechart formal/prediction/ForecastWindow.tla --config formal/prediction/CrossingWindow.cfg `
    --view formal/prediction/statechart.mjs --out output/sdlc/prediction/rerun-counterexample
```

[정상 상태 그래프](graphs/normal.svg) · [분할 경계 위반 그래프](graphs/counterexample.svg) · [정상 Mermaid](graphs/normal.mmd) · [반례 Mermaid](graphs/counterexample.mmd)
