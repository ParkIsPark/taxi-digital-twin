# Loop 20 제출 기준 대조

기준: [과제 원문 §2·5·6·7](ASSIGNMENT_SOURCE.md), [Loop 19 감사](LOOP19_ASSIGNMENT_AUDIT.md). 상태는 로컬 증거의 범위를 뜻합니다.

## M1 · 디지털 트윈

| 요구사항 | 범위와 저장소 근거 | 상태 |
|---|---|---|
| 3×3 도시와 필수 객체 | [정적 인벤토리](results/loop20/scene-census.json): 승객 5명, 택시 3대, 세단·SUV·밴·픽업 각 5대, 자율주행차 1대, 장애물 2개에 해당하는 필수 이름이 모두 활성 객체와 일치. 필수 이름의 존재만 검사하며 추가 객체나 중복 이름을 실패로 처리하지 않음 | 로컬 확인 |
| 제공 지도 | 활성 루트 `Codyssey 3×3 City` 1개와 활성 후보 이름 `Block_01`~`Block_09` 9개. 3×3 형태는 [화면](results/loop19/visual-pair.png)에서 시각적으로 확인해야 함. 이름은 물리적 블록의 증명이 아니며 기하학적 측정이나 검증은 수행하지 않음 | 부분 확인 |
| 호출·이동·배차 적용 | [모듈](../module1_simulation/), [Loop 19 감사](LOOP19_ASSIGNMENT_AUDIT.md): Unity 스모크 테스트와 이동 화면, 2월 12일 OFF/P3 매칭 화면 | 로컬 확인 |
| 제공 애니메이션·효과 | 바퀴 `carwheel_move_1.anim`, 스쿠터 `kickboard_fall_1.anim`, 효과 `Kakao_MapSetting.prefab` 존재. 두 장면의 직접·도달 가능 의존성 그래프에는 없음. 수요 장면을 열어 런타임 Animator 컨트롤러를 검사하지 않았음. 실제 재생 프리뷰는 별도 | 부분 확인 |

인벤토리는 `TaxiCity`의 **정적 편집 모드** 증거이며 런타임 동작을 관찰하지 않았습니다. 합격 조건은 필수 이름 각각의 활성 일치와 활성 지도 루트의 존재이며, 중복 이름은 경고만 발생시킵니다. 지도 기하학은 별도로 화면에서 확인해야 합니다. 저장소 루트에서 PowerShell로 실행하고 `$unity`를 설치된 Unity Editor 경로로 조정합니다. 같은 프로젝트를 연 Editor를 닫은 뒤 배치 검사를 실행합니다. 기존 추적 증거는 수정하지 않으며, 아래의 새 `verify` 폴더가 이미 있거나 추적된 파일이 있으면 중단합니다.

```powershell
$ErrorActionPreference = 'Stop'
$unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe'
$project = (Resolve-Path 'module1_simulation').Path
$verify = 'output/sdlc/loop20/verify'
$tracked = @(git ls-files -- "$verify/")
if ($LASTEXITCODE -ne 0) { throw 'Could not check tracked files.' }
if ($tracked.Count -gt 0 -or (Test-Path -LiteralPath $verify)) {
    throw "Verify output must be fresh and untracked: $verify"
}
New-Item -ItemType Directory -Force -Path 'output/sdlc/loop20' | Out-Null
$out = (New-Item -ItemType Directory -Path $verify).FullName
$json = Join-Path $out 'scene-census.json'
$log = Join-Path $out 'scene-census.log'
$args = @(
    '-batchmode', '-nographics', '-projectPath', ('"{0}"' -f $project),
    '-executeMethod', 'TaxiSubmissionAudit.Run',
    '-taxiSubmissionAuditJson', ('"{0}"' -f $json),
    '-logFile', ('"{0}"' -f $log)
)
$p = Start-Process -FilePath $unity -ArgumentList $args -WindowStyle Hidden -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Unity failed ($($p.ExitCode)); see $log" }
if (-not (Test-Path -LiteralPath $json -PathType Leaf)) { throw "Missing census: $json" }
Get-Content -LiteralPath $json -Raw | ConvertFrom-Json | Out-Null
```

종료 코드와 JSON 생성·구문을 확인한 뒤 새 JSON과 로그에서 인벤토리 및 검사 플래그를 직접 확인합니다. 예외 상세와 개인 파일 경로가 로그에 포함될 수 있으므로 공유 전에 검토합니다. 이 재실행은 추적된 기존 증거를 대체하지 않습니다.

