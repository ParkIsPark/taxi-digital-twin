# Loop 19 사용자 검증

## 상태

로컬 브랜치 `loop19-submission`이 준비되었습니다. 이 브랜치는 로컬 전용이며 아직 게시되지 않았습니다. 다음 루프는 사용자 검증이 끝난 뒤에 시작합니다.

## 검증 절차

1. 과제 에셋을 복원합니다.

   `py -3 scripts/import_course_assets.py '<ZIP 경로>'`

2. Unity 6000.3.27f1에서 프로젝트를 열고 `TaxiDemandCity` 씬을 Play 합니다.
3. 정책은 기본값 OFF로 시작합니다. 화면의 P1, P2, P3 버튼으로 각 정책을 켜고 동작을 확인합니다.

## 범위 주의

- 일반 Play: 예측을 자동으로 실행하고 README에 적힌 기본값을 선택합니다.
- E1: 동결된 평가 조건입니다. 저장된 증거는 이 조건에서 쌍으로 비교한 결과입니다.
- 일반 Play는 실시간 실행이므로 수치가 저장된 증거와 동일하게 재현되지 않을 수 있습니다.

## 증거 파일

- [visual-pair.png](visual-pair.png): 쌍 비교 화면
- [visual-evidence.json](visual-evidence.json): 시각 증거 메타데이터
- [course-kickboard-after.png](course-kickboard-after.png): 과제 에셋 복원 후 화면
- [clean-clone-proof.json](clean-clone-proof.json): 클린 클론 검증
- [peak-metadata.json](peak-metadata.json): 피크 메타데이터
- [contract-statechart.mmd](contract-statechart.mmd): 계약 상태 차트
- [loop19_policy_summary.json](loop19_policy_summary.json): 정책 요약
- [LOOP19_ASSIGNMENT_AUDIT.md](../../LOOP19_ASSIGNMENT_AUDIT.md): 과제 감사 문서

## 결과 요약

### 실제 데이터 쌍 비교 (E1)

- 실제 요청 38건이 모두 픽업되었습니다.
- 평균 경과 대기 시간(분)은 15.75에서 15.53으로 낮아졌습니다.
- 비영업 이동(시뮬레이션 단위)은 1.22% 줄었습니다.
- 2025-02-15는 쌍 비교 호출 21건에서 개선되었고, 2025-02-16은 쌍 비교 호출 17건 전체가 동률이었습니다.
- 기본 설정은 변경하지 않았습니다.

### 별도 HGB 피크 결과

- HGB의 30분 호출 합계 MAE는 42.54에서 28.62로 낮아졌습니다 (n=1716, 시점 발행 윈도 기준). 자세한 내용은 [peak-metadata.json](peak-metadata.json)에 있습니다.
- 이 결과는 위 쌍 비교와 분리된 별도 평가입니다.

## 한계

- 실제 스트리밍 GPS는 사용하지 않았습니다.
- 공급자 가용성 정보는 알려진 값이 없어 반영하지 않았습니다.
- 브랜치는 로컬에만 있으며 게시되지 않았습니다.

## 다음 단계

사용자 검증을 기다립니다. 검증 결과를 받기 전에는 다음 루프를 진행하지 않습니다.
