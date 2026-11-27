# GPU Transformer 수요 재현 실험

모든 명령은 Windows PowerShell에서 저장소 루트를 작업 디렉터리로 사용한다. Unity 경로는 Unity Hub에 설치된 6000.3.27f1을 가리킨다. GPU 학습과 Unity 실행에는 각각 CUDA 사용 가능 장치와 해당 Unity 에디터가 필요하다.

## 환경과 원본 데이터

```powershell
py -3 -m venv --system-site-packages output/sdlc/gpu-transformer-env
$Python = 'output/sdlc/gpu-transformer-env/Scripts/python.exe'
& $Python -m pip install -r requirements.txt
& $Python -m pip install torch==2.10.0 --index-url https://download.pytorch.org/whl/cu128
nvidia-smi
& $Python -c "import torch; print(torch.__version__, torch.version.cuda); print('CUDA available', torch.cuda.is_available()); print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CUDA unavailable'); print(torch.ones(1, device='cuda'))"
```

마지막 CUDA 연산이 성공해야 GPU 학습을 진행할 수 있다. 장치명과 드라이버, torch 및 CUDA 버전을 실행 기록에 남긴다.

[NYC TLC 공식 Trip Record Data](https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page)의 HVFHV 원본 세 파일을 받는다. 취득 시각과 크기, SHA-256을 기록하고 원본은 Git에 넣지 않는다.

```powershell
$Run = (Join-Path (Get-Location).Path 'output/sdlc/gpu-transformer')
$Raw = Join-Path $Run 'raw'
New-Item -ItemType Directory -Force $Raw | Out-Null
foreach ($Month in @('2024-11', '2024-12', '2025-01')) {
    $Name = "fhvhv_tripdata_$Month.parquet"
    $File = Join-Path $Raw $Name
    Invoke-WebRequest "https://d37ci6vzurychx.cloudfront.net/trip-data/$Name" -OutFile $File
    Get-Item $File | Select-Object FullName, Length, LastWriteTime
    Get-FileHash -Algorithm SHA256 $File
}
```

## 집계와 GPU 학습

출발지와 도착지가 모두 내부인 운행을 `module1_simulation/Assets/DemandData/city_points.csv`의 A1–C3 매핑으로 출발지별 5분 건수로 집계한다. 제출된 운행 기록은 요청 수요의 대용치다. DST 전환일과 월 경계를 포함한 집계 결과를 확인한다.

```powershell
& $Python -m module2_preprocessing.build_transformer_demand --raw-dir "$Raw" --output "$Run/counts.csv"
& $Python -m module3_prediction.train_transformer --input "$Run/counts.csv" --output-dir "$Run/model-final" --device cuda --epochs 16
```

학습 결과는 `model-final/transformer.pt`, `training.csv`, `metrics.json`, `predictions.csv`다. 고정 예측은 학습 명령에서 함께 생성된다.

2층, 4헤드, 폭 64 Transformer는 9개 지점의 5분 관측 24개로 다음 5분 구간 6개의 기대 건수를 Poisson 모형으로 예측한다. 전체 건수로 학습하고 고정 예측에 0.002를 한 번 적용한다. 서비스에서 다시 곱하지 않는다. 검증일은 2025-01-17부터 01-21까지, 홀드아웃 테스트일은 01-22부터 01-26까지다. 검증의 지점별 30분 누적 건수 MAE로 epoch를 선택한다.

## 고정 호출 입력

```powershell
& $Python -m module2_preprocessing.build_replay_calls --raw "$Raw/fhvhv_tripdata_2025-01.parquet" --output "$Run/nyc-2025-01-27-calls.csv" --sim-date 2025-01-27 --seed 1907 --sample-fraction 0.002
Get-FileHash -Algorithm SHA256 "$Run/counts.csv", "$Run/model-final/predictions.csv", "$Run/nyc-2025-01-27-calls.csv"
```

각 예측 발행에는 그 시점까지 완료된 관측을 사용한다. 당일의 이전 관측을 포함한 사전 생성 고정 배치이며 Unity 실행 중 이력을 갱신하지 않는다. 예측과 호출 파일을 Unity 시작 전에 고정하고 해시를 기록한다.

## 대화형 Unity 실행

새 `demo` 디렉터리로 서비스와 Unity를 실행한다. 기존 `demo`가 있으면 보관한 뒤 경로를 비워 새 세션을 시작한다. 두 PowerShell 창 모두 저장소 루트에서 시작한다.

첫 번째 창에서 서비스를 실행하고 계속 열어 둔다.

