# Loop 18 샤드 C 대조 대장 (원문 143–201줄)

- 판정 기준은 로컬 작업 트리이다. `module1_simulation`~`module4_dispatch`, `docs`, `notebooks`, `REPORT.md`는 HEAD `cd99b39`에 추적 항목이 없다.
- 원격은 캐시된 추적 참조(HEAD와 동일 커밋)만 확인했고 이번 루프에서 fetch하지 않았다.
- 표기에서 fresh는 Loop 18 새 스모크, hist는 과거 실행 증거, unproven은 제공 증거로 확인하지 못한 범위를 뜻한다.
- 빈 줄(144, 146, 151, 153, 155, 157, 159, 161, 166, 168, 172, 174, 178, 180, 184, 186, 194, 196, 201)은 행에서 제외했다.
- §5의 MAPE는 `등`으로 열거된 예시 지표여서 MAE·RMSE 평가로 판정했고, §6의 MAPE 예시 미재현은 §5 판정에 전이하지 않았다.

| 원문 줄 | 유형 | 판정 | 대조 항목 | 근거와 범위 |
|---|---|---|---|---|
| 143 | 맥락 | 해당 없음 | §3 과제 목표 제목 | 구조 제목이다. |
| 145 | 맥락 | 해당 없음 | 학습 목표 도입 문장 | 독립 요구가 없는 도입 문장이다. |
| 147 | 맥락 | 해당 없음 | 대규모 시공간 데이터 처리 능력 목표 | 학습 목표이며 관련 산출물은 `module2_preprocessing/`와 `observed_features.csv` 80,352행(hist)이다. |
| 148 | 맥락 | 해당 없음 | 딥러닝 시계열 예측 경험 목표(CNN-LSTM 등) | 학습 목표이며 관련 산출물은 `module3_prediction/train_transformer.py`의 Transformer이다. |
| 149 | 맥락 | 해당 없음 | 최적화 기반 자원 할당 설계 목표 | 학습 목표이며 관련 산출물은 `module4_dispatch/dispatch.py`이다. |
| 150 | 맥락 | 해당 없음 | 수급 불균형과 플랫폼 비즈니스 이해 목표 | 학습 목표이며 관련 서술은 `REPORT.md`에 있다고 `README.md`가 안내하고, 본문 대조는 unproven이다. |
| 152 | 맥락 | 해당 없음 | §4 목표 수행 시간 제목 | 구조 제목이다. |
| 154 | 맥락 | 해당 없음 | 총 200시간 목표(개인차 가능) | 기능 요구가 아닌 안내 수치이며, 실제 소요 시간 기록은 제공 증거에서 unproven이다. |
| 156 | 맥락 | 해당 없음 | §5 기능 요구 사항 제목 | 구조 제목이다. |
| 158 | 맥락 | 해당 없음 | 모듈별 세부 기능 구현 의무 선언 | 160–183줄 항목을 필수로 만드는 문장이며 판정은 각 행에서 한다. |
| 160 | 맥락 | 해당 없음 | Module 1 소제목 | 구조 제목이다. |
| 162 | 필수 | 충족 | 제공 3D Map Asset으로 도시 교통 환경 구성 | `module1_simulation/Assets/Scenes/TaxiCity.unity`에 수업 지도 이름이 직렬화됨(fresh)이고 `street_main_1.prefab` 참조는 Loop 8 hist이며, 실제 NYC 지리 재현은 주장하지 않는다. |
| 163 | 필수 | 충족 | 차량·승객 Object 배치와 호출 상황 재현 | 같은 씬에서 승객 5, 택시 3, 일반차 4종 각 5, 자율차 1, 장애물 2를 세었고 `TaxiSceneSmoke.Run` 승하차 통과(fresh headless, 시연 픽스처)이다. |
| 164 | 필수 | 부분 충족 | 차량 이동 Animation으로 교통 흐름 표현 | Taxi01의 웨이포인트 이동은 고정 운행 1건으로 `output/sdlc/loop18/m1-fixed-scene.log`에서 fresh 확인했고, 도시 화면은 `output/sdlc/unity/demand-camera.png`(hist, 이번 감사에서 다시 열람)로 보았으며, 제공 애니메이션 클립 사용 여부와 일반 차량 흐름의 화면 재생은 unproven이어서 67줄 판정과 같게 둔다. |
| 165 | 필수 | 충족 | 시뮬레이션에서 배차 알고리즘 적용 결과 확인 | `docs/results/loop17/record.md`의 OFF/ON 쌍 재생과 트레이스 720행 대조(hist, 실제 TLC 재생 입력)이며 새 쌍 실행은 하지 않았다. |
| 167 | 맥락 | 해당 없음 | Module 2 소제목 | 구조 제목이다. |
| 169 | 필수 | 충족 | 위경도를 Geohash 또는 H3 격자로 매핑 | `module2_preprocessing/feature_engineering.py --h3-resolution 8`이 호출 3건 픽스처(`example_gps_calls.csv`)로 155셀 7,440행을 생성(fresh)해 Module 2 필수 구현 수준을 충족하며, TLC 학습 경로는 택시 구역 ID를 쓰는 별도 계약이고 위경도에서 학습까지 이어지는 종단 파이프라인 증거는 없다. |
| 170 | 필수 | 충족 | 타임스탬프 분해와 공휴일 여부 추가 | `module2_preprocessing/GPS_FEATURES.md`의 연·월·일·시·분·요일·계절·`is_holiday` 열과 공휴일 값 0/1을 픽스처 실행(fresh, `output/sdlc/loop18/m2-checks.log`)으로 확인해 Module 2 필수 구현 수준을 충족하며, 구역 ID 계약인 TLC 학습 경로까지의 종단 파이프라인 증거는 없다. |
| 171 | 필수 | 충족 | 과거 기간 평균·이동평균 등 시계열 피처 생성 | 픽스처의 24시간 시차와 이동평균 각 3,720행 비결측(fresh)이고 `observed_features.csv`의 시차·이동평균은 `README.md` 기재(hist), 단위 테스트 4건(hist)이며, 지난주 동일 시간대는 원문상 예시이다. |
| 173 | 맥락 | 해당 없음 | Module 3 소제목 | 구조 제목이다. |
| 175 | 필수 | 충족 | 시간순 학습·검증·테스트 분할과 입력·타겟 시퀀스 정의 | `module3_prediction/train_transformer.py`의 `split_origins`와 HISTORY 24, HORIZONS 6이며 계약 테스트 5건 통과(fresh)이다. |
| 176 | 필수 | 충족 | 시공간 딥러닝 구조 구현 또는 검증된 라이브러리 활용 | 같은 파일의 `DemandTransformer`가 9개 지점 공동 이력을 입력으로 쓰고 HGB 기준선을 함께 두며, GPU 학습 기록은 `output/sdlc/loop7/gpu-training.log`(hist)이다. |
| 177 | 필수 | 충족 | 테스트셋 정량 평가와 실제값 대 예측값 비교 시각화 | `module3_prediction/forecast.py`의 HGB 스모크가 홀드아웃 테스트 MAE 4.2487, RMSE 5.9149(n=77490, fresh)를 냈고, 같은 실행이 만든 `output/sdlc/loop18/prediction/actual_vs_predicted.png`(A1 지점, 테스트 첫날, 5분 단위)를 Codex가 열어 실제값과 예측값 곡선을 확인(fresh)했으며, 지표와 PNG는 노트북 재실행에 의존하지 않는다. |
| 179 | 맥락 | 해당 없음 | Module 4 소제목 | 구조 제목이다. |
| 181 | 필수 | 충족 | 예측 수요와 가용 공급으로 불균형 점수화 | `module4_dispatch/dispatch.py`의 gap(예측 수요 합 − 유휴 공급, 하한 0)이며 손계산 예 수요 6·유휴 2·gap 4 통과(fresh, `sample_supply.csv` 픽스처)이다. |
| 182 | 필수 | 충족 | 불균형 점수에 따라 증가하는 인센티브 함수 | 같은 파일의 CLI 배수 1, 1.5, 1.2619와 손계산 1.4배 통과(fresh)이며 상한은 `README.md` 기재 `cap=1.5`이다. |
| 183 | 선택 | 충족 | 시뮬레이션에서 이동 패턴 변화와 불균형 해소 효과 확인 | 선택 항목인 평가를 실제로 수행했고 `docs/results/loop17/record.md`가 재배치 시작과 배정 차이를 확인(hist)했으며, 실증 결과는 02-08 대기 악화와 02-12 개선으로 엇갈려 해소 효과 자체는 입증되지 않았다. |
| 185 | 맥락 | 해당 없음 | §6 결과 예시 제목 | 구조 제목이다. |
| 187 | 예시 | 충족 | Digital Twin 도시 교통 시뮬레이션 화면 | `output/sdlc/unity/demand-camera.png`(hist 렌더)이며, 교육용 3×3 도시로 실제 도로 재현은 아니라고 `README.md`가 밝힌다. |
| 188 | 예시 | 부분 충족 | 택시 및 차량 이동 애니메이션 결과 | 시각 근거는 이번 감사에서 다시 열람한 `output/sdlc/gpu-transformer/visual/dashboard.png`와 `output/sdlc/unity/demand-camera.png`(hist)이고, 이동 자체는 스크립트 구동과 fresh headless 스모크 로그로 확인했으며, 제공 클립 사용과 연속 재생 영상 산출물은 주장하지 않는다. |
| 189 | 예시 | 범위 미확립 | 수요 집중 지역 차량 분포 시각화 | `README.md`는 `ticks.csv`의 지점별 유휴 택시 수를 안내하나, 이를 그린 분포 시각화는 제공 증거에서 unproven이다. |
| 190 | 예시 | 충족 | 배차 알고리즘 적용 전후 비교 시뮬레이션 | `docs/results/loop16/operations-comparison.png`와 `output/sdlc/loop8/unity-pair/comparison.csv`(hist)이다. |
| 191 | 예시 | 부분 충족 | 시간대·요일·지역별 수요 히트맵과 분포 시각화 | 시간대·지역 그림은 `docs/figures/eda_hour_zone.png`(hist)로 있고, 요일별 그림과 분포 그림은 `notebooks/taxi_demand_analysis.ipynb` 산출 범위인데 이번 루프에서는 코드 셀 7개의 구문 컴파일만 fresh여서 unproven이다. |
| 192 | 예시 | 부분 충족 | 특정 지역 실제 대 예측 시계열 그래프와 전체 테스트 MAPE | 실제 대 예측 시계열 그래프는 `output/sdlc/loop18/prediction/actual_vs_predicted.png`(A1 지점, fresh)로 있고, 예시 지표인 MAPE는 미재현(`README.md`가 MAE와 RMSE만 측정한다고 명시)이며 필수가 아니어서 177줄 판정에 전이하지 않는다. |
| 193 | 예시 | 범위 미확립 | 수급 불균형 지역 지도와 전후 기사 분포 변화(선택 사항) | 지도 표시 산출물은 unproven이고, 분포의 근거 자료로는 모드별 `ticks.csv`와 `reposition.csv`(hist)가 있다. |
| 195 | 맥락 | 해당 없음 | §7 제약 사항 제목 | 구조 제목이다. |
| 197 | 필수 | 충족 | 카카오 실데이터가 아닌 공개 또는 가상 데이터 사용 | `README.md`가 NYC TLC 2025년 1월 HVFHV 사용과 카카오 데이터 미사용을 밝히고, 원자료 해시는 `output/sdlc/loop18/baseline.json`에 있다. |
| 198 | 권장 | 충족 | TensorFlow 또는 PyTorch 활용 권장 | `module3_prediction/train_transformer.py`가 `torch`로 모델과 학습을 구현하며 계약 테스트 5건 통과(fresh)이다. |
| 199 | 권장 | 충족 | GPU 환경 활용 권장 | `output/sdlc/loop7/gpu-training.log`의 E0–E3 GPU 학습(hist)이며 이번 루프에서 GPU 학습은 하지 않았다. |
| 200 | 필수 | 충족 | H3, Geohash 등 공간 인덱싱 라이브러리 활용 | 위경도 입력을 받는 해당 경로인 픽스처 GPS 경로에서 h3 4.5.1로 155셀 매핑을 실행(fresh)했고, 기본 Python에 H3가 없어 이전에 기록된 고정 버전 의존성 `output/sdlc/preprocessing/deps`를 재사용했으며 새 클론 설치 검증은 주장하지 않고, 구역 ID 계약인 병행 TLC 학습 경로는 이 요구의 적용 대상이 아니다. |

## 집계

- 필수 14행 중 충족 13, 부분 충족 1 (164).
- 선택 1행 충족 (183), 해소 효과 자체는 미입증.
- 권장 2행 충족 (198, 199).
- 예시 7행 중 충족 2, 부분 충족 3 (188, 191, 192), 범위 미확립 2 (189, 193).
- 맥락 16행 해당 없음.
