# Loop 17 기록 · 배차 차이 귀인

이 기록은 요약, 호출별 자료, 상태도 두 개를 근거로 삼는다([summary.json](summary.json), [calls.csv](calls.csv), [formal-statechart.mmd](formal-statechart.mmd), [formal-DoubleCommit.mmd](formal-DoubleCommit.mmd)). 실행 증거는 출력 폴더에 있다(`../../../output/sdlc/loop17/`).

## 진행 순서

의도·설계·역할 → 계측(배치 전용 선택 플래그 `-taxiLoopDecisionTrace`, 기본 OFF) → Unity 수정과 결과 → TLA·상태도 → Sol·Opus 독립 종결 → 사용자 검토.

## 역할

| 역할 | 모델 | 담당 |
|---|---|---|
| Fable | claude-fable-5-2 | 계획, 기록 |
| Terra | gpt-6.1-terra | 구현, 정형 |
| Sol | gpt-6.2-sol | 독립 검수(종결) |
| Opus | claude-opus-5-5 | 독립 검수(종결) |
| Codex | 오케스트레이터 | 잠금 보유, 실제 테스트 실행 |

## 실행 사실

- 러너는 계획안의 Python이 아닌 .ps1이며 `-TraceMode off/on`으로 실행했다.
- 공유 잠금은 오케스트레이터가 보유했다. Unity는 처음에 닫혀 있었고 끝난 뒤에도 닫혀 있다. 남은 에디터나 서비스는 없다.
- 첫 Unity 실행은 CS0117(TrimEndingDirectorySeparator, 컴파일러 비호환)로 재생 전에 실패했다. 해당 API를 제거했고 실패분은 `../../../output/sdlc/loop17/compiler-rejected-off`에 보관했다.
- 재시도에서 두 캡처 모드는 같은 컴파일된 Assembly-CSharp SHA(`78764df2...1611d`)를 썼다.

## 게이트 결과

- 새 캡처 8회 모두 성공.
- OFF/ON 4쌍 × 11파일 바이트 일치. 정규화 대상은 run.csv의 session_id 하나.
- 과거 loop16 캡처 대비 44건 일치는 별도 기준으로 집계.
- 트레이스 720행(사례당 180행)을 실제 ETA CSV·시작 CSV와 대조. 시작/ETA 행 수는 E1이 31·54, 후보가 32·53이다.
- 런타임 증거 해시 24개. 귀인 전에 캡처 해시를 다시 확인.
- 메모리 내 프로브로 틱 누락, 잘못된 시작, 잘못된 어셈블리 다이제스트, 오래된 ETA CSV가 거부됨을 확인. UI 검증은 하지 않았다.

## 정형 검증

TLA 범위는 2틱, 택시 2대, 목적지 2곳이다. 정상 설정은 146 생성/31 고유, 깊이 3, 오류 없음. 변이는 계획의 3개 범주를 4개 설정으로 나누어 실행했다.

| 변이 | 위반 불변식 |
|---|---|
| TraceMutates | Noninterference |
| RankMutates | DeterministicOrder |
| MissingTrace | TraceCorrect |
| DoubleCommit | AtMostOne |

상태도는 정상 설정이 [formal-statechart.mmd](formal-statechart.mmd), 이중 커밋이 [formal-DoubleCommit.mmd](formal-DoubleCommit.mmd)이다. TLC 로그 요약은 [summary.json](summary.json)의 `tla` 항목.

## 귀인

**2025-02-08 11:55 (분 715)** — 이전 공통 시작 0건, 사전 상태 공유.
- E1: 시작 없음. B1 부족분 0.073452로 하한 0.08 미만.
- 후보: B1 0.080341로 하한 통과. Taxi01 A2→B1 시작, ETA 7.495, 실제 도착 시뮬레이션 분 722.671.
- 배정·픽업이 처음 달라진 호출은 9번(C1)이다. 배정 시각은 같고 Taxi02→Taxi03, 대기 6.255→12.145분.
- 일일 대기 합 차이 +35.676분(21건).

**2025-02-12 07:15 (분 435)** — 이전 공통 시작 2건, 직전 이벤트 동일.
- 두 군 모두 Taxi03이 C3에서 출발. E1은 C2(C2 1위, A1 3위), 후보는 A1(A1 1위, C2 2위).
- 도착 439.079 대 453.231.
- 처음 달라진 호출은 2번(B2)이다. Taxi03→Taxi02. 후보 배정 시각 452.332는 Taxi03 도착 전. 대기 27.436→18.826분.
- 일일 대기 합 차이 −29.645분(24건).

**합계** 45건, 이벤트 기준 대기 합 +6.031분, 호출당 +0.134분. 모든 호출이 픽업됨. 이전 공통 시작 수는 원시 재배치 시작 행과 대조해 확인했다.

## 결론과 한계

- 분기 틱의 즉시 결정 사유는 트레이스로 확인했다.
- 이후 배정·대기 차이는 연관 관찰이며 인과로 주장하지 않는다.
- 예측·정책·UI 변경 없음. 기존 E1 유지. 후속 루프 없음.
- 범위는 2일, 3대, 동결 scale이며 일반화하지 않는다.

## 회고

첫 전체 재생과 증명 전에 실제 Unity 스크립트 컴파일러 API와 샘플 스키마를 먼저 확인한다. 규칙 변경은 없다.
