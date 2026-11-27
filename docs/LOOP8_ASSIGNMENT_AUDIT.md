# Loop 8 사용자 검증 감사

## 범위와 판정

[과제 원문](ASSIGNMENT_SOURCE.md)의 M1 61–68행 및 115–121행, M2 70–76행 및 122–125행, M3 78–84행 및 175–177행, M4 86–95행 및 181–182행을 기준으로 기록된 실행과 독립 검수를 대조했다. 공개 TLC 대체 허용은 원문 197행에 근거한다. 결과는 해당 입력과 실행 범위의 관찰이며 전체 소스의 증명이나 성능 개선을 뜻하지 않는다. Loop 8에서 클린 클론 재현을 주장하지 않는다.

## 모듈별 요구와 실행 판정

- **M1 — 구성과 호출 재현은 기록된 범위에서 확인.** 3×3 도시와 지정 객체, 이동 및 호출 재현이 요구된다. 물리적으로 직렬화된 장면의 수는 승객 5, 택시 3, 일반차 4종 각 5, 자율차 1, 장애물 2다. TaxiCity와 TaxiDemandCity 양쪽이 수업 지도 프리팹 `module1_simulation/Assets/Map/street_main_1.prefab`을 참조한다는 [보충 증거](../output/sdlc/loop8/supplemental-evidence.txt)가 있다. 실제 Unity 프로세스 두 개의 정상 종료와 배차 이벤트 검증기 통과가 기록됐다. 렌더링 품질이나 물리적 교통 이론은 새로 검토하지 않았다.
- **M2 — 예제 경로 동작 확인, 모델 기여는 미확인.** GPS의 H3 격자화, 시간 및 외부 데이터 결합, 결측과 시차 처리가 요구된다. H3 CLI 예제는 호출 3건과 7,440행을 생성했고 기상·교통·이벤트 및 공휴일을 결합했다. 24시간 지연과 이동평균은 첫 완전한 24시간이 지난 뒤에만 존재하며 각 3,720행이 비결측이다. 단위 테스트 4건이 통과했다. 앞선 실행 시도에는 H3가 없었고 격리 환경에 4.5.1을 설치한 뒤 통과했으며 제품 변경은 없었다. 이 시간 단위 H3 표본은 현재 TLC 9구역 × 5분 모델 파이프라인과 별개다. 피처 품질이나 예측 기여는 입증되지 않았다.
- **M3 — 소스의 시간 인과성과 실행 결과는 확인, 최신 제출물 통합은 부분 완료.** 완료된 과거로 다음 5분 구간 6개를 예측하고 시간순 분할, 검증 선택, 테스트 평가가 요구된다. `module3_prediction/train_transformer_loop7.py` 298–309행과 329–343행은 완료 이력 사용과 검증 선택 후 테스트를 보여준다. 단위 테스트 5건이 통과했다. 현재 Transformer의 30분 합계 TEST MAE는 E0 4.410562, E1 4.372372다. 검증 평균은 E0 4.074699에서 E1 4.021698이다. 지표 파일에는 9개 구역, 24개 목표 시간, 6개 예측 구간이 포함된다. [보충 증거](../output/sdlc/loop8/supplemental-evidence.txt)는 이 구분을 뒷받침한다. Astra가 4.411과 4.372를 검증값이라 부른 것은 잘못된 레이블이며 TEST 값이다. 최신 그래프, README, 보고서 통합은 부분 완료다. 이전 보고서는 HGB를 설명하고 노트북은 존재하지만 새로 실행한 증거는 없다.
- **M4 — 고정 정책 실행 확인, 개선 실패.** 수요와 공급의 불균형, 인센티브 및 이동·대기·분포 효과가 요구된다. `module4_dispatch/dispatch.py` 144–154행과 `scripts/taxi_policy_service.py` 98–124행의 서버 gap은 예측 수요 합에서 유휴 공급을 뺀 뒤 0으로 하한을 둔다. `module1_simulation/Assets/Scripts/TaxiDemandSimulation.cs` 207–238행의 재배치 적격 부족분은 유입 중인 차량도 차감한다. 두 값은 별도 정책 신호이며 의미 정합을 Loop 9에서 검토해야 한다. Python의 `FrozenForecast`는 사전예측 재생이며 원문 요구를 위해 실시간 추론이 필수인 것은 아니다.

## M4 짝 실행의 실제 결과

[비교 CSV](../output/sdlc/loop8/unity-pair/comparison.csv)에서 OFF 프리셋 0과 ON 프리셋 3은 각각 180틱, 예측 9,720행이며 입력 해시가 일치한다. 양쪽 요청은 정확히 21건이다. 승차는 4→2건, 미승차는 17→19건, 완료 운행은 3→1건이다. 전체 호출 평균 대기는 425.72→474.48분이고 미승차 호출도 1350분 시점에서 잘라 계산했다. 비수익 이동은 897.74단위 증가했다. ON의 재배치 출발과 도착은 각 2건이며 435→743.334, 440→973.834 시뮬레이션 분으로 소요시간은 약 308.334분과 533.834분이다. 둘 다 30분을 넘는다. 한 날짜, 시드 1907에서 관찰된 악화이며 원인은 증명되지 않았다. 이동 시간과 시점이 결과에 미치는 영향은 경험적 확인 과제다.

