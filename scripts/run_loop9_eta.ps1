#Requires -Version 7.0
<#
.SYNOPSIS
Reproduce the three Loop 9 pairs and the Jan 27 uncapped diagnostic.
.DESCRIPTION
Before Unity or All, acquire the external unity-editor lock and hold it until
this script exits. Close all Unity editors first. Do not pass -quit: the smoke
method exits the editor after Play mode completes.
Relative paths are repo-relative. Use a fresh output root for Inputs or All;
then use that same root for Unity and Compare. Use a new root for retries that
would overwrite evidence. The Windows py -3 environment must have the replay
and service dependencies installed.
#>
[CmdletBinding()]
param(
    [string]$Unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe',
    [string]$ForecastPython = 'output/sdlc/gpu-transformer-env/Scripts/python.exe',
    [string]$OutputRoot = 'output/sdlc/loop9/experiment',
    [ValidateSet('Inputs', 'Unity', 'Compare', 'All')][string]$Phase = 'All',
    [string]$Counts = 'output/sdlc/loop7/counts.csv',
    [string]$Checkpoints = 'output/sdlc/loop7/experiment',
    [string]$Raw = 'output/sdlc/gpu-transformer/raw/fhvhv_tripdata_2025-01.parquet'
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$dates = @('2025-01-27', '2025-01-28', '2025-01-29')

function FullPath([string]$Path) {
    [IO.Path]::GetFullPath($Path, $repo)
}

function RequireFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Missing file: $Path" }
}

function RequireFresh([string]$Path) {
    if (Test-Path -LiteralPath $Path) { throw "Refusing to overwrite: $Path" }
}

function AssertNoUnity {
    if (Get-Process -Name Unity -ErrorAction SilentlyContinue) {
        throw 'A Unity editor is already running. Close it and hold the external unity-editor lock.'
    }
}

