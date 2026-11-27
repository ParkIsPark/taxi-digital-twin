# 택시 3D 시뮬레이션

새로 내려받은 프로젝트는 Unity를 열기 전에 [원본 에셋 복원 절차](../README.md#unity-실행)를 먼저 실행합니다. 제공 프리팹을 수정해 공유할 때는 Unity의 Prefab Variant나 새 프로필을 만들어 `Assets/TaxiCityMaterials` 또는 Git에서 추적하는 새 폴더에 저장합니다.

## Unity Editor에서 바로 실행

1. Unity Hub에 `module1_simulation`을 추가하고 Unity **6000.3.27f1**로 엽니다. 저장소 루트에서 `python -m venv .venv`로 가상 환경을 만들고, 그 환경의 Python으로 `-m pip install -r requirements.txt`를 실행합니다. Windows에서 `python` 대신 `py -3`을 쓸 수 있으며, 실행 시 `.venv`가 없으면 `py -3`으로 대체합니다. 사용할 Python 실행 파일의 경로는 `TAXI_POLICY_PYTHON` 환경 변수로 직접 지정할 수 있습니다.
2. Project 창에서 `Assets/Scenes/TaxiDemandCity.unity`를 열고 별도 플래그 없이 **Play**를 누릅니다. 서비스가 준비되는 동안 시뮬레이션은 07:00에서 대기합니다. 기본 날짜는 2025-01-27이며, 씬은 시드로 호출을 생성하고 온라인 모델은 Git에서 추적하는 `module2_preprocessing/module2_output/observed_features.csv`를 사용합니다.
3. Game 뷰 오른쪽 위의 정책 컨트롤 4개에서 선택하면 상세 정보가 즉시 바뀝니다. 현재 적용값과 적용 대기값은 별도로 표시됩니다. 여러 번 바꾸면 마지막 선택만 다음 시뮬레이션 5분 경계에서 전송되고, 서비스 응답을 받은 뒤 적용값이 확정됩니다. 기준 30 fps에서는 한 경계에서 다음 경계까지 약 22초입니다.
4. 실행별 결과는 저장소 루트의 `output/editor_play` 아래에 기록됩니다. **Stop**을 누르면 이번 Play가 시작한 서비스만 종료합니다.

Game 뷰에서 A1–C3 지점별 대기 호출, 전체 대기열, 완료 건수를 확인합니다. **Follow taxi**는 최근 배정된 택시를 따라가고 **City overview**는 9개 지점을 한 화면에 표시합니다.

## CSV·Transformer 실험

CSV 입력과 Transformer를 명시하는 실험은 기본 Editor Play와 별도로 실행합니다.

## 씬 두 가지

- `TaxiDemandCity`는 CSV에서 읽은 확률로 승객을 생성합니다. 호출 순서대로 승차 지점까지 주행할 경로가 가장 짧은 빈 택시를 배정합니다. 택시 위에는 승차 전 `Pickup` 지점, 승차 후 `Drop-off` 지점이 표시됩니다.
- `TaxiCity`는 택시 한 대가 호출을 받아 승객을 태우고 내려주는 고정 시나리오입니다. `Route Waypoints`에서 경로를 수정할 수 있고 **Replay trip**으로 다시 재생합니다.

도로·택시·트럭·SUV와 조명 프로필의 Bloom은 Codyssey 제공 에셋입니다. 배경에는 일반 차량 4종 각 5대, 자율주행 시연 차량 1대, 장애 차량 2대가 있습니다. 택시와 배경 차량은 지도에 맞춘 우측 차로를 사용하고, 교차로와 정차 구간에서 감속합니다. 같은 방향의 앞차와 간격을 유지하고 차량이 교차로를 통과할 때까지 다음 차가 진입 전에 멈춥니다. 택시는 연석에서 출발하기 전에 같은 차로의 접근 차량을 보냅니다. 제공 차량의 애니메이션 재생 속도는 주행 속도에 맞춥니다.

## 확률과 실행 기록

Play 전에 `Demand Simulation` 오브젝트의 Inspector에서 `Seed`, `Weekend`, `Sample Fraction`, 시간 배율과 택시 속도를 조정합니다. 기본 시나리오는 평일 07:00부터 22:00까지 호출을 생성합니다. 대기 중인 운행까지 처리하면 시계가 멈춥니다. 동일한 CSV와 설정, 시드를 사용하면 동일한 호출 목록을 얻습니다.

| 파일 | 역할 |
| --- | --- |
| `Assets/DemandData/city_points.csv` | A1–C3에 대응하는 NYC TLC 구역, 차로 위치, 실제 씬의 대기 위치 |
| `Assets/DemandData/point_distributions.csv` | 지점 및 평일·주말별 일간 호출 건수, 호출 시각, 목적지, 승객 수의 확률 |
| `Assets/DemandData/point_statistics.csv` | 원천 관측 건수, 일간·5분 호출량의 왜도와 초과첨도 |

호출 시각은 관측 30분 구간 비중을 가중치로 사용한 가우시안 혼합에서 뽑습니다. 각 가우시안의 평균은 구간 가운데, 표준편차는 18분이며 자정 경계에서 하루를 순환합니다. 일간 호출량은 관측 일별 건수 가운데 하나를 뽑고, 그만큼 독립적으로 `Sample Fraction` 확률을 적용합니다. 목적지는 같은 지점의 하차도 포함하며, 승객 수는 옐로 택시의 관측 인원 분포에서 뽑습니다. NYC 구역과 3D 위치 간 대응은 시연용입니다. 같은 블록 안에서도 승차와 하차 위치를 구분하며 택시별 정차 간격을 둡니다.

실행마다 Unity의 `Application.persistentDataPath`에 `taxi-events-*.csv`가 생성됩니다. Console에 표시되는 경로를 열면 요청·배정·승차·하차 시각과 출발지·목적지·승객 수를 볼 수 있습니다. 전처리 재현 방법은 [데이터 안내](../module2_preprocessing/MODULE2.md)를 참고하세요.

## 배치 실행과 로그 확인

저장소 루트에서 Unity 6000.3.27f1 설치 파일로 `TaxiSceneSmoke.Run`을 실행하면 고정 승하차 씬을, `TaxiDemandSmoke.Run`을 실행하면 동적 수요 씬의 지점 간 운행을 확인합니다. Play Mode에서 검사가 끝날 때 에디터가 종료됩니다.

```powershell
$unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe'
$project = (Resolve-Path 'module1_simulation').Path
$evidence = (New-Item -ItemType Directory -Force 'output/sdlc/unity').FullName
& $unity -batchmode -projectPath $project -executeMethod TaxiSceneSmoke.Run `
    -logFile (Join-Path $evidence 'fixed-scene.log')
& $unity -batchmode -projectPath $project -executeMethod TaxiDemandSmoke.Run `
    -logFile (Join-Path $evidence 'demand-evidence.log') `
    -taxiEvidenceImage (Join-Path $evidence 'demand-camera.png')
```

`-taxiEvidenceImage`에 절대 PNG 경로를 넘기면 운행 검사를 통과한 순간의 HDRP 카메라 프레임을 저장합니다. 위 수요 씬 명령의 `Event CSV:`에 표시된 경로를 다음 명령에 넘기면 FIFO, 중복 배정, 승하차 순서와 하차 뒤 같은 택시의 재사용을 검사합니다.

```powershell
py -3 scripts/verify_unity_dispatch_log.py '<Event CSV에 표시된 경로>'
```

수요 씬의 기본 배치 검사는 첫 지점 간 운행이 끝나면 종료되므로 동시에 다른 호출이 진행 중일 수 있습니다. 전체 운행이 담긴 로그를 확인할 때는 `--verify-all-completed`를 붙입니다. [배차 상태 모델](../formal/dispatch/README.md) · [루프별 실행 기록](../docs/VERIFICATION_LOG.md)
## 루프 5 정책 적용 비교

수요 씬에서 5분마다 직전 구간의 호출과 현재 유휴 택시 수를 전송합니다. Python 서비스는 NYC TLC의 이전 관측을 같은 비율로 샘플링해 한 번 학습하고, 각 요청에서 모듈 3 예측과 모듈 4 인센티브를 계산합니다. 정책 실행에서는 대기 호출을 먼저 배차한 뒤 인센티브가 높은 부족 지점에 빈 차를 보냅니다.

저장소 루트의 첫 번째 PowerShell 창에서 서비스를 실행합니다. `scikit-learn`, `numpy`, `pandas`, `matplotlib`이 있는 Python을 사용합니다. 매 실험에 새 출력 폴더를 쓰면 이전 기록을 보관할 수 있습니다.

```powershell
py -3 scripts/taxi_policy_service.py `
    --observations module2_preprocessing/module2_output/observed_features.csv `
    --output-dir output/sdlc/loop5-rerun
```

`port.txt`가 생성되면 두 번째 PowerShell 창에서 같은 장면으로 기준 운행과 정책 운행을 차례로 실행합니다. 루프 5 에디터 메서드가 실행을 종료합니다.

```powershell
$unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe'
$project = (Resolve-Path 'module1_simulation').Path
$run = (Resolve-Path 'output/sdlc/loop5-rerun').Path
$port = (Get-Content -LiteralPath (Join-Path $run 'port.txt') -Raw).Trim()
foreach ($mode in @('baseline', 'policy')) {
    $dir = Join-Path $run $mode
    $log = Join-Path $dir 'unity.log'
    $unityArgs = @('-batchmode', '-projectPath', ('"' + $project + '"'),
        '-executeMethod', 'TaxiPolicySmoke.Run', '-taxiLoopMode', $mode,
        '-taxiLoopUrl', "http://127.0.0.1:$port/tick", '-taxiLoopOut', ('"' + $dir + '"'),
        '-logFile', ('"' + $log + '"'))
    if ($mode -eq 'policy') {
        $unityArgs += @('-taxiLoopImage', ('"' + (Join-Path $run 'policy-in-motion.png') + '"'))
    }
    $process = Start-Process -FilePath $unity -ArgumentList $unityArgs -PassThru -WindowStyle Hidden
    $process.WaitForExit()
    if ($process.ExitCode -ne 0) { throw "Unity $mode failed. See $log" }
}
py -3 scripts/compare_taxi_policy.py --run-dir $run
```

`comparison.csv`와 `comparison.png`에 두 모드의 결과를, `paired_calls.csv`에 호출별 승차 대기시간을 기록합니다. 모드별 `predictions.csv`, `ticks.csv`, `events.csv`, `reposition.csv`, `fleet.csv`에서 산출 근거를 확인할 수 있습니다. 실행을 마친 뒤 첫 번째 창의 서비스를 Ctrl+C로 종료합니다. 실험 설계와 검증 범위는 [루프 5 계획](../docs/superpowers/plans/2026-11-26-loop5-unity-policy.md)에 있습니다.
