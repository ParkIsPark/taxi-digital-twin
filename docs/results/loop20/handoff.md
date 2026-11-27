# Loop 20 제출 인계

## 후보
- 패키지 페이로드: `db3b9fe` (브랜치 `loop20-submission`, 트리 `f2c9be3`)
- 새 로컬 체크아웃에서 확인: 필수 디렉터리 7개 존재, README·REPORT·체크리스트 상대 링크 해석됨, 최종 PPTX가 원본과 바이트 일치(SHA-256 `2245bff8...f54e265`)
- 같은 내용이 [로컬 클론 검증 기록](candidate-proof.json)에 있음
- 이 문서는 인계 전용 후속 커밋에 포함됨

## 발표 자료
- 실제 PowerPoint에서 10장 렌더링 확인
- 편집 가능한 차트 3개와 내장 워크북 확인, 축은 0 기준, 텍스트가 영역 안에 들어감
- 증빙: [presentation-proof.json](presentation-proof.json), [scene-census.json](scene-census.json)

## 빠른 확인
1. [발표 자료](../../loop20/Taxi_Digital_Twin.pptx) 6–8쪽 열기
2. 예측 지표와 동일 입력 정책 사례 추적
3. 주장과 대조군 확인
4. [제출 체크리스트](../../LOOP20_SUBMISSION_CHECKLIST.md) 대조

## TLA 재실행
- Normal: 서로 다른 상태 193개
- 변형 구성과 대응 불변식: FutureFeature / CausalLearningInput, DescriptivePermit / PermitSeparated, EarlyEvaluation / EvaluationAfterLock
- 결과는 모델 경계 안에서만 유효

## 남은 일
- GitHub 최종 게시: 사용자의 대상 저장소 지정과 승인 대기

## 알려진 한계
- 실시간 GPS 미연동
- 제공 애니메이션·효과는 격리 미리보기에서 확인했고 메인 씬 통합은 미확인
- 인과 하류 HGB 체인 검증 미완

## 역할 (Pleum 경유)
- Fable 5.2: 계획·설계
- Carbon (`gemini-4-carbon`): 문안
- Terra: 구현
- Sol, Opus: 검토
