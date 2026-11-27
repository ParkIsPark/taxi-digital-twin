#Requires -Version 7.0
<#
.SYNOPSIS
Run the Loop 17 policy-only decision-trace OFF/ON pairs.
.DESCRIPTION
The orchestrator must hold the external unity-editor lock throughout a run.
No lock is acquired here. Close Unity before running. CheckOnly validates
inputs and fresh selected output arms without starting Unity or checking for
an active editor. All paths are relative to the repository.

All runs both trace modes; off or on can be used for separate orchestration.
Each selected output arm must be absent, including after a failed attempt;
partial or completed outputs are never resumed. CountsManifest may be
specified if the frozen Loop 16 counts manifest is stored elsewhere.
#>
[CmdletBinding()]
param(
    [ValidateSet('All', 'off', 'on')][string]$TraceMode = 'All',
    [switch]$CheckOnly,
    [string]$Unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe',
    [string]$Counts = 'output/sdlc/loop16/counts-through-feb14.csv',
    [string]$CountsManifest = 'output/sdlc/loop16/counts-through-feb14.json',
    [string]$ScaleFile = 'output/sdlc/loop10/scale.json',
    [string]$E1Provenance = 'output/sdlc/loop16/e1-test/provenance.json'
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$dates = @('2025-02-08', '2025-02-12')
$dateMarker = $dates -join ' '
$arms = @('E1', 'candidate')
$modes = if ($TraceMode -ieq 'All') { @('off', 'on') } else { @($TraceMode.ToLowerInvariant()) }
$inputRoot = [IO.Path]::GetFullPath('output/sdlc/loop16/inputs', $repo)
$outputRoot = [IO.Path]::GetFullPath('output/sdlc/loop17', $repo)
$archiveRoot = [IO.Path]::GetFullPath('output/sdlc/loop16/unity', $repo)
$evaluation = [IO.Path]::GetFullPath('output/sdlc/loop16/evaluation', $repo)
$runner = Join-Path $repo 'scripts/run_loop10_scale.ps1'
$summaryPath = Join-Path $evaluation 'summary.json'
$candidateProvenancePath = Join-Path $evaluation 'provenance.json'
$Unity = [IO.Path]::GetFullPath($Unity, $repo)
$Counts = [IO.Path]::GetFullPath($Counts, $repo)
$CountsManifest = [IO.Path]::GetFullPath($CountsManifest, $repo)
$ScaleFile = [IO.Path]::GetFullPath($ScaleFile, $repo)
$E1Provenance = [IO.Path]::GetFullPath($E1Provenance, $repo)

function RequireFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Missing file: $Path" }
}
function Digest([string]$Path) {
    RequireFile $Path
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function ReadJson([string]$Path) {
    RequireFile $Path
    [IO.File]::ReadAllText($Path) | ConvertFrom-Json -AsHashtable
}
function AssertHash([string]$Path, $Expected) {
    if ($Expected -isnot [string] -or $Expected -cnotmatch '\A[0-9a-fA-F]{64}\z') {
        throw "Missing or invalid SHA-256 for $Path"
    }
    $actual = Digest $Path
    if ($actual -ine $Expected) { throw "SHA-256 mismatch: $Path (actual $actual, expected $Expected)" }
}
function AssertNoUnity {
    if (Get-Process -Name Unity -ErrorAction SilentlyContinue) {
        throw 'A Unity editor is running. Close it and hold the external unity-editor lock.'
    }
}
function AssertFresh([string]$Path) {
    if (Test-Path -LiteralPath $Path) { throw "Refusing existing output arm: $Path" }
}
function AssertFreshSelected {
    foreach ($mode in $modes) {
        foreach ($arm in $arms) { AssertFresh (Join-Path $outputRoot "$mode/$arm") }
    }
}
function AssertMarker([string]$Path) {
    RequireFile $Path
    $actual = [IO.File]::ReadAllText($Path).TrimEnd([char[]]"`r`n")
    if ($actual -cne $dateMarker) { throw "Expected date marker '$dateMarker': $Path" }
}

# Retain a digest for every file used by the gate or passed to Loop 10.
# Rechecking this snapshot prevents different batches from using changed inputs.
$snapshot = [ordered]@{}
function Remember([string]$Path) {
    $hash = Digest $Path
    if ($snapshot.Contains($Path) -and $snapshot[$Path] -cne $hash) {
        throw "Input changed during preflight: $Path"
    }
    $snapshot[$Path] = $hash
}
function AssertSnapshot {
    foreach ($entry in $snapshot.GetEnumerator()) { AssertHash $entry.Key $entry.Value }
}

RequireFile $runner
AssertFreshSelected
if (-not $CheckOnly) {
    AssertNoUnity
    RequireFile $Unity
    if ([IO.Path]::GetFileName($Unity) -ine 'Unity.exe') { throw '-Unity must point to Unity.exe.' }
    RequireFile (Join-Path $repo 'module1_simulation/ProjectSettings/ProjectVersion.txt')
}
foreach ($path in @($runner, $Counts, $CountsManifest, $ScaleFile, $summaryPath, $E1Provenance, $candidateProvenancePath)) {
    Remember $path
}
$summary = ReadJson $summaryPath
$e1 = ReadJson $E1Provenance
$candidate = ReadJson $candidateProvenancePath
if ($summary.forecast_improvement_supported -isnot [bool] -or -not $summary.forecast_improvement_supported) {
    throw 'Loop 16 forecast improvement gate is not true.'
}
if ($summary.protocol -cne 'loop16-v1' -or $candidate.protocol -cne 'loop16-v1' -or
    $summary.candidate.id -cne 'regional-w0.2' -or $candidate.candidate.id -cne $summary.candidate.id) {
    throw 'Unexpected Loop 16 protocol or candidate.'
}
foreach ($field in @('input_sha256', 'lock_sha256', 'counts_manifest_sha256')) {
    $value = $summary[$field]
    if ($value -isnot [string] -or $value -cnotmatch '\A[0-9a-fA-F]{64}\z' -or
        $candidate[$field] -ine $value) { throw "Evaluation summary/provenance mismatch: $field" }
}
AssertHash $E1Provenance $candidate.baseline_provenance_sha256
AssertHash $Counts $summary.input_sha256
AssertHash $Counts $e1.input_sha256
AssertHash $CountsManifest $summary.counts_manifest_sha256
foreach ($date in $dates) {
    if ($date -cnotin $summary.test_dates) { throw "Date missing from evaluation test dates: $date" }
}

$scaleHash = $snapshot[$ScaleFile]
foreach ($arm in $arms) {
    $marker = Join-Path $inputRoot "$arm/loop10-inputs.complete"
    Remember $marker
    AssertMarker $marker
    foreach ($date in $dates) {
        # All four successful Loop 16 archival sessions must use this scale.
        $archivedHash = Join-Path $archiveRoot "$arm/$date/loop10-scale.sha256"
        Remember $archivedHash
        if ([IO.File]::ReadAllText($archivedHash).Trim() -ine $scaleHash) {
            throw "Scale differs from archival Loop 16 session: $archivedHash"
        }
    }
}
foreach ($date in $dates) {
    $e1Calls = Join-Path $inputRoot "E1/$date/calls.csv"
    $candidateCalls = Join-Path $inputRoot "candidate/$date/calls.csv"
    # E1's original calls sidecar anchors both identical calls copies.
    $callsMetadata = Join-Path $inputRoot "E1/$date/calls.json"
    foreach ($path in @($e1Calls, $candidateCalls, $callsMetadata)) { Remember $path }
    if ($snapshot[$e1Calls] -cne $snapshot[$candidateCalls]) { throw "Calls differ between arms for $date" }
    $calls = ReadJson $callsMetadata
    if ($calls.sim_date -cne $date -or $calls.seed -isnot [long] -or $calls.seed -ne 1907 -or
        ($calls.sample_fraction -isnot [double] -and $calls.sample_fraction -isnot [decimal]) -or
        $calls.sample_fraction -ne 0.002) {
        throw "Unexpected calls date, seed or sample fraction: $callsMetadata"
    }
    AssertHash $e1Calls $calls.csv_sha256
    AssertHash $candidateCalls $calls.csv_sha256

    $e1Forecast = Join-Path $inputRoot "E1/$date/predictions.csv"
    $candidateForecast = Join-Path $inputRoot "candidate/$date/predictions.csv"
    $e1Record = $e1.forecasts[$date]
    $candidateRecord = $candidate.forecasts[$date]
    if ($null -eq $e1Record -or $null -eq $candidateRecord) { throw "Missing forecast provenance for $date" }
    $expectedRelative = "candidate/$date/predictions.csv"
    if ($candidateRecord.path -cne $expectedRelative) {
        throw "Unexpected candidate provenance path for ${date}: $($candidateRecord.path)"
    }
    $candidateSource = Join-Path $evaluation $expectedRelative
    foreach ($path in @($e1Forecast, $candidateForecast, $candidateSource)) { Remember $path }
    AssertHash $e1Forecast $e1Record.sha256
    AssertHash $candidateForecast $candidateRecord.sha256
    AssertHash $candidateSource $candidateRecord.sha256
    Write-Host "${date}: calls=$($snapshot[$e1Calls]) E1=$($snapshot[$e1Forecast]) candidate=$($snapshot[$candidateForecast])"
}
AssertSnapshot
AssertFreshSelected
if ($CheckOnly) {
    Write-Host 'Loop 17 preflight passed; no Unity runs started.'
    return
}

Push-Location -LiteralPath $repo
try {
    foreach ($mode in $modes) {
        foreach ($arm in $arms) {
            AssertNoUnity
            AssertSnapshot
            $armOutput = Join-Path $outputRoot "$mode/$arm"
            AssertFresh $armOutput
            $armInputs = Join-Path $inputRoot $arm
            & $runner -Phase Unity -PolicyOnly -DecisionTrace:($mode -eq 'on') -MaxRepositionMinutes 30 `
                -Unity $Unity -Counts $Counts -ScaleFile $ScaleFile `
                -InputsRoot $armInputs -OutputRoot $armOutput -Dates $dates
            foreach ($date in $dates) {
                $complete = Join-Path $armOutput "$date/loop10-unity.complete"
                RequireFile $complete
                if ([IO.File]::ReadAllText($complete).TrimEnd([char[]]"`r`n") -cne $date) {
                    throw "Unexpected completion marker: $complete"
                }
            }
        }
    }
    AssertSnapshot
    Write-Host "Loop 17 trace run complete: $outputRoot"
} finally {
    Pop-Location
}