## 형식 모델과 소스 대응

[새 형식 결과 JSON](../output/sdlc/loop8/formal-results.json)과 [형식 보고서 및 차트 디렉터리](../output/sdlc/loop8/formal/)에 실행 결과가 있다. TLC 정상 구성 7개 중 7개가 지정 위반 없이 끝났고 의도적 결함 구성 13개 중 13개가 지정 속성 위반을 검출했다. 상태 수는 구성별 15–466개인 유한 추상화다.

| 모델과 소스 대응 범위 | 결함 구성에서 검출한 속성 |
|---|---|
| `dispatch` 호출과 택시 배차 단계 | `OneCallPerTaxi`, `ActiveMatchesPhase`, `OneTaxiPerCall`, `DropoffRequiresPickup` |
| `preprocessing` 시간 지연 처리 | `LagIsPreviousHour` |
| `prediction` 분할 경계 | `AcceptedSameFold` |
| `prediction_features` 완료된 과거 입력 | `NoFutureRead` |
| `policy` 공급과 인센티브 상한 | `PublishedReady`, `MultiplierBounded` |
| `live_policy` 유휴 재배치, 완료 이력과 현재 틱 | `RelocationRequiresIdle`, `ForecastUsesCompleted`, `IncentiveUsesCurrentTick` |
| `policy_preset` 프리셋 전환 | `NextTickOnly` |

`dispatch/HoldTaxi`는 지정 `ActiveMatchesPhase` 외에 `NoDeadlock`도 검출했다. 이 대응은 `dispatch.py`의 gap·배수, 서비스의 틱별 예측과 공급, C#의 유휴 조건 및 다음 틱 프리셋 경계, Transformer의 이력·분할 조건에 대한 추상적 연결이다. 대기 호출 차단과 inbound 차감, 실제 재배치 소요시간의 완전한 모델화나 런타임 전체 정합을 증명하지 않는다. 정상 모델 통과와 결함 검출은 효과 개선의 증거도 아니다.

PowerShell에서 새 출력 경로를 지정하는 기록된 형식 실행 형태는 아래와 같다. `<statechart>`와 `<fresh output>`은 해당 실행 환경의 경로로 바꾼다.

```powershell
node --disable-warning=ExperimentalWarning <statechart> formal/live_policy/LivePolicy.tla --config formal/live_policy/LivePolicy.cfg --view formal/live_policy/statechart.mjs --out <fresh output>
```

Python 단위 테스트의 실제 기록은 M2 4건과 M3 5건 통과다. 짝 비교 스크립트의 결과는 위 CSV에 있다. 제공된 발췌에는 해당 unittest 명령과 비교 스크립트의 정확한 경로 및 인자가 없으므로 임의로 만들어 재현 명령이라고 제시하지 않는다.

## 독립 검수 대조와 Loop 9

[Fable 검수](../output/sdlc/loop8/fable-review.md)와 [Astra 검수](../output/sdlc/loop8/astra-review.md)는 각각 발췌와 기록만 독립 검토했고 직접 실행하지 않았다. 둘 다 Loop 9 진행을 판정했다. Fable은 M1–M3을 부분 확인, M4 효과를 개선 실패로 판정했다. Astra는 M1 계수·실행과 M2 예제 경로를 확인하고 M3을 부분 확인, M4를 고정 정책 실행 확인 및 개선 실패로 판정했다.

Fable이 발췌에서 확인하지 못한 장면 지도 참조, 24시간 피처의 3,720개 결측 이유, TEST 지표와 구역·시간·구간 범위는 보충 증거로 구체적으로 해소된다. 사전예측 경로는 Python `FrozenForecast`의 재생이다. 이는 H3 예제가 TLC 모델에 연결됐다는 증거가 아니며, 형식 모델이 실제 소스 전체에 대응한다는 증거도 아니다. 최신 보고서와 README 정리, 노트북의 새 실행은 여전히 남아 있다.

두 검수의 공통 첫 우선순위는 **300분 이상 걸린 재배치의 원인을 진단하고 gap 의미를 통일하거나 명시하는 것**이다. ETA 게이트 후보를 여러 사전 지정 시나리오에서 같은 입력의 OFF와 짝 비교한다. 미승차 건수를 1차 지표로 삼고 그다음 관측 평균 대기를 비교하며 개선되는 후보만 유지한다. 개선이 없으면 OFF를 유지하고 악화를 보고한다.

- Fable 추가 권고는 구역별 예측과 실제 발생 호출을 비교하는 것이다.
- Astra 추가 권고는 틱별 공급, 배수, 목적지와 전환 경계를 독립 계산해 로그와 비교하고 불일치 0건을 종료조건으로 삼는 것이다.
- 그다음 `REPORT.md`와 README에 최신 모델, TEST·검증 구분, 예제와 모델 경로, 재생과 온라인의 차이, M4 결과를 출처와 함께 반영하고 노트북을 최신 결과로 갱신한다. 보고서, README, 코드와 노트북의 존재 및 제출 요건을 확인하되 존재 자체를 최신 실행이나 결과 검증으로 취급하지 않는다.
