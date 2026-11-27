# 택시 디지털 트윈 검증 기록

[실행 계획](superpowers/plans/2026-11-26-taxi-digital-twin-sdlc.md)과 함께 읽는다. 아래에 루프별 수용기준, 실행 방법, 결과, 수정과 재실행 근거를 순서대로 추가한다. 실행 전 항목은 계획으로 표시한다.

| 루프 | 수용기준 | 남길 증거 |
| --- | --- | --- |
| 1 · 배차 상태 | 중복 배정과 잘못된 호출 상태 전이가 없다. 조건을 뺀 모델에서 반례를 얻는다. | TLC 기본 모델 로그, 의도적 실패 로그, 상태 수 |
| 2 · Unity | 실제 씬에서 요청, 배정, 승차, 하차가 순서대로 기록된다. | Unity 실행 명령과 로그, 이벤트 CSV, 확보한 화면 |
| 3 · 데이터 | 기존 GPS 예제와 H3 매핑을 실행한다. 지역별 5분 연속성과 시차 값이 일치한다. | 재현한 GPS 출력, H3 예제, 5분 테이블 검증 결과 |
| 4 · 예측 | 미래 6구간 정렬과 시간순 분할을 확인하고, 동일한 평가 구간에서 기준 모델과 후보 모델을 비교한다. | 예측 CSV, 검증·테스트 지표, 실제값 비교 그래프 |
| 5 · 인센티브 | 시각과 지역이 맞는 예측·공급 데이터를 결합한다. 부족량과 상한을 손계산 사례와 대조한다. | CLI 출력, 계산 검산, Unity 정책 적용 범위 |
| 6 · 제출 및 발표 | 실행 안내와 분석이 증거를 가리킨다. 발표 자료의 주장과 숫자가 그 증거와 일치한다. | 보고서, 발표 자료와 렌더 확인 기록 |

## 2026-11-26 · 설계 확정

- 과제 명세와 기존 구현을 대조한 뒤, TLA+ 배차 상태 모델을 첫 루프로 택했다. `Update`의 접수·배정과 `Advance`의 승하차·택시 반환을 모델링한다.
- 5분 예측은 2025년 1월 NYC TLC 테이블을 사용한다. 검증 시작을 1월 22일, 테스트 시작을 1월 27일로 정한다. 날짜와 인센티브 정책은 프로젝트 실행을 위한 설계 선택이다.
- 사용자 확인 지점을 각 루프 뒤에 둔다. 구현 담당자는 실행 증거와 재현 방법을 전달한다. 사용자가 확인한 후 다음 루프를 시작하며, 수정 요청이 있으면 해당 루프를 다시 실행해 결과를 추가한다.
- 모듈 1–4에 실제 실행 검증과 정형 검사 그래프를 함께 남긴다. 다음 모듈의 정형 검사 대상은 데이터 시차와 관측 완료 여부, 예측 정답 창과 분할 경계, 인센티브 발행 조건과 상한이다.

## 루프 1 · 배차 상태 TLA+ 모델 (2026-11-26)

