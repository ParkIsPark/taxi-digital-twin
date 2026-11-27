# 인센티브 발행 조건과 상한 검증

`IncentivePolicy.tla`는 지역·시각·예측 구간을 확인한 뒤 인센티브를 한 번 발행하는 과정을 표현한다. 기본 증가폭 0.1과 상한 1.5를 10분의 1 단위 정수 `10..15`로 검사한다. 총수요와 빈 택시 수는 정상·중간·상한 결과를 만드는 정수 사례로 구성했다. 실수 예측을 받아 계산하는 동작은 Python CLI로 검증한다.

| 설정 | 검사 결과 |
| --- | --- |
| `IncentivePolicy.cfg` | 고유 상태 15개에서 지역·시각·대상 구간과 발행 배수 규칙을 통과했다. |
| `StaleSupply.cfg` | 공급 시각 검사를 생략하면 이전 시각 공급으로 1.4배를 발행하는 두 단계 반례가 나온다. |
| `Uncapped.cfg` | 상한을 제거하면 부족분 8에서 1.8배를 발행하는 두 단계 반례가 나온다. |

[정상 그래프](graphs/normal.svg) · [공급 시각 반례](graphs/stale-supply.svg) · [상한 반례](graphs/uncapped.svg)

## 재현

저장소 루트에서 [TLC 1.7.4](https://github.com/tlaplus/tlaplus/releases/tag/v1.7.4)와 설치된 pstack `statechart`를 사용한다. `$statechart`에는 스킬의 `scripts/statechart.ts` 경로를 지정하고 새 출력 경로를 사용한다.

```powershell
$env:TLA2TOOLS = (Resolve-Path 'output/sdlc/tools/tla2tools-1.7.4.jar').Path
$env:JAVA = (Get-Command java).Source
foreach ($case in 'IncentivePolicy', 'StaleSupply', 'Uncapped') {
    node $statechart formal/policy/IncentivePolicy.tla --config "formal/policy/$case.cfg" `
        --view formal/policy/statechart.mjs --out "output/sdlc/policy/rerun-$case"
}
```

정상 설정은 `0`을, 변형 두 개는 반례와 함께 `1`을 반환한다. [실제 CLI와 입력 계약](../../module4_dispatch/README.md) · [검증 기록](../../docs/VERIFICATION_LOG.md)
