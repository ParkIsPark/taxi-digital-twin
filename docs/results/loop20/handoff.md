# Loop 20 제출 인계

## 제출 저장소
- https://github.com/ParkIsPark/taxi-digital-twin (`main`)

## 발표 자료
- [Taxi_Digital_Twin_Walkthrough.pptx](../../loop20/Taxi_Digital_Twin_Walkthrough.pptx): 15장, 네이티브 차트 2개(8·14장)
- 증빙: [walkthrough-proof.json](walkthrough-proof.json), [scene-census.json](scene-census.json)

## 빠른 확인
1. [발표 자료](../../loop20/Taxi_Digital_Twin_Walkthrough.pptx) 8·13·14장 열기
2. 예측 지표와 동일 입력 정책 사례 추적
3. 주장과 대조군 확인
4. [제출 체크리스트](../../LOOP20_SUBMISSION_CHECKLIST.md) 대조

## TLA 재실행
- Normal: 서로 다른 상태 193개
- 변형 구성과 대응 불변식: FutureFeature / CausalLearningInput, DescriptivePermit / PermitSeparated, EarlyEvaluation / EvaluationAfterLock
- 결과는 모델 경계 안에서만 유효

## 확인된 기술적 범위
- 실시간 GPS 미연동
- 제공 애니메이션·효과는 격리 미리보기에서 확인했고 메인 씬 통합은 미확인
- 인과 하류 HGB 체인 검증 미완

## 역할 (Pleum 경유)
- Fable 5.2: 계획·설계
- Carbon (`gemini-4-carbon`): 문안
- Terra: 구현
- Sol, Opus: 검토
