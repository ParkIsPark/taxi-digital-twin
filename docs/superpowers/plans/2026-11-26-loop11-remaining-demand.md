# Loop 11 사전등록: 도착 후 잔여 수요 필터

상태: 사용자 승인 완료. Carbon 제안 이후 Fable·Astra가 합의한 설계와 판정 기준을 고정한다. 이 문서 작성 단계에서는 운영 코드 변경, 빌드, 실험 실행을 하지 않는다. 후속 구현은 이미 승인되었으며 추가 승인을 기다리지 않는다.

## 가설과 고정 조건

Loop 10에서 P3는 1월 30일 57건, 31일 48건(총 105건)을 시작했고 두 날짜 모두 미승차는 0이었다. OFF 대비 평균 대기는 첫날 1.91분 감소, 둘째 날 2.16분 증가했고 공차거리는 각각 3.45배, 3.55배였다. ETA 전에 소진될 수요를 30분 합계로 추종했을 가능성은 있으나 원인으로 확인된 것은 아니다. 도착 이후의 온전한 버킷만 사용하면 OFF 대비 서비스 비악화와 기존 P3 대비 공차 감소를 동시에 달성할 수 있다는 가설을 검증한다. 근거: `docs/results/loop10_comparison.csv`, `output/sdlc/loop11/carbon-ideas.md`.

- [ ] Loop 10의 도로·배차 기하, 시간 설정, 입력을 고정한다. 날짜는 2025-01-30/31, 속도는 시뮬레이션 분/초 `0.23251647577353432`, 표본 비율 `0.002`, seed `1907`, 관측 컷오프 `1350`으로 유지한다. 고정 P3 임계값 `0.08`, ETA cap `30`을 유지하며 새 필터 외 정책 차이를 두지 않는다.

## 구현 계약

- [ ] `scripts/taxi_policy_service.py`: `/tick` 요청의 `forecast_buckets`는 bool이다. `true`일 때만 각 지점의 `predicted_calls_5m`에 유한·비음수 숫자 6개를 horizon 5, 10, …, 30 순서로 추가한다. 각 값은 누적합이 아닌 독립적인 5분 구간 적분 예측이다. 필드 미지정 또는 `false`면 기존 응답 5필드를 유지한다. 비불리언 요청을 거부한다.
- [ ] `TaxiDemandSimulation.cs`: Unity 명령 인자 `-taxiLoopRemainingDemandFilter true`는 고정 P3 + cap 30에서만 허용한다. 활성 시 `forecast_buckets: true`를 보내고 누락, 길이 오류, 잘못된 타입, 비유한 또는 음수 값이 있는 응답 배열은 실행 실패로 처리한다. 기존 총합으로 대체하지 않는다. 미활성 경로는 기존 동작을 유지한다.
- [ ] `TaxiPolicyLoop.cs`: 기존 대기열·출발지·총부족 검사와 목적지 및 fleet 정렬을 유지한다. 후보별 유효 ETA `e`가 `e <= min(30, 1350-t)`를 만족한 뒤에만 잔여 검사를 한다. `i=0..5`에 대해 `e <= 5i`인 `[t+5i,t+5i+5)`만 전량 합산하며 안분하지 않는다. 틱의 고정 스냅샷에서 목적지 idle과 inbound를 각각 한 번 빼고 `residual >= 0.08`이면 통과시킨다(엡실론 없음). 탈락하면 같은 목적지의 다음 택시, 모두 탈락하면 다음 목적지를 검사한다. 틱당 첫 합격 한 건만 시작하며 전부 탈락하면 시작하지 않는다. ETA 30은 기존 상한에서 허용될 수 있으나 잔여 버킷 0개로 탈락한다.
- [ ] 활성 경로에서 ETA를 통과해 잔여 판정을 받은 후보만 `remaining_demand_candidates.csv`에 기록한다. 실수는 invariant `R` 형식으로 기록하고 `included_buckets`는 포함된 온전한 버킷 개수로 기록한다. `decision`은 `started` 또는 `insufficient_remaining_demand`다. 기존 `eta_candidates.csv`는 헤더를 유지하며 활성 경로에서만 새 판정값을 추가할 수 있다.

```csv
decision_minute,taxi,origin,destination,eta_minutes,included_buckets,remaining_demand,dest_idle,dest_inbound,residual,threshold,decision
```