```powershell
$Python = 'output/sdlc/gpu-transformer-env/Scripts/python.exe'
$Run = (Join-Path (Get-Location).Path 'output/sdlc/gpu-transformer')
if (Test-Path "$Run/demo") { throw 'demo already exists; archive it before starting a fresh session' }
& $Python scripts/taxi_policy_service.py --observations "$Run/counts.csv" --forecasts "$Run/model-final/predictions.csv" --output-dir "$Run/demo"
```

서비스가 `demo/port.txt`를 쓴 뒤 두 번째 창에서 Unity를 연다.

```powershell
$Run = (Join-Path (Get-Location).Path 'output/sdlc/gpu-transformer')
$Unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe'
$Project = (Join-Path (Get-Location).Path 'module1_simulation')
$Port = (Get-Content "$Run/demo/port.txt" -Raw).Trim()
& $Unity -projectPath $Project -executeMethod TaxiPolicySmoke.OpenInteractive -taxiLoopMode policy -taxiLoopInteractive true -taxiLoopPreset 1 -taxiLoopCalls "$Run/nyc-2025-01-27-calls.csv" -taxiLoopUrl "http://127.0.0.1:$Port/tick" -taxiLoopOut "$Run/demo/policy" -logFile "$Run/demo/unity.log"
```

Unity 에디터에서 Game 탭을 선택하고 **Maximize**를 켠다. 우측 컨트롤로 프리셋이나 OFF를 선택하면 변경은 다음 tick에 적용된다. 종료 상태와 로그를 확인하고 에디터를 닫은 뒤 첫 번째 창의 서비스를 중지한다. 종료된 런을 진행 중인 결과로 해석하지 않는다.

## 고정 프리셋 배치 비교

각 프리셋의 baseline과 policy 쌍은 하나의 서비스 세션을 공유한다. 세 쌍은 `sweep-new/preset-1`, `preset-2`, `preset-3`에 분리한다. 모든 실행에 같은 관측, 고정 예측, 호출 파일을 사용한다. baseline은 OFF이고 policy는 해당 프리셋을 사용한다. 배치 실행 중 프리셋을 바꾸지 않는다.

| 설정 | step | cap | net gap |
|---|---:|---:|---:|
| preset 1 | 0.05 | 1.25 | 0.22 |
| preset 2 | 0.10 | 1.50 | 0.15 |
| preset 3 | 0.20 | 1.80 | 0.08 |

아래 블록은 서비스 포트를 기다리고 쌍의 두 Unity 프로세스를 순차 실행한 뒤 서비스를 종료한다. `sweep-new`가 이미 있으면 보관하고 새 디렉터리에서 실행한다. Unity 에디터가 같은 프로젝트를 열고 있다면 먼저 닫는다.