## M2 · 시공간 전처리

| 요구사항 | 범위와 저장소 근거 | 상태 |
|---|---|---|
| 공간 인덱싱·시간 분해·시계열 피처 | [모듈](../module2_preprocessing/), [감사](LOOP19_ASSIGNMENT_AUDIT.md): H3 모의 GPS 피처 7,440행, 오프라인 리플레이 | 로컬 확인; 실제 라이브 소스 대기 |
| 외부 데이터 결합·결측 처리 | 같은 감사의 날씨·교통 지연 조인 5,184행. 이벤트는 게시 시각이 불명확해 HGB 입력에서 제외 | 범위 한정 |
| 데이터 출처 | [data/](../data/)에는 소량 샘플과 로드 안내. 공식 NYC 택시 공개 데이터는 §7에서 허용하는 대체 데이터 | 로컬 확인 |

## M3 · 수요 예측

| 요구사항 | 범위와 저장소 근거 | 상태 |
|---|---|---|
| 시간순 분할·모델 학습·평가 및 시각화 | [모듈](../module3_prediction/), [노트북](../notebooks/taxi_demand_analysis.ipynb), [README](../README.md), [REPORT](../REPORT.md) | 로컬 실행 증거 |
| 피크 평가 | [메타데이터](results/loop19/peak-metadata.json): HGB 피크 중첩 윈도 1,716개에서 MAE 기준선 42.54, 모델 28.62. 고정 E1 Unity 배치와 별도 평가 | 범위 한정 |
| 평가지표 | MAE 기준선 대비 결과를 확인. §6의 MAPE 등은 결과 예시이며 필수 점수 기준은 제시되지 않음 | 확인 |

## M4 · 동적 배차

| 요구사항 | 범위와 저장소 근거 | 상태 |
|---|---|---|
| 수급 불균형·인센티브 | [모듈](../module4_dispatch/), [REPORT](../REPORT.md): 점수와 정책 설계 및 실행 결과 | 로컬 실행 증거 |
| 홀드아웃 검증 | [정책 요약](results/loop19/loop19_policy_summary.json): 2025-02-15~16 일별 지원 홀드아웃, 총 38건 모두 픽업. 평균 대기 15.75→15.53, 비수익 주행 1.22% 감소 | 범위 한정 |
| 전후 화면 | [2월 12일 매칭 화면](results/loop19/visual-pair.png): 동일 E1·호출의 OFF/P3 한 세션에서 P3 결과가 불리함 | 관찰 확인 |

## 제출물과 최종 확인

- 필수 구조: [data/](../data/), [module1_simulation/](../module1_simulation/), [module2_preprocessing/](../module2_preprocessing/), [module3_prediction/](../module3_prediction/), [module4_dispatch/](../module4_dispatch/), [notebooks/](../notebooks/), [docs/](./), 루트 [README.md](../README.md), [REPORT.md](../REPORT.md).
- [발표 자료](loop20/Taxi_Digital_Twin_Walkthrough.pptx)는 사용자 요청 제출물입니다. 과제의 필수 항목은 아닙니다. 동영상 제출 요구는 없습니다.
- 선행 `d0d58be` 정확 클론 증명은 [추적된 증명](results/loop20/predecessor-candidate-proof.json)에 있습니다. Unity 6000.3.27f1 실행 로그와 노트북 실행 증거는 [Loop 19 감사](LOOP19_ASSIGNMENT_AUDIT.md)를 참조하며, 실행 증거의 소스 후보는 `4774fb8`입니다. 포장 전 최종 후보 해시는 확정하지 않습니다.
- [Loop 20 인계](results/loop20/handoff.md)에서 로컬 클론의 폴더·링크와 PPTX 파일 확인 결과를 볼 수 있습니다. **GitHub 제출은 대기 중**입니다.

### 평가자 확인 순서

- [ ] README의 모드별 경로와 실행 방법을 확인하고 필요한 데이터를 준비한다.
- [ ] [정적 인벤토리](results/loop20/scene-census.json)의 필수 활성 이름과 [장면 화면](results/loop19/visual-pair.png)의 3×3 형태를 확인하고, 제공 클립·효과의 통합 및 런타임 재생을 별도로 확인한다.
- [ ] 노트북과 보고서에서 MAE 기준선, 피크 평가 범위 및 E1 배치의 구분을 확인한다.
- [ ] 홀드아웃 일별 결과와 2월 12일 P3 화면을 확인한다.
- [ ] 최종 브랜치 검증 후 GitHub 제출 상태를 확인한다.
