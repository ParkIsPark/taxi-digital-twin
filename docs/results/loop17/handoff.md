# Loop 17 인계 · 사용자 확인 항목

상세는 [record.md](record.md).

## 결과 두 줄

| 날짜·시각 | E1 | 후보 | 분류 |
|---|---|---|---|
| 02-08 11:55 | 시작 없음 (B1 0.073452 < 0.08) | Taxi01 A2→B1 (B1 0.080341) | 목표 하한 통과 |
| 02-12 07:15 | Taxi03 C3→C2 | Taxi03 C3→A1 | 목적지 순위 변경 |

## 확인 방법

1. [summary.json](summary.json)의 `days` 두 항목이 위 표와 같은지 본다.
2. [calls.csv](calls.csv)에서 호출 ID를 본다. 02-08은 9번(Taxi02→03, 대기 6.255→12.145), 02-12는 2번(Taxi03→02, 대기 27.436→18.826).
3. 합계는 45건이며 대기 합은 +6.031분, 호출당 +0.134분이다.
4. 상태도는 [formal-statechart.mmd](formal-statechart.mmd)와 [formal-DoubleCommit.mmd](formal-DoubleCommit.mmd)에서 확인한다.
5. 실행 증거는 `../../../output/sdlc/loop17/`에 있다.

## 알아둘 점

- 새 캡처 8회 성공, OFF/ON 44건 비교에서 run.csv의 session_id만 제외하고 바이트 일치, 트레이스 720행 검증, TLC 정상 통과와 변이 4종 반례 재현.
- Sol과 Opus 검수 모두 종결.
- 분기 시점의 결정 사유는 확인됨. 이후 대기 차이는 연관 관찰.
- 예측·정책·UI 변경 없음, E1 유지. UI 검증은 하지 않음.
- Unity는 닫힌 상태이며 남은 에디터나 서비스 없음.
- 후속 루프 없음. 사용자 확인을 기다림.