# Start-Process joins ArgumentList; encode each token for Windows argv parsing.
function QuoteArg([string]$Value) {
    '"' + ($Value -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
}

function InvokeChecked([string]$Exe, [string[]]$Argv) {
    Write-Host ((QuoteArg $Exe) + ' ' + (($Argv | ForEach-Object { QuoteArg $_ }) -join ' '))
    & $Exe @Argv
    if ($LASTEXITCODE -ne 0) { throw "$Exe exited with code $LASTEXITCODE" }
}

$OutputRoot = FullPath $OutputRoot
$Counts = FullPath $Counts
$inputs = Join-Path $OutputRoot 'inputs'
$diagnostic = Join-Path $OutputRoot '2025-01-27-uncapped'
$project = Join-Path $repo 'module1_simulation'

function ForecastFile([string]$Date) { Join-Path $inputs "$Date/predictions.csv" }
function CallsFile([string]$Date) { Join-Path $inputs "$Date/calls.csv" }

function RunGroup([string]$Date, [string]$Directory, [switch]$Uncapped) {
    AssertNoUnity
    RequireFresh $Directory
    New-Item -ItemType Directory -Path $Directory | Out-Null
    $argv = @('scripts/taxi_policy_service.py', '--observations', $Counts,
        '--forecasts', (ForecastFile $Date), '--output-dir', $Directory,
        '--sim-date', $Date, '--sample-fraction', '0.002', '--seed', '1907')
    $commandLine = ($argv | ForEach-Object { QuoteArg $_ }) -join ' '
    Write-Host "Starting service for $Directory`: $servicePython $commandLine"
    $service = Start-Process -FilePath $servicePython -ArgumentList $commandLine -WorkingDirectory $repo `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $Directory 'service.stdout.log') `
        -RedirectStandardError (Join-Path $Directory 'service.stderr.log')
    try {
        $portFile = Join-Path $Directory 'port.txt'
        $deadline = [DateTime]::UtcNow.AddSeconds(120)
        $port = 0
        do {
            if ($service.HasExited) { throw "Service exited with code $($service.ExitCode); see $Directory/service.stderr.log" }
            if (Test-Path -LiteralPath $portFile -PathType Leaf) {
                $text = Get-Content -LiteralPath $portFile -Raw
                if ([int]::TryParse($text, [ref]$port) -and $port -ge 1 -and $port -le 65535) { break }
            }
            if ([DateTime]::UtcNow -ge $deadline) { throw "Timed out waiting for $portFile" }
            Start-Sleep -Milliseconds 250
        } while ($true)
        RequireFile (Join-Path $Directory 'selection.json')
        # Repeat the deterministic OFF baseline for the uncapped comparison.
        foreach ($mode in @('baseline', 'policy')) {
            AssertNoUnity
            if ($service.HasExited) { throw "Service exited unexpectedly: $Directory" }
            $arm = Join-Path $Directory $mode
            RequireFile (Join-Path $arm 'ticks.csv')
            $argv = @('-batchmode', '-nographics', '-projectPath', $project,
                '-executeMethod', 'TaxiPolicySmoke.Run', '-taxiLoopMode', $mode,
                '-taxiLoopUrl', "http://127.0.0.1:$port/tick", '-taxiLoopOut', $arm,
                '-taxiLoopCalls', (CallsFile $Date), '-taxiLoopSimDate', $Date,
                '-logFile', (Join-Path $arm 'unity.log'))
            if ($mode -eq 'policy') {
                $argv += @('-taxiLoopPreset', '3', '-taxiLoopEtaDiagnostics', 'true')
                if (-not $Uncapped) { $argv += @('-taxiLoopMaxRepositionMinutes', '30') }
            }
            $commandLine = ($argv | ForEach-Object { QuoteArg $_ }) -join ' '
            $command = (QuoteArg $Unity) + ' ' + $commandLine
            Write-Host $command
            Set-Content -LiteralPath (Join-Path $arm 'unity-command.txt') -Value $command -Encoding utf8
            $editor = Start-Process -FilePath $Unity -ArgumentList $commandLine -WorkingDirectory $repo `
                -WindowStyle Hidden -PassThru -Wait
            if ($editor.ExitCode -ne 0) { throw "Unity exited with code $($editor.ExitCode); see $arm/unity.log" }
            if ($service.HasExited) { throw "Service exited unexpectedly: $Directory" }
            RequireFile (Join-Path $arm 'run.csv')
            Write-Host "PASS Unity: $Date $mode ($arm)"
        }
    } finally {
        # Kill only the Process object returned by this launch.
        if (-not $service.HasExited) {
            try { $service.Kill($true) } catch { if (-not $service.HasExited) { throw } }
            $service.WaitForExit()
        }
        $service.Dispose()
    }
}

Push-Location -LiteralPath $repo
try {
    $py = (Get-Command py.exe -CommandType Application | Select-Object -First 1).Source
    RequireFile $Counts
    if ($Phase -in @('Unity', 'All')) {
        $Unity = FullPath $Unity
        RequireFile $Unity
        if ([IO.Path]::GetFileName($Unity) -ine 'Unity.exe') { throw '-Unity must point to Unity.exe.' }
        RequireFile (Join-Path $project 'ProjectSettings/ProjectVersion.txt')
        AssertNoUnity
        $servicePython = & $py -3 -c 'import sys; print(sys.executable)'
        if ($LASTEXITCODE -ne 0 -or -not $servicePython) { throw 'Could not resolve the service Python executable.' }
        RequireFile $servicePython
    }
    if ($Phase -in @('Inputs', 'All')) {
        RequireFresh $OutputRoot
        $ForecastPython = FullPath $ForecastPython
        $Checkpoints = FullPath $Checkpoints
        $Raw = FullPath $Raw
        RequireFile $ForecastPython
        RequireFile $Raw
        if (-not (Test-Path -LiteralPath $Checkpoints -PathType Container)) { throw "Missing checkpoint directory: $Checkpoints" }
        New-Item -ItemType Directory -Path $inputs | Out-Null
        Write-Host 'Exporting frozen replay forecasts'
        InvokeChecked $ForecastPython (@('-m', 'module3_prediction.export_replay_forecasts',
            '--input', $Counts, '--checkpoints', $Checkpoints, '--output-dir', $inputs,
            '--sim-date') + $dates + @('--device', 'cuda'))
        foreach ($date in $dates) {
            RequireFile (ForecastFile $date)
            $calls = CallsFile $date
            RequireFresh $calls
            RequireFresh ([IO.Path]::ChangeExtension($calls, '.json'))
            Write-Host "Building replay calls for $date"
            InvokeChecked $py @('-3', '-m', 'module2_preprocessing.build_replay_calls',
                '--raw', $Raw, '--output', $calls, '--sim-date', $date,
                '--seed', '1907', '--sample-fraction', '0.002')
            RequireFile $calls
        }
    }
    if ($Phase -in @('Unity', 'All')) {
        RequireFresh $diagnostic
        foreach ($date in $dates) {
            RequireFile (ForecastFile $date)
            RequireFile (CallsFile $date)
            RequireFresh (Join-Path $OutputRoot $date)
        }
        foreach ($date in $dates) { RunGroup $date (Join-Path $OutputRoot $date) }
        RunGroup $dates[0] $diagnostic -Uncapped
    }
    if ($Phase -in @('Compare', 'All')) {
        $groups = @(
            foreach ($date in $dates) {
                @{ Date = $date; Directory = (Join-Path $OutputRoot $date) }
            }
            @{ Date = $dates[0]; Directory = $diagnostic }
        )
        foreach ($group in $groups) {
            $date = $group.Date
            $day = $group.Directory
            if (-not (Test-Path -LiteralPath $day -PathType Container)) {
                throw "Missing pair directory: $day"
            }
            RequireFile (ForecastFile $date)
            RequireFile (CallsFile $date)
            foreach ($mode in @('baseline', 'policy')) {
                RequireFile (Join-Path $day "$mode/run.csv")
                $events = Join-Path $day "$mode/events.csv"
                RequireFile $events
                InvokeChecked $py @('-3', 'scripts/verify_unity_dispatch_log.py', $events)
                Write-Host "PASS dispatch log: $date $mode"
            }
            InvokeChecked $py @('-3', 'scripts/compare_taxi_policy.py', '--run-dir', $day,
                '--sim-date', $date, '--expected-forecasts', (ForecastFile $date),
                '--expected-calls', (CallsFile $date), '--expected-observations', $Counts)
            Write-Host "PASS comparison: $date ($day)"
        }
    }
    Write-Host "Loop 9 $Phase complete: $OutputRoot"
} finally {
    Pop-Location
}
