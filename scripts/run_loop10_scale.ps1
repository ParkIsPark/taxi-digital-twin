#Requires -Version 7.0
<##
.SYNOPSIS
Run the Loop 10 probe or the two frozen-scale holdout pairs.
.DESCRIPTION
Hold the external unity-editor lock through Probe, Unity or All. Close Unity
first. Probe separately before fitting; All requires an already frozen scale.
Paths are repo-relative. Probe files may coexist with the holdout inputs.
Failed outputs are retained; use a fresh root to retry a started run.
Use -RepeatBaseline to run Jan 30 OFF once more with the default dates.
Use -Phase Unity -PolicyOnly for a policy-only session in a separate output root.
With -InputsRoot, omit -Dates to use the full prepared list or specify a subset.
Use -DecisionTrace with -Phase Unity -PolicyOnly to require a policy decision trace.
#>
[CmdletBinding()]
param(
    [string]$Unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe',
    [string]$ForecastPython = 'output/sdlc/gpu-transformer-env/Scripts/python.exe',
    [string]$OutputRoot = 'output/sdlc/loop10/experiment',
    [ValidateSet('Probe', 'Inputs', 'Unity', 'Compare', 'All')][string]$Phase = 'All',
    [string]$ScaleFile = 'output/sdlc/loop10/scale.json',
    [string]$Counts = 'output/sdlc/loop7/counts.csv',
    [string]$Checkpoints = 'output/sdlc/loop7/experiment',
    [string]$Raw = 'output/sdlc/gpu-transformer/raw/fhvhv_tripdata_2025-01.parquet',
    [switch]$RepeatBaseline,
    [string]$InputsRoot,
    [switch]$RemainingDemandFilter,
    [string[]]$Dates = @('2025-01-30', '2025-01-31'),
    [double]$MaxRepositionMinutes = 30,
    [switch]$PolicyOnly,
    [switch]$DecisionTrace
)

