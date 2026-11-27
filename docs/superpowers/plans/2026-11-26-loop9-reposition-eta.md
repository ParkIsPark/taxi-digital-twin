# Loop 9 사전 SDLC 실행 계획

- [ ] 승인 범위를 고정한다. 기존 지도·씬·속도·시계 설정을 유지하고 2025-01-27/28/29 각각 OFF vs P3-30을 실행한다. 27일은 Loop 8 재검증용, 28~29일만 평가용으로 사용한다. 전 후보 탈락은 정상이며 스케일 변경·여유계수 튜닝·주행 중단을 추가하지 않는다. 사전 Fable 자문(`output/sdlc/loop9/fable-design-advice.md`)의 추정/실측 구분을 유지한다.

## 병렬 구현 몫 — 파일별 단일 소유

- [ ] **A — Unity (`LaneDrive.cs`, `TaxiDemandSimulation.cs`, `TaxiPolicyLoop.cs`)**: 기존 `Advance` 운동학을 공유하는 고정스텝 shadow를 만들고, 충돌·교통 차량 및 라이브 상태 변경 없이 실제 출발 상태에서 동일 경로를 재생한다. 가감속·경로 제한·종단/도착 판정을 공유하고, 명목 ETA는 스텝 수 × 고정 dt × 시뮬 분/초로 산출한다(틱 스냅 실측과 구별). 유효 경로의 ETA가 **≤30분**이면 통과시키고, 검사한 바로 그 경로를 실제 `Begin`에 전달한다. 목적지 우선순위와 fleet 순서를 유지하며 탈락 시 다음 쌍을 검사하고 tick당 최대 한 건만 시작한다. 22:30 종료까지 모든 결정에 같은 제한을 적용하고 종료 시 미도착을 기록한다. 명시적 실험 날짜로 날짜 메타데이터와 요일 플래그를 계산한다. 평가와 분리된 Jan27 unclamped P3 진단 모드를 제공한다. 기존 CSV 호환성을 유지하며 별도 진단에 경로 거리·자유주행 기준·무교통 ETA·출발/도착 시각·실측 초과/미도착, 합류/교차로/추종/경로 제동/자유주행 프레임, 런타임 속도·시계 배율·고정 dt·틱 스냅을 남긴다.
- [ ] **B — 입력·비교·실행 (`module3_prediction/export_replay_forecasts.py`, `scripts/compare_taxi_policy.py`, `scripts/run_loop9_eta.ps1`)**: frozen E1 단일 동결본으로 날짜별 replay CSV를 내보내고 각 날짜의 TLC(뉴욕 택시 데이터) 호출 CSV와 기존 counts를 확인한다. 모델 선택/학습 경계와 예측 as-of를 검증하고 평가일로 재학습·선택하지 않는다. 페어는 정책과 출력 위치를 제외한 호출·관측·예측·seed·sample fraction·씬·실행 인자를 일치시킨다. comparator에 필수 날짜를 두고 양쪽 메타데이터와 실제 입력 바이트 SHA-256을 대조해 불일치 시 실패시킨다. 모든 호출의 관측 경과 대기를 `승차 시각 − 호출 시각`, 미승차는 `1350 − 호출 시각`으로 집계한다. 아래 명령의 CLI를 구현 계약으로 제공한다.
- [ ] **C — 형식 검증 (`formal/reposition_eta/*`)**: `RepositionETA.tla`와 `Normal.cfg`, `Boundary30.cfg`, `NoGate.cfg`를 작성한다. 상태 배타성, 재배치 중 배차 금지, OFF/대기열 차단, tick당 최대 1건, inbound 일관성, 첫 적격 쌍 또는 무변경, 시작 ETA ≤30을 검사한다. 경계 구성에 정확히 30과 직후 탈락 및 다음 후보 선택을 실제 도달 상태로 포함한다. NoGate는 게이트만 제거해 시작 불변식 반례를 얻는다. pstack 그래프와 재생 가능한 증거 생성 스크립트(`verify.ps1`)를 같은 디렉터리에 둔다. 모델은 추상 결정 논리만 증명하며 실제 운동학·교통·30분 도착 보장은 주장하지 않는다.
- [ ] **D — 문서 (`REPORT.md`, `README.md`, `docs/VERIFICATION_LOG.md`)**: 실행법, 원시 증거 링크, 명령/종료 상태와 날짜별 판정표 틀을 작성하고 두 검증 묶음 뒤 실측으로 채운다. A/B/C 소유 파일은 수정하지 않는다.

## 통합 후 검증 두 묶음

