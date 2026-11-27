#Requires -Version 7.0
<#
.SYNOPSIS
Run the fixed Loop 19 E1 OFF versus P3/ETA30 visual pair.
.DESCRIPTION
The caller must hold the external unity-editor lock and close all Unity editors.
This script does not acquire the lock. It never resumes a partial pair: remove
nothing automatically and use a fresh output/sdlc/loop19/m1/pair for a retry.

Before running, supply the independently approved SHA-256 of the 2025-02-12
E1 calls.csv and the actual Loop 16 counts manifest referenced by the Loop 16
evaluation. The calls hash must come from an independently approved record,
not be computed from the unverified file as part of this invocation. The
manifest is checked against the evaluation's counts_manifest_sha256. Forecasts
and counts are checked against the original E1 provenance and its digest in
the Loop 16 evaluation provenance. The Loop 16 candidate calls copy is also
checked for equality, as in the Loop 16 runner. Neither historical runner is
invoked or modified.

-CheckOnly performs preflight and lineage checks without creating output or
starting child processes. It is not a reservation of inputs, outputs, or the
Unity lock. A normal run repeats all checks. Frames are requested at the
predeclared simulation minutes 425, 450 and 480; successful execution alone
is not a claim that the rendered evidence shows a divergence.
.EXAMPLE
./scripts/run_loop19_visual.ps1 -CheckOnly -CountsManifest <manifest.json> -ApprovedCallsSha256 <approved-64-hex-sha256>
#>
[CmdletBinding()]
param(
    [string]$Unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe',
    [string]$Python = 'py.exe',
    [string]$Counts = 'output/sdlc/loop16/counts-through-feb14.csv',
    [string]$ScaleFile = 'output/sdlc/loop10/scale.json',
    [string]$E1Provenance = 'output/sdlc/loop16/e1-test/provenance.json',
    [Parameter(Mandatory)][string]$CountsManifest,
    [Parameter(Mandatory)][string]$ApprovedCallsSha256,
    [switch]$CheckOnly
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$date = '2025-02-12'
$rateText = '0.23251647577353432'
$culture = [Globalization.CultureInfo]::InvariantCulture
$pair = Join-Path $repo 'output/sdlc/loop19/m1/pair'
$project = Join-Path $repo 'module1_simulation'
$sourceRoot = Join-Path $repo 'output/sdlc/loop16/inputs/E1'
$calls = Join-Path $sourceRoot "$date/calls.csv"
$forecasts = Join-Path $sourceRoot "$date/predictions.csv"
$candidateCalls = Join-Path $repo "output/sdlc/loop16/inputs/candidate/$date/calls.csv"
$marker = Join-Path $sourceRoot 'loop10-inputs.complete'
$summaryPath = Join-Path $repo 'output/sdlc/loop16/evaluation/summary.json'
$evalPath = Join-Path $repo 'output/sdlc/loop16/evaluation/provenance.json'
$serviceScript = Join-Path $repo 'scripts/taxi_policy_service.py'
$compareScript = Join-Path $repo 'scripts/compare_taxi_policy.py'
$verifyScript = Join-Path $repo 'scripts/verify_unity_dispatch_log.py'
function FullPath([string]$Path) { [IO.Path]::GetFullPath($Path, $repo) }
function RequireFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Missing file: $Path" }
}
function Digest([string]$Path) {
    RequireFile $Path
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function AssertHash([string]$Path, $Expected) {
    if ($Expected -isnot [string] -or $Expected -cnotmatch '\A[0-9a-fA-F]{64}\z') {
        throw "Missing or invalid SHA-256 for $Path"
    }
    $actual = Digest $Path
    if ($actual -ine $Expected) { throw "SHA-256 mismatch: $Path (actual $actual, expected $Expected)" }
}
function ReadJson([string]$Path) {
    RequireFile $Path
    [IO.File]::ReadAllText($Path) | ConvertFrom-Json -AsHashtable
}
function AssertFresh {
    if (Test-Path -LiteralPath $pair) { throw "Refusing existing output branch: $pair" }
}
function AssertNoUnity {
    if (Get-Process -Name Unity -ErrorAction SilentlyContinue) {
        throw 'A Unity editor is running. Close it and hold the external unity-editor lock.'
    }
}
function WriteFresh([string]$Path, [string]$Text) {
    $stream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        $bytes = [Text.UTF8Encoding]::new($false).GetBytes($Text + "`n")
        $stream.Write($bytes, 0, $bytes.Length)
    } finally { $stream.Dispose() }
}
function RecordCommand([string]$Path, [string]$Exe, [string[]]$Argv) {
    $json = ConvertTo-Json -Compress -InputObject (@($Exe) + $Argv)
    WriteFresh $Path $json
    Write-Host $json
}
# Redirect streams asynchronously so a verbose child cannot deadlock on a full pipe.
function StartChild([string]$Exe, [string[]]$Argv, [string]$Stdout, [string]$Stderr) {
    $out = [IO.File]::Open($Stdout, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        $err = [IO.File]::Open($Stderr, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    } catch { $out.Dispose(); throw }
    $proc = $null
    try {
        $info = [Diagnostics.ProcessStartInfo]::new()
        $info.FileName = $Exe
        $info.WorkingDirectory = $repo
        $info.UseShellExecute = $false
        $info.CreateNoWindow = $true
        $info.RedirectStandardOutput = $true
        $info.RedirectStandardError = $true
        $info.Environment['PYTHONDONTWRITEBYTECODE'] = '1'
        foreach ($token in $Argv) { $info.ArgumentList.Add($token) }
        $proc = [Diagnostics.Process]::Start($info)
        if ($null -eq $proc) { throw "Failed to start $Exe" }
        $outTask = $proc.StandardOutput.BaseStream.CopyToAsync($out)
        $errTask = $proc.StandardError.BaseStream.CopyToAsync($err)
        return @{ Process = $proc; Out = $out; Err = $err; OutTask = $outTask; ErrTask = $errTask }
    } catch {
        if ($null -ne $proc) {
            try { if (-not $proc.HasExited) { $proc.Kill(); $proc.WaitForExit() } } finally { $proc.Dispose() }
        }
        $out.Dispose(); $err.Dispose()
        throw
    }
}
function StopChild($Child) {
    if ($null -eq $Child) { return }
    $proc = $Child.Process
    try {
        if (-not $proc.HasExited) {
            try { $proc.Kill() } catch { if (-not $proc.HasExited) { throw } }
        }
        $proc.WaitForExit()
        $Child.OutTask.GetAwaiter().GetResult()
        $Child.ErrTask.GetAwaiter().GetResult()
    } finally { $Child.Out.Dispose(); $Child.Err.Dispose(); $proc.Dispose() }
}
function InvokeChecked([string]$Exe, [string[]]$Argv, [string]$Stem) {
    RecordCommand "$Stem.argv.json" $Exe $Argv
    $child = StartChild $Exe $Argv "$Stem.stdout.log" "$Stem.stderr.log"
    try {
        $child.Process.WaitForExit()
        if ($child.Process.ExitCode -ne 0) { throw "$Exe exited with code $($child.Process.ExitCode); see $Stem logs" }
    } finally { StopChild $child }
}
function CheckSettings([string]$Arm, [string]$Mode) {
    $path = Join-Path $Arm 'eta_settings.csv'
    RequireFile $path
    $rows = @(Import-Csv -LiteralPath $path)
    if ($rows.Count -ne 1) { throw "Expected one settings row: $path" }
    $row = $rows[0]
    foreach ($field in @('sim_minutes_per_second', 'vehicle_speed', 'step_seconds', 'max_eta_minutes')) {
        if ($null -eq $row.PSObject.Properties[$field]) { throw "Missing field $field in $path" }
    }
    $value = 0.0
    foreach ($entry in @(@('sim_minutes_per_second', [double]::Parse($rateText, $culture)), @('vehicle_speed', 16.0), @('step_seconds', (1.0 / 30.0)))) {
        if (-not [double]::TryParse($row.($entry[0]), [Globalization.NumberStyles]::Float, $culture, [ref]$value) -or $value -ne $entry[1]) {
            throw "Unexpected $($entry[0]) in $path"
        }
    }
    if ($Mode -eq 'policy') {
        if (-not [double]::TryParse($row.max_eta_minutes, [Globalization.NumberStyles]::Float, $culture, [ref]$value) -or $value -ne 30) { throw "Expected policy ETA 30: $path" }
    } elseif (-not [string]::IsNullOrEmpty($row.max_eta_minutes)) { throw "Expected blank baseline ETA: $path" }
}

$Unity = FullPath $Unity
$Counts = FullPath $Counts
$ScaleFile = FullPath $ScaleFile
$E1Provenance = FullPath $E1Provenance
$CountsManifest = FullPath $CountsManifest
if ($Python -match '[/\\]' -or [IO.Path]::IsPathRooted($Python)) {
    $Python = FullPath $Python
} else {
    $cmd = Get-Command $Python -CommandType Application -ErrorAction Stop | Select-Object -First 1
    $Python = $cmd.Source
}
RequireFile $Python
$pythonPrefix = @()
if ([IO.Path]::GetFileName($Python) -ieq 'py.exe') { $pythonPrefix = @('-3') }
RequireFile $Unity
if ([IO.Path]::GetFileName($Unity) -ine 'Unity.exe') { throw '-Unity must point to Unity.exe.' }
RequireFile (Join-Path $project 'ProjectSettings/ProjectVersion.txt')
foreach ($path in @($serviceScript, $compareScript, $verifyScript, $calls, $candidateCalls, $forecasts, $marker, $Counts, $CountsManifest, $ScaleFile)) { RequireFile $path }
AssertFresh
AssertNoUnity
if ([IO.File]::ReadAllText($marker).TrimEnd([char[]]"`r`n") -cne '2025-02-08 2025-02-12') { throw "Unexpected E1 input marker: $marker" }
$summary = ReadJson $summaryPath
$evaluation = ReadJson $evalPath
$e1 = ReadJson $E1Provenance
if ($summary.forecast_improvement_supported -isnot [bool] -or -not $summary.forecast_improvement_supported -or
    $summary.protocol -cne 'loop16-v1' -or $evaluation.protocol -cne 'loop16-v1' -or
    $summary.candidate.id -cne 'regional-w0.2' -or $evaluation.candidate.id -cne $summary.candidate.id) {
    throw 'Unexpected Loop 16 evaluation gate, protocol, or candidate.'
}
foreach ($field in @('input_sha256', 'lock_sha256', 'counts_manifest_sha256')) {
    if ($summary[$field] -isnot [string] -or $summary[$field] -cnotmatch '\A[0-9a-fA-F]{64}\z' -or $evaluation[$field] -ine $summary[$field]) {
        throw "Evaluation summary/provenance mismatch: $field"
    }
}
if ($date -cnotin $summary.test_dates) { throw "Missing $date in evaluation test dates" }
AssertHash $E1Provenance $evaluation.baseline_provenance_sha256
AssertHash $Counts $summary.input_sha256
AssertHash $Counts $e1.input_sha256
AssertHash $CountsManifest $summary.counts_manifest_sha256
if ($null -eq $e1.forecasts[$date]) { throw "Missing E1 forecast provenance for $date" }
AssertHash $forecasts $e1.forecasts[$date].sha256
AssertHash $calls $ApprovedCallsSha256
AssertHash $candidateCalls $ApprovedCallsSha256
$scale = ReadJson $ScaleFile
$scaleValue = $scale.minutes_per_second
if (($scaleValue -isnot [int] -and $scaleValue -isnot [long] -and $scaleValue -isnot [double] -and $scaleValue -isnot [System.Numerics.BigInteger]) -or
    -not [double]::IsFinite([double]$scaleValue) -or [double]$scaleValue -ne [double]::Parse($rateText, $culture)) {
    throw "Scale must contain the fixed Loop 10 minutes_per_second $rateText"
}
# Snapshot the exact source bytes used in the gate; check them around both arms.
$snapshot = [ordered]@{}
foreach ($path in @($calls, $candidateCalls, $forecasts, $marker, $Counts, $CountsManifest, $ScaleFile, $E1Provenance, $summaryPath, $evalPath, $serviceScript, $compareScript, $verifyScript, (Join-Path $project 'ProjectSettings/ProjectVersion.txt'))) {
    $snapshot[$path] = Digest $path
}
function AssertSnapshot {
    foreach ($entry in $snapshot.GetEnumerator()) { AssertHash $entry.Key $entry.Value }
}
AssertSnapshot
if ($CheckOnly) {
    Write-Host "PASS preflight only: E1 $date; calls=$($snapshot[$calls]); forecast=$($snapshot[$forecasts]); pair must remain fresh. Hold the external Unity lock for the run."
    return
}

AssertFresh
AssertNoUnity
AssertSnapshot
# Retain partial output on every failure. Only the pair branch is new.
New-Item -ItemType Directory -Path (Split-Path -Parent $pair) -Force | Out-Null
New-Item -ItemType Directory -Path $pair -ErrorAction Stop | Out-Null
$clone = Join-Path $pair 'inputs'
New-Item -ItemType Directory -Path $clone | Out-Null
$cloneCalls = Join-Path $clone 'calls.csv'
$cloneForecasts = Join-Path $clone 'predictions.csv'
$cloneCounts = Join-Path $clone 'counts.csv'
Copy-Item -LiteralPath $calls -Destination $cloneCalls
Copy-Item -LiteralPath $forecasts -Destination $cloneForecasts
Copy-Item -LiteralPath $Counts -Destination $cloneCounts
function AssertClones {
    AssertHash $cloneCalls $snapshot[$calls]
    AssertHash $cloneForecasts $snapshot[$forecasts]
    AssertHash $cloneCounts $snapshot[$Counts]
}
AssertSnapshot
AssertClones
$evidence = [ordered]@{ date = $date; source_sha256 = $snapshot; approved_calls_sha256 = $ApprovedCallsSha256.ToLowerInvariant(); frame_minutes = @(425, 450, 480); minutes_per_second = $rateText; policy_preset = 3; policy_max_reposition_minutes = 30 }
WriteFresh (Join-Path $pair 'lineage.json') (ConvertTo-Json -Depth 8 -InputObject $evidence)

# A single service supplies one selection.json and both arms, as expected by
# compare_taxi_policy.py. The service itself creates the arm ticks files.
$serviceArgs = @($pythonPrefix) + @($serviceScript, '--observations', $cloneCounts, '--forecasts', $cloneForecasts,
    '--output-dir', $pair, '--sim-date', $date, '--sample-fraction', '0.002', '--seed', '1907')
RecordCommand (Join-Path $pair 'service.argv.json') $Python $serviceArgs
$service = $null
try {
    $service = StartChild $Python $serviceArgs (Join-Path $pair 'service.stdout.log') (Join-Path $pair 'service.stderr.log')
    $portFile = Join-Path $pair 'port.txt'
    $deadline = [DateTime]::UtcNow.AddSeconds(120)
    $port = 0
    do {
        if ($service.Process.HasExited) { throw "Service exited ($($service.Process.ExitCode)); see service logs" }
        if ((Test-Path -LiteralPath $portFile -PathType Leaf) -and
            [int]::TryParse([IO.File]::ReadAllText($portFile).Trim(), [ref]$port) -and $port -ge 1 -and $port -le 65535) { break }
        if ([DateTime]::UtcNow -ge $deadline) { throw "Timed out waiting for $portFile" }
        Start-Sleep -Milliseconds 250
    } while ($true)
    RequireFile (Join-Path $pair 'selection.json')
    foreach ($mode in @('baseline', 'policy')) {
        AssertNoUnity
        AssertSnapshot
        AssertClones
        if ($service.Process.HasExited) { throw 'Service exited unexpectedly before Unity.' }
        $arm = Join-Path $pair $mode
        RequireFile (Join-Path $arm 'ticks.csv')
        $unityArgs = @('-batchmode', '-projectPath', $project, '-executeMethod', 'TaxiPolicySmoke.Run',
            '-taxiLoopMode', $mode, '-taxiLoopUrl', "http://127.0.0.1:$port/tick", '-taxiLoopOut', $arm,
            '-taxiLoopCalls', $cloneCalls, '-taxiLoopSimDate', $date,
            '-taxiLoopMinutesPerSecond', $rateText, '-taxiLoopFrameMinutes', '425,450,480',
            '-taxiLoopEtaDiagnostics', 'true', '-logFile', (Join-Path $arm 'unity.log'))
        if ($mode -eq 'policy') { $unityArgs += @('-taxiLoopPreset', '3', '-taxiLoopMaxRepositionMinutes', '30') }
        InvokeChecked $Unity $unityArgs (Join-Path $arm 'unity')
        if ($service.Process.HasExited) { throw 'Service exited unexpectedly during Unity.' }
        RequireFile (Join-Path $arm 'run.csv')
        CheckSettings $arm $mode
        AssertSnapshot
        AssertClones
    }
} finally { StopChild $service }

foreach ($mode in @('baseline', 'policy')) {
    $arm = Join-Path $pair $mode
    $events = Join-Path $arm 'events.csv'
    RequireFile $events
    InvokeChecked $Python (@($pythonPrefix) + @($verifyScript, $events)) (Join-Path $arm 'verify')
}
AssertSnapshot
AssertClones
InvokeChecked $Python (@($pythonPrefix) + @($compareScript, '--run-dir', $pair, '--sim-date', $date,
    '--expected-forecasts', $cloneForecasts, '--expected-calls', $cloneCalls, '--expected-observations', $cloneCounts)) (Join-Path $pair 'compare')
AssertSnapshot
AssertClones
WriteFresh (Join-Path $pair 'loop19-unity.complete') $date
Write-Host "Loop 19 pair and comparison completed: $pair. Inspect frame and telemetry evidence separately."
