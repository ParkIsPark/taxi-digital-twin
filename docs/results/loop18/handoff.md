# Loop 18 인계 — 감사 완료, 현재 제출 작업 트리 검증 경계

감사는 끝났고 제출 준비는 끝나지 않았다. 상세 내용은 [감사 문서](../../LOOP18_ASSIGNMENT_AUDIT.md)에 있다.

## 사용자가 확인할 지점

1. **원문 대조** [ASSIGNMENT_SOURCE.md](../../ASSIGNMENT_SOURCE.md)에서 임의의 줄을 골라 해당 대장의 행과 맞는지 본다. 대장은 [mission.md](mission.md), [deliverables.md](deliverables.md), [requirements.md](requirements.md), [optional-peer.md](optional-peer.md)다.
2. **증거 확인 하나** [evidence.json](evidence.json)의 `coverage`에서 비공백 190줄, 189행, 필수 60 충족과 16 부분 충족을 확인한다.
3. **증거 확인 둘** `git ls-tree --name-only HEAD`를 실행해 HEAD `cd99b39`에 7개 디렉터리가 없음을 확인한다.

## 남은 격차

| 격차 | 상태 |
|---|---|
| 제출 구조 | HEAD와 캐시된 `origin/main`에 7개 디렉터리 없음. 작업 트리에만 존재 |
| 원격과 새 클론 | 실제 원격의 현재 상태와 새 클론 전 과정 실행은 미검증 |
| 문서 추적 | `README.md`는 HEAD 대비 수정, `REPORT.md`와 노트북은 미추적 |
| 보고서 최신성 | `REPORT.md`의 절은 Loop 12까지, 이후 증명은 별도 문서 |
| M1 | 제공 클립과 Effect의 사용이 이동 구현과 구분되어 확인되지 않음 |
| 전후 시각 확인 | 보관 화면 두 장 재열람뿐, 새 쌍 실행 없음 |
| 정책 효과 | Loop 15 대기 14.6540→15.9528로 불리, 효과 미입증 |
| 외부 데이터 | 기상·교통·행사 열 전부가 E1 학습에 쓰이지는 않음 |
| 노트북 | 코드 셀 7개 문법만 이번 루프에 확인, 현재 판본의 전체 실행 없음 |
| TLC | 새 실행 없음, 과거 한정 모델을 불변식 근거로만 사용 |
| 범위 미확립 6행, 선택 미수행 3행 | 대장에 행별로 기록 |

## 판정을 읽는 법

- 필수 부분 충족 16항목은 로컬 기능과 범위 한계를 함께 적은 감사 판정이다. 배점이나 공식 채점이 아니다.
- 필수 76항목에는 겹치는 조항이 들어 있다.
- 기능 변경, 게시, 원문과 데이터 스냅샷 갱신은 없었다.

## 재현 명령

- `py -3 -m module3_prediction.forecast --input module2_preprocessing/module2_output/observed_features.csv --output-dir output/sdlc/loop18/prediction`
- 기대값은 n=77,490, MAE 4.2487, RMSE 5.9149다.

계획은 [감사 계획](../../superpowers/plans/2026-11-27-loop18-assignment-audit.md), 기록은 [VERIFICATION_LOG.md](../../VERIFICATION_LOG.md)에 있다. 승인 또는 수정 요청을 기다린다.