- [ ] **묶음 1 — Unity·데이터·페어**: 루트에서 `pwsh -File scripts/run_loop9_eta.ps1`로 기존 Unity 배치 빌드/실행 설정을 사용해 입력 내보내기, Jan27 OFF 반복 및 unclamped P3, 무교통 parity/경계 검사, 3일 페어를 실행하도록 한다. runner는 실제 Unity 명령과 모든 인자를 기록하고 실패를 전파한다. 날짜마다 `python scripts/compare_taxi_policy.py --date <YYYY-MM-DD> --off <OFF-출력> --on <P3-30-출력>`을 호출한다. 합격: 날짜·counts·실제 해시 일치, OFF 반복 events 바이트 일치, 무교통 shadow와 실제 도착 스텝 일치, 30분 포함/초과 배제 및 다음 후보 선택, 모든 시작의 ETA ≤30. 전부 탈락한 날짜는 OFF/P3-30 events 바이트 일치. Jan27 기존 unclamped P3 경로와 OFF/P3 미승차 17/19(21건)를 재현하고 기존 약 308/534분과 약 512/718 units를 원시 행과 대조한다. 거리×5/16은 최고속 자유주행 기준으로만 표시하고 스냅을 따로 반영한다. 같은 경로의 무교통 운동학과 실측 차이 및 프레임 분류를 기록하고 스냅 보정 후 프레임 합계를 실측과 대조한다. 교통 실측 30분 초과와 cutoff 미도착은 분리 집계하며 ETA 게이트 실패로 바꾸지 않는다.
- [ ] **묶음 2 — 모델·증거 대조**: `pwsh -File formal/reposition_eta/verify.ps1`로 각 구성에 `java -cp <tla2tools.jar> tlc2.TLC -config <구성.cfg> RepositionETA.tla`를 실행하고 pstack 그래프를 생성한다. 합격: 정상/경계는 불변식 위반 없이 완료하고 경계 도달 증거가 있으며, NoGate는 의도한 ETA 시작 위반 반례로만 실패하고 그래프에서 반례 경로를 추적할 수 있다. C# 조건과 모델 술어를 대조하고 원시 events/reposition/fleet/run/ticks 및 진단 CSV에서 날짜별 지표와 시작·초과·미도착을 독립 재계산해 보고값과 일치시킨다.

## 판정·최종 게이트

- [ ] 날짜별 `(미승차 건수, 전체 호출 평균 관측 대기)`를 작은 값 우선으로 사전식 비교한다. 27일은 회귀 결과만 표시하고 28~29일 승/무/패를 각각 공개한다. 평가일 모두 비열세이고 적어도 하루 우세일 때만 개선으로 기록한다. 전부 동률은 효과 없음이며, 패배를 평균으로 상쇄하거나 통계적 유의성을 주장하지 않는다. 검증 합격과 정책 성과는 분리한다.
- [ ] 두 묶음과 문서가 완성되면 구현과 독립된 Fable·Astra에 각각 동일한 코드·명세·원시 증거로 최종 리뷰를 요청한다. ETA/실주행 동일 경로, 입력 누수·매칭, 판정 및 증거 한계를 각각 확인받고 차단 이슈는 수정 후 영향 묶음과 리뷰를 다시 통과시킨다.
- [ ] 이후 사용자 테스트 게이트에 재실행 명령, 3일 페어와 Jan27 재현 증거, 두 리뷰 및 알려진 한계를 제출한다. 사용자가 동일 조건·30분 추정 게이트·판정 규칙을 확인하기 전 최종 인수로 표시하지 않는다. 착수에 별도 승인은 요구하지 않는다.

## 실제 실행 명령과 증거

저장소 루트에서 아래 명령을 사용한다. 이 명령은 기존 계획의 실행 예시를 대체한다. 재실행마다 새 출력 디렉터리를 지정한다. 로컬 CUDA, Loop7 기준 건수와 체크포인트, TLC 1월 원본 데이터가 필요하다.

```powershell
pwsh -File scripts/run_loop9_eta.ps1 -OutputRoot output/sdlc/loop9/replay
py -3 scripts/compare_taxi_policy.py --run-dir "<페어 디렉터리>" --sim-date "<YYYY-MM-DD>" --expected-forecasts "<예측 CSV>" --expected-calls "<호출 CSV>" --expected-observations "<관측 CSV>"
pwsh -File formal/reposition_eta/verify.ps1 -Runner "<statechart.ts>" -OutPrefix "<새 폴더>"
```

입력 러너와 비교기를 각각 검증했다. 비교기는 마운트한 실제 산출물을 사용했다. Unity 8개 실행은 동일한 서비스 플래그로 직접 배치 실행했다. 씬은 v16이며 Unity 1초당 시뮬레이션 5분을 유지했다.

- 시작 기준은 같은 경로의 무교통 ETA가 30분 이하인 경우다. 실제 도착과 소요 시간은 별도 지표로 집계한다.
- 2025-01-27은 기존 상한 없는 실행을 재현했다. 반복 기준군은 이벤트·재배치·플릿 산출물이 바이트 단위로 일치했다. 정책군은 2건을 시작해 모두 도착했고 실제 소요 시간은 308.334분과 533.834분으로 모두 30분을 넘었다.
- 01-28과 01-29는 신규 평가일이다. 상한 적용 결과 01-27~29의 시작과 도착은 모두 0건이었고 거절은 각각 46건, 60건, 45건이었다. 날짜별 기준군과 정책군의 이벤트 바이트가 일치했다. Unity 평가 경로의 무교통 ETA는 모두 83.5분 이상이어서 30분 수락 사례는 실행되지 않았다.
- 30분 수락은 TLA `Boundary30`에서만 확인했다. 남은 예산 30에서 ETA 31 후보를 제외하고 ETA 30 후보를 시작했다. TLC `Normal`은 고유 상태 3001개, `Boundary30`은 4개를 오류 없이 탐색했다. `NoGate`는 첫 결정에서 `EtaStartWithinBudget` 위반을 재현했다. 이 결과의 범위는 해당 입력의 시작 판단이며 일반적인 정책 효과나 교통 상황에서의 30분 도착을 보장하지 않는다.

비교와 도착 증거는 `docs/results/loop9_eta_comparison.csv`, `docs/results/loop9_eta_diagnosis.csv`에 있다. 형식 검증 절차와 로그는 `formal/reposition_eta/README.md`, `output/sdlc/loop9/formal-verified/`에서 확인한다. 루프 종료 후 사용자 확인을 받으며 추가 설계는 진행하지 않는다.
