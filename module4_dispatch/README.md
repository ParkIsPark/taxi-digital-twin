# 모듈 4 · 수요와 공급 기반 인센티브

모듈 3의 30분 예측과 같은 의사결정 시점의 빈 택시 수를 비교해 지점별 예시 인센티브 배수를 계산합니다. 과제 시나리오는 CSV를 입력받아 CSV를 출력하며 Python 3.13 표준 라이브러리와 `Decimal`을 사용합니다.

## 입력 생성과 실행

저장소 루트에서 [모듈 3 실행 안내](../module3_prediction/README.md)에 따라 입력을 준비하고 백테스트 예측을 생성합니다.

```powershell
py -3 module3_prediction/forecast.py --input module2_preprocessing/module2_output/observed_features.csv --output-dir output/sdlc/prediction
py -3 module4_dispatch/dispatch.py --predictions output/sdlc/prediction/predictions.csv --supply module4_dispatch/sample_supply.csv --output output/sdlc/policy/incentives.csv --step 0.1 --cap 1.5
```

모듈 3에는 해당 안내의 추가 패키지가 필요합니다. `--step`과 `--cap`은 생략할 수 있으며 기본값은 각각 `0.1`과 `1.5`입니다. `step`은 유한한 0 이상의 수, `cap`은 유한한 1 이상의 수입니다. 출력 디렉터리는 필요할 때 생성합니다.

## 데이터와 시간 규칙

예측 CSV의 필수 열은 `point_id`, `forecast_at`, `target_time`, `horizon_minutes`, `predicted_calls`입니다. 공급 CSV의 필수 열은 `point_id`, `decision_at`, `idle_taxis`입니다. 열 순서는 자유롭고 추가 열도 허용합니다. 지점은 A1부터 C3까지의 9개 지점이며 시각은 오프셋 없는 뉴욕 현지 시각의 5분 경계입니다. `idle_taxis`는 0 이상의 정수이며 유휴 택시 한 대를 즉시 이용 가능한 공급 1단위로 가정합니다. 각 `predicted_calls`는 유한한 0 이상의 수로 소수도 허용합니다.

공급 행마다 `point_id`와 `decision_at`이 같은 예측 발행을 사용합니다. 공급 파일에 한 행 이상 담고 해당 지점·시각 조합을 한 번씩 지정합니다. 각 요청에는 예측 길이 5, 10, 15, 20, 25, 30분이 한 번씩 필요합니다. 예측 길이는 발행부터 대상 구간 종료까지의 분 수이며 대상 5분 구간의 시작은 `target_time = forecast_at + (horizon_minutes - 5)분`입니다.

열 누락이나 중복, 빈 입력, 유효하지 않은 공급, 요청한 예측의 누락·중복·잘못된 시간 구간이나 수치는 오류입니다. 모든 요청을 검증하고 결과를 계산한 뒤 출력 파일을 엽니다. 출력 경로가 입력 파일을 가리키면 거부합니다. 공급에 없는 예측 그룹은 지점과 발행 시각을 확인한 뒤 나머지 필드를 평가하지 않습니다.

`sample_supply.csv`는 비교를 위해 가정한 빈 택시 수를 담습니다. 모듈 3 과거 시험 구간의 예측과 함께 사용하면 공급 충분, 상한 도달, 중간 배수의 예시를 볼 수 있습니다.

## 계산과 출력

6개 구간의 예측 호출 수를 더해 30분 수요를 구합니다. 정책은 발행 시점에 즉시 이용할 수 있는 택시 수를 공급으로 사용합니다.

```text
predicted_demand_30m = sum(predicted_calls)
gap = max(0, predicted_demand_30m - idle_taxis)
multiplier = 1 + min(cap - 1, step * gap)
```

예를 들어 6개 예측의 합이 6이고 유휴 택시가 2대이면 부족량은 4입니다. 기본 설정에서 승수는 `1 + min(0.5, 0.1 × 4) = 1.4`입니다. 수요가 공급 이하이면 부족량은 0이고 승수는 1입니다. 부족량이 커져도 승수는 `cap`을 넘지 않으며 `step=0` 또는 `cap=1`이면 항상 1입니다. 소수 수요와 부족량을 십진수로 보존합니다.

출력 CSV 열은 `point_id,decision_at,predicted_demand_30m,idle_taxis,gap,multiplier` 순서입니다. 행은 의사결정 시각과 지점 순으로 정렬하고 시각은 초까지 ISO 형식으로 기록합니다.

[정형 검사와 반례](../formal/policy/README.md) · [루프별 검증 기록](../docs/VERIFICATION_LOG.md)
