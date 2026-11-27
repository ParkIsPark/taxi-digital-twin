#Requires -Version 7.0
<#
.SYNOPSIS
Run the registered Loop 19 OFF versus locked active holdout pairs locally.
.DESCRIPTION
The caller must hold the external Unity editor lock for the entire run and
close all Unity editors. This script does not acquire that lock. CheckOnly is
an input gate, not a reservation. Started output is never removed or resumed.

The SHA arguments must come from independent approved records, not from the
files being checked. LockSha256 is the SHA-256 of the lock file bytes, as
used by the counts producer. The lock's self-excluding canonical hash is
validated separately. The preparation manifest must bind the counts, lock,
protocol, and the holdout interval. The E1 provenance must
bind the same counts and each date's forecast. Calls have independent hashes.
Default paths are relative to the repository; the manifest default is the
counts sidecar, and may be overridden with the actual preparation proof.
No acceptance or pooled aggregation is performed by this runner.
#>
[CmdletBinding()]
param(
    [string]$Unity = 'C:/Program Files/Unity/Hub/Editor/6000.3.27f1/Editor/Unity.exe',
    [string]$Python = 'py.exe',
    [string]$Counts = 'output/sdlc/loop19/holdout/counts.csv',
    [string]$CountsManifest,
    [string]$E1Provenance = 'output/sdlc/loop19/holdout/e1/provenance.json',
    [string]$PolicyLock = 'output/sdlc/loop19/policy-lock.json',
    [string]$Protocol = 'docs/results/loop19/protocol.json',
    [Parameter(Mandatory)][Alias('sha')][string]$LockSha256,
    [Parameter(Mandatory)][string]$CountsManifestSha256,
    [Parameter(Mandatory)][string]$E1ProvenanceSha256,
    [Parameter(Mandatory)][string]$Feb15CallsSha256,
    [Parameter(Mandatory)][string]$Feb16CallsSha256,
    [switch]$CheckOnly
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$root = Join-Path $repo 'output/sdlc/loop19/holdout'
$project = Join-Path $repo 'module1_simulation'
$serviceScript = Join-Path $repo 'scripts/taxi_policy_service.py'
$selectorScript = Join-Path $repo 'scripts/select_loop19_policy.py'
$dates = @('2025-02-15', '2025-02-16')
$rate = '0.23251647577353432'
$culture = [Globalization.CultureInfo]::InvariantCulture
function FullPath([string]$Path) { [IO.Path]::GetFullPath($Path, $repo) }
function RequireFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Missing file: $Path" }
}
function Digest([string]$Path) {
    RequireFile $Path
    (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function AssertHash([string]$Path, $Expected) {
    if ($Expected -isnot [string] -or $Expected -cnotmatch '\A[0-9a-fA-F]{64}\z') { throw "Invalid SHA-256 for $Path" }
    if ((Digest $Path) -ine $Expected) { throw "SHA-256 mismatch: $Path" }
}
function ReadJson([string]$Path) {
    RequireFile $Path
    $v = [IO.File]::ReadAllText($Path) | ConvertFrom-Json -AsHashtable -ErrorAction Stop
    if ($v -isnot [System.Collections.IDictionary]) { throw "Expected JSON object: $Path" }
    return ,$v
}
function AssertFresh([string]$Path) {
    if (Test-Path -LiteralPath $Path) { throw "Refusing existing output: $Path" }
}
function AssertNoUnity {
    if (Get-Process -Name Unity -ErrorAction SilentlyContinue) { throw 'Close Unity and hold the external unity-editor lock.' }
}
function WriteFresh([string]$Path, [string]$Text) {
    $stream = [IO.File]::Open($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try {
        $bytes = [Text.UTF8Encoding]::new($false).GetBytes($Text + "`n")
        $stream.Write($bytes, 0, $bytes.Length)
    } finally { $stream.Dispose() }
}
function RecordCommand([string]$Path, [string]$Exe, [string[]]$Argv) {
    $line = ConvertTo-Json -Compress -InputObject (@($Exe) + $Argv)
    WriteFresh $Path $line
    Write-Host $line
}
function StartChild([string]$Exe, [string[]]$Argv, [string]$Stdout, [string]$Stderr) {
    $out = [IO.File]::Open($Stdout, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try { $err = [IO.File]::Open($Stderr, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read) }
    catch { $out.Dispose(); throw }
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
        $out.Dispose(); $err.Dispose(); throw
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
        [void]$Child.OutTask.GetAwaiter().GetResult()
        [void]$Child.ErrTask.GetAwaiter().GetResult()
    } finally { $Child.Out.Dispose(); $Child.Err.Dispose(); $proc.Dispose() }
}
function InvokeChecked([string]$Exe, [string[]]$Argv, [string]$Stem) {
    RecordCommand "$Stem.argv.json" $Exe $Argv
    $child = StartChild $Exe $Argv "$Stem.stdout.log" "$Stem.stderr.log"
    try {
        $child.Process.WaitForExit()
        if ($child.Process.ExitCode -ne 0) { throw "$Exe exited $($child.Process.ExitCode); see $Stem logs" }
    } finally { StopChild $child }
}
function CheckRunEvidence([string]$Arm) {
    $runPath = Join-Path $Arm 'run.csv'
    RequireFile $runPath
    $runs = @(Import-Csv -LiteralPath $runPath)
    $endMinute = 0
    if ($runs.Count -ne 1 -or -not [int]::TryParse($runs[0].end_minute, [ref]$endMinute) -or $endMinute -ne 1350) { throw "Unexpected run cutoff: $runPath" }

    $fleetPath = Join-Path $Arm 'fleet.csv'
    RequireFile $fleetPath
    $fleet = @(Import-Csv -LiteralPath $fleetPath)
    if ($fleet.Count -ne 3) { throw "Expected three fleet rows: $fleetPath" }
    $taxis = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($row in $fleet) {
        if ([string]::IsNullOrWhiteSpace($row.taxi) -or -not $taxis.Add($row.taxi.Trim())) { throw "Invalid or duplicate fleet taxi: $fleetPath" }
    }

    $logPath = Join-Path $Arm 'unity.log'
    RequireFile $logPath
    $log = [IO.File]::ReadAllText($logPath)
    if ($log -cnotmatch '(?m)^Initialize engine version:\s*6000\.3\.27f1(?=\s|\(|$)' -and
        $log -cnotmatch '(?m)^Built from [^\r\n]*\bVersion is\s*[''"']?6000\.3\.27f1(?=\s|\(|[''"']|$)') { throw "Missing pinned Unity version evidence: $logPath" }
}
function CheckSettings([string]$Arm, [string]$Mode, [int]$Cap) {
    $path = Join-Path $Arm 'eta_settings.csv'
    RequireFile $path
    $rows = @(Import-Csv -LiteralPath $path)
    if ($rows.Count -ne 1) { throw "Expected one settings row: $path" }
    $row = $rows[0]
    foreach ($field in @('sim_minutes_per_second', 'vehicle_speed', 'step_seconds', 'max_eta_minutes')) {
        if ($null -eq $row.PSObject.Properties[$field]) { throw "Missing $field in $path" }
    }
    $actual = 0.0
    foreach ($entry in @(@('sim_minutes_per_second', [double]::Parse($rate, $culture)), @('vehicle_speed', 16.0), @('step_seconds', (1.0 / 30.0)))) {
        if (-not [double]::TryParse($row.($entry[0]), [Globalization.NumberStyles]::Float, $culture, [ref]$actual) -or $actual -ne $entry[1]) { throw "Unexpected $($entry[0]) in $path" }
    }
    if ($Mode -eq 'policy') {
        if (-not [double]::TryParse($row.max_eta_minutes, [Globalization.NumberStyles]::Float, $culture, [ref]$actual) -or $actual -ne $Cap) { throw "Unexpected policy ETA in $path" }
    } elseif (-not [string]::IsNullOrEmpty($row.max_eta_minutes)) { throw "Expected blank baseline ETA: $path" }
}

$Unity = FullPath $Unity
$Counts = FullPath $Counts
if ([string]::IsNullOrWhiteSpace($CountsManifest)) { $CountsManifest = [IO.Path]::ChangeExtension($Counts, '.json') } else { $CountsManifest = FullPath $CountsManifest }
$E1Provenance = FullPath $E1Provenance
$PolicyLock = FullPath $PolicyLock
$Protocol = FullPath $Protocol
if ($Python -match '[/\\]' -or [IO.Path]::IsPathRooted($Python)) { $Python = FullPath $Python }
else { $Python = (Get-Command $Python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source }
RequireFile $Python
$pythonPrefix = @()
if ([IO.Path]::GetFileName($Python) -ieq 'py.exe') { $pythonPrefix = @('-3') }
RequireFile $Unity
if ([IO.Path]::GetFileName($Unity) -ine 'Unity.exe') { throw '-Unity must point to Unity.exe.' }
RequireFile (Join-Path $project 'ProjectSettings/ProjectVersion.txt')
RequireFile $serviceScript
AssertNoUnity
foreach ($date in $dates) { AssertFresh (Join-Path $root "unity/$date") }

# Pin the file bytes independently, then validate the embedded self hash using
# the selector's own canonical encoding (not PowerShell's JSON serialization).
AssertHash $PolicyLock $LockSha256
RequireFile $selectorScript
$selectorHash = Digest $selectorScript
$canonicalCheck = @'
import hashlib, importlib.util, json, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location('select_loop19_policy', sys.argv[1])
selector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selector)
lock = json.loads(Path(sys.argv[2]).read_bytes().decode('utf-8'),
                  object_pairs_hook=selector.unique_object,
                  parse_constant=selector.reject_constant)
if not isinstance(lock, dict):
    raise ValueError('lock must be an object')
self_hash = lock.pop('sha256', None)
if not isinstance(self_hash, str) or self_hash != hashlib.sha256(selector.canonical(lock)).hexdigest():
    raise ValueError('lock canonical self hash mismatch')
'@
& $Python @pythonPrefix -c $canonicalCheck $selectorScript $PolicyLock
if ($LASTEXITCODE -ne 0) { throw 'Lock canonical self hash validation failed.' }
AssertHash $selectorScript $selectorHash
AssertHash $PolicyLock $LockSha256
$lock = ReadJson $PolicyLock
if ($lock.schema -cne 'loop19-policy-lock-v1' -or $lock.holdout.outcomes_used -isnot [bool] -or $lock.holdout.outcomes_used -or
    ($lock.holdout.date_ids -join ' ') -cne ($dates -join ' ') -or $lock.holdout.comparator_roles.baseline -cne 'OFF' -or
    $lock.holdout.comparator_roles.selected_active_challenger -cne $lock.selected_active_challenger -or
    ($lock.holdout.actual_arm_ids -join '|') -cne "OFF|$($lock.selected_active_challenger)") { throw 'Unexpected lock or holdout roles.' }
switch -CaseSensitive ($lock.selected_active_challenger) {
    'P3/30' { $cap = 30; $remaining = $false }
    'Loop11/30' { $cap = 30; $remaining = $true }
    'P3/15' { $cap = 15; $remaining = $false }
    default { throw 'Unknown active challenger in lock.' }
}
AssertHash $Protocol $lock.protocol_sha256
# Pin the exact registered protocol, independently of the lock's assertion.
AssertHash $Protocol '1eb984eceb9e5863c30fc63af033a6a39011dcc49e046ac09736757ac21ad2e7'
$protocolData = ReadJson $Protocol
if ($protocolData.protocol -cne 'loop19-v1' -or $protocolData.registration -cne 'registered_before_scoring' -or
    $protocolData.contains_outcomes -isnot [bool] -or $protocolData.contains_outcomes -or
    ($protocolData.operational.evaluation.dates -join ' ') -cne ($dates -join ' ')) { throw 'Unexpected registered protocol.' }

AssertHash $CountsManifest $CountsManifestSha256
$manifest = ReadJson $CountsManifest
# The approved producer sidecar binds exact file hashes and the complete
# half-open holdout interval, along with its append accounting.
if ($manifest.protocol -cne 'loop19-v1' -or $manifest.selected_active_challenger -cne $lock.selected_active_challenger -or
    $manifest.cost_guard_feasible_attested_by_lock -isnot [bool] -or -not $manifest.cost_guard_feasible_attested_by_lock -or
    $manifest.timezone -cne 'America/New_York (naive wall time)' -or $manifest.bucket_minutes -ne 5) { throw 'Unexpected counts producer metadata.' }
AssertHash $Counts $manifest.sha256.output
AssertHash $PolicyLock $manifest.sha256.candidate_lock
AssertHash $Protocol $manifest.sha256.protocol
$start = [datetime]::MinValue
$end = [datetime]::MinValue
if (-not [datetime]::TryParse([string]$manifest.start_inclusive, $culture, [Globalization.DateTimeStyles]::None, [ref]$start) -or
    -not [datetime]::TryParse([string]$manifest.end_exclusive, $culture, [Globalization.DateTimeStyles]::None, [ref]$end) -or
    $start -gt [datetime]'2025-02-15T00:00:00' -or $end -lt [datetime]'2025-02-17T00:00:00' -or $start -ge $end) { throw 'Counts producer interval does not cover both holdout dates.' }
foreach ($field in @('history_rows', 'history_requests', 'history_prefix_bytes', 'appended_rows', 'zero_rows', 'eligible_requests', 'appended_requests', 'output_rows', 'output_requests')) {
    if ($manifest[$field] -isnot [int] -and $manifest[$field] -isnot [long]) { throw "Invalid counts producer field: $field" }
    if ($manifest[$field] -lt 0) { throw "Negative counts producer field: $field" }
}
if ($manifest.eligible_requests -le 0 -or $manifest.appended_rows -le 0 -or $manifest.history_prefix_bytes -le 0 -or
    $manifest.appended_requests -ne $manifest.eligible_requests -or $manifest.zero_rows -gt $manifest.appended_rows -or
    $manifest.output_rows -ne ($manifest.history_rows + $manifest.appended_rows) -or
    $manifest.output_requests -ne ($manifest.history_requests + $manifest.appended_requests)) { throw 'Inconsistent counts producer accounting.' }
# Confirm the actual observations use the producer schema and contain both dates.
$observations = @(Import-Csv -LiteralPath $Counts)
if ($observations.Count -eq 0) { throw 'Empty counts CSV.' }
if (($observations[0].PSObject.Properties.Name -join ',') -cne 'timestamp_nyc,point_id,network_request_count') { throw 'Unexpected counts CSV header.' }
foreach ($date in $dates) {
    if (-not @($observations | Where-Object { $_.timestamp_nyc -cmatch ('^' + [regex]::Escape($date) + '(?:$|[ T])') }).Count) { throw "No observed counts for $date" }
}
AssertHash $E1Provenance $E1ProvenanceSha256
$e1 = ReadJson $E1Provenance
AssertHash $Counts $e1.input_sha256
$callsHashes = @{ '2025-02-15' = $Feb15CallsSha256; '2025-02-16' = $Feb16CallsSha256 }
$inputs = @{}
foreach ($date in $dates) {
    $calls = Join-Path $root "inputs/$date/calls.csv"
    $forecast = Join-Path $root "e1/$date/predictions.csv"
    AssertHash $calls $callsHashes[$date]
    if ($null -eq $e1.forecasts[$date]) { throw "Missing frozen E1 forecast provenance for $date" }
    AssertHash $forecast $e1.forecasts[$date].sha256
    $inputs[$date] = @{ Calls = $calls; Forecast = $forecast }
}
# Preserve the independently approved expectations, rather than re-baselining
# checked inputs from later reads. Local source files have no supplied SHA.
$snapshot = [ordered]@{}
$snapshot[$Counts] = $manifest.sha256.output
$snapshot[$CountsManifest] = $CountsManifestSha256
$snapshot[$E1Provenance] = $E1ProvenanceSha256
$snapshot[$PolicyLock] = $LockSha256
$snapshot[$Protocol] = '1eb984eceb9e5863c30fc63af033a6a39011dcc49e046ac09736757ac21ad2e7'
$snapshot[$selectorScript] = $selectorHash
foreach ($path in @($serviceScript, (Join-Path $project 'ProjectSettings/ProjectVersion.txt'))) {
    $snapshot[$path] = Digest $path
}
foreach ($date in $dates) {
    $snapshot[$inputs[$date].Calls] = $callsHashes[$date]
    $snapshot[$inputs[$date].Forecast] = $e1.forecasts[$date].sha256
}
function AssertSnapshot { foreach ($entry in $snapshot.GetEnumerator()) { AssertHash $entry.Key $entry.Value } }
AssertSnapshot
if ($CheckOnly) {
    Write-Host "PASS input gate only: OFF vs $($lock.selected_active_challenger), $($dates -join ', '); caller must hold Unity lock."
    return
}

# Each day is a fresh single service session. Never delete or reuse partial output.
foreach ($date in $dates) {
    $day = Join-Path $root "unity/$date"
    AssertFresh $day
    AssertNoUnity
    AssertSnapshot
    New-Item -ItemType Directory -Path (Split-Path -Parent $day) -Force | Out-Null
    New-Item -ItemType Directory -Path $day -ErrorAction Stop | Out-Null
    $evidence = [ordered]@{ date = $date; lock_sha256 = $LockSha256.ToLowerInvariant(); selected_active_challenger = $lock.selected_active_challenger; source_sha256 = $snapshot; seed = 1907; sample_fraction = '0.002'; minutes_per_second = $rate }
    WriteFresh (Join-Path $day 'lineage.json') (ConvertTo-Json -Depth 10 -InputObject $evidence)
    $serviceArgs = @($pythonPrefix) + @($serviceScript, '--observations', $Counts, '--forecasts', $inputs[$date].Forecast, '--output-dir', $day, '--sim-date', $date, '--sample-fraction', '0.002', '--seed', '1907')
    RecordCommand (Join-Path $day 'service.argv.json') $Python $serviceArgs
    $service = $null
    try {
        $service = StartChild $Python $serviceArgs (Join-Path $day 'service.stdout.log') (Join-Path $day 'service.stderr.log')
        $portFile = Join-Path $day 'port.txt'
        $deadline = [DateTime]::UtcNow.AddSeconds(120)
        $port = 0
        do {
            if ($service.Process.HasExited) { throw "Service exited $($service.Process.ExitCode): $day" }
            if ((Test-Path -LiteralPath $portFile -PathType Leaf) -and [int]::TryParse([IO.File]::ReadAllText($portFile).Trim(), [ref]$port) -and $port -ge 1 -and $port -le 65535) { break }
            if ([DateTime]::UtcNow -ge $deadline) { throw "Timed out waiting for $portFile" }
            Start-Sleep -Milliseconds 250
        } while ($true)
        $selection = Join-Path $day 'selection.json'
        RequireFile $selection
        $selectionHash = Digest $selection
        foreach ($mode in @('baseline', 'policy')) {
            AssertNoUnity
            AssertSnapshot
            AssertHash $selection $selectionHash
            if ($service.Process.HasExited) { throw 'Service exited before Unity.' }
            $arm = Join-Path $day $mode
            RequireFile (Join-Path $arm 'ticks.csv')
            $argv = @('-batchmode', '-nographics', '-projectPath', $project, '-executeMethod', 'TaxiPolicySmoke.Run',
                '-taxiLoopMode', $mode, '-taxiLoopUrl', "http://127.0.0.1:$port/tick", '-taxiLoopOut', $arm,
                '-taxiLoopCalls', $inputs[$date].Calls, '-taxiLoopSimDate', $date,
                '-taxiLoopMinutesPerSecond', $rate, '-taxiLoopEtaDiagnostics', 'true', '-logFile', (Join-Path $arm 'unity.log'))
            if ($mode -eq 'policy') {
                $argv += @('-taxiLoopPreset', '3', '-taxiLoopMaxRepositionMinutes', [string]$cap)
                if ($remaining) { $argv += @('-taxiLoopRemainingDemandFilter', 'true') }
            }
            InvokeChecked $Unity $argv (Join-Path $arm 'unity')
            if ($service.Process.HasExited) { throw 'Service exited during Unity.' }
            CheckRunEvidence $arm
            CheckSettings $arm $mode $cap
            if ($mode -eq 'policy' -and $remaining) {
                $audit = Join-Path $arm 'remaining_demand_candidates.csv'
                RequireFile $audit
                if ((Get-Item -LiteralPath $audit).Length -eq 0) { throw "Empty remaining-demand audit: $audit" }
            }
            AssertHash $selection $selectionHash
            AssertSnapshot
        }
    } finally { StopChild $service }
    AssertSnapshot
    WriteFresh (Join-Path $day 'loop19-unity.complete') $date
}
Write-Host 'Holdout pairs completed. Comparison and pooled acceptance remain to be performed separately.'