- **요구사항** · 호출과 택시의 양쪽 중복 배정을 금지한다. 호출 상태 순서와 하차 뒤 택시 반환을 검사한다.
- **설계·구현** · Unity의 접수, FIFO 대기, 배정, 승차 지점 도착, 승차, 하차를 TLA+ 전이로 작성했다. 택시 2대, 호출 3건을 탐색한다. 이동 시간과 경로는 추상화했다. [모델과 C# 대응](../formal/dispatch/README.md)
- **첫 실행과 수정** · 첫 TLC 실행의 구문 분석에서 `<=`를 정의한 `Naturals` 가져오기가 빠진 것을 확인했다. 가져오기를 추가한 뒤 변형 네 개와 기본 설정을 실행했다. [첫 실행 로그](../output/sdlc/formal-dispatch/initial-counterexample.log)

| 설정 | 기대 결과 | 실제 결과 |
| --- | --- | --- |
| `TaxiDispatch.cfg` | 중복·순서·반환 등 규칙 8개 통과 | 종료 `0`. 생성 290개, 고유 142개, 깊이 16, 탐색 대기 0개. [로그](../output/sdlc/formal-dispatch/TaxiDispatch.log) |
| `BusyTaxi.cfg` | 한 택시에 두 호출 배정 감지 | 종료 `12`. `OneCallPerTaxi` 위반. 호출 두 건을 같은 택시에 배정하는 4단계 반례. [로그](../output/sdlc/formal-dispatch/BusyTaxi.log) |
| `QueuedCall.cfg` | 같은 호출을 두 택시에 배정한 사례 감지 | 종료 `12`. `OneTaxiPerCall` 위반. [로그](../output/sdlc/formal-dispatch/QueuedCall.log) |
| `SkipPickup.cfg` | 승차 전 하차 감지 | 종료 `12`. `DropoffRequiresPickup` 위반. [로그](../output/sdlc/formal-dispatch/SkipPickup.log) |
| `HoldTaxi.cfg` | 하차 후에도 배정을 유지한 사례 감지 | 종료 `12`. `ActiveMatchesPhase` 위반. [로그](../output/sdlc/formal-dispatch/HoldTaxi.log) |

- **pstack 그래프** · 기본 차트와 중복 배정 차트를 TLC에서 생성했다. 첫 렌더에서 SVG 색상 변수가 PNG 변환기에 해석되지 않아 상태 텍스트가 가려졌다. 색을 고정하고 다시 렌더링해 두 차트의 노드와 글자를 확인했다. [정상 상태](../formal/dispatch/graphs/normal.svg) · [중복 배정 반례](../formal/dispatch/graphs/counterexample.svg)
- **독립 검수** · Opus가 Unity 상태 대응과 반례를 검토했다. Pleum의 `gpt-6.1-terra`는 모델, 설정, 해당 C# 코드와 실행 발췌를 검수해 `PASS`를 반환했다. [Terra 검수](../output/sdlc/pleum-review/dispatch-loop-1-review.txt)
- **작업자 실행 검증** · Pleum의 Responses API와 함수 호출, Windows 자격 증명 관리자 재조회를 확인했다. Codex CLI 검수는 성공했고 해당 세션에서는 편집 도구가 열리지 않았다. 지정한 파일만 읽고 쓰는 함수 호출 실행기로 전환한 뒤 테스트 파일을 쓰고 다시 읽었다. 지휘자도 로컬 파일의 기대값을 확인했다. [프로젝트 작업자 지침](../AGENTS.md) · [실행 증거](../output/sdlc/pleum-review/scope-proof.txt)
- **사용자 확인 대기** · 정상 그래프에서 하차 후 택시가 다시 배정 가능해지는 흐름과, 반례 그래프에서 빈 차 확인을 제거하면 중복 배정에 도달하는지 확인받는다. Unity 실제 재실행은 사용자 확인 뒤의 루프 2다.

## 루프 2 · 모듈 1 Unity 실제 실행 (2026-11-26)

- **사용자 확인** · 루프 1 인계 후 다음 루프 진행 지시를 받았다.
- **역할 변경** · 사용자 지시에 따라 Opus는 오케스트레이션, Pleum `gpt-6.1-terra`는 작업과 독립 검수를 담당한다. [프로젝트 지침](../AGENTS.md)
- **요구사항·설계** · 실제 고정 씬에서 승하차를 실행하고, 수요 씬의 이벤트 CSV를 TLA+ 배차·승하차 규칙과 비교한다. 같은 택시가 하차하면 다음 호출에 재배정할 수 있다. 로그 캡처가 중간에 끝난 호출은 미완료 상태로 센다.
- **첫 실제 실행** · Unity 6000.3.27f1의 `TaxiSceneSmoke.Run`과 `TaxiDemandSmoke.Run`을 실행했다. 둘 다 종료 `0`. 고정 씬의 승차·하차가 완료됐고, 수요 씬은 호출 24건을 생성해 C3→C1 하차 이후 캡처를 끝냈다. [고정 씬 로그](../output/sdlc/unity/fixed-scene.log) · [수요 씬 로그](../output/sdlc/unity/demand-scene.log)
- **검사기 실패 재현** · TLA+의 `BusyTaxi` 반례를 운행 CSV 이벤트로 옮겼다. Pleum Terra가 실제 프로젝트에 작성한 검사기가 5행에서 택시의 기존 활성 배정을 검출하고 종료 `1`을 반환했다. [반례 CSV](../output/sdlc/unity/counterexample-tlc.csv) · [오류 출력](../output/sdlc/unity/counterexample-verdict.txt)
- **작업자 편집** · Pleum Terra에 지정한 파일 두 개의 쓰기 권한을 작업별로 부여했다. 작업자가 운행 검사 CLI를 작성하고 Unity 수요 검사의 `-taxiEvidenceImage` 옵션을 구현했다. 지휘자는 diff 확인과 실제 실행을 담당했다. [검사기 작업 보고](../output/sdlc/unity/terra-worker.txt) · [Unity 편집 작업 보고](../output/sdlc/unity/terra-capture-worker.txt)
- **재실행과 실제 증거** · 이미지 옵션을 적용해 수요 씬을 재실행하고 종료 `0`을 확인했다. 요청 8건, 배정 4건, 승차 2건, 하차 1건을 기록했다. 동시에 배정된 택시는 최대 3대였고 미배정 대기 호출은 최대 5건이었다. 기본 검사가 첫 지점 간 하차에서 캡처를 종료해 그때 7건이 진행 중이었다. 같은 실행에서 나온 1400×1020 도시 카메라 그림을 확인했다. [실행 로그](../output/sdlc/unity/demand-evidence.log) · [운행 CSV](../output/sdlc/unity/taxi-events-evidence.csv) · [검사 결과](../output/sdlc/unity/evidence-verdict.txt) · [도시 화면](../output/sdlc/unity/demand-camera.png)
- **정형 모델 대조** · `Taxi 03`은 호출 2에서 C3→C1을 운행했다. 하차 뒤 같은 시뮬레이션 시각인 622.515분에 호출 4가 배정됐다. 기록의 행 순서상 하차가 먼저였다. `boarding`은 별도 CSV 이벤트가 없어 상태 모델에서만 확인된다. 실제 캡처에서 호출 2의 `picked_up`을 제거하면 검사기가 하차 순서 오류를 내는 것도 확인했다. [관측 상태 그래프](../output/sdlc/unity/runtime-trace.svg) · [TLA+ 정상 그래프](../formal/dispatch/graphs/normal.svg) · [승차 누락 진단](../output/sdlc/unity/skip-pickup-verdict.txt)
- **독립 검수** · 별도 Pleum `gpt-6.1-terra` 세션이 CSV, 검사기 및 Unity 캡처 코드를 읽고 `PASS`를 반환했다. Unity 실행과 그래프·화면 확인은 지휘자가 수행했다. [검수 보고](../output/sdlc/unity/terra-loop-2-review.txt)
- **사용자 확인 대기** · 도시 화면의 3×3 배치와 관측 그래프에서 `Taxi 03`이 하차 뒤 다음 호출을 받는 순서를 확인받는다. 승인 후 루프 3에서 모듈 2를 실행한다.

## 루프 3 · 모듈 2 시공간 데이터 (2026-11-26)

- **착수 조건** · 사용자가 과제 요구사항 재확인 후 진행하라고 했다. Notion 원문에서 모듈 1 최소 구성과 모듈 2 필수 내용을 다시 읽었다. 모듈 1의 고정 씬이 최소 배치 구성을 충족하고 수요 씬이 실제 호출·배정·승하차를 재현해 다음 루프에 착수했다. [과제 명세](https://nimble-ceder-40b.notion.site/28_DT_-c2b17efd202c8264a17e0121e23f412d)
- **요구사항·설계** · 기본 직사각 격자 API를 유지하고 H3와 공휴일 날짜 목록을 추가한다. 시간별 GPS 외부 자료 결합과 5분 TLC 예측 입력을 두 경로에서 각각 검증한다. 정형 모델은 발행한 시차가 직전 완료 구간의 건수와 일치하는지 검사한다.
- **구현 전 확인** · 기본 명령은 432행을 재현했고 저장된 예제와 해시가 같았다. H3 옵션을 붙인 명령은 미지원 옵션으로 종료 `2`를 반환했다. [구현 전 오류](../output/sdlc/preprocessing/h3-before-verdict.txt)
- **구현 후 첫 실행** · Pleum Terra가 만든 H3 CLI는 `LatLngPoly`에 점 네 개를 별도 인자로 전달해 종료 `1`을 반환했다. 설치 API의 서명은 `(outer, *holes)`이고 외곽 고리 하나로 전달하면 테스트 경계에서 기대한 셀 155개를 반환했다. 작업자에게 인자 수정과 반례 그래프 전이 문구 정정을 맡겼다. [첫 H3 실행](../output/sdlc/preprocessing/h3-first-run.txt)
- **원본 자료 확인** · NOAA와 NYC 번들 원천 자료에서 가공 CSV 3종을 재생성해 기존 파일과 일치함을 확인했다. 실제 NYC TLC로 집계한 제공 5분 테이블의 9개 지역, 80,352행, 시차 3개 및 이동평균을 확인했다. 원천 전체 Parquet는 로컬에 없어, 별도 소형 가상 Parquet로 실제 집계 CLI를 실행해 시간 경계와 기상 결측을 검사했다. [외부 자료 변환](../output/sdlc/preprocessing/external-verdict.txt) · [제공 5분 테이블](../output/sdlc/preprocessing/tlc-observed-verdict.txt) · [가상 Parquet 실행](../output/sdlc/preprocessing/tlc-fixture-verdict.txt)
- **수정 후 실제 실행** · H3 4.5.1에서 올바른 외곽 좌표 목록으로 재실행했다. 직사각형 432행과 매핑 CSV가 기존 출력과 바이트 단위로 같았다. H3는 155개 셀 × 48시간으로 7,440행을 만들었다. 검증 쪽에서 처음 적은 도착 셀 ID가 독립 H3 호출의 결과와 다름을 확인하고, 각 원본 좌표를 라이브러리에 직접 전달해 전체 출발·도착 매핑을 검산했다. [실행 명령](../module2_preprocessing/GPS_FEATURES.md) · [H3 결과](../output/sdlc/preprocessing/gps_h3_features.csv) · [매핑 CSV](../output/sdlc/preprocessing/gps_h3_mapped_calls.csv) · [검증 출력](../output/sdlc/preprocessing/h3-integration-verdict.txt)
- **시간 경계와 외부 조인** · 이후 시각에 북쪽 경계에 걸친 예제 호출을 추가했다. 이전 4,185행과 셀 목록이 그대로였고, 범위 안 출발만 집계됐다. 같은 셀의 첫 시차는 빈 칸, 이전 완료 시간에 호출이 없을 때는 `0`이었다. 공휴일 `1`·`0`·결측, 셀별 교통 자료의 우선 적용과 빈 셀 값 유지도 확인했다. [미래 호출 예제](../output/sdlc/preprocessing/gps-future-boundary.csv) · [셀별 교통 예제](../output/sdlc/preprocessing/traffic-cell-override.csv)
- **정형 검사** · 셀 하나, 연속 세 시간, 시간당 호출 0·1의 범위에서 TLC가 고유 상태 43개를 확인했다. 현재 시간 건수를 쓰는 변형은 `LagIsPreviousHour`를 위배했다. 두 단계 반례는 관측 0을 준비하고 이를 첫 시간의 시차로 발행하는 경우다. 처음 반례의 전이 문구가 이전 이력을 읽는 것으로 표시돼 수정하고 두 그래프를 재생성했다. [정상 그래프](../formal/preprocessing/graphs/normal.svg) · [반례 그래프](../formal/preprocessing/graphs/counterexample.svg) · [재현 명령과 코드 대응](../formal/preprocessing/README.md)
- **독립 검수** · Pleum `gpt-6.1-terra`가 H3 CLI, 실행 안내, TLA+ 모델과 핵심 증거를 읽기 전용으로 검수해 `PASS`를 반환했다. 구현 작업자 두 세션의 파일 변경과 수정 작업은 지휘자가 확인했다. [H3 구현 보고](../output/sdlc/preprocessing/terra-h3-worker.txt) · [수정 보고](../output/sdlc/preprocessing/terra-fix-worker.txt) · [검수 보고](../output/sdlc/preprocessing/terra-loop-3-review.txt)
- **사용자 확인 대기** · H3 매핑 샘플과 시간 시차의 정상·반례 그래프를 인계한다. 승인 후 모듈 3에서 NYC TLC의 5분 테이블을 사용해 향후 여섯 구간을 예측한다.

## 루프 4 · 모듈 3 수요 예측 (2026-11-26)

- **착수 조건** · 사용자의 다음 단계 진행 지시를 받았다.
- **요구사항·설계** · 마지막 5분 관측 구간이 끝나면 앞으로 30분을 5분 단위로 예측한다. 예측 발행 시각을 완료 구간 끝으로 잡아 모듈 4의 공급 스냅샷과 맞춘다. 마지막 관측값·지난주 같은 시각을 기준선으로 두고, 학습 기간에 적합한 트리 모델 두 설정의 검증 MAE를 비교한다. 테스트 결과는 선택에 쓰지 않는다. [실행 계획](superpowers/plans/2026-11-26-taxi-digital-twin-sdlc.md)
- **구현과 실행** · 구현 전 CLI가 파일 부재로 종료 `2`를 반환했다. Pleum Terra 두 세션이 예측 CLI와 TLA+ 모델을 각각 구현했다. Python 3.13.7 및 scikit-learn 1.7.2에서 제공 TLC 5분 표를 입력해 전체 CLI를 실행했다. 이 표는 2025년 1월 뉴욕 실제 호출 기록을 우리 택시 구역 9개로 집계한 자료다. [기준선 오류](../output/sdlc/prediction/before-cli.txt) · [재현 명령](../module3_prediction/README.md) · [실행 로그](../output/sdlc/prediction/forecast-cli.txt)
- **분할 계약 검증** · 검증 구간 관측값만 바꿔 학습 전체가 그대로였고, 시험 구간 변경 후에도 학습·검증 표가 그대로였다. 두 경계 앞 25분부터 5분 전까지의 발행 시점은 제외됐고, 경계 30분 전과 경계 시각에는 각 지역에서 여섯 구간이 생성됐다. 시험 출력 77,490행에서 12,915개 지역·발행 시각 조합 각각의 6개 대상 시간과 열 계약을 확인했다. [계약 검증](../output/sdlc/prediction/contract-verdict.txt) · [모듈 4 인계 CSV](../output/sdlc/prediction/predictions.csv)

| 모델 | 검증 MAE | 시험 MAE | 시험 RMSE |
| --- | ---: | ---: | ---: |
| 직전 관측값 반복 | 5.6002 | 5.2969 | 7.3960 |
| 지난주 같은 시각 | 5.7843 | 5.8553 | 8.4489 |
| Poisson HGB 15잎 | 4.6428 | 4.3079 | 6.0100 |
| Poisson HGB 31잎 | 4.5525 | 4.2487 | 5.9149 |

- **모델 선택과 평가** · 검증 MAE가 가장 낮은 31잎 설정을 선택했다. 별도 배열 계산으로 기준선 지표를 검산했고, 실제값과 선택 예측으로 시험 지표를 다시 계산했다. 이번 시험에서 직전 관측값 대비 MAE가 19.79% 줄었다. 지역 9개, 시간대 24개, 예측 길이 6개 평가표와 A1의 첫 시험일 비교 그래프를 확인했다. [기준선 검산](../output/sdlc/prediction/independent-baselines.csv) · [평가표](../output/sdlc/prediction/metrics.csv) · [실제값 비교](../output/sdlc/prediction/actual_vs_predicted.png)
- **정형 검사** · 기본 TLC 모델의 고유 상태 43개에서 분할·완전성 규칙을 통과했다. 분할 검사 제거 변형은 구간 2의 학습 발행에서 대상 2–7을 승인했다. 마지막 대상이 검증 구간 7에 속해 `AcceptedSameFold`를 위배한 두 단계 반례다. 두 그래프의 렌더를 확인했다. [정상 그래프](../formal/prediction/graphs/normal.svg) · [반례 그래프](../formal/prediction/graphs/counterexample.svg) · [재현 명령](../formal/prediction/README.md)
- **독립 검수** · 별도 Pleum `gpt-6.1-terra`가 소스, 실행 안내, TLA+ 모델과 검증 출력을 읽고 `PASS`를 반환했다. 실제 실행 및 화면 확인은 지휘자가 맡았다. [검수 보고](../output/sdlc/prediction/terra-loop-4-review.txt)
- **사용자 확인 대기** · 시험 평가표, 예측 그래프 및 시각 경계의 반례를 인계한다. 승인 후 모듈 4에서 같은 지역·발행 시각의 여섯 예측을 해당 시각의 빈 택시 스냅샷과 결합한다.

## 루프 5 · 모듈 4 공급 부족과 인센티브 (2026-11-26)

- **착수 조건** · 사용자의 다음 루프 진행 지시를 받았다.
- **요구사항·설계** · 같은 지역·발행 시각의 여섯 예측을 합산해 해당 시각의 빈 택시 수를 뺀 양의 부족분을 구한다. 부족 1건당 0.1을 더하고 배수는 1.5로 제한한다. 지역·시각이나 예측 구간이 맞지 않는 입력은 결과 작성 전에 거부한다. 공급은 설명을 위한 스냅샷 시나리오로 제공한다.
- **구현 전 확인** · 정책 CLI가 파일 부재로 종료 `2`를 반환했다. Pleum Terra 두 세션이 정책 CLI와 정형 모델을 파일별로 맡아 구현했다. [기준선 실행](../output/sdlc/policy/before-cli.txt) · [CLI 구현 보고](../output/sdlc/policy/terra-policy-worker.txt) · [정형 모델 구현 보고](../output/sdlc/policy/terra-formal-worker.txt)
- **정형 검사** · 기본 TLC 모델은 고유 상태 15개에서 모든 규칙을 통과했다. 공급 시각 검사를 빼면 이전 스냅샷으로 1.4배가 발행돼 `PublishedReady`를 위배했다. 상한을 빼면 부족분 8에서 1.8배가 발행돼 `MultiplierBounded`를 위배했다. 두 반례는 각각 두 단계였고 정상·반례 그래프를 렌더해 확인했다. [정상](../formal/policy/graphs/normal.svg) · [공급 시각 반례](../formal/policy/graphs/stale-supply.svg) · [상한 반례](../formal/policy/graphs/uncapped.svg) · [재현 안내](../formal/policy/README.md)
- **실제 실행** · 정책 코드의 십진수 산술을 단순화한 뒤 모듈 3의 전체 예측 CSV와 예시 공급 3행을 연결했다. 아래 결과는 손계산 규칙으로 독립 검산했다. [실행 명령](../module4_dispatch/README.md) · [예시 공급](../module4_dispatch/sample_supply.csv) · [결과 CSV](../output/sdlc/policy/incentives.csv)

| 지역·시각 (뉴욕 현지) | 30분 예측 | 예시 빈 택시 | 부족분 | 인센티브 배수 |
| --- | ---: | ---: | ---: | ---: |
| A1 · 1월 27일 00:00 | 15.2601 | 16 | 0 | 1.0000 |
| C1 · 1월 27일 00:00 | 118.0191 | 3 | 115.0191 | 1.5000 |
| A1 · 1월 27일 00:05 | 12.6186 | 10 | 2.6186 | 1.2619 |

- **입력 계약 검증** · 예측 6건·빈 차 2대에서 부족 4건과 1.4배를 확인했다. 상한을 1.25로 바꾼 실행에서 1.25배가 나왔다. 이전 시각이나 다른 지역, 누락·중복된 예측 구간, 대상 시각 불일치, 유한하지 않은 예측, 중복 공급은 종료 `2`로 거부했다. 모든 실패 사례에서 미리 둔 출력이 그대로였다. [검증 출력](../output/sdlc/policy/contract-verdict.txt) · [손계산 CSV](../output/sdlc/policy/hand-incentives.csv)
- **독립 검수** · 별도 Pleum `gpt-6.1-terra`가 정책 소스, 실행 안내, 정형 명세와 검증 출력을 읽고 `PASS`를 반환했다. 실제 실행 및 그래프 확인은 지휘자가 맡았다. [검수 보고](../output/sdlc/policy/terra-loop-5-review.txt)
- **사용자 확인 대기** · 예시 공급 3건의 계산 결과와 두 반례를 인계한다. 사용자 확인을 받은 뒤 통합 보고서, 제출용 실행 안내, 노트북과 발표 자료를 정리한다.

### 루프 5 확장 · Unity 정책 적용 전후 실험

- **요구사항** · 사용자가 모듈 2 입력 처리, 모듈 3 추론, 모듈 4 인센티브, Unity의 빈 차 재배치까지 이어지는 실험을 루프 5에 추가했다. [SDLC 실행 계획](superpowers/plans/2026-11-26-loop5-unity-policy.md)
- **설계** · NYC 현지 2025-01-27에 대응하는 평일 합성 운행을 시드 1907, 샘플 비율 0.002와 세 대로 고정했다. 07:00부터 22:00까지 요청을 발생시키고 22:30에 두 운행을 함께 비교한다. 매 5분의 결정은 현재 시각까지 완료된 호출 구간으로 예측하고, 같은 시각의 유휴 공급으로 인센티브를 계산한다. Unity는 FIFO 배차 뒤 대기열이 비어 있으면 출발지 잉여와 도착지 부족을 확인해 틱당 최대 한 대를 보낸다. 도착지 부족 기준은 인바운드를 뺀 0.15건으로 정했다. 재배치 중 택시는 도착한 뒤 배차 대상으로 돌아온다.
- **구현** · Pleum `gpt-6.1-terra`가 Python 전처리·추론 서비스, Unity 배치 실험, 비교기와 TLA+ 모델을 파일 범위별로 구현했다. 기존 오프라인 예측과 온라인 추론이 특성 생성 함수를 공유한다. 통합 모델은 1월 27일 이전의 NYC 관측만 0.002 비율로 이항 샘플링하고 시간순 학습·검증으로 `hgb_poisson_15`를 선택했다. 축소 표본의 검증 MAE는 0.076905건이다. [모델 선택](../output/sdlc/loop5-unity/selection.json) · [실행 안내](../module1_simulation/README.md#루프-5-정책-적용-비교)
- **서비스 검증** · 구현 전에는 서비스 진입점 부재를 확인했다. 구현 후 1월 27일 이후 과거 파일의 호출 수를 전부 100만씩 올려도 최초 틱의 예측 54행이 동일했다. 5분 경계에 어긋난 시각, 중복 지점, 음수 요청은 HTTP 400으로 거절했다. 기존 모듈 3 전체 데이터 백테스트를 다시 실행해 선택 모델과 시험 MAE 4.248748, RMSE 5.914875를 재현했고 예측 CSV의 SHA-256이 기존 결과와 일치했다. [서비스 검증 출력](../output/sdlc/loop5-unity/service-validation.txt) · [기존 백테스트 재실행](../output/sdlc/loop5-forecast-regression/metrics.csv)
- **Unity 실행** · 최초 컴파일에서 기존 카메라 캡처 함수의 접근 오류 `CS0122`를 재현했다. Pleum 작업자가 메서드 접근 범위를 조정한 뒤 Unity 6000.3.27f1의 `TaxiPolicySmoke.Run`으로 두 실행이 종료 `0`을 반환했다. 같은 파일 형식·호출 목록·관측 종료 시각에서 모드별 의사결정 180회와 9,720개 예측을 기록했다. 수요 예측 CSV는 두 모드에서 바이트 단위로 일치했다. 관측이 같은 동안 공급·운행 상태에 따라 정책 결과가 달라지는 구조다. [최초 오류](../output/sdlc/loop5-unity/first-build-failure.log) · [기준 실행](../output/sdlc/loop5-unity/baseline/unity.log) · [정책 실행](../output/sdlc/loop5-unity/policy/unity.log)
- **정형 검사** · 정상 TLC는 고유 상태 241개를 탐색해 타입, 완료 구간 사용, 같은 틱 사용, 유휴 택시 이동, 대기열·모드 가드와 교착 검사를 통과했다. 미래 관측 허용은 `ForecastUsesCompleted`를 두 전이에서, 이전 틱 허용과 사용 중 택시 허용은 각각 `IncentiveUsesCurrentTick`, `RelocationRequiresIdle`을 세 전이에서 위배했다. pstack statechart의 정상·반례 SVG를 렌더링해 노드와 반례 경로를 확인했다. Windows 임시 출력 정리 중 `EPERM`이 난 이전 틱 설정은 단독 재실행해 예상 반례를 얻었다. [정상](../formal/live_policy/graphs/normal.svg) · [미래 관측](../formal/live_policy/graphs/future-input.svg) · [이전 틱](../formal/live_policy/graphs/stale-tick.svg) · [사용 중 택시](../formal/live_policy/graphs/busy-taxi.svg)
- **비교기 검증** · 최초 실제 파일 대조에서 이벤트의 추가 열과 예측 열 순서가 비교기 계약과 달랐다. Pleum 작업자가 생산 파일의 스키마를 따르고 호출 예약 시각과 실제 생성 프레임의 차이를 허용하도록 고쳤다. 재실행은 동일 요청 집합, 완료 버킷 관측, 여섯 대상 시각, 정책 산술, 대기 호출 우선과 중복 운행 금지를 확인하고 종료 `0`을 반환했다. 별도로 예측 첫 행의 대상 시각을 5분 밀면 거부했다. [비교 CSV](../output/sdlc/loop5-unity/comparison.csv) · [호출별 CSV](../output/sdlc/loop5-unity/paired_calls.csv) · [비교 그래프](../output/sdlc/loop5-unity/comparison.png) · [음성 사례](../output/sdlc/loop5-unity/comparison-negative.txt)

| 22:30까지 관측한 지표 | 정책 OFF | 정책 ON | ON−OFF |
| --- | ---: | ---: | ---: |
| 호출 | 24 | 24 | 0 |
| 탑승 | 5 | 5 | 0 |
| 미탑승 | 19 | 19 | 0 |
| 하차 완료 | 3 | 2 | −1 |
| 호출→탑승 대기 중앙값, 시뮬레이션 분 | 453.178 | 505.011 | +51.833 |
| 호출→탑승 대기 90백분위수, 시뮬레이션 분 | 539.550 | 646.482 | +106.933 |
| 공차 이동거리, Unity 단위 | 2,920.760 | 3,161.492 | +240.732 |
| 빈 차 재배치 도착 | 0 | 1 | +1 |

- **실험 해석** · 두 운행에서 같은 호출 다섯 건이 탑승했다. 첫 07:05 예측에서 C1은 다음 30분 0.153건, 유휴 택시 0대, 배수 1.01531이었다. 정책 실행은 Taxi 01을 A1에서 C1으로 보내 12:23경 도착시켰다. 이 재배치에는 예측창보다 긴 318.334 시뮬레이션 분이 걸렸다. 기본 운행은 이 택시를 호출 3에 배정했고, 정책 운행에서는 Taxi 03이 호출 3을 맡아 호출부터 승차까지 105.833분 더 걸렸다. 합성 시나리오 한 건의 결과이며 미탑승 19건은 대기시간 통계에서 제외했다. 최대 30분 예측을 재배치에 적용하더라도 이동 소요와 배차 가능 시간이 성능에 영향을 준다는 점을 이 실행에서 관찰했다. 실제 Unity 렌더에서 이동 중 장면을 확인했고, 정책 이동의 출발·도착은 CSV에서 확인했다. [이동 이벤트](../output/sdlc/loop5-unity/policy/reposition.csv) · [Unity 캡처](../output/sdlc/loop5-unity/policy-in-motion.png)
- **독립 검수** · 별도 Pleum `gpt-6.1-terra`가 Unity·Python 실시간 계약과 비교기, 정형 모델, 집계표와 재배치 CSV를 읽고 `PASS`를 반환했다. 양쪽 Unity 원본 로그와 모델 검사 출력의 실행·확인은 지휘자가 맡았다. [Pleum 검수 보고](../output/sdlc/loop5-unity/terra-review.txt)
- **기존 씬 회귀와 사용자 확인** · 정책 서비스 없이 기존 `TaxiDemandSmoke.Run`을 다시 실행해 C3→C1 승차·하차와 종료 `0`을 확인했다. Unity 프로세스를 닫고 에디터 잠금을 해제했으며 로컬 정책 서비스도 종료했다. 사용자가 두 운행의 비교표와 반례를 확인하는 지점에서 루프 5를 마친다. [기존 실행 확인](../output/sdlc/loop5-unity/regular-demand-regression.log)

## 과제 요구사항 독립 검수 · Pleum Sol (2026-11-26)

- **범위** · 사용자가 승인한 루프 5까지의 로컬 작업본을 과제 원문 §2 최종 결과물, §5 기능 요구 사항, §6 결과 예시와 대조했다. Pleum `gpt-6.2-sol`의 읽기 전용 세션 두 개가 요구사항과 재현·측정 근거를 검토했다. 구현 파일과 제출물에는 변경을 가하지 않았다. [과제 원문](https://nimble-ceder-40b.notion.site/28_DT_-c2b17efd202c8264a17e0121e23f412d) · [기능 검수 원문](../output/sdlc/assignment-audit/sol-spec.txt) · [재현·측정 검수 원문](../output/sdlc/assignment-audit/sol-execution.txt)

| 요구 사항 | 판정 | 검증 근거 |
| --- | --- | --- |
| 모듈 1 Digital Twin | 충족 | 고정 `TaxiCity`에 3×3, 승객 5명, 택시 3대, Sedan·SUV·Van·Pickup 각 5대, 자율주행 차량 1대, `Obstacles` 자식 2개를 확인했다. `TaxiDemandCity`는 승객을 실행 중 생성하고, 배차·승하차와 선택 정책의 적용을 기록한다. |
| 모듈 2 시공간 전처리 | 필수 기능 구현 확인 | H3와 공휴일, 기상·교통 속도·행사 결합과 결측 처리, 완료 구간 시차와 이동평균을 확인했다. H3 예제를 재실행해 7,440행이 기존 결과와 바이트 단위로 일치했다. 모델은 별도의 NYC TLC 9개 지점·5분 경로를 사용하며 H3·교통·행사 조인이나 모듈 2의 전체 파생 변수를 사용하지 않는다. |
| 모듈 3 시계열 예측 | 기능 충족, 통합 분석 필요 | 순차 분할, 5분 타깃 6개, 기준선 두 개·Poisson HGB 설정 두 개와 검증 MAE 기반 선택을 확인했다. 시험 MAE 4.248748, RMSE 5.914875이며 9지점·24시간대·6예측 길이별 평가와 실제값 비교 그림이 있다. 시간·지점 특성을 쓰는 시계열 예측기를 과제에서 허용하며 딥러닝과 MAPE 등은 각각 권장과 예시에 해당한다. |
| 모듈 4 수급 점수·인센티브 | 필수 기능 충족 | 같은 시각의 6개 예측과 빈 택시 수를 비교하고 부족 점수와 상한이 있는 인센티브를 계산한다. CLI 재실행에서 공급 충분 1.0배, 중간 약 1.261855배, 상한 1.5배를 확인했다. |
| 모듈 4 선택 Unity 실험 | 정책 적용과 비교 확인 | 원본 기록과 집계표를 독립 대조했다. 동일 호출 24건, 동일 예측 9,720행씩과 동일 관측 종료 시각에서 ON 재배치 1건과 OFF 0건을 확인했다. 지점·시각별 유휴·이동 중 공급 스냅샷 1,620행 중 78행에서 두 모드의 값이 달랐다. 공급 분포나 수급 개선 효과를 요약한 별도 시각화는 없고, 두 모드 모두 미탑승 19건이며 이번 실행의 대기와 공차 이동은 증가했다. |
| 통합 보고서와 노트북 | 필수 산출물 누락 | 루트 `REPORT.md`와 제출용 분석·모델링 노트북을 찾지 못했다. 보고서에 시공간 EDA와 시각화, 모델 선택·시간대/지역별 성능 해석, 정책 설계와 실제 효과를 묶어야 한다. |
| 저장소 구조와 루트 README | 부분 충족 | 코드는 `module1_simulation/`과 `module2_preprocessing/`에 있다. 명세의 `data/`, `module1_simulation/`, `module2_preprocessing/`, `notebooks/`가 없고 루트 README는 모듈 3·4와 ON/OFF 재현 경로, 데이터 출처·기간·특성을 한 흐름으로 안내하지 않는다. |

- **재현성 보완 사항** · Python 서비스가 실험 날짜·시드·샘플률을 받아 `selection.json`에 기록하지만 비교기는 그 값을 Unity 실행 기록이나 사용한 모델 입력과 연결해 검사하지 않는다. 이번 검증은 문서의 기본값으로 만들어진 기록을 대상으로 했다. NYC TLC 기반 합성 수요로 진행한 단일 Unity 실험과 실측 TLC 백테스트를 별도로 해석한다. 깨끗한 클론의 종단 재현과 현재 작업본의 GitHub 제출 상태는 확인 대상에서 제외했다. [기록 재대조](../output/sdlc/assignment-audit/evidence-check.txt) · [예측 시각화](../output/sdlc/prediction/actual_vs_predicted.png)

## 루프 6 · GPU Transformer와 Unity 정책 프리셋

- **데이터** · 공식 2024-11~2025-01 TLC 운행 기록에서 내부 OD 837,124건을 집계해 235,872행을 얻었다. 1월 80,352행은 기존 표와 모든 키가 같고 count 합계는 288,486이다. DST 전환일인 11월 3일은 제외했다. [집계 기록](../output/sdlc/gpu-transformer/counts.json)
- **학습과 평가** · RTX 5060 Ti, PyTorch 2.10.0+cu128에서 실제 CUDA 연산과 학습을 수행했다. epoch 9에서 조기 종료하고 epoch 5를 선택했으며 고정 예측은 9,720행이다. 테스트의 지점별 30분 총건수 MAE는 Transformer 4.425702, HGB 5.320532, zero 24.899264다. 최초 총건수 MAE 계산을 교정한 뒤 학습을 다시 실행했다. [지표](../output/sdlc/gpu-transformer/model-final/metrics.json) · [모델 출력](../output/sdlc/gpu-transformer/model-final/)
- **고정 입력** · 1월 27일 실제 운행 가능 기록 7,464건에서 비율 0.002와 시드 1907로 21건을 표본화했다. 각 운행은 승객 한 명으로 가정한다.
- **Unity와 독립 대조** · Unity 배치 6회가 완료됐다. 비교기에 `--expected-forecasts`와 `--expected-calls`를 전달하고 각 실행의 예측 9,720행을 원본의 키와 값에 독립 대조했다. 최초 Unity 컴파일의 CS1061을 수정하고 재컴파일했다. [실험 결과](../output/sdlc/gpu-transformer/sweep-final/sweep.csv) · [실행 안내](GPU_TRANSFORMER_EXPERIMENT.md)

| 설정 | 미승차 | 평균 대기 | 빈 차 이동 | 재배치 |
| --- | ---: | ---: | ---: | ---: |
| OFF / 1 / 2 각각 | 17 | 425.722857 | 2543.328035 | 0 |
| 3 | 19 | 496.659381 | 3720.631670 | 3 |

- **측정 해석** · 미승차 호출은 22:30까지의 대기를 포함한다. 탑승 사건은 승차 시간이 포함된 승차 완료 시점이다. 택시 3대, 한 날짜와 한 시드의 결과로 일반적인 최적 정책을 단정하지 않는다.
- **화면 검증** · Opus 5.5 시안의 실제 우측 UI를 [dashboard.png](../output/sdlc/gpu-transformer/visual/dashboard.png)로 캡처해 지도와 지표를 확인했다. 425틱의 프리셋 1은 초기 선택 상태였다. 실제 창에서 프리셋 3, 2, OFF를 클릭했고 각각 655틱, 1145틱, 1300틱에 기록됐다. 180틱과 완료 UI를 확인한 뒤 레이아웃을 복원했다.
- **정형 검사와 TDD** · PresetSwitch 정상 모델은 280상태, 769단계, 6규칙을 통과했고 조기 변경 변형은 1스텝 반례를 냈다. ForecastWindow를 재검사해 43상태 정상 및 분할 경계 넘김 반례를 확인했다. TDD는 모듈 부재로 RED를 확인한 뒤 2개 테스트 GREEN을 확인했다. [PresetSwitch 정상 차트](../output/sdlc/gpu-transformer/formal/preset-normal/chart.mmd) · [조기 변경 반례](../output/sdlc/gpu-transformer/formal/preset-early-switch/report.md)
- **검수와 인계** · Sol과 Opus가 검수했다. 운영 모델은 Terra `gpt-6.1-terra`, Sol `gpt-6.2-sol`, Opus `claude-opus-5-5`이며 Pleum에서만 사용한다. [AGENTS.md](../AGENTS.md)에 기록했다. [루프 7 다도시 수요 계획](superpowers/plans/2026-11-26-loop7-multi-city-demand.md)은 계획 단계다. 사용자 확인을 기다린다.

## 루프 7 · Transformer 입력과 학습 검증

- **사용자 기준 조정** · 루프 6의 1일 정책 결과를 다음 루프의 전제로 삼고 이번에는 같은 NYC 홀드아웃의 모델 품질과 Unity CSV 소비까지만 평가했다. 최신 요청에 따라 데이터 확대와 특성 추가, Fable 설계 검토를 반영했다. 각 루프에서 자동 검증 증거와 사용자 판단을 구분하고, 기준이 바뀌면 해당 단계를 재검증한 뒤 다음 루프로 진행한다.
- **데이터와 범위 결정** · [NYC TLC 공식 자료](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)의 2024-07부터 2025-01까지 7개 파일로 554,688행을 만들고 내부 OD 1,854,388건을 집계했다. 기존 235,872행과 겹치는 부분은 정확히 일치했다. 파일별 이름, 길이와 URL은 [집계 기록](../output/sdlc/loop7/counts.json)에 있고 입력 및 체크포인트 해시는 [지표](../output/sdlc/loop7/experiment/metrics.json)와 [선택 기록](../output/sdlc/loop7/experiment/selection.json)에 있다. Chicago의 15분 반올림 운행 시작 시각과 Porto UCI의 운행 시작 시각은 같은 5분 요청 자료가 아니므로 도시 간 직접 비교에서 제외했다. 발행 시점 가용성을 확인할 수 없는 날씨도 제외했다.
- **설계와 구현** · `claude-fable-5-2`의 실제 low reasoning 설계 검토는 전일·전주 lag와 mask, calendar·휴일, 가중치 0.5의 30분 합계 Poisson 손실을 권고했다. [Fable 설계 검토](../output/sdlc/loop7/fable-design.md)를 참고해 Terra `gpt-6.1-terra`가 구현했다. E0는 원래 기준, E1은 데이터만 확대한 설정, E2는 E1에 특성과 horizon decoder를 더한 설정, E3는 E2에 합계 손실을 더한 설정이다.
- **학습과 선택** · RTX 5060 Ti에서 시드 1907, 1908, 1909로 12회 학습했다. 각 epoch는 21,830개 표본과 171단계로 같은 최대 예산을 썼고 조기 종료 기준도 같았으나 실제 단계 수는 달랐다. 고정 시드가 비트 단위 결정성을 뜻하지는 않는다. 모델 결정에는 1월 17–21일 검증만 사용했다. 3개 시드의 30분 합계 MAE 평균은 E0 4.074699, E1 4.021698, E2 4.034836, E3 4.053992로 E1을 동결했다. [학습 로그](../output/sdlc/loop7/gpu-training.log) · [선택 기록](../output/sdlc/loop7/experiment/selection.json)
- **제한된 시험** · 1월 22–26일에는 E0와 동결된 E1만 평가했다. 3개 시드 앙상블의 30분 합계 MAE는 4.410562에서 4.372372로 약 0.87% 감소했고 5일 중 4일이 개선됐으나 1월 26일은 악화됐다. 5분 MAE는 1.561385에서 1.558077로 변했다. 단일 시드 결과는 엇갈렸으며 짧은 한 기간만으로 유의성이나 일반적 개선을 주장하지 않는다. 다른 후보의 시험 성능은 주장하지 않는다. [지표](../output/sdlc/loop7/experiment/metrics.json) · [예측 CSV](../output/sdlc/loop7/experiment/predictions.csv)
- **정형 검사와 코드 테스트** · 코드에 대응한 `t+h-288`과 `t+h-2016`을 모델링했다. 정상 검사에서 36개 상태와 65개 전이를 탐색하고 `NoFutureRead`를 포함한 불변식 6개가 통과했다. 의도적으로 미래 읽기를 허용한 변형은 두 단계 반례를 냈다. [정상 차트](../output/sdlc/loop7/formal/normal/chart.mmd) · [미래 읽기 반례](../output/sdlc/loop7/formal/future-leak/report.md). 코드 테스트 5개가 통과했으며 미래 값을 바꿔도 특성이 불변인 사례, lag 경계와 mask, 손실, 분할과 CSV를 검사했다. pandas의 2차원 인덱싱이 처음 실패해 수정했고 자정 경계도 확인했다. 물리적 lag 읽기 범위를 제한한 뒤 전체 61,915개 origin의 출력이 변경 전후 SHA로 동일함을 확인했다.
- **독립 검수** · Fable의 설계 의견에 이어 Sol `gpt-6.2-sol`과 Opus `claude-opus-5-5`가 코드를 검수했고 지적 사항을 대상으로 재확인했다. [Sol 재확인](../output/sdlc/loop7/sol-recheck.md) · [Opus 재확인](../output/sdlc/loop7/opus-recheck.md)
- **Unity 소비 확인** · 실제 Unity에서 정책 OFF 고정 실행 1회가 종료 `0`을 반환했다. 호출 21건, 180틱, 원본 9,720행의 키와 실수 값을 확인했고 값 차이는 `1e-12` 이하였다. 원본과 선택 기록의 SHA도 일치했다. 새 정책 효과는 시험하지 않았다. [Unity 검증](../output/sdlc/loop7/unity-smoke/verify.txt)
- **학습 재현 명령** · `python -m module3_prediction.train_transformer_loop7 --input output/sdlc/loop7/counts.csv --output-dir output/sdlc/loop7/repro --device cuda --epochs 12 --patience 3 --batch-size 128 --seeds 1907 1908 1909`
- **사용자 판단 대기** · 관측된 약 0.87% 개선을 이번 실험의 통과로 볼지, 후속 루프에 최소 개선폭이나 복수 기간 일관성 기준을 더 둘지 확인받는다. 사용자 답변은 아직 기록되지 않았다.

## 루프 8 · 과제 대조 검증

- **범위와 실행** · 원본 `docs/ASSIGNMENT_SOURCE.md` §1·§2·§5·§7을 대조했다. Windows PowerShell에서 pstack·Java와 unittest를 실행했다. 실제 결과와 판정은 [감사 문서](LOOP8_ASSIGNMENT_AUDIT.md)에 남겼다.
- **정형 검사와 코드 검증** · TLC 정상 설정 7개가 통과했고 결함 설정 13개는 각각 지정된 규칙 위반을 검출했다. 전체 20개 검사에 pstack statechart를 남겼다. [정형 결과](../output/sdlc/loop8/formal-results.json)
- **모듈과 씬** · M2 H3 CLI는 7,440행과 매핑 3건을 생성했다. unittest는 M2 4개와 M3 5개가 통과했다. 직렬화된 씬의 구성 개수와 기존 씬의 코스 맵 참조를 확인했다.
- **Unity 짝 비교** · Loop7 frozen CSV를 그대로 사용해 새 ON·OFF 실행을 비교했다. 동일 호출 21건, 각 180틱과 예측 9,720행을 확인했고 이벤트 parser와 비교기가 성공했다. ON 프리셋 3은 재배치 2회를 실행했다. 미승차는 17→19건, 평균 대기는 425.72→474.48분, 공차 이동은 897.74단위 증가했다. 정책 작동은 확인했지만 이 한 쌍에서 개선은 확인되지 않았다. [비교 CSV](../output/sdlc/loop8/unity-pair/comparison.csv)
- **독립 검토와 인계** · Pleum Fable `claude-fable-5-2`와 Astra `gpt-6.2-astra`의 독립 응답은 모두 HTTP 200이었다. 두 검토자는 Loop9에서 308분과 534분 재배치 및 짝 시나리오를 진단하고 REPORT, README, notebook을 현재 결과에 맞게 갱신하도록 권고했다. 사용자 승인 대기 중이다.

## 루프 9 · 재배치 ETA 제한과 다일 비교

- 계획과 구현 — Pleum Fable의 초기 설계 자문을 바탕으로 Sol이 동일 경로의 교통 방해 없는 예상 소요 시간이 30분 이하일 때 재배치를 허용하도록 구현했다. 실제 도착 소요 시간은 별도 지표로 기록했다. Unity 장면은 v16과 Unity 1초당 시뮬레이션 5분을 유지했다.
- 실행 검증 — 입력 생성 러너와 비교기를 각각 시험했다. 동일 서비스 플래그로 Unity 8개 실험군을 직접 배치 실행했다. 비교기는 지정한 날짜와 실행 기록을 대조하고 날짜가 다른 입력을 거부했다. 01/27 무제한 실험은 기존 이벤트·재배치·차량 기록을 바이트 단위로 재현했다. 반복 기준군 이벤트도 바이트가 일치했으며 재현성 산출물은 별도로 보관했다.
- [다일 비교](results/loop9_eta_comparison.csv) — 01/27 재현 비교와 01/28–29 신규 평가에서 제한 적용 시 재배치 시작은 모두 0건이었다. 날짜별 거절은 46·60·45건이었고 유한 거절 ETA의 최솟값은 모두 83.5분이었다. 각 날짜의 기준군과 제한군은 이벤트 바이트와 미픽업 건수 및 마감 기준 평균 대기 시간이 같았다. 01/27 무제한군의 [실제 도착](results/loop9_eta_diagnosis.csv)은 2건으로 각각 308.334분과 533.834분이었다.
- [형식 검증](../formal/reposition_eta/README.md) — 기존 상태차트 파이프라인을 재사용했다. TLC는 Normal 3,001개와 Boundary30 4개 고유 상태를 오류 없이 검사했다. ETA 30분 허용은 이번 범위에서 TLA 경계 사례로만 확인했다. 이 사례는 31분 후보를 제외하고 30분 후보를 시작했다. NoGate는 첫 전이에서 예산 불변식을 위반했다. 결론은 관측한 날짜와 모델 경계에 한정한다. 실제 교통에서 30분 내 도착은 보장하지 않는다.
- 재실행 — 로컬 CUDA 환경, Loop 7의 알려진 건수와 체크포인트, TLC 1월 원시 데이터가 필요하다. 저장소 루트에서 아직 존재하지 않는 출력 디렉터리를 지정해 `pwsh -File scripts/run_loop9_eta.ps1 -OutputRoot output/sdlc/loop9/replay`를 실행한다. [러너](../scripts/run_loop9_eta.ps1) · [실험 산출물](../output/sdlc/loop9/experiment) · [형식 검증 산출물](../output/sdlc/loop9/formal-verified)
- 인계 · 루프 9의 날짜별 결과와 재현 명령을 사용자 확인에 넘긴다.

- Pleum `claude-fable-5-2`는 사전 자문 및 [최종 조건부 통과](../output/sdlc/loop9/fable-review.md), `gpt-6.2-astra`는 [범위 한정 결론에 최종 근거 충분](../output/sdlc/loop9/astra-review.md), `gpt-6.2-sol`은 전체 코드와 초안 작성.
- [재대조](../output/sdlc/loop9/review-recheck.txt)에서 평균 대기 차이는 예정 `request_minute`와 스폰 프레임 `event_minute`의 차이로 확인. 1/27–29 후보 평가 틱 실측 범위는 각각 435–470, 425–465, 430–465분. 학습 forward 소스 118–124행에서 `cache.get`은 E2/E3만 사용하며 E1은 사용하지 않음. 새 평가 결과에 맞춘 튜닝 없음.
- 30분 캡 적용 시 3일 모두 출발 0건으로 OFF와 동률이며 실제 게이트 통과 출발·도착 사례는 0건. [TLC 경계 로그](../output/sdlc/loop9/formal-verified/Boundary30/tlc.out)는 유계 모델의 30분 허용과 31분 기각 근거이며 런타임 양성 사례는 아님. [원시 바이트 대조](../output/sdlc/loop9/repro-check.txt)에서 기존 재현 출력과 3일 입력 일치 확인.

## 루프 10 · Unity 주행시간 보정과 정책 비교

[실행 계획](superpowers/plans/2026-11-26-loop10-unity-time-calibration.md)은 사전 계획 검토 Fable(`claude-fable-5-2`)을 거쳤고, 구현은 `gpt-6.2-sol`이 맡았다. [독립 최종 Fable 검수](../output/sdlc/loop10/fable-review.md)는 보고 범위를 지키는 조건으로 통과시켰다. [최종 `gpt-6.2-astra` 검수](../output/sdlc/loop10/astra-review.md)도 제공 범위에서 차단급 구현 결함을 확인하지 않았다. 두 검수의 공통 결론은 Unity 통과와 거절이 서로 다른 시계율에서 관측됐으며 정책 비교는 이틀로 제한된다는 것이다.

### 입력 동결과 재현

승차일 1/1–19로 보정하고 1/20–26으로 확인했다. 1/27 레거시 대조와 1/30·31 정책 평가는 모두 별도 날짜다. 무교통 Unity 프로브 216개에서 얻은 OD 비율 72개로 `0.23251647577353432`분/Unity초를 고정했다. 날짜 검증 72쌍에서 절대 분 오차 중앙값은 317.025분에서 4.806분으로 줄었다. 이는 중앙 경향 보정이며 개별 경로나 실제 교통의 정확도를 보증하지 않는다.

[입력·리뷰 재확인 기록](../output/sdlc/loop10/review-recheck.txt)에서 scale SHA-256 `3fdf219b017575f13b49bc9db4fd91620bdcefbdffb761096cab5236c5882f79`의 최종 쓰기 시각은 2026-11-26 12:44:43.951894 UTC로, 네 비교 명령의 기록 시각인 12:46:13.657465–12:49:13.790827 UTC보다 앞선다. 동결 forecast selection SHA-256 `dad05c5e17a545be104e006e47cc365733d2527193436a02bd09d22868e9eee7`과 E1 시드 1907·1908·1909의 해시도 같은 기록에 있다. E1의 학습 계보까지 독립 인증한 것은 아니다. 날짜 안에서 양쪽은 같은 호출·예측과 세션을 사용했다. 날짜별 호출은 24/23건, 예측은 각 9,720행이었다. 공통 설정은 시드 1907, 표본율 0.002, 속도 16, 스텝 1/30초였으며 비교는 OFF와 30분 상한을 둔 고정 P3였다.

| 재현 단계 | `scripts/run_loop10_scale.ps1` 실행에서 확인한 산출물 |
|---|---|
| `Probe` | Unity 무교통 경로 관측 216개 |
| `Inputs` | OD 보정 입력, 동결 시계율 및 날짜별 호출·예측 |
| `Unity` | 1/30·31 OFF/P3 실행 로그, 1/30 OFF 반복, 1/27 레거시 대조 |
| `Compare` | [날짜별 비교표](results/loop10_comparison.csv), [SHA-256 재확인](../output/sdlc/loop10/review-recheck.txt), [레거시 대조 기록](../output/sdlc/loop10/legacy-gate-check.txt) |

반복 입력 예측과 서비스 로그에서 디코딩한 예측을 대조할 때 부동소수점 직렬화로 약 `1e-16`의 차이가 발생했다. 비교기의 예측 원본 대조에 기존 `1e-12` 허용오차를 적용했고, 같은 종류의 서비스 로그 사이 SHA-256 비교는 유지했다. Unity 에디터를 다시 실행하지 않고 비교를 재실행해 통과했다. 1/30 OFF 원본과 반복의 `events.csv`, `ticks.csv`, `predictions.csv`, `fleet.csv`는 모두 바이트 단위로 일치했다. 반복 검증은 이 실행에 한정된다. 레거시 기본값 5분/Unity초는 변경하지 않았으며, 레거시 재생의 `events.csv`, `reposition.csv`, `fleet.csv`, `eta_candidates.csv`, `eta_settings.csv`도 모두 바이트 단위로 일치했다.

### Unity 게이트와 정책 결과

| 날짜와 시계율 | 후보 | 출발 및 30분 이내 도착 | ETA 30분 초과 거절 |
|---|---:|---:|---:|
| 1/30 보정값 | 57 | 57 | 0 |
| 1/31 보정값 | 48 | 48 | 0 |
| 1/27 레거시 기본값 5 | 46 | 0 | 46 |

1/30 Taxi 01의 A1→C1은 추정 ETA **12.905분**으로 허용됐고 실제 도착까지 **13.482분** 걸렸다. 보정 실행 양일에 무효 ETA, 30분 초과 도착, 마감 미도착은 없었다. 게이트는 출발 전 추정 ETA를 검사하며 도착 시각을 강제하지 않는다. **통과와 거절은 서로 다른 시계율과 날짜에서 관측됐다.** 보정값에서 상한은 한 번도 후보를 걸러내지 않았고 Unity 실측에는 30분 경계 사례가 없다. 따라서 보정값에서 거절을 실증했거나 상한이 정책 결과에 기여했다고 해석할 수 없다.

평가 기준은 22:30 마감 기준 미승차 최소화, 동률이면 전체 호출 평균 대기 최소화다. 미승차 호출은 마감까지의 대기를 포함한다.

| 날짜 | 완료 OFF/P3 | 미승차 OFF/P3 | 평균 대기 OFF → P3 | P3−OFF | 비유상 이동량 OFF → P3 | 결과 |
|---|---:|---:|---:|---:|---:|---|
| 1/30 | 24/24 | 0/0 | 15.194 → 13.281분 | −1.913분 | 12,192.27 → 42,099.73 (약 3.45배) | P3 승 |
| 1/31 | 23/23 | 0/0 | 13.662 → 15.825분 | +2.163분 | 10,713.85 → 38,037.16 (약 3.55배) | OFF 승 |

비유상 이동량은 픽업 접근과 재배치를 합산한 **상대적 시뮬레이터 장면 단위**이며 실제 NYC 주행거리가 아니다. 대기 효과는 날짜별로 반대였고 비유상 이동량은 양일 증가했다. **정책 이득은 확인되지 않았으며 이틀, 단일 시드, 0.2% 표본으로 성능을 일반화하거나 통계적 유의성을 주장할 수 없다.**

### 정형 검증과 사용자 인계

| [pstack 성공 산출물 및 상태도](../output/sdlc/loop10/formal-statechart/) | 결과 |
|---|---|
| `Normal.log` | TLA+/TLC 3,001상태에서 규칙 위반 없음 |
| `Boundary30.log` | TLC 4상태에서 30분 경계 규칙 확인 |
| `NoGate.log` | 게이트 제거 시 예상 반례 확인 |
| 상태도 | 같은 디렉터리에 기록된 정형 모델 산출물 |

정형 결과는 추상 모델의 증거이며 Unity 구현과의 대응을 증명하거나 실측 경계 사례를 대신하지 않는다. 사용자 인계 시에는 기존 미커밋 변경을 보존한 작업 트리에서 별도 작업 트리 없이 진행했음을 함께 전달한다. 커밋만으로 같은 작업 상태가 복원된다고 가정하지 말고, 재현할 때는 위 네 단계의 산출물과 동결 해시를 대조한다.

## 루프 11 · 도착 후 잔여 수요

- **설계** — 루프 10을 근거로 P3의 후보 순서는 유지하고, 출발 판단에 쓰인 수요가 도착 전에 소진될 수 있다는 가설을 검증했다. 계획대로 무교통 ETA 이후에 시작하는 완전한 5분 버킷만 보간 없이 합산하고 목적지 대기 차량과 유입 차량을 각각 한 번 뺐다. 프리셋별 임계값은 0.22 / 0.15 / 0.08이며 경계값도 수용한다. 검증은 비대화형 P3 고정, 임계값 0.08, 관측 컷오프 1350으로 진행했다. [재확인](../output/sdlc/loop11/review-recheck.txt)에서 양일 ETA cap 30과 진단 CSV를 확인했다. 이 모드에서 cap 설정이 진단과 필터 경로를 활성화한다.
- **분업** — Pleum `claude-fable-5-2`와 `gpt-6.2-astra`가 설계를 교환했고, `gemini-4-carbon`이 아이디어를 제안했으며, `gpt-6.2-sol`이 구현과 문서화를 맡았다. 새 `claude-fable-5-2` 세션의 [최종 읽기 전용 검수](../output/sdlc/loop11/fable-final-review.md)는 발췌 자료에서 차단 결함을 찾지 못했다. 직접 실행하거나 수정하지 않았으며, 보고 범위는 해당 opt-in 설정과 두 날짜의 사전등록 판정에 한정한다.
- **검증** — 서비스 테스트는 opt-in 응답 형식 누락으로 RED, 엄격한 bool 검사와 정확히 6개 버킷, OFF 응답 불변 확인으로 GREEN이었다. Editor는 산술 경계만 검사했다. 거절 후 다음 후보 진행과 틱당 최대 1회 출발은 런타임 이벤트와 TLC로 확인했다. TLC Normal/Boundary는 각각 24/82 상태에서 통과했고, 가드 제거 변이는 예상 단계에서 불변식을 위반했다. TLC는 추상 모델 검증이며 구현 전체의 증명은 아니다. [산출물 대조](../output/sdlc/loop11/artifact-check.txt)에서 두 날짜 × 세 arm을 새로 실행했고, OFF/P3의 기존 산출물 7종을 바이트 단위로 재현했다.

| 날짜 | 요청 | 미배차 OFF / 변형 | 평균 대기 OFF / 변형(분) | 공차 P3 / 변형(약) | 거절 평가 | 변형 출발 / 도착 | 일별 판정 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 2025-01-30 | 24 | 0 / 0 | 15.194 / 14.845 | 42,100 / 12,735 | 856 | 5 / 5 | pass |
| 2025-01-31 | 23 | 0 / 0 | 13.662 / 13.120 | 38,037 / 10,992 | 538 | 1 / 1 | pass |

[비교 CSV](results/loop11_comparison.csv)와 [지표 차이](../output/sdlc/loop11/metric-deltas.txt) 기준으로 양일 모두 변형 서비스가 OFF 이상(미배차 우선, 동률이면 평균 대기 비교)이고 변형 공차가 P3 미만이었다. `day_verdict`는 대조군 행에도 반복되는 날짜 단위 판정이며 각 arm의 독립 판정이 아니다. 856/538은 고유 경로 수가 아닌 후보 거절 평가 횟수다. 변형 동작은 OFF에 가까웠고 공차는 OFF 대비 약 4.5%/2.6% 늘었다. 1/30 평균 대기는 P3가 더 짧았다. 일별 요청 수가 적고 변형은 날짜당 한 번만 실행했으므로 대기 차이를 필터의 인과 효과로 해석하거나 다른 날짜·설정으로 일반화하지 않는다.

재현 절차는 [README](../README.md)를 따른다. 외부 공개는 하지 않았다.

## 루프 12 · 대표 인센티브 정책 3종

- **역할과 설계 동결** — 모든 역할은 Pleum 라우터를 거쳤다. Fable(`claude-fable-5-2`)과 Astra(`gpt-6.2-astra`)가 설계안을 교차 검토했고, Carbon(`gemini-4-carbon`)이 후보 아이디어를 제공했으며, Sol(`gpt-6.2-sol`)이 구현했다. OFF를 대조군으로 두고 P3/30, 잔여수요 필터를 켠 Loop11/30, 필터 없이 ETA 상한만 낮춘 P3/15를 비교했다. ETA15는 공차와 서비스 변화가 상한 하나에서 비롯되는지 분리해 보기 위해 이동비용 가드, 잔여수요 필터, 대체 차량 선택과 결합하지 않았다. 30분 예측창을 2로 나눈 15분을 결과 열람 전에 고정했으며 1월 통계나 2월 결과로 조정하지 않았다. [동결 계획](superpowers/plans/2026-11-26-loop12-incentive-profiles.md)
- **입력과 회귀** — 공식 TLC 2025년 2월 HVFHV의 2월 1~7일 호출은 날짜순으로 21, 17, 21, 23, 24, 26, 23건이며 군별 합계는 155건이다. 단일 시드 `1907`, 표본율 `.002`, 차량 3대 및 동결 E1 가중치를 사용했다. 연장 counts의 원본 접두 구간은 행·순서·값이 모두 일치했고, 1월 30·31일 예측 회귀는 두 날짜 모두 최대 절대차 `0.0`이었다. 날짜별 네 군에서 같은 입력 SHA-256과 틱별 요청 수를 확인했다. [동결 기록](../output/sdlc/loop12/freeze.json) · [입력 회귀 로그](../output/sdlc/loop12/freeze-check.log)
- **검증** — 변경 전 CLI가 `-Dates`를 지원하지 않는 실패를 먼저 확인한 뒤, 첫날 네 군의 실행 계약을 검증하고 7일 × 4군의 실제 Unity 실행 28건을 완료했다. 원시 지표를 독립 재계산하고 코호트 84행과 유효 ETA 상한 적용을 감사했다. Unity C#은 변경하지 않았고 전체 C# 소스의 SHA-256 일치를 별도로 확인했다. 기존 분기에는 변경이 없어 이전 통합 검증 전체를 다시 돌리지 않았다. 형식 모델은 정상 144상태를 통과했고, 상한을 제거한 `NoShortCap` 변이는 예상대로 한 단계에서 `ShortCapSafety`를 위반했다. 이 검사는 C# 구현과의 동등성 증명이 아니다. [산출물 검산](../output/sdlc/loop12/artifact-check.txt)
- **판정** — 22:30 기준으로 네 군 모두 미배차 0건이었다. 두 변형은 매일 P3/30 대비 공차를 줄였으나, OFF 대비 서비스가 나빠지지 않아야 한다는 일별 조건에서 Loop11/30은 5/7일, P3/15는 3/7일만 통과했다. 전체 호출을 합친 평균 대기도 각각 14.769분과 15.553분으로 OFF의 14.654분보다 길었다. Loop11/30은 P3/30 대비 공차를 64.16% 줄였지만 OFF 대비 공차는 10.19% 늘었고 평균 대기는 0.115분 늘었다. 7일 전부 통과와 전체 서비스의 엄격한 개선을 모두 요구하는 사전 게이트에 따라 누적 채택 권고는 `none`이다. [지표 차이](../output/sdlc/loop12/metric-deltas.txt) · [루프 11 비교 결과](results/loop11_comparison.csv)
- **독립 검토와 인계** — 새 Fable(`claude-fable-5-2`) 세션은 읽기 전용으로 패킷을 검토해 `none`을 지지했고 결론을 뒤집을 구체적 블로커는 없다고 판정했다. 결론은 지정된 7일과 단일 시드의 실행 조건에 한정한다. 이 기록은 기본 정책 변경을 뜻하지 않는다. 세 정책 구성은 [호출 안내](../formal/incentive_profiles/README.md)에 따라 각각 호출할 수 있다. [Fable 최종 독립 리뷰](../output/sdlc/loop12/fable-final-review.md)

## Loop 13

- **의도와 범위** — Unity `TaxiDemandCity`를 정책 플래그 없이 일반 Play로 실행할 때 서비스가 자동 연결되고, 상단 대시보드가 프리셋의 선택 상태와 적용 상태를 구분해 보여 주는지 확인했다.
- **SDLC 분업** — Fable(`claude-fable-5-2`)이 설계를 주도했고 Astra(`gpt-6.2-astra`)와 Carbon(`gemini-4-carbon`)이 기여했으며 Sol(`gpt-6.2-sol`)이 구현했다. Fable, Astra, Sol, Opus(`claude-opus-5-5`)가 독립 정적 리뷰를 했고 런타임 검증은 Codex가 수행했다.
- **구현과 수정** — 최초 컴파일에서 nullable ETA로 인한 `CS1503`이 나와 수정했다. 이어 일반 Play에서 `py` 인용 문제로 종료 코드 `2`가 발생해 이것도 수정했다.
- **정적 검증** — 네 모델의 독립 리뷰는 코드를 읽는 정적 검토였고, 실행 증거는 아래 항목으로 따로 남겼다.
- **실제 실행** — 수정 후 정책 플래그 없는 일반 Play가 시작됐다. 로딩 중에는 시각이 07:00에 유지됐고 HGB 소스를 확인했다. 07:05 P1, 07:10 P3 전환은 이전 에디터 실행에서 실제로 기록된 것이다. [policies.csv](../output/editor_play/20261126T145152145Z-daf1708862364b5d8bb7491e2b031977/policy/policies.csv)
- **화면 결함** — 이동·확대된 좌표에서 기존 그래프가 `EMPTY DIST` 상태의 `Avg observed wait` 영역으로 새어 나와 보였다. Terra(`gpt-6.1-terra`)가 로컬 행렬 회전을 수정했고, 실제 컴파일과 재생 뒤 사용자가 사라졌음을 확인했다. 에이전트의 시각 후속 확인은 Escape로 중단됐으므로 완료된 에이전트 확인으로 보지 않는다.
- **서비스와 정형 검사** — Python 서비스 재검증은 [PASS](../output/sdlc/loop13/service-retest.log)였다. TLA [Normal](../output/sdlc/loop13/final-Normal-1/report.md)은 195개 상태에서 규칙을 만족했다. 예상한 반례로 [Early](../output/sdlc/loop13/final-Early-1/report.md)는 `ConfirmBeforeApply`를, [Stale](../output/sdlc/loop13/final-Stale-1/report.md)은 `CurrentGenerationOnly`를 위반했다.
- **한계** — 전체 CLI 회귀, 도메인 재로드 없는 실행(no-domain-reload), 장애 매트릭스는 검증하지 않았다.

## 루프 14 · 배차 효과(Assignment Effects) 상단 밴드 — 최종 SDLC 검증 기록 (2026-11-27)

### 1. 의도

- 실행 중 재배치 정책이 실제로 무엇을 하는지 읽을 수 있도록, Game 화면 상단에 읽기 전용 밴드를 추가하고 같은 표본을 로그로 남긴다.
- 표시 지표는 세 가지다.
  - 부족 구역으로의 이동(MOVES TO SHORTAGE): 목적지별 누적 출발과 실제 도착.
  - 관측 평균 대기: 미픽업 호출의 경과 대기를 포함한다.
  - 차량 분포: 3x3 구역별 대기(Idle)와 운행·재배치 합계.
- 이 밴드는 **관측용 대시보드**다. 이 기록은 정책이 대기를 줄였다는 식의 인과 주장을 하지 않는다.
- 계획: [superpowers/plans/2026-11-27-loop14-assignment-effects.md](superpowers/plans/2026-11-27-loop14-assignment-effects.md)

### 2. 역할 (모든 모델은 Pleum Router 경유)

| 역할 | 모델 | 범위 |
|---|---|---|
| Fable | claude-fable-5-2 | AGENTS, SDLC 계획, 실제 Unity UI, 레이아웃 수정 2건, 본 기록 |
| Carbon | gemini-4-carbon | 증거 파일 4건을 통한 교차 토론 |
| Terra | gpt-6.1-terra | DTO·데이터 로그 배선, 검증기, TLA 명세·차트 |
| Sol | gpt-6.2-sol | 독립 리뷰 |
| Opus | claude-opus-5-5 | 독립 리뷰 |
| Codex | — | 테스트 실행 |

### 3. SDLC 단계와 구현 상태

| 단계 | 상태 |
|---|---|
| 계획 | 완료 (Fable) |
| 정형 모델 | 완료: TLC 정상 실행, 차트, 뮤테이션 4종 (Terra) |
| DTO·배선·로그 | 완료 (Terra). 07:00부터 시뮬레이션 5분 간격으로 스냅샷 생성 |
| 패널 UI | 완료 (Fable). 레이아웃 수정 2건 반영 |
| 실증 검증 | 실제 Unity 실행, 검증기 감사, 부정 테스트 완료. 미실행 항목은 7절 |
| 독립 리뷰 | 완료. Sol과 Opus 모두 지적 사항 해결로 결론 |

### 4. 실제 Unity 테스트 반복

환경은 Windows, Unity 6000.3.27f1, 플래그 없는 일반 Play다.

1. **초기 QHD 실행, 07:20 표본**
   - 출발 3, 도착 2, 이동 중 1.
   - 평균 대기 9.56024분(화면 표시 9.6).
   - 대기 2, 운행 0, 이동 1.
2. **P3→OFF 전환, 07:35(455분)**
   - 전환 이후 출발 누적은 5에서 늘지 않았다.
   - 도착은 455분의 2에서 07:50까지 5로 계속 집계되었다.
3. **정적 복사 실행의 최종 감사 (07:00~09:30)** — PASS
   - 스냅샷 31개, 구역 리플레이 31개.
   - 출발 5, 도착 5, 프리셋 변경 1회.
   - 로그: [final-audit.log](../output/sdlc/loop14/final-audit.log)
4. **최종 그리기 순서 빌드, 같은 일반 입력(P3)으로 QHD와 WXGA 확인**
   - 시작 시 대시 표시와 초기 데이터를 확인했다.
   - 수정 전에는 차량 이름표가 격자 위에 그려졌다.
   - 최종 WXGA 스크린샷에서 07:35 패널이 읽히고 이름표는 패널 뒤에 있다. 이 스크린샷은 단순 증거다.
   - 확인 후 원래 QHD로 복원했다.
5. **최종 라이브 실행 감사** — PASS
   - 표본 18개(505분까지), 출발 11, 도착 9, 프리셋 변경 0회.
   - 로그: [final-unity-arm.log](../output/sdlc/loop14/final-unity-arm.log)

재현 명령(저장소 루트에서):

```
py -3 scripts/verify_assignment_effects.py output/sdlc/loop14/observed-arm
```

기대 출력: `rc=0; PASS: ticks=31 end_minute=570 starts=5 arrivals=5 changed_presets=1 applied_presets=checked regional_replay_ticks=31 regional_boundary_skips=0`

### 5. 독립 리뷰: 지적, 수정, 후속

검증기는 스냅샷을 그대로 믿지 않고 이벤트·결정·재배치 표본을 읽어 대조한다. 리뷰 지적에 대한 수정은 실제 부정 테스트로 확인했다. 아래 네 건은 모두 `rc=1`이며 [final-audit.log](../output/sdlc/loop14/final-audit.log)에 있다.

| 부정 실행 | 검출 메시지 |
|---|---|
| `misplaced-idle-arm` (잘못 놓인 대기 차량) | `minute 420, A1: idle 0 != replay 1` |
| `bad-preset-arm` (틀린 프리셋) | `minute 425, A1: preset 2 != policy 3 at 425` |
| `started-off-arm` (OFF 중 출발) | `reposition started under OFF policy` |
| `ledger-target-arm` (틀린 목적지) | `minute 425: C1 started is 1, raw log permits 0..0` |

- 차량 누락은 이전 감사 로그 `audit-and-negatives.log`에서 검출되었다.
- **Sol**: 구역 리플레이와 프리셋 교차 확인 두 건 모두 해결, 차단 사항 없음. [sol-final-recheck.md](../output/sdlc/loop14/sol-final-recheck.md)
- **Opus**: 틀린 목적지와 OFF 정수 비교 두 건 해결. 이 결론은 기록된 `final-audit.log`에 근거한다. [opus-final-recheck.md](../output/sdlc/loop14/opus-final-recheck.md)
- **후속(Sol이 명시한 감사 미포함 범위)**: 경계 스킵, 기본값이 아닌 차량 수, 종료 후 프리셋 이월.

### 6. 정형 검증과 한계

- TLC 직접 실행(정상 모델)은 119개 상태, 210 스텝에 도달했다.
- 여섯 규칙이 성립했다: TypeOK, PhysicalAccounting, MovementLedger, OffNoStarts, FleetAccounting, MovementSafety.
- 차트는 61개 상태, 142개 화살표다. [final-Normal-1/report.md](../output/sdlc/loop14/final-Normal-1/report.md)
- 뮤테이션 차트 4종은 각각 기대한 위반을 보였다.
- **한계**: 모델은 택시 2대, 구역 2개로 추상화했다. 타이밍, 대기 시간 값, 렌더링은 증명하지 않는다. 이 부분은 4절의 실제 실행 증거에만 의존한다.

### 7. 실행하지 않은 테스트

- 밴드 표시 ON/OFF 간 출력의 바이트 동일성(순수 뷰 토글 검사).
- 독립적으로 고정한 전체 OFF 대 ON 짝 정책 스모크.
- 988px 미만 폭의 세 번째 도킹 레이아웃.

### 8. 사용자 인계

- 밴드와 로그는 한 번의 실행에서 일어난 일을 보여준다. OFF/ON 짝 실행이 없으므로 정책 효과를 인과적으로 해석하면 안 된다.
- 남긴 로그는 이후 짝 맞춘(matched) 실행 비교에 쓸 수 있다.
- OFF 전환 뒤에는 새 출발이 없고, 이미 출발한 이동의 도착은 계속 집계된다(4절 2번에서 관측).
- 평균 대기는 미픽업 호출의 경과 대기를 포함한 관측값이다.
- 감사를 다시 하려면 4절의 재현 명령을 실행 디렉터리에 적용한다.

## 루프 15 — 동일 입력 OFF vs P3/ETA30 짝 실험 (2025-02-01~07)

### 한 줄 결론
고정 7일 배치에서 P3/30의 **서비스 개선은 지지되지 않았다**(`service_improvement_not_supported`). 증거는 7짝 모두 유효해 판정은 `보류`가 아니다. 두 군 모두 155건을 전부 픽업했지만 ON은 평균 대기 +1.30분, 공차거리 약 3.07배, 부족 프록시 +57이었다.

### 의도
- 같은 입력에서 OFF와 P3/ETA30을 날짜별 짝으로 실제 Unity에서 새로 실행해 서비스 지표와 지역×시간 부족 프록시를 비교한다.
- 과거 Loop12 결과는 재사용하지 않았다. 정책 튜닝, 새 임계값, 재학습은 범위 밖이다.
- 계획: [Loop15 계획](superpowers/plans/2026-11-27-loop15-matched-policy-experiment.md)

### 동결한 SDLC 계획과 게이트 (실행 전 확정)
| 항목 | 값 |
|---|---|
| 날짜 | 2025-02-01~07 |
| 군 | 고정 OFF vs P3/30 (preset 3, ETA 상한 30분은 P3에만 적용) |
| 실행 | Unity 6000.3.27f1 실제 배치 14회(군·날짜당 1회), 모두 22:30(sim 1350) 종료 |
| 입력 | Loop12에서 고정한 호출, 동결 예측, 관측을 두 군에 동일하게 사용 |
| seed / 표본율 / 차량 | 1907 / .002 / 3대 |
| scale | .23251647577353432 |

- **유효성 게이트**: 동결 입력 해시 일치, 두 군 요청 집합 일치, 187×9 완전한 5분 격자, 구역별 미픽업 합과 스냅샷 일치, OFF 재배치 출발 0건.
- **사전등록 판정**: 일별로 ON의 (종료 미픽업, 평균 대기)가 모든 날 OFF 이하이고, 풀링 값이 엄격히 작아야 `개선 지지`다.
- **게이트가 아닌 부호 보고**: 공차거리, 부족 프록시.
- **재실행 규칙**: 결과를 본 뒤의 선택적 재실행은 금지했다.

### 파일럿
- 02-01의 두 군을 먼저 실행하고 유효성만으로 수용했다. 서비스 지표는 게이트에 쓰지 않았다.
- 파일럿 확인 내용: 두 군 모두 187틱, OFF 출발/도착 0/0, P3 29/29, 지역 미픽업 정확 일치, 예측 로그 SHA 동일.
- 계획대로 02-01은 재실행하지 않고 본 집계에 포함했다. 이후 02-02~07을 실행했다.
- 로그: [pilot-gate.log](../output/sdlc/loop15/pilot-gate.log)

### 구현 상태
- 추가한 것은 분석 스크립트(`scripts/summarize_loop15_matched.py`, `scripts/plot_loop15_matched.py`)와 정형 모델(`formal/matched_policy/`)뿐이다.
- Unity 뷰와 결정 로직은 수정하지 않았다.

### 테스트 반복 (고친 순서)
1. 사전 검사(preflight)가 처음에는 비활성 상태였다. 활성화하고 구체적인 스키마를 채웠다.
2. 차트 검증이 처음에는 유효한 추가 키를 거부했다. 이를 수정했다.
3. 정형 모델과 실제 실행 경로 양쪽에 부정 테스트를 추가했다.
4. Sol과 Opus의 독립 점검에서 나온 지적을 반영해 수정했다.
5. 최종 감사에서 두 로그(집계, 부정 테스트)와 결과를 함께 확인했다.

### 7일 집계 명령 (플롯은 별도 실행)
```
py -3 scripts/summarize_loop15_matched.py --runs-root output/sdlc/loop15/runs --frozen-manifest output/sdlc/loop15/frozen-inputs.json --results-dir docs/results/loop15
py -3 scripts/plot_loop15_matched.py --results-dir docs/results/loop15
```
- 집계는 `loop15: accepted 7 day(s)`, exit 0으로 끝났다. 플롯도 exit 0이다.
- 로그: [full-analysis.log](../output/sdlc/loop15/full-analysis.log)

### 수치 결과 (독립 감사 재현값, OFF → P3/30)
| 지표 | OFF | P3/30 | 차이 |
|---|---|---|---|
| 요청 수 | 155 | 155 | 0 |
| 종료 미픽업 | 0 | 0 | 0 |
| 풀링 평균 대기(분) | 14.6540104035 | 15.9527534731 | +1.29874306956 |
| 공차거리(Unity 단위) | 79224.302822 | 243562.935104 | +164338.632282 |
| 부족 프록시(점) | 427 | 484 | +57 (짝 지은 11,781칸) |
| 재배치 출발 / 도착 | 0 / 0 | 301 / 301 | +301 / +301 |

- **판정**: 비악화일은 3/7(02-01, 02-02, 02-04)이다. 증거 유효성은 통과했지만 일별·풀링 조건을 모두 충족하지 못했다.
- **일별 대기 차이(분) / 프록시 차이**:

| 날짜 | 대기 차이 | 프록시 차이 |
|---|---|---|
| 02-01 | −0.234 | +2 |
| 02-02 | −0.492 | +1 |
| 02-03 | +3.182 | +15 |
| 02-04 | −0.452 | 0 |
| 02-05 | +1.501 | +9 |
| 02-06 | +2.769 | +17 |
| 02-07 | +2.179 | +13 |

- **구역별 프록시 차이**: A3만 −15로 개선됐다. 악화는 C2 +18, B2 +16이 가장 크다.
- **칸별**: 개선 68칸, 악화 122칸, 동일 11,591칸.
- **부호 표기**: 공차거리는 ON > OFF라서 `공차 비용 수반`이다. 프록시는 ON > OFF라서 `지역 부족 완화 동반`이 아니다.
- 감사 로그: [independent-result-audit.log](../output/sdlc/loop15/independent-result-audit.log)

### 부호와 프록시 읽는 법
- 모든 차이는 ON − OFF다. 대기, 공차거리, 프록시 모두 양수면 P3가 나쁘다.
- 프록시는 5분 간격 시점 표본의 `max(0, 대기 호출 − 유휴 차량)`을 칸별로 합한 값이다.
- 이 값은 잠재 예측 불균형을 측정한 것이 아니고, 시간 가중 적분도 아니다.

### 정형 검증 (TLA+)
- 정상 모델은 불변식 6개를 277 상태 / 339 스텝에서 통과했다.
- 뮤턴트 HashMismatch, IncompleteGrid, OneArm은 모두 예상한 반례가 나왔다.
- 이 모델은 짝 수용 규칙만 추상적으로 다룬다. Unity 동작이나 정책 효과는 증명하지 않는다.
- 모델: [formal/matched_policy/](../formal/matched_policy/)

### 부정 테스트
- **실행 경로(모두 rc=1로 거부)**: 다른 날짜의 동결 해시, 격자 칸 누락(1682칸), 한 군 누락(`run.csv` 없음), 허용되지 않은 날짜 부분집합(02-02 단독).
- **추가 테스트**: 두 군에 같은 잘못된 예측을 넣은 경우, 종료 시점 평균을 바꾼 경우, 플롯 다이제스트 불일치(`cells.csv` SHA 불일치 시 플롯 미발행).
- 로그: [final-negative-acceptance.log](../output/sdlc/loop15/final-negative-acceptance.log), [plot-hash-negative.log](../output/sdlc/loop15/plot-hash-negative.log)

### 회귀 방지 범위와 한계
- 부정 테스트가 보장하는 것은 위에 적은 변조 유형을 집계기와 플롯이 거부한다는 점까지다.
- seed 1개와 고정 코호트(7일, 155건, 차량 3대, 동결 scale)의 결과다. 정책 전반의 인과 효과로 일반화하지 않는다.
- seed를 바꾼 실행은 하지 않았으므로 seed에 따른 변동은 실제로 검증되지 않았다.
- Opus 지적: 동결 입력 자체는 발행 시점에 다시 해시하지 않는다.

### 산출물
- 히트맵: [shortage-heatmap.png](results/loop15/shortage-heatmap.png)
- 일별 비교: [daily.csv](results/loop15/daily.csv)
- 풀링 결과: [pooled.json](results/loop15/pooled.json)
- 짝 검증표: [pair-validation.csv](results/loop15/pair-validation.csv)
- 검토 종결: [sol-closure.md](../output/sdlc/loop15/sol-closure.md), [opus-closure.md](../output/sdlc/loop15/opus-closure.md). 둘 다 이 고정 배치의 보고를 막을 사유가 없다고 했다.

### 역할 (Pleum 전용)
| 역할 | 담당 |
|---|---|
| 계획·기록 | Fable (claude-fable-5-2) |
| 코드·정형 모델 | Terra (gpt-6.1-terra) |
| 읽기 전용 독립 검토 | Sol (gpt-6.2-sol), Opus (claude-opus-5-5) |
| 테스트 실행 | Codex |

### 다음 단계
- 사용자가 부호가 표시된 히트맵과 일별 조건(daily.csv)을 직접 확인한다.
- 다음 루프는 시작하지 않았다.

## Loop 16 예측 보정과 운영 효과 귀속

- 계획은 [잠긴 계획](superpowers/plans/2026-11-27-loop16-forecast-calibration.md)이며 수정하지 않았다. 상세는 [감사](results/loop16/audit.md), 사용자 확인 절차는 [인계 기록](results/loop16/record.md)에 있다.
- 의도는 E1 체크포인트 3개(GPU 추론)를 그대로 두고 출력에 사후 보정만 얹어, 예측 개선과 운영 개선을 따로 판정하는 것이다. 재학습과 대시보드 변경은 없다.
- 잠금 후보는 `regional-w0.2`다. 원 count 단위에서 구역 보정 E1 80%와 전주 같은 슬롯 실제값 20%를 섞는다. 입력은 발행 시각 5분 전까지만 쓰고 표본율 0.002는 한 번만 곱한다.

| 단계 | 실제 증거 | 판정 |
|---|---|---|
| 적합·선택 | 02-01~04 적합, 02-05~07 선택 MAE 5.811172→5.687593, 테스트 전 잠금 | 통과 |
| counts 연장 | 접두 불변, 18,144행 추가, 요청 68,618건, 계절 결측 0 | 통과 |
| 회귀 | Jan27 최대 절대차 9.97e−17, 이전 내보내기 8개 일치 | 통과 |
| 독립 테스트 | 02-08~14, 발행×구역 창 11,340개, 30분 MAE 5.286962→5.212839(−1.40%) | 예측 개선 지지 |
| 부 지표 | 5분 MAE 1.8646→1.8855, H5 MAE 1.8472→1.8724, 02-13·14 악화 | 공개 |
| TLA+ | TLC 생성 21, 고유 15, 깊이 7, 불변식 전부 통과, 뮤턴트 4개 검출 | 통과 |
| 프로토콜 테스트 | 7개 통과, 틀린 해시·잠금 누락·이력 바이트 변조·재실행 거부 | 통과 |
| Unity 교체 | 두 군 모두 45건 완료, 미픽업 0→0, 가중 대기 16.2692→16.4032분(+0.1340) | 운영 개선 지지 안 됨 |

- 날짜별 대기는 02-08에 14.3173→16.0162분, 02-12에 17.9772→16.7419분이다. 나빠지지 않은 날짜가 2일 중 1일이고 풀링 개선도 없어 게이트를 넘지 못했다.
- Sol과 Opus가 각자 원자료에서 날짜별 대기 합을 재계산해 같은 판정을 확인했다.
- Windows 평가 첫 시도는 held-out counts와 지표를 열기 전에 Errno 13으로 멈췄다. 채점 실행은 1회뿐이고 재실행은 거부됐다.
- 결정은 기본 E1 유지이며 후속 loop는 시작하지 않는다.
- 한계는 2일·3대·동결 scale 범위, 통계적 일반화 없음, GUI 검증 없음, 온라인 실시간 추론 없음이다.
- 사용자 확인은 대기 중이다.
- 담당은 계획·기록 Fable(claude-fable-5-2), 코드·정형 Terra(gpt-6.1-terra), 독립 검토 Sol(gpt-6.2-sol)과 Opus(claude-opus-5-5), 조정·테스트 실행 Codex다.

## Loop 17 · 배차 차이 귀인 (2025-02-08, 2025-02-12)

- 범위: E1과 loop16 보정 후보의 첫 재배치 분기 틱 확인. 정책·예측·UI 변경 없음, 기본 예측은 E1 유지.
- 실행: 실제 러너는 .ps1이며 `-TraceMode off/on`으로 실행. 공유 잠금은 오케스트레이터가 보유. Unity는 시작 시 닫혀 있었고 종료 후에도 닫힌 상태이며, 남은 에디터나 서비스 없음.
- 첫 Unity 실행은 CS0117(TrimEndingDirectorySeparator 컴파일러 비호환)로 재생 전에 실패. 해당 API 제거 후 재시도. 실패분은 `../output/sdlc/loop17/compiler-rejected-off`에 보관.
- 게이트: 새 캡처 8회 성공, 4쌍 × 11파일 바이트 일치(run.csv의 session_id만 정규화). 과거 loop16 대비 44건 일치는 별도 집계. 트레이스 720행, 런타임 증거 해시 24개. Assembly-CSharp SHA는 두 모드에서 동일.
- 거부 확인(메모리 내 프로브): 틱 누락, 잘못된 시작, 잘못된 어셈블리 다이제스트, 오래된 ETA CSV. UI 검증은 하지 않음.
- TLC: 정상 146 생성/31 고유, 깊이 3. 변이 4종 반례 재현.
- 귀인: 02-08 11:55는 B1 목표 하한 통과, 02-12 07:15는 목적지 순위 변경. 이후 대기 차이는 연관 관찰.
- 검수: gpt-6.2-sol, claude-opus-5-5 독립 검토 모두 종결.
- 근거: [record.md](results/loop17/record.md), [summary.json](results/loop17/summary.json), [calls.csv](results/loop17/calls.csv), [formal-statechart.mmd](results/loop17/formal-statechart.mmd), [formal-DoubleCommit.mmd](results/loop17/formal-DoubleCommit.mmd)
- 상태: 사용자 확인 대기. 후속 루프 없음.

## Loop 18 — 과제 원문 전수 대조 감사 (2026-11-27)

감사 완료, 현재 제출 작업 트리 검증 경계. 기능 변경과 게시는 없다.

- **원문** [ASSIGNMENT_SOURCE.md](ASSIGNMENT_SOURCE.md) §1–§9, 확인일 2026-11-26 스냅샷. SHA-256 `5f43d5fb...b053`의 전체 값은 [evidence.json](results/loop18/evidence.json)에 있고, 감사 전후로 동일하다. 입력 스냅샷 해시도 변동이 없다.
- **커밋** HEAD와 캐시된 `origin/main`은 `cd99b39`이며 이번 루프에 fetch하지 않았다. 두 곳 모두 7개 디렉터리가 없고 작업 트리에는 있다. 실제 원격과 새 클론 전 과정은 미검증이며 제출 준비 완료 상태가 아니다.
- **적용 범위** 263줄 가운데 비공백 190줄을 대장 네 개의 189행이 한 번씩 추적한다.
- **전체 등급** 충족 72, 부분 충족 36, 범위 미확립 6, 선택 미수행 3, 해당 없음 72.
- **필수 76항목** 충족 60, 부분 충족 16. 로컬 기준의 감사 판정이며 공식 채점이 아니다.

| 스모크 | 결과 | 구분 |
|---|---|---|
| M1 고정 씬 승하차 | 통과, YAML 집계 5·3·각 5·1·2 | 새 실행 |
| M2 H3 픽스처 | 155셀, 7,440행, 24시간 시차 3,720 | 새 실행, 픽스처 |
| M3 HGB | n=77,490, MAE 4.2487, RMSE 5.9149, PNG 열람 | 새 실행 |
| M3 Transformer 계약 | 5건 통과 | 새 실행, GPU E1은 과거 |
| M4 손계산과 CLI | 부족 4에서 1.4, 배수 1·1.5·1.261855 | 새 실행 |
| Loop 17 기록 재대조 | 4건, 720틱, run.csv 세션 ID 정규화 후 CSV 44개 바이트 일치 | 과거 기록의 새 대조 |
| 노트북 | 코드 셀 7개 문법 컴파일 | 전체 실행은 Loop 6 |

- **정책** Loop 15 전체 호출 평균 대기 14.6540→15.9528분, 호출 155건, 미탑승 양쪽 0. 검증은 수행됐고 효과는 입증되지 않았다.
- **검수 정정** 94·183줄(효과 검증과 결과 분리), 169·170·200줄(단독 범위), 177줄(실제 PNG), 101줄(HEAD 경로).
- **역할** Fable(claude-fable-5-2)이 계획·줄 감사·최종 통합, gpt-6.2-sol과 claude-opus-5-5가 독립 검수 두 차례, Codex가 증거와 테스트 실행. Terra는 참여하지 않았다.
- **문서** [감사 문서](LOOP18_ASSIGNMENT_AUDIT.md), [인계](results/loop18/handoff.md), [계획](superpowers/plans/2026-11-27-loop18-assignment-audit.md).

## Loop 19

**요약:** 과제 필수 16개 부분 충족 행을 닫는 루프다. 기본 정책은 바꾸지 않았고, GitHub 공개는 보류 상태다.

**모델 경로 (Pleum):** 계획·문서 Fable `claude-fable-5-2`, 구현 Terra `gpt-6.1-terra`, 리뷰 Sol `gpt-6.2-sol`과 Opus `claude-opus-5-5`, 오케스트레이션 Codex.

### 계획

- Fable이 필수 16개 부분 충족 행을 계획으로 작성했다.
- 평가 프로토콜 `loop19-v1`은 채점 전에 동결했다. 프로토콜 SHA는 `1eb984ec...`, 잠금 SHA는 `bfbcdf2f...`이다.

### 구현

- **Unity:** 2월 12일 OFF/P3 매칭 이미지 쌍을 확보했다. 첫 공간적 분기는 07:30이며 이 구간의 대기 시간은 악화되었다. 실제 바퀴·스쿠터 모델과 Effect 격리를 적용했다.
- **M2 외생 변수:** TLC 5184행의 날씨·교통은 시차 피처로만 썼다. 허가(permit) 데이터는 공개 시점을 알 수 없어 기술적(descriptive) 용도로만 두었고 HGB 입력에서 제외했다.
- **HGB 피크 예측 (E1과 별개 결과):** 고수요 1716행에서 MAE 42.54 → 28.62. 예측 정확도 지표이며 아래 배차 실험 E1의 근거로 쓰지 않았다.
- **동결 SHA 실험 E1:** 입력 호출과 E1 파일을 SHA로 고정하고 OFF와 Loop11/30을 비교했다. 38건 모두 픽업되었다.

| 범위 | 호출 | 총 대기(분) OFF → Loop11/30 | 비수익 거리 OFF → Loop11/30 |
|---|---|---|---|
| 2월 15일 | 21 | 373.111 → 364.965 | 12863.40 → 12611.18 |
| 2월 16일 | 17 | 225.334 → 225.334 (동률) | 7732.40 → 7732.40 (동률) |
| 합산 | 38 | 598.445 → 590.299 | 20595.80 → 20343.58 (-1.22%) |

- 평균 대기는 15.75 → 15.53분이다. 2월 16일은 두 정책이 완전히 동률이어서 개선은 전부 2월 15일 하루에서 나왔다.
- 사전 기준(일별 비악화, 합산 개선, 비용 가드 1.40)은 충족했다. 표본이 2일뿐이라 기본값 전환은 하지 않았다.

### 실행 테스트

- **클린 클론:** `git clone --no-local`로 만든 신규 클론 `4774fb8`에서 실행했다. 과제 에셋 아카이브에서 에셋·폴더 경로 703개를 복원했다.
- **Unity 6000.3.27f1 오프스크린:** fixed 씬 통과(승객 1명 픽업·하차), demand 씬 통과(C3→C1 첫 구간 주행 완료). 프레임은 `clean-clone-unity.png`로 저장했으며 GUI 창은 필요하지 않다.
- **전처리:** H3 피처 7440행, TLC 외생 5184행을 확인했다.
- **노트북:** `notebooks/taxi_demand_analysis.ipynb`의 코드 셀 7개가 오류 0건으로 실행되었다.
- **Windows:** `autocrlf` 줄바꿈 문제를 재현했고 대상 한정 `.gitattributes`로 수정했다.

### 독립 검수·정형 검증

- **TLC 모델 검사:** 고유 상태 193개, 생성 상태 241개. 뮤턴트 3개가 각각 의도한 불변식에서 검출되었다.

| 뮤턴트 | 의도한 불변식 |
|---|---|
| FutureFeature | CausalLearningInput |
| DescriptivePermit | PermitSeparated |
| EarlyEvaluation | EvaluationAfterLock |

- **Sol·Opus 리뷰 반영:** SHA 검증 강화, 런타임 3대 플릿 및 컷오프 확인, 시간 기준 분할, 렌더·에셋 수령 증빙, 비공개 Git 인덱스.

### 사용자 인계

- 기본 정책 전환 없음. GitHub 공개 보류.
- 문서:
  - [과제 감사](LOOP19_ASSIGNMENT_AUDIT.md)
  - [인계 문서](results/loop19/handoff.md)
  - [클린 클론 증명](results/loop19/clean-clone-proof.json)
  - [상태차트](results/loop19/contract-statechart.mmd)
- 다음 루프는 사용자가 위 결과를 확인한 뒤 시작한다.

## Loop 20

### 계획

- Pleum이 제출 요건 준수 계획을 세우고 10장 슬라이드 구성을 설계했다.
- 필수 제출 항목은 GitHub 하나뿐이다. 영상은 요청되지 않아 만들지 않았다.
- 이번 루프에서는 제출 검증과 발표 자료를 추가했다.
- 기록은 추가 전용으로만 남겼고 이전 항목은 수정하지 않았다.

### 구현

- Carbon(gemini-4-carbon)이 간결한 한국어 슬라이드 문안을 작성했다.
- Terra(gpt-6.1-terra)가 편집 가능한 PPTX, README, 체크리스트를 만들었다.
- Terra가 에디터 전용 클래스 TaxiSubmissionAudit를 새로 추가했다. 이 클래스는 런타임 동작에 관여하지 않는다.
- 산출물은 [발표 자료](loop20/Taxi_Digital_Twin.pptx), [제출 체크리스트](LOOP20_SUBMISSION_CHECKLIST.md), [씬 인벤토리](results/loop20/scene-census.json)이다.

### 실행 테스트

- Unity 6000.3.27f1에서 TaxiCity 씬을 읽기 전용으로 조사했다. 요구된 활성 오브젝트 이름이 정확히 일치했다.
- 이름이 붙은 블록 9개를 확인했다. 3x3 배치는 육안 확인이며 기하학적 측정은 하지 않았다.
- 두 의존성 조사 모두에 휠, 스쿠터, 이펙트 원본이 포함되지 않았다. 이 원본들은 격리 프리뷰에서만 확인된 것이다.
- 진단 출력을 변경한 뒤 다시 실행한 JSON은 이전 결과와 동일했다.
- 네이티브 PowerPoint로 초안 10장을 읽기 전용으로 열고 내보냈다.
- 최종 PPTX 패키지를 검증했다. 네이티브 차트 3개와 내장 워크북이 들어 있다.
- 차트 축을 0 기준으로 바로잡았다.
- 8번 슬라이드에는 실제 프레임 2장을 더 크게 배치했다.
- 최종 네이티브 렌더링과 브랜치 바이트 대조는 오케스트레이터가 확보한 증거이며 이 작업자의 직접 관측이 아니다.

### 독립 검수·정형 검증

- Sol(gpt-6.2-sol)과 Opus(claude-opus-5-5)가 서로 독립적으로 검수했다. 지적 사항을 고친 뒤 해당 검사를 다시 실행했다.
- 기존 TLA+ 계약 모델을 다시 돌렸다. 정상 구성은 서로 다른 상태 193개를 탐색했고 위반이 없었다.
- 의도적으로 깨뜨린 구성 3개는 각각 예상한 반례를 냈다. FutureFeature에서 CausalLearningInput, DescriptivePermit에서 PermitSeparated, EarlyEvaluation에서 EvaluationAfterLock 위반을 확인했다.
- 이 결과는 유한 범위 모델 검사이며 코드 자체에 대한 증명이 아니다.
- 이전 Loop 19 스냅샷과 [상태차트](results/loop19/contract-statechart.mmd)는 그대로 두고 참조만 했다.

### 사용자 인계

- 로컬 제출물 검토는 사용자 확인을 기다리고 있다.
- 원본 에셋 파일은 제출물에 넣지 않았다.
- 원격 저장소 게시는 수행하지 않았다. 게시 여부와 시점은 사용자가 결정한다.
- 이 기록은 개별 확인 항목만 보고한다. 채점 기준 전체를 충족했다고 주장하지 않는다.
- 항목별 상태는 [제출 체크리스트](LOOP20_SUBMISSION_CHECKLIST.md)에서 볼 수 있다.

### Loop 20 발표 흐름 개편

- 성격: 사용자 지적에 따른 기존 Loop 20 보완이며, 새 번호의 루프를 추가하지 않는다.
- 재검토: Pleum Fable(claude-fable-5-2)이 기존 발표 흐름을 다시 검토한 결과, 루브릭 집계와 폴더 구조가 앞에 나와 있었고, 설명보다 결과가 먼저 제시되었으며, E1과 HGB의 구분이 불명확했다.
- 재작성: 14개 슬라이드와 발표자 노트를 [loop20/presentation-story.md](loop20/presentation-story.md)에 다시 썼고, Terra(gpt-6.1-terra)가 별도의 편집 가능한 PowerPoint [loop20/Taxi_Digital_Twin_Walkthrough.pptx](loop20/Taxi_Digital_Twin_Walkthrough.pptx)를 제작했다.
- 순서: 호출 생애주기 → 필드·데이터·CSV 역할 → 예측 모드 → 5분 단위 인센티브와 제약 → 서로 분리된 두 가지 관측 비교 → 한계.
- 검증: 실제 PowerPoint에서 슬라이드 경계를 검증했고, 네이티브 편집 가능 차트 2개를 포함했다.
- 범위: 시뮬레이션과 결과는 기존 산출물을 재사용했으며 런타임 시뮬레이션 동작은 변경하지 않았다. 덱에 감사 집계를 넣지 않았고 새 배포도 하지 않았다.
- 보존: 기존 첫 번째 버전은 이력으로 그대로 둔다.

### Loop 20 발표 문장·시각 개편

- 원고와 노트만 받은 독립 첫 독자 Pleum Fable (claude-fable-5-2)과 Carbon (gemini-4-carbon)이 방어 문장과 맥락을 재검토하고 앞뒤 원고를 각각 작성했으며, 둘 다 수정 원고를 재검토함
- 합성 GPS 연습 예시와 방어성 표현을 걷어내고, Unity에 쓰인 E1과 별도 예측 시험에 쓰인 HGB의 역할을 설명했으며, 2월 실험 공통 조건 1장을 추가해 14장에서 15장으로 늘림
- Pleum (gpt-6.1-terra)이 시각 재설계와 PPT 작성을 맡아 실제 Unity 확대, 호출 타임라인, CSV별 행, 12/22분 판정, 비교 수치를 반영함
- 실제 Microsoft PowerPoint에서 렌더 15장, 발표자 노트 15장, 0 기준선을 둔 편집형 차트 2개(8번, 14번 슬라이드), 글 넘침 0건을 확인함
- 자료는 [발표 자료](loop20/Taxi_Digital_Twin_Walkthrough.pptx), [발표 원고](loop20/presentation-story.md), [PowerPoint 확인 기록](results/loop20/walkthrough-proof.json)에 있음