$ErrorActionPreference = 'Stop'
if ($PSBoundParameters.ContainsKey('InputsRoot') -and
    ($Phase -notin @('Unity', 'Compare') -or [string]::IsNullOrWhiteSpace($InputsRoot))) {
    throw '-InputsRoot requires a nonempty prepared inputs path and -Phase Unity or Compare.'
}
if ($RemainingDemandFilter -and ($Phase -ne 'Unity' -or $RepeatBaseline)) {
    throw '-RemainingDemandFilter requires -Phase Unity and cannot be combined with -RepeatBaseline.'
}
if ($PolicyOnly -and ($Phase -ne 'Unity' -or $RepeatBaseline)) {
    throw '-PolicyOnly requires -Phase Unity and cannot be combined with -RepeatBaseline.'
}
if ($DecisionTrace -and ($Phase -ne 'Unity' -or -not $PolicyOnly)) {
    throw '-DecisionTrace requires -Phase Unity -PolicyOnly.'
}
if (-not [double]::IsFinite($MaxRepositionMinutes) -or $MaxRepositionMinutes -le 0) {
    throw '-MaxRepositionMinutes must be positive and finite.'
}
if ($RemainingDemandFilter -and $MaxRepositionMinutes -ne 30) {
    throw '-RemainingDemandFilter requires -MaxRepositionMinutes 30.'
}
$repo = Split-Path -Parent $PSScriptRoot
$culture = [Globalization.CultureInfo]::InvariantCulture
$capText = $MaxRepositionMinutes.ToString('R', $culture)
$defaultDateMarker = '2025-01-30 2025-01-31'
function AssertDateList([string[]]$List, [string]$Source) {
    if (-not $List.Count) { throw "Empty date list: $Source" }
    $previous = $null
    foreach ($entry in $List) {
        $parsed = [DateTime]::MinValue
        if ($entry -cnotmatch '\A[0-9]{4}-[0-9]{2}-[0-9]{2}\z' -or
            -not [DateTime]::TryParseExact($entry, 'yyyy-MM-dd', $culture, [Globalization.DateTimeStyles]::None, [ref]$parsed)) {
            throw "Invalid ISO date '${entry}': $Source"
        }
        if ($null -ne $previous -and [string]::CompareOrdinal($previous, $entry) -ge 0) {
            throw "Dates must be sorted and unique: $Source"
        }
        $previous = $entry
    }
}
AssertDateList $Dates '-Dates'
if ($RepeatBaseline -and ($Dates -join ' ') -ne $defaultDateMarker) {
    throw '-RepeatBaseline requires the default date list.'
}
function FullPath([string]$Path) { [IO.Path]::GetFullPath($Path, $repo) }
function RequireFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Missing file: $Path" }
}
function RequireFresh([string]$Path) {
    if (Test-Path -LiteralPath $Path) { throw "Refusing to overwrite: $Path" }
}
function AssertNoUnity {
    if (Get-Process -Name Unity -ErrorAction SilentlyContinue) {
        throw 'A Unity editor is running. Close it and hold the external unity-editor lock.'
    }
}
function Digest([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash }
function WriteFresh([string]$Path, [string]$Text) {
    $stream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew)
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($Text + "`n")
        $stream.Write($bytes, 0, $bytes.Length)
    } finally { $stream.Dispose() }
}
function RecordCommand([string]$Path, [string]$Exe, [string[]]$Argv) {
    $line = ConvertTo-Json -Compress -InputObject (@($Exe) + $Argv)
    WriteFresh $Path $line
    Write-Host $line
}
function StartChild([string]$Exe, [string[]]$Argv) {
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $Exe
    $info.WorkingDirectory = $repo
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    foreach ($token in $Argv) { $info.ArgumentList.Add($token) }
    [Diagnostics.Process]::Start($info)
}
function InvokeChecked([string]$Exe, [string[]]$Argv, [string]$CommandPath) {
    RecordCommand $CommandPath $Exe $Argv
    $child = StartChild $Exe $Argv
    try {
        $child.WaitForExit()
        if ($child.ExitCode -ne 0) { throw "$Exe exited with code $($child.ExitCode); see $CommandPath" }
    } finally { $child.Dispose() }
}

$OutputRoot = FullPath $OutputRoot
$Counts = FullPath $Counts
$inputs = if ($PSBoundParameters.ContainsKey('InputsRoot')) { FullPath $InputsRoot } else { Join-Path $OutputRoot 'inputs' }
$project = Join-Path $repo 'module1_simulation'
$repeat = Join-Path $OutputRoot '2025-01-30-baseline-repeat'
function ForecastFile([string]$Date) { Join-Path $inputs "$Date/predictions.csv" }
function CallsFile([string]$Date) { Join-Path $inputs "$Date/calls.csv" }

function ReadEtaSettings([string]$Arm, [string]$Mode) {
    $path = Join-Path $Arm 'eta_settings.csv'
    RequireFile $path
    $rows = @(Import-Csv -LiteralPath $path)
    if ($rows.Count -ne 1) { throw "Expected one settings row: $path" }
    $settings = $rows[0]
    foreach ($field in @('sim_minutes_per_second', 'vehicle_speed', 'step_seconds', 'max_eta_minutes')) {
        if ($null -eq $settings.PSObject.Properties[$field]) { throw "Missing settings field ${field}: $path" }
    }
    $actual = 0.0
    $actualSpeed = 0.0
    $actualStep = 0.0
    $style = [Globalization.NumberStyles]::Float
    if (-not [double]::TryParse($settings.vehicle_speed, $style, $culture, [ref]$actualSpeed) -or $actualSpeed -ne 16) {
        throw "Expected vehicle speed 16: $path"
    }
    if (-not [double]::TryParse($settings.step_seconds, $style, $culture, [ref]$actualStep) -or $actualStep -ne (1.0 / 30.0)) {
        throw "Expected step_seconds equal to 1/30: $path"
    }
    if (-not [double]::TryParse($settings.sim_minutes_per_second, $style, $culture, [ref]$actual) -or $actual -ne $expectedRate) {
        throw "Expected frozen rate ${rateText}: $path"
    }
    if ($Mode -eq 'policy') {
        $cap = 0.0
        if (-not [double]::TryParse($settings.max_eta_minutes, $style, $culture, [ref]$cap) -or $cap -ne $MaxRepositionMinutes) {
            throw "Expected max_eta_minutes equal to ${capText} for policy: $path"
        }
    } elseif ($Mode -eq 'baseline' -and -not [string]::IsNullOrEmpty($settings.max_eta_minutes)) {
        throw "Expected blank max_eta_minutes for baseline: $path"
    }
}