```powershell
$Python = 'output/sdlc/gpu-transformer-env/Scripts/python.exe'
$Run = (Join-Path (Get-Location).Path 'output/sdlc/gpu-transformer')
$Unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe'
$Project = (Join-Path (Get-Location).Path 'module1_simulation')
$Sweep = "$Run/sweep-new"
if (Test-Path $Sweep) { throw 'sweep-new already exists; archive it before starting a fresh sweep' }
New-Item -ItemType Directory -Force $Sweep | Out-Null

for ($Preset = 1; $Preset -le 3; $Preset++) {
    $Pair = "$Sweep/preset-$Preset"
    New-Item -ItemType Directory -Force $Pair | Out-Null
    $Service = Start-Process -FilePath $Python -PassThru -ArgumentList @(
        'scripts/taxi_policy_service.py',
        '--observations', "`"$Run/counts.csv`"",
        '--forecasts', "`"$Run/model-final/predictions.csv`"",
        '--output-dir', "`"$Pair`""
    )
    try {
        $PortFile = "$Pair/port.txt"
        $Deadline = (Get-Date).AddSeconds(60)
        while (-not (Test-Path $PortFile)) {
            if ($Service.HasExited) { throw "Service exited for preset $Preset" }
            if ((Get-Date) -gt $Deadline) { throw "Service port timeout for preset $Preset" }
            Start-Sleep -Milliseconds 250
            $Service.Refresh()
        }
        $Port = (Get-Content $PortFile -Raw).Trim()
        foreach ($Mode in @('baseline', 'policy')) {
            $Args = @(
                '-batchmode', '-nographics',
                '-projectPath', "`"$Project`"",
                '-executeMethod', 'TaxiPolicySmoke.Run',
                '-taxiLoopMode', $Mode,
                '-taxiLoopCalls', "`"$Run/nyc-2025-01-27-calls.csv`"",
                '-taxiLoopUrl', "http://127.0.0.1:$Port/tick",
                '-taxiLoopOut', "`"$Pair/$Mode`"",
                '-logFile', "`"$Pair/$Mode.log`""
            )
            if ($Mode -eq 'policy') { $Args += @('-taxiLoopPreset', "$Preset") }
            $Process = Start-Process -FilePath $Unity -ArgumentList $Args -Wait -PassThru
            if ($Process.ExitCode -ne 0) { throw "Unity failed for preset $Preset $Mode, exit $($Process.ExitCode)" }
        }
    }
    finally {
        $Service.Refresh()
        if (-not $Service.HasExited) { Stop-Process -Id $Service.Id }
    }
}
```

비교기 경로는 저장소 `scripts`에서 세 필수 옵션을 가진 Python 파일로 찾는다. 정확히 하나가 발견되어야 비교를 실행한다.

```powershell
$Comparators = @(Get-ChildItem scripts -Recurse -File -Filter '*.py' | Where-Object {
    $Text = Get-Content $_.FullName -Raw
    $Text.Contains('--sweep-dir') -and $Text.Contains('--expected-forecasts') -and $Text.Contains('--expected-calls')
})
if ($Comparators.Count -ne 1) {
    $Comparators | Select-Object -ExpandProperty FullName
    throw 'Expected exactly one sweep comparator in scripts'
}
& $Python $Comparators[0].FullName --sweep-dir "$Run/sweep-new" --expected-forecasts "$Run/model-final/predictions.csv" --expected-calls "$Run/nyc-2025-01-27-calls.csv"
```

비교 결과와 각 모드의 로그, 입력 해시와 종료 상태를 보존한다. 예측 키와 값 및 호출 파일이 지정된 원본과 일치하는지도 확인한다.

## 기존 실행 결과

상세 기록은 [검증 로그](VERIFICATION_LOG.md)를 참조한다.

- 데이터 — 내부 OD 837,124건, 집계 235,872행. 1월 80,352행의 모든 키가 기존 표와 같고 count 합계는 288,486이다. DST 전환일 11월 3일은 제외했다. [집계 기록](../output/sdlc/gpu-transformer/counts.json)
- GPU와 모델 — RTX 5060 Ti와 PyTorch 2.10.0+cu128에서 CUDA 연산과 학습을 수행했다. epoch 9에서 조기 종료하고 epoch 5를 선택했다. 테스트 1,435개 발행 시점의 지점당 30분 총건수 MAE는 Transformer 4.425702, pooled Poisson HGB 5.320532, zero 24.899264다. [지표와 예측 출력](../output/sdlc/gpu-transformer/model-final/)
- 고정 입력 — 1월 27일 운행 가능 기록 7,464건에서 비율 0.002와 시드 1907로 21건을 표본화했다. 각 운행은 승객 한 명으로 가정한다. 고정 예측은 9,720행이다.
- 비교 — Unity 배치 6회가 완료됐고 각 실행의 9,720개 예측 키와 값을 원본과 독립 대조했다. [스윕 결과](../output/sdlc/gpu-transformer/sweep-final/sweep.csv)

| 설정 | 미승차 | 평균 대기 | 빈 차 이동 | 재배치 |
|---|---:|---:|---:|---:|
| OFF / 1 / 2 각각 | 17 | 425.722857 | 2543.328035 | 0 |
| 3 | 19 | 496.659381 | 3720.631670 | 3 |

미승차 대기는 22:30까지 포함한다. 탑승 사건은 승차 시간이 포함된 승차 완료 시점이다. 세 택시, 한 날짜와 한 시드의 결과로 일반적인 최적 정책을 단정하지 않는다.

### Unity 화면과 정형 검사

[검증 화면](../output/sdlc/gpu-transformer/visual/dashboard.png)은 실제 창의 초기 preset 1 상태다. 초기 preset 1은 클릭으로 선택한 상태가 아니다. 실제 창에서 이후 preset 3, preset 2, OFF를 차례로 클릭했다. 각각 655틱, 1145틱, 1300틱에 선택했다. 180틱과 완료 UI도 확인하고 레이아웃을 복원했다.

PresetSwitch 정상 검사는 280상태, 769단계, 6규칙이며 조기 변경 변형은 1스텝 반례를 냈다. ForecastWindow 재검사는 43상태 정상 및 분할 경계 넘김 반례를 확인했다. [정상 차트](../output/sdlc/gpu-transformer/formal/preset-normal/chart.mmd) · [조기 변경 반례](../output/sdlc/gpu-transformer/formal/preset-early-switch/report.md)
