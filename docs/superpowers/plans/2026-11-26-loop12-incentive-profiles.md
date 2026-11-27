# Loop12 인센티브 프로필 — 승인 동결 계획

이 문서는 실행 전 확정 사항만 기록한다. 아래 명령은 후속 작업용이며 이번 문서 작성에서는 실행하지 않는다. C#·프로덕션 코드와 기본 토글은 변경하지 않는다.

## 1. 비교군과 입력

| 군 | 기존 C# 설정 | 출력 루트 |
|---|---|---|
| OFF | preset 0, 재배치 없음 | `loop12/control` |
| P3/30 | preset 3, ETA 30분, 잔여 필터 끔 | `loop12/control` |
| Loop11/30 | preset 3, ETA 30분, 기존 도착 후 잔여 필터 켬 | `loop12/remaining` |
| P3/15 | preset 3, ETA 15분, 잔여 필터 끔 | `loop12/short` |

Loop11은 `eta ≤ 5i`인 버킷의 합에서 목적지 유휴·유입을 빼고 `0.08` 이상인지 검사하는 기존 경로를 재현한다. 후보 순서도 유지한다. ETA15는 결과를 보기 전에 30분 예측창을 2로 나눈 값으로 고정했다. 1월 중앙값이나 2월 결과로 조정하지 않는다. Fable과 Astra의 교차 검토를 반영했다. Carbon의 이동비용 가드·잔여 필터와 ETA15의 결합·대체 차량 선택은 채택하지 않는다. 근거: `output/sdlc/loop12/cross-fable.md`, `output/sdlc/loop12/cross-astra.md`, `output/sdlc/loop12/carbon-ideas.md`, `docs/results/loop11_comparison.csv`.

공식 TLC HVFHV 2025년 2월 자료의 2025-02-01~07만 평가한다. seed `1907`, 표본율 `.002`, 출발·도착 모두 기존 9지점, 차량 3대, scale `0.23251647577353432`, 기존 동결 E1 가중치를 사용한다. 재학습·조정 없이 as-of `t−5` 관측까지 사용한다. 날짜마다 호출·예측·관측을 한 번 준비해 네 군이 공유한다.

## 2. 준비 및 검증

- `scripts/prepare_loop12_counts.py`: 기존 counts를 수정하지 않고 새 파일에 원본 뒤로 2월 첫 7일의 완전한 관측을 추가한다. 누락·중복을 검사하고 원본 접두 구간의 행·순서·값이 일치하는지 검증한다. 연장 입력으로 1월 30·31일 예측이 기존 Loop10 입력과 일치하는지 확인한다.
- `scripts/run_loop10_scale.ps1`: `-Dates`, `-MaxRepositionMinutes`, `-PolicyOnly`만 추가한다. 생략 시 기존 동작을 보존한다. 기대 상한을 실행 검증에 연결하고, 잔여 필터와 30분 아닌 상한의 조합은 실행 전에 거부한다.
- `scripts/summarize_loop12_profiles.py` 및 `formal/incentive_profiles/`: 상한 비교와 잔여 필터 비교를 분리하고 OFF 대조 및 판정 규칙을 검사한다. ETA 5·15·30분 정각과 직후, 잔여량 `0.08`, `min(상한, 1350−t)`, 후보 거절 후 다음 후보 출발, 요청 시각 600·960·1140 경계, 미승차 절단 대기를 검증한다.
- Unity 실행 전에 공식 원본, 원본·연장 counts, E1 가중치, 날짜별 호출·예측·관측 및 틱별 요청 수, 실행 설정·코드의 SHA-256 목록을 `loop12/frozen-manifest.json`에 동결한다. 날짜별 네 군의 입력 해시와 틱별 요청 수가 같아야 실행할 수 있다. C# 무변경을 diff로 증빙하고 결정성 확인만을 위한 반복 실행은 하지 않는다.

## 3. 후속 실행 명령과 완료 조건

아래는 신규 스크립트와 추가 옵션의 계획된 호출 계약이다. 기존 자료 경로 인자는 기존 러너 방식으로 전달하고, 날짜별 호출은 반드시 동결 목록의 입력을 참조한다.

