# 시간별 호출 시차 정형 검사

`GpsLag.tla`는 한 셀에서 연속 세 시간의 호출 수를 읽는 경우를 검사한다. 각 시간의 호출 수는 0 또는 1이다. 첫 시간에 이전 이력이 없으면 결측을 발행한다. 나머지 시간에는 직전 완료 시간의 건수를 발행하며, 그 값이 0일 때도 그대로 쓴다.

| 모델 전이 | Python 전처리의 대응 |
| --- | --- |
| `LoadObserved` | 현재 시간과 셀의 출발 건수를 준비한다. |
| `Publish` | `history[zone]`을 읽어 `lag_1h`를 출력한다. |
| `Advance` | 발행 이후 현재 건수를 `history[zone]`에 추가한다. |

검사 대상은 `lag_1h`의 값과 출처 시각이다. 실제 관측 자료의 수집 범위는 입력자가 선언한다. H3 공간 경계, 외부 자료 결합, 24시간 시차와 이동평균은 실제 CLI로 검증한다. [GPS CLI](../../module2_preprocessing/feature_engineering.py) · [루프별 검증 기록](../../docs/VERIFICATION_LOG.md)

## 재현

저장소 루트에서 [TLC 1.7.4](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4)와 설치된 pstack `statechart`를 사용한다. `$statechart`에는 해당 스킬의 `scripts/statechart.ts` 경로를 지정한다. 결과 폴더는 새 경로를 사용한다.

```powershell
$env:TLA2TOOLS = (Resolve-Path 'output/sdlc/tools/tla2tools-1.7.4.jar').Path
$env:JAVA = (Get-Command java).Source
node $statechart formal/preprocessing/GpsLag.tla `
    --view formal/preprocessing/statechart.mjs --out output/sdlc/preprocessing/rerun-normal
node $statechart formal/preprocessing/GpsLag.tla --config formal/preprocessing/CurrentHour.cfg `
    --view formal/preprocessing/statechart.mjs --out output/sdlc/preprocessing/rerun-counterexample
```

정상 모델은 고유 상태 43개에서 설정된 규칙을 통과한다. 결함 설정은 현재 시간의 건수를 `lag_1h`에 쓰므로 `LagIsPreviousHour` 반례가 두 단계에 나타난다. 그래프는 같은 의미를 가진 탐색 상태를 묶어 표시한다.

[정상 상태 그래프](graphs/normal.svg) · [현재 시간 사용 반례](graphs/counterexample.svg) · [정상 Mermaid](graphs/normal.mmd) · [반례 Mermaid](graphs/counterexample.mmd)
