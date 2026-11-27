# 제출 검증 기록

## Loop 6 재현 결과

- 제출 기준 경로는 [data/](../data/), [module1_simulation/](../module1_simulation/), [module2_preprocessing/](../module2_preprocessing/), [module3_prediction/](../module3_prediction/), [module4_dispatch/](../module4_dispatch/), [notebooks/](../notebooks/), [docs/](./), [REPORT.md](../REPORT.md), [루트 README](../README.md)다.
- 클린 사본에는 Git 포함 후보만 있었고 복원 전 `Library`와 `Map`은 없었다. 공식 아카이브를 복원해 702개 경로의 GUID를 확인했다. H3는 7,440행, module3 HGB는 MAE 4.248748와 RMSE 5.914875, module4 CLI 결과는 1.0 / 1.261855 / 1.5였다. 클린 사본에서 정적 정책 폴백을 포함해 노트북 코드 셀 7개를 확인했다.
- Unity 6000.3.27f1에서 OFF·ON과 레거시 기준선 스모크가 모두 종료 코드 0이었다. 앞선 실행에서 `SearchInit.IndexationOnStartup` 오류가 재현됐고 필터는 해당 스택에만 한정했다. 클린 사본의 일반 HDRP 렌더는 육안 확인을 통과했다. 선택적인 초기 정책 카메라 이미지는 화면 잡음이 있어 검증 근거로 쓰지 않았다. 정책 실행의 원시 로그와 CSV는 [output/sdlc/loop6-unity](../output/sdlc/loop6-unity/)에 있으며, 제출용 실행 매니페스트는 [policy_run_manifest.json](results/policy_run_manifest.json)이다.
- TLC 직접 실행에서 정상 모델은 241개 상태를 탐색하고 종료 코드 0을 반환했다. 결함 가드 3개는 각각 종료 코드 12를 반환했다.

## 정책 비교와 남은 한계

산출물: [목표 요약 JSON](results/policy_objective_summary.json) · [구역별 비교 CSV](results/policy_zone_comparison.csv) · [정책 비교 CSV](results/policy_comparison.csv) · [정책 비교 그림](figures/policy_comparison.png).

| 지표 | OFF | ON |
|---|---:|---:|
| 요청 | 24 | 24 |
| 픽업 | 5 | 5 |
| 미픽업 | 19 | 19 |
| 완료 | 3 | 2 |
| 전체 요청 평균 관측 대기, 22:30 마감 기준(시뮬레이션 분) | 417.714 | 428.770 |

판정은 미픽업이 적은 쪽을 우선하고, 동률이면 **모든 요청의 평균 관측 대기**가 짧은 쪽을 택한다. 요청 24건을 짝지어 원시 CSV에서 대기를 독립적으로 재계산해 두 평균과 ON의 11.056분 증가를 재현했다. 미픽업 요청은 22:30까지의 대기만 반영하며 그 이후는 추정하지 않았다. 픽업된 요청의 대기 중앙값은 51.833 시뮬레이션 분 늘었다. 별도 지표인 **비수익 주행 거리**는 240.732 Unity 단위 늘었으며, 시간 지표가 아니다.

운행과 재배치가 모두 없는 쌍도 유효한 입력으로 받아들였고, 독립 스모크도 유지했다. 두 실행의 세션·해시·날짜·시드·fraction은 일치했으며, 이 다섯 출처 항목을 하나씩 변경한 테스트는 모두 거부됐다. 마감 시각을 변경한 입력도 로더의 고정 마감 가드에 의해 거부됐다.

고정 정책 설정은 단계 0.1, 상한 1.5, 목적지 임계값 0.15다. 파라미터 스윕과 정책 최적화는 수행하지 않았다. ETA 318 > 30, 대상 집단 불일치, 희소한 조건에서 0 기준선의 우세, 경계 시각의 소폭 보정은 남아 있다.

## 프로젝트 모델 정책과 독립 검토

프로젝트 기본 모델은 `gpt-6.2-sol`이다. Goldfish 초기 검토는 Pleum `gpt-6.2-sol` 경로를 사용했다. 갱신 전 전체 검토는 Pleum `gpt-6.2-astra`로 진행했고, 핵심 발췌는 `gemini-4-neon`과 `claude-fable-5-2`가 각각 독립 검토했다. Fable은 HGB 결과의 보수적 해석을 권고했다. 원문은 XGBoost를 모델 예시에 포함하며 MAPE를 필수로 요구하지 않는다. Neon이 지적한 마스킹 현상은 실제 CSV 수치에서 확인되지 않았다. 초기 검토에서 Neon은 Responses 503과 Chat 길이 제한을, Fable은 Responses 미완료와 524를 겪으나 두 모델 모두 33 KiB 입력의 Chat `low` 경로에서 응답을 완료했다.

전체·발췌 검토 뒤 통계만 대상으로 Goldfish를 별도로 재실행했다. 실제 Pleum `gpt-6.2-astra`, `gemini-4-neon`, `claude-fable-5-2` 세 모델 모두 발췌 자료로 산술을 확인했다. Neon과 Fable이 남긴 날짜·관측 구간의 불확실성은 로더의 고정 마감 가드와 마감 시각을 직접 변경한 입력의 거부 테스트로 해소했다. 새 읽기 전용 검토 스크립트 [pleum_readonly_review.py](../scripts/pleum_readonly_review.py)에서 Neon과 Fable은 모두 HTTP 200, 요청 모델명과 정확히 일치하는 응답, 종료 코드 0을 기록했다. 요청 폴백 경로는 [AGENTS.md](../AGENTS.md)에 기록돼 있다.

보존하는 제출 기록은 [REPORT.md](../REPORT.md)와 이 문서다. 원시 검토 대화는 로컬 전용으로 제출물에 포함하지 않으며, 보존 보고서에는 비밀정보를 넣지 않는다.

로컬 검토 대화 기록: [Astra 과제 검토](../output/sdlc/loop6-submission/astra-assignment.txt) · [Goldfish Astra](../output/sdlc/loop6-submission/goldfish-astra.txt) · [Goldfish Neon 발췌](../output/sdlc/loop6-submission/goldfish-neon-short.txt) · [Goldfish Fable 발췌](../output/sdlc/loop6-submission/goldfish-fable-short.txt).