function RequireRemainingDemandAudit([string]$Arm, [string]$Mode) {
    if ($RemainingDemandFilter -and $Mode -eq 'policy') {
        $path = Join-Path $Arm 'remaining_demand_candidates.csv'
        RequireFile $path
        if ((Get-Item -LiteralPath $path).Length -eq 0) { throw "Empty audit output: $path" }
    }
}

function RequireDecisionTrace([string]$Arm, [string]$Mode) {
    if ($DecisionTrace -and $Mode -eq 'policy') {
        $path = Join-Path $Arm 'decision_trace.jsonl'
        RequireFile $path
        if ((Get-Item -LiteralPath $path).Length -eq 0) { throw "Empty decision trace: $path" }
    }
}

function RunGroup([string]$Date, [string]$Directory, [string[]]$Modes) {
    AssertNoUnity
    RequireFresh $Directory
    New-Item -ItemType Directory -Path $Directory | Out-Null
    WriteFresh (Join-Path $Directory 'loop10-scale.sha256') $scaleHash
    $argv = @('scripts/taxi_policy_service.py', '--observations', $Counts,
        '--forecasts', (ForecastFile $Date), '--output-dir', $Directory,
        '--sim-date', $Date, '--sample-fraction', '0.002', '--seed', '1907')
    RecordCommand (Join-Path $Directory 'loop10-service-command.txt') $servicePython $argv
    $line = ($argv | ForEach-Object { '"' + ($_ -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"' }) -join ' '
    $service = Start-Process -FilePath $servicePython -ArgumentList $line -WorkingDirectory $repo `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $Directory 'loop10-service.stdout.log') `
        -RedirectStandardError (Join-Path $Directory 'loop10-service.stderr.log')
    try {
        $portFile = Join-Path $Directory 'port.txt'
        $deadline = [DateTime]::UtcNow.AddSeconds(120)
        $port = 0
        do {
            if ($service.HasExited) { throw "Service exited ($($service.ExitCode)): $Directory" }
            if ((Test-Path -LiteralPath $portFile -PathType Leaf) -and
                [int]::TryParse((Get-Content -LiteralPath $portFile -Raw), [ref]$port) -and
                $port -ge 1 -and $port -le 65535) { break }
            if ([DateTime]::UtcNow -ge $deadline) { throw "Timed out waiting for $portFile" }
            Start-Sleep -Milliseconds 250
        } while ($true)
        RequireFile (Join-Path $Directory 'selection.json')
        foreach ($mode in $Modes) {
            AssertNoUnity
            if ($service.HasExited) { throw "Service exited unexpectedly: $Directory" }
            $arm = Join-Path $Directory $mode
            RequireFile (Join-Path $arm 'ticks.csv')
            $argv = @('-batchmode', '-nographics', '-projectPath', $project,
                '-executeMethod', 'TaxiPolicySmoke.Run', '-taxiLoopMode', $mode,
                '-taxiLoopUrl', "http://127.0.0.1:$port/tick", '-taxiLoopOut', $arm,
                '-taxiLoopCalls', (CallsFile $Date), '-taxiLoopSimDate', $Date,
                '-taxiLoopMinutesPerSecond', $rateText, '-taxiLoopEtaDiagnostics', 'true',
                '-logFile', (Join-Path $arm 'loop10-unity.log'))
            if ($mode -eq 'policy') {
                $argv += @('-taxiLoopPreset', '3', '-taxiLoopMaxRepositionMinutes', $capText)
                if ($RemainingDemandFilter) { $argv += @('-taxiLoopRemainingDemandFilter', 'true') }
                if ($DecisionTrace) { $argv += @('-taxiLoopDecisionTrace', [IO.Path]::GetFullPath((Join-Path $arm 'decision_trace.jsonl'))) }
            }
            InvokeChecked $Unity $argv (Join-Path $arm 'unity-command.txt')
            if ($service.HasExited) { throw "Service exited unexpectedly: $Directory" }
            RequireFile (Join-Path $arm 'run.csv')
            ReadEtaSettings $arm $mode
            RequireRemainingDemandAudit $arm $mode
            RequireDecisionTrace $arm $mode
        }
    } finally {
        try {
            if (-not $service.HasExited) {
                try { $service.Kill() } catch { if (-not $service.HasExited) { throw } }
                $service.WaitForExit()
            }
        } finally { $service.Dispose() }
    }
    WriteFresh (Join-Path $Directory 'loop10-unity.complete') $Date
}

function CheckGroup([string]$Directory, [string[]]$Modes) {
    RequireFile (Join-Path $Directory 'loop10-unity.complete')
    $hashPath = Join-Path $Directory 'loop10-scale.sha256'
    RequireFile $hashPath
    if ((Get-Content -LiteralPath $hashPath -Raw).Trim() -ne $scaleHash) {
        throw "Scale file differs from the one used for $Directory"
    }
    foreach ($mode in $Modes) {
        $arm = Join-Path $Directory $mode
        ReadEtaSettings $arm $mode
        RequireRemainingDemandAudit $arm $mode
        RequireDecisionTrace $arm $mode
    }
}
function VerifyDispatch([string]$Arm) {
    $events = Join-Path $Arm 'events.csv'
    RequireFile $events
    InvokeChecked $py @('-3', 'scripts/verify_unity_dispatch_log.py', $events) (Join-Path $Arm 'loop10-verify-command.txt')
}

Push-Location -LiteralPath $repo
try {
    if ($Phase -in @('Probe', 'Unity', 'All')) {
        AssertNoUnity
        $Unity = FullPath $Unity
        RequireFile $Unity
        if ([IO.Path]::GetFileName($Unity) -ine 'Unity.exe') { throw '-Unity must point to Unity.exe.' }
        RequireFile (Join-Path $project 'ProjectSettings/ProjectVersion.txt')
    }
    if ($Phase -eq 'Probe') {
        $names = @('probe_routes', 'probe_routes_repeat')
        foreach ($name in $names) {
            foreach ($suffix in @('.csv', '.loop10-unity.log', '.loop10-command.txt')) {
                RequireFresh (Join-Path $OutputRoot ($name + $suffix))
            }
        }
        $hashPath = Join-Path $OutputRoot 'loop10-probe.sha256'
        RequireFresh $hashPath
        New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null
        $hashes = foreach ($name in $names) {
            AssertNoUnity
            $csv = Join-Path $OutputRoot "$name.csv"
            InvokeChecked $Unity @('-batchmode', '-nographics', '-projectPath', $project,
                '-executeMethod', 'TaxiPolicySmoke.ProbeRoutes', '-taxiProbeOut', $csv,
                '-logFile', (Join-Path $OutputRoot "$name.loop10-unity.log")) (Join-Path $OutputRoot "$name.loop10-command.txt")
            RequireFile $csv
            if ((Get-Item -LiteralPath $csv).Length -eq 0) { throw "Empty probe output: $csv" }
            Digest $csv
        }
        WriteFresh $hashPath ("$($hashes[0])  probe_routes.csv`n$($hashes[1])  probe_routes_repeat.csv")
        if ($hashes[0] -ne $hashes[1]) { throw 'Probe outputs differ by SHA-256.' }
        Write-Host "PASS Loop 10 Probe: $OutputRoot"
        return
    }

    if ($Phase -in @('Unity', 'Compare', 'All')) {
        $ScaleFile = FullPath $ScaleFile
        RequireFile $ScaleFile
        # Parse and hash the same frozen bytes once per invocation.
        $bytes = [IO.File]::ReadAllBytes($ScaleFile)
        $scaleHash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
        $scale = [Text.Encoding]::UTF8.GetString($bytes).TrimStart([char]0xFEFF) | ConvertFrom-Json -AsHashtable
        $value = $scale.minutes_per_second
        if (($value -isnot [long] -and $value -isnot [int] -and $value -isnot [double] -and
            $value -isnot [System.Numerics.BigInteger]) -or -not [double]::IsFinite([double]$value) -or $value -le 0) {
            throw "$ScaleFile must contain a positive finite numeric minutes_per_second."
        }
        $expectedRate = [double]$value
        $rateText = $expectedRate.ToString('R', $culture)
    }
    $py = (Get-Command py.exe -CommandType Application | Select-Object -First 1).Source
    RequireFile $Counts
    if ($Phase -in @('Inputs', 'All')) {
        RequireFresh $inputs
        foreach ($date in $dates) { RequireFresh (Join-Path $OutputRoot $date) }
        RequireFresh $repeat
        $ForecastPython = FullPath $ForecastPython
        $Checkpoints = FullPath $Checkpoints
        $Raw = FullPath $Raw
        RequireFile $ForecastPython
        RequireFile $Raw
        if (-not (Test-Path -LiteralPath $Checkpoints -PathType Container)) { throw "Missing checkpoint directory: $Checkpoints" }
        New-Item -ItemType Directory -Path $inputs | Out-Null
        InvokeChecked $ForecastPython (@('-m', 'module3_prediction.export_replay_forecasts',
            '--input', $Counts, '--checkpoints', $Checkpoints, '--output-dir', $inputs,
            '--sim-date') + $dates + @('--device', 'cuda')) (Join-Path $inputs 'loop10-forecast-command.txt')
        foreach ($date in $dates) {
            RequireFile (ForecastFile $date)
            $calls = CallsFile $date
            RequireFresh $calls
            RequireFresh ([IO.Path]::ChangeExtension($calls, '.json'))
            InvokeChecked $py @('-3', '-m', 'module2_preprocessing.build_replay_calls',
                '--raw', $Raw, '--output', $calls, '--sim-date', $date,
                '--seed', '1907', '--sample-fraction', '0.002') (Join-Path $inputs "$date/loop10-calls-command.txt")
            RequireFile $calls
        }
        WriteFresh (Join-Path $inputs 'loop10-inputs.complete') ($dates -join ' ')
    }
    if ($Phase -in @('Unity', 'Compare', 'All')) {
        $marker = Join-Path $inputs 'loop10-inputs.complete'
        RequireFile $marker
        $preparedDates = [IO.File]::ReadAllText($marker).TrimEnd([char[]]"`r`n") -split ' '
        AssertDateList $preparedDates $marker
        if ($PSBoundParameters.ContainsKey('InputsRoot') -and -not $PSBoundParameters.ContainsKey('Dates')) {
            $dates = $preparedDates
        }
        if ($RepeatBaseline -and ($dates -join ' ') -ne $defaultDateMarker) {
            throw '-RepeatBaseline requires the default date list.'
        }
        foreach ($date in $dates) {
            if ($date -cnotin $preparedDates) { throw "Date ${date} is not listed in $marker" }
            RequireFile (ForecastFile $date)
            RequireFile (CallsFile $date)
        }
    }
    $modes = @('baseline', 'policy')
    if ($RemainingDemandFilter -or $PolicyOnly) { $modes = @('policy') }
    if ($Phase -in @('Unity', 'All')) {
        $servicePython = & $py -3 -c 'import sys; print(sys.executable)'
        if ($LASTEXITCODE -ne 0 -or -not $servicePython) { throw 'Could not resolve service Python.' }
        RequireFile $servicePython
        foreach ($date in $dates) {
            $day = Join-Path $OutputRoot $date
            if (Test-Path -LiteralPath $day) {
                if (Test-Path -LiteralPath (Join-Path $day 'loop10-unity.complete')) {
                    CheckGroup $day $modes
                    Write-Host "Keeping completed pair: $day"
                } else {
                    Write-Warning "Keeping incomplete pair: $day; retry it in a fresh root."
                }
                continue
            }
            RunGroup $date $day $modes
        }
        if ($RepeatBaseline) {
            CheckGroup (Join-Path $OutputRoot $dates[0]) $modes
            if (Test-Path -LiteralPath $repeat) { CheckGroup $repeat @('baseline') }
            else { RunGroup $dates[0] $repeat @('baseline') }
        }
        foreach ($date in $dates) { CheckGroup (Join-Path $OutputRoot $date) $modes }
    }
    if ($Phase -in @('Compare', 'All')) {
        $checkRepeat = ($dates -join ' ') -eq $defaultDateMarker -and
            ($RepeatBaseline -or (Test-Path -LiteralPath $repeat))
        foreach ($date in $dates) {
            $day = Join-Path $OutputRoot $date
            CheckGroup $day $modes
            foreach ($name in @('comparison.csv', 'comparison_by_zone.csv', 'comparison.png',
                'paired_calls.csv', 'objective_summary.json', 'loop10-compare-command.txt')) {
                RequireFresh (Join-Path $day $name)
            }
            foreach ($mode in $modes) { RequireFresh (Join-Path $day "$mode/loop10-verify-command.txt") }
        }
        if ($checkRepeat) {
            CheckGroup $repeat @('baseline')
            $arm = Join-Path $repeat 'baseline'
            RequireFresh (Join-Path $repeat 'loop10-repeat-check-command.txt')
            VerifyDispatch $arm
            $reference = Join-Path $OutputRoot "$($dates[0])/baseline"
            # Validate the repeat against its own session, not the main pair's session.
            $check = @'
import sys
from pathlib import Path
sys.path.insert(0, 'scripts')
from compare_taxi_policy import (read_selection, load_mode, file_sha256,
    require, read_expected_calls, check_expected_calls, read_predictions)
root, reference, forecasts, calls, counts = map(Path, sys.argv[1:6])
date = sys.argv[6]
selection = read_selection(root / 'selection.json', file_sha256(forecasts), date)
require(selection[4].lower() == file_sha256(counts), 'repeat observations differ')
data = load_mode(root, 'baseline', selection)
check_expected_calls(data['calls'], read_expected_calls(calls), root)
expected = read_predictions(forecasts, date)
actual = data['predictions']
require(actual.keys() == expected.keys() and all(abs(actual[k] - expected[k]) <= 1e-12 for k in expected),
        'repeat forecasts differ')
for name in ('events.csv', 'ticks.csv', 'predictions.csv', 'fleet.csv'):
    require(file_sha256(root / 'baseline' / name) == file_sha256(reference / name),
            f'repeat {name} differs from Jan 30 baseline')
print('PASS Jan 30 baseline repeat')
'@
            InvokeChecked $py @('-3', '-c', $check, $repeat, $reference, (ForecastFile $dates[0]),
                (CallsFile $dates[0]), $Counts, $dates[0]) (Join-Path $repeat 'loop10-repeat-check-command.txt')
        }
        foreach ($date in $dates) {
            $day = Join-Path $OutputRoot $date
            foreach ($mode in $modes) { VerifyDispatch (Join-Path $day $mode) }
            InvokeChecked $py @('-3', 'scripts/compare_taxi_policy.py', '--run-dir', $day,
                '--sim-date', $date, '--expected-forecasts', (ForecastFile $date),
                '--expected-calls', (CallsFile $date), '--expected-observations', $Counts) `
                (Join-Path $day 'loop10-compare-command.txt')
        }
    }
    Write-Host "Loop 10 $Phase complete: $OutputRoot"
} finally { Pop-Location }