설계 출처: `output/sdlc/loop11/cross-fable.md`, `output/sdlc/loop11/cross-astra.md`. `output/sdlc/loop11/carbon-ideas.md`의 후보별 검사·고정 임계값·로그·폴백은 반영하고 안분과 ETA 30 즉시 거절은 채택하지 않는다. 동적 공급, inbound별 ETA 추적, 교통 보정, 출발지 대칭 필터는 Loop 12로 미룬다. 재정렬도 범위 밖이다.

## 검증과 실행 순서

- [ ] 서비스 계약 테스트를 먼저 작성해 실패(red)를 확인하고 구현 뒤 통과(green)를 확인한다. 미지정 응답 호환성, 시간순 비누적 버킷, 배열 오류의 실패 처리까지 확인한다.
- [ ] `TaxiPolicySmoke.cs`의 Editor 순수 테스트로 ETA 0/5/10/25 정각과 직후, 30 및 남은 시간 상한의 등호를 확인한다. 예: ETA 5에서 5개, 직후 4개, ETA 10에서 4개, ETA 25에서 1개, 직후와 ETA 30에서 0개. 잔여 `0.08`과 바로 아래, 공급 1회 차감, 같은 목적지 다음 택시 및 다음 목적지 폴백, 전부 탈락과 틱당 최대 한 건을 검증한다.
- [ ] `scripts/run_loop10_scale.ps1`에 `-InputsRoot`와 `-RemainingDemandFilter`를 추가한다. 후자는 variant의 Unity phase에서 policy arm에만 `-taxiLoopRemainingDemandFilter true`를 전달한다. 두 실행 모두 이전에 동결한 `loop10/input-build/inputs`를 읽고 재생성하지 않는다. 동일 신규 빌드로 새 `loop11/control`에 날짜별 OFF/P3 4 arm, 새 `loop11/variant`에 날짜별 변형 P3 2 arm을 실행한다. 기존 결과를 arm 대신 재사용하지 않는다.
- [ ] 기존 비교기로 새 OFF/P3와 Loop 10의 입력 SHA, events·reposition·fleet 및 P3 시작 57/48건 재현을 확인한다. 불일치 시 비결정성으로 기록하고 변형 판정을 보류한다.
- [ ] `scripts/summarize_loop11_remaining.py`에서 변형별 산출물 계보를 독립 검증한다. 날짜·arm·세션·활성 플래그·스케일 및 설정을 매니페스트/사이드카와 대조하고, 동결 입력 SHA와 해당 실행의 원본 events·reposition·fleet·후보 CSV 연결을 확인한다. 누락·혼입·불일치 시 판정하지 않는다. 실제 원본 로그로 ETA 통과 후보, 버킷 개수, 잔여합·공급·판정과 실제 시작의 대응을 검사하고 증거를 보존한다. 자연 실행 로그가 충분하면 합성 추가 실험은 하지 않는다.
- [ ] 기존 명세와 분리해 `formal/reposition_remaining/`에 TLA+ 모델과 실행 설정을 둔다. 정상 및 경계 모델에서 잔여 기준, 순서, 틱당 최대 한 건을 검증하고, 필터 제거 모델에서는 잔여 미달 시작의 반례를 확보한다. pstack 차트와 정상·경계·반례 실행 로그를 보존한다.

## 사전 고정 채택 기준

- [ ] 날짜마다 변형과 OFF의 `(미승차 수, 전체 호출 컷오프 평균 대기)`를 사전식으로 비교한다. 미승차 수가 우선이며 동률일 때만 전체 평균 대기를 비교한다. 대기는 요청 시각부터 픽업까지, 미승차는 컷오프까지로 계산한다. 변형은 OFF 대비 비악화여야 한다.
- [ ] 같은 날짜 변형 공차거리가 기존 P3 대비 엄격히 낮아야 한다. 두 날짜가 각각 두 조건을 모두 만족할 때만 채택을 권고한다. 날짜별 OFF·P3·변형 서비스와 공차·시작 건수를 같은 표에 보고한다. OFF 수준의 시작 건수도 유효한 결과다. 합산 승패, 대기 허용폭, 사후 임계값 조정은 금지한다. 판정 및 새 대조군 근거: `output/sdlc/loop11/cross-fable.md`, `output/sdlc/loop11/cross-astra.md`.
- [ ] 결과와 원본 증거를 정리한 뒤 최종 독립 검토는 사용자 요청에 따라 Fable 단독으로 별도 수행한다.
