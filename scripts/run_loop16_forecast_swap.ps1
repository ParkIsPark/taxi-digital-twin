#Requires -Version 7.0
<#
.SYNOPSIS
Run the frozen Loop 16 two-date, policy-only forecast swap.
.DESCRIPTION
The orchestrator must hold the shared unity-editor lock for the entire run.
Close Unity first. This script does not acquire the lock or build anything.
It runs Loop 10's Unity phase once per arm, with the same counts, scale,
policy and dates. The prepared input markers must contain exactly
"2025-02-08 2025-02-12". Both output arm directories must be absent before
starting; failed or partial output is retained and must not be reused.

All relative paths are relative to the repository, not the current directory.
Override E1Provenance if the frozen E1 provenance is stored elsewhere. It
must be the exact provenance referenced by the evaluation provenance and
contain forecasts keyed by date with sha256 fields. The candidate provenance
paths are relative to the evaluation directory.
.EXAMPLE
./scripts/run_loop16_forecast_swap.ps1 -Counts output/sdlc/loop16/counts-through-feb14.csv -ScaleFile output/sdlc/loop10/scale.json -E1Provenance output/sdlc/loop16/e1-test/provenance.json
#>
[CmdletBinding()]
param(
    [string]$Unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe',
    [string]$Counts = 'output/sdlc/loop16/counts-through-feb14.csv',
    [string]$ScaleFile = 'output/sdlc/loop10/scale.json',
    [string]$E1Provenance = 'output/sdlc/loop16/e1-test/provenance.json'
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$dates = @('2025-02-08', '2025-02-12')
$dateMarker = $dates -join ' '
$inputRoot = [IO.Path]::GetFullPath('output/sdlc/loop16/inputs', $repo)
$outputRoot = [IO.Path]::GetFullPath('output/sdlc/loop16/unity', $repo)
$evaluation = [IO.Path]::GetFullPath('output/sdlc/loop16/evaluation', $repo)
$runner = Join-Path $repo 'scripts/run_loop10_scale.ps1'
$summaryPath = Join-Path $evaluation 'summary.json'
$candidateProvenancePath = Join-Path $evaluation 'provenance.json'
$Unity = [IO.Path]::GetFullPath($Unity, $repo)
$Counts = [IO.Path]::GetFullPath($Counts, $repo)
$ScaleFile = [IO.Path]::GetFullPath($ScaleFile, $repo)
$E1Provenance = [IO.Path]::GetFullPath($E1Provenance, $repo)

function RequireFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Missing file: $Path" }
}
function Digest([string]$Path) {
    RequireFile $Path
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function ReadJson([string]$Path) {
    RequireFile $Path
    return [IO.File]::ReadAllText($Path) | ConvertFrom-Json -AsHashtable
}
function AssertNoUnity {
    if (Get-Process -Name Unity -ErrorAction SilentlyContinue) {
        throw 'A Unity editor is running. Close it and hold the external unity-editor lock.'
    }
}
function AssertHash([string]$Path, $Expected) {
    if ($Expected -isnot [string] -or $Expected -cnotmatch '\A[0-9a-fA-F]{64}\z') {
        throw "Missing or invalid SHA-256 for $Path"
    }
    $actual = Digest $Path
    if ($actual -ine $Expected) { throw "SHA-256 mismatch: $Path (actual $actual, expected $Expected)" }
}
function AssertMarker([string]$Path) {
    RequireFile $Path
    $actual = [IO.File]::ReadAllText($Path).TrimEnd([char[]]"`r`n")
    if ($actual -cne $dateMarker) { throw "Expected date marker '$dateMarker': $Path" }
}
function AssertFreshOutputs {
    foreach ($arm in @('E1', 'candidate')) {
        $path = Join-Path $outputRoot $arm
        if (Test-Path -LiteralPath $path) { throw "Refusing existing output arm: $path" }
    }
}

# Verify every input before either arm starts. The same snapshot is rechecked
# between arms and after the run so changed inputs cannot silently form a pair.
AssertNoUnity
RequireFile $runner
RequireFile $Unity
if ([IO.Path]::GetFileName($Unity) -ine 'Unity.exe') { throw '-Unity must point to Unity.exe.' }
RequireFile $Counts
RequireFile $ScaleFile
AssertFreshOutputs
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
foreach ($date in $dates) {
    if ($date -cnotin $summary.test_dates) { throw "Date missing from evaluation test dates: $date" }
}

# Keep hashes of all files used in the gate and the delegated calls. Besides
# comparing the two calls files, verify both copied forecasts against the
# frozen provenance; candidate paths are interpreted relative to evaluation.
$snapshot = [ordered]@{}
foreach ($path in @($runner, $Unity, $Counts, $ScaleFile, $summaryPath, $E1Provenance, $candidateProvenancePath)) {
    $snapshot[$path] = Digest $path
}
foreach ($arm in @('E1', 'candidate')) {
    $marker = Join-Path $inputRoot "$arm/loop10-inputs.complete"
    AssertMarker $marker
    $snapshot[$marker] = Digest $marker
}
foreach ($date in $dates) {
    $e1Calls = Join-Path $inputRoot "E1/$date/calls.csv"
    $candidateCalls = Join-Path $inputRoot "candidate/$date/calls.csv"
    $e1CallsHash = Digest $e1Calls
    $candidateCallsHash = Digest $candidateCalls
    if ($e1CallsHash -cne $candidateCallsHash) { throw "Calls differ between arms for $date" }
    $snapshot[$e1Calls] = $e1CallsHash
    $snapshot[$candidateCalls] = $candidateCallsHash

    $e1Forecast = Join-Path $inputRoot "E1/$date/predictions.csv"
    $candidateForecast = Join-Path $inputRoot "candidate/$date/predictions.csv"
    $e1Record = $e1.forecasts[$date]
    $candidateRecord = $candidate.forecasts[$date]
    if ($null -eq $e1Record -or $null -eq $candidateRecord) { throw "Missing forecast provenance for $date" }
    $expectedRelative = "candidate/$date/predictions.csv"
    if ($candidateRecord.path -cne $expectedRelative) { throw "Unexpected candidate provenance path for ${date}: $($candidateRecord.path)" }
    $candidateSource = Join-Path $evaluation $expectedRelative
    AssertHash $e1Forecast $e1Record.sha256
    AssertHash $candidateForecast $candidateRecord.sha256
    AssertHash $candidateSource $candidateRecord.sha256
    $snapshot[$e1Forecast] = Digest $e1Forecast
    $snapshot[$candidateForecast] = Digest $candidateForecast
    $snapshot[$candidateSource] = Digest $candidateSource
    Write-Host "${date}: calls=$e1CallsHash E1=$($snapshot[$e1Forecast]) candidate=$($snapshot[$candidateForecast])"
}
function AssertSnapshot {
    foreach ($entry in $snapshot.GetEnumerator()) { AssertHash $entry.Key $entry.Value }
}

# The Loop 10 runner retains incomplete and completed directories. Do not let
# that resume behaviour turn a partial or previous run into this experiment.
# Require both complete arm paths to be fresh before the first invocation.
AssertSnapshot
AssertFreshOutputs
Push-Location -LiteralPath $repo
try {
    foreach ($arm in @('E1', 'candidate')) {
        AssertNoUnity
        AssertSnapshot
        $armOutput = Join-Path $outputRoot $arm
        if (Test-Path -LiteralPath $armOutput) { throw "Refusing existing output arm: $armOutput" }
        $armInputs = Join-Path $inputRoot $arm
        & $runner -Phase Unity -PolicyOnly -MaxRepositionMinutes 30 `
            -Unity $Unity -Counts $Counts -ScaleFile $ScaleFile `
            -InputsRoot $armInputs -OutputRoot $armOutput -Dates $dates
        foreach ($date in $dates) {
            $complete = Join-Path $armOutput "$date/loop10-unity.complete"
            RequireFile $complete
            if ([IO.File]::ReadAllText($complete).TrimEnd([char[]]"`r`n") -cne $date) {
                throw "Unexpected completion marker: $complete"
            }
        }
        AssertSnapshot
    }
    Write-Host "Loop 16 forecast swap complete: $outputRoot"
} finally {
    Pop-Location
}