1. `python scripts/prepare_loop12_counts.py --start 2025-02-01 --end 2025-02-07 --seed 1907 --sample-fraction .002 --output loop12/inputs/counts.csv`
2. 2월 1일부터 7일까지 날짜 우선으로 순회한다. 각 날짜 `$d`에서 아래 네 명령을 순서대로 호출한다. `-OutputRoot`는 계획상 루트 표기이며 실제 호출에서는 기존 러너의 출력 인자 이름을 사용한다. `-PolicyOnly` 값은 아래 군 식별자로 연결한다.

   ```powershell
   & ./scripts/run_loop10_scale.ps1 -Dates $d -PolicyOnly OFF       -MaxRepositionMinutes 30 -OutputRoot loop12/control
   & ./scripts/run_loop10_scale.ps1 -Dates $d -PolicyOnly P3        -MaxRepositionMinutes 30 -OutputRoot loop12/control
   & ./scripts/run_loop10_scale.ps1 -Dates $d -PolicyOnly remaining -MaxRepositionMinutes 30 -OutputRoot loop12/remaining
   & ./scripts/run_loop10_scale.ps1 -Dates $d -PolicyOnly P3        -MaxRepositionMinutes 15 -OutputRoot loop12/short
   ```

3. `python scripts/summarize_loop12_profiles.py --root loop12 --manifest loop12/frozen-manifest.json --end-minute 1350`

Unity Editor 락 아래 실제 Unity 실행 28건을 직렬로 처리한다. 루트 안에서도 날짜·군별 세션과 출력 디렉터리를 분리한다. 성공 증거는 Unity 종료 코드 `0`, 날짜·군·유효 상한·필터·종료분이 맞는 `run.csv`, Editor 로그, `events.csv`, `fleet.csv`, `reposition.csv`, `eta_candidates.csv`, `remaining_demand_candidates.csv`의 해당 군 로그 계약 충족과 동결 입력 일치다. 적용되지 않는 로그는 그 사유를 기록한다. 네 군 모두 검증된 날짜에만 완료 표시를 남기고 재개 시 그 날짜만 건너뛴다. 불완전 블록의 기존 증거는 보존하고 완료로 세지 않는다. 지표 열람 뒤 선택적 재실행은 금지한다.

준비·러너·집계의 종료 코드는 검증 성공 `0`, 실행 또는 증거 검증 실패 `1`로 정의한다. Unity의 원래 종료 코드는 별도 보존한다. 종료 코드가 0이어도 로그나 해시가 불완전하면 증거 무효로 처리한다. 집계는 28건 검증이 끝나면 정책 통과 여부와 관계없이 `0`을 반환한다. 무효 증거 또는 미완료 블록이 있으면 `1`과 사유를 남기고 정책 판정을 보류한다.

## 4. 사전등록 판정 및 보고

모든 지표의 종료는 기존 합의대로 **22:30 (`EndMinute=1350`)**이다. Astra의 정오 해석은 영문 오기에 따른 것으로, 정오 스냅숏이나 정오 게이트를 쓰지 않는다. 전체 호출 평균 대기는 승차 호출의 실제 대기와 미승차 호출의 `1350−요청분`을 모두 포함한다. 공차거리는 종료까지 `PickupUnits + RepositionUnits`다.

- **일별:** Loop11/30과 P3/15 각각 `(22:30 미승차 수, 전체 호출 절단 평균 대기)`가 같은 날 OFF 대비 사전식으로 작거나 같고, 공차거리 합이 같은 날 P3/30 대비 엄격히 작아야 통과한다. 반올림 전 값으로 비교한다.
- **권고:** 7일 전부 일별 통과하고 풀링 서비스 `(미승차 총수, 전체 대기 합 ÷ 전체 호출 수)`가 OFF 대비 사전식으로 엄격히 작아야 한다. 둘 다 충족하면 더 짧고 단순한 P3/15, 하나만 충족하면 해당 군, 모두 미충족이면 변경 없음이다. 유효한 증거의 정책 실패와 증거 무효에 따른 보류를 구분한다.
- **기술 통계:** 네 군의 일별·전체 결과, OFF 및 P3/30 대비 차이와 두 변형의 직접 차이를 공개한다. OFF 대비 공차거리 차이는 별도 표로 제시하며 게이트가 아니다. 요청 시각 기준 AM `[420,600)`, PM `[960,1140)`, 기타와 평일·주말을 분리한다. 빈 코호트는 `NA`이며 주말 2일은 기술 통계로만 해석한다. 요청 기반 코호트에 재배치 거리를 임의 귀속하지 않는다. 노출은 출발·도착·cutoff 건수를 포함하고 일평균 출발 3회 미만은 ‘실질 OFF’로 병기하되 판정에는 쓰지 않는다. 서비스 최악일과 P3/30 대비 공차 절감이 가장 작은 날을 공개하며, 하루씩 제외한 집계는 참고용이다.

최종 독립 Fable 검토에서 동결 목록, 28건 실행 증거, 집계와 판정의 재계산 및 무변경 증빙을 확인한 뒤 결론을 기록한다. 결론은 지정 7일·차량 3대·동결 scale에 한정한다.
