# 모듈 3 · 지점별 호출 수 예측

Module 2의 관측값을 이용해 5분 버킷 호출 수를 예측하고 시간순 백테스트를 수행합니다. 1월 입력 데이터는 [Module 2](../module2_preprocessing/)의 `module2_output/observed_features.csv`를 사용합니다.

## 실행

Python 3.13 환경에 pandas, numpy, scikit-learn, matplotlib가 필요합니다.

```powershell
py -3 module3_prediction/forecast.py --input module2_preprocessing/module2_output/observed_features.csv --output-dir output/sdlc/prediction
```

선택 인자 `--validation-start`와 `--test-start`의 기본값은 각각 `2025-01-22T00:00:00`, `2025-01-27T00:00:00`입니다. 5분 경계에 맞는 오프셋 없는 뉴욕 현지 시각으로 지정하며 테스트 시작은 검증 시작보다 늦어야 합니다.

## 입력과 시간 규칙

필수 열은 `point_id`(A1~C3), `timestamp_nyc`, `request_count`입니다. 호출 수는 유한한 0 이상의 정수여야 합니다. 지점별 시각은 중복 없이 연속된 5분 간격이어야 하며, 타임스탬프는 시간대 오프셋이 없는 뉴욕 현지 시각의 5분 버킷 시작입니다.

버킷 시작이 `t`이면 관측값은 `[t, t+5분)`의 호출 수이고 예측 발행 시각 `forecast_at`은 완료 경계인 `t+5분`입니다. 6개 horizon 5, 10, 15, 20, 25, 30분은 발행 시각부터 **대상 버킷 종료**까지의 시간입니다. 따라서 대상 버킷 시작 `target_time = forecast_at + (horizon_minutes - 5)분`입니다.

## 평가 및 누출 방지

발행 시각 기준으로 학습, 검증, 테스트를 나눕니다. 한 발행 시각의 6개 대상 버킷이 모두 존재하고 같은 구간에 속할 때만 해당 발행을 사용합니다. 구간의 마지막 대상 시작이 다음 경계 이상이면 발행 전체를 제외합니다. 검증 또는 테스트 시작 시점의 발행에는 이전 구간에서 이미 완료된 관측값을 사용할 수 있습니다. 각 예시의 특성은 발행 시점까지 완료된 관측값, 대상 시각 달력, 지점, horizon만 사용합니다. 정답과 미래 관측값은 모델 특성에서 명시적으로 제외됩니다. 학습 예시는 검증 호출 수를 바꿔도 바뀌지 않습니다.

기준 모델은 마지막 완료 관측값 반복과 지점별 대상 버킷의 7일 전 관측값(`same_week`, 없으면 마지막 관측값)입니다. 두 Poisson HistGradientBoostingRegressor 설정도 같은 긴 형식의 지점·horizon 특성으로 학습합니다. 학습 구간만으로 적합하고 전체 검증 MAE가 가장 낮은 모델을 선택합니다. 동점은 `last_observed`, `same_week`, 15잎, 31잎 순서입니다. 선택을 확정한 뒤 테스트를 예측·평가합니다. 과거 백테스트의 각 발행에서 이미 완료된 과거 관측값은 실제값을 사용합니다.

## 산출물과 Module 4 전달

CLI만 출력 디렉터리에 다음 파일을 씁니다.

- `predictions.csv`에는 선택 모델의 테스트 예측 `point_id,forecast_at,target_time,horizon_minutes,predicted_calls`가 있습니다. 시각은 오프셋 없는 현지 시각이며 호출 수 예측은 유한한 0 이상의 값입니다.
- `evaluation.csv`는 테스트 예측과 `actual_calls`를 포함하며 점수 재계산에 사용합니다.
- `metrics.csv`는 모든 후보의 검증·테스트 전체 MAE/RMSE와 선택 모델의 테스트 지점·대상 시간대·예측 길이별 점수 및 표본 수를 담습니다.
- `selection.json`은 선택 모델, 분할 경계, 검증 MAE, 후보 설정, 사용 특성과 동점 순서를 기록합니다.
- `actual_vs_predicted.png`는 한 지점의 첫 테스트 일자를 5분 예측으로 비교한 그림입니다.

모듈 4에는 과거 시험 구간을 예측한 `predictions.csv`를 전달합니다. `forecast_at`, `target_time`, `horizon_minutes`는 위에서 정의한 시각 계약을 따릅니다.
