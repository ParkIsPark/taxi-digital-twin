[CmdletBinding()]
param(
    [string]$TlaToolsJar,
    [string]$Runner = (Join-Path $HOME '.codex/skills/pstack/scripts/statechart.ts'),
    [string]$OutPrefix
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).ProviderPath
if (-not $TlaToolsJar) { $TlaToolsJar = Join-Path $root 'output/sdlc/tools/tla2tools-1.7.4.jar' }
if (-not $OutPrefix) { $OutPrefix = Join-Path $root 'output/sdlc/loop9/formal' }
$OutPrefix = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutPrefix)
foreach ($file in @($TlaToolsJar, $Runner)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Required file not found: $file" }
}
$Runner = (Resolve-Path -LiteralPath $Runner).ProviderPath
$jar = (Resolve-Path -LiteralPath $TlaToolsJar).ProviderPath
$java = $env:JAVA
if (-not $java) { $java = (Get-Command java -CommandType Application | Select-Object -First 1).Source }
$node = (Get-Command node -CommandType Application | Select-Object -First 1).Source
$module = Join-Path $PSScriptRoot 'RepositionETA.tla'
$view = Join-Path $PSScriptRoot 'statechart.mjs'

function Invoke-Scenario([string]$Name) {
    $out = Join-Path $OutPrefix $Name
    $cfg = Join-Path $PSScriptRoot "$Name.cfg"
    $tlcLog = Join-Path $out 'tlc.out'
    $runnerLog = Join-Path $OutPrefix "$Name.log"
    $started = [DateTime]::UtcNow
    # Capture native diagnostics without treating stderr or a counterexample exit as a PowerShell error.
    $ErrorActionPreference = 'Continue'
    $PSNativeCommandUseErrorActionPreference = $false
    & $node --disable-warning=ExperimentalWarning $Runner $module --config $cfg --view $view --out $out 2>&1 |
        Out-File -LiteralPath $runnerLog -Encoding utf8
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if (-not (Test-Path -LiteralPath $tlcLog -PathType Leaf)) {
        throw "$Name produced no TLC log (runner exit $code); see $runnerLog"
    }
    $text = Get-Content -LiteralPath $tlcLog -Raw
    if ($Name -eq 'NoGate') {
        if ($text -notmatch 'Invariant EtaStartWithinBudget is violated' -or
            $text -notmatch 'behavior up to this point') {
            throw "NoGate did not produce the expected counterexample (runner exit $code); see $tlcLog"
        }
        $verdict = 'expected EtaStartWithinBudget counterexample'
    } else {
        if ($code -ne 0 -or $text -notmatch 'Model checking completed\. No error has been found\.' -or
            $text -notmatch '\b0 states left on queue\.') {
            throw "$Name did not complete successfully (runner exit $code); see $tlcLog and $runnerLog"
        }
        $verdict = 'TLC passed'
    }
    if ($Name -ne 'Normal') {
        $graphs = @(Get-ChildItem -LiteralPath $out -File -Recurse | Where-Object {
            $_.LastWriteTimeUtc -ge $started -and $_.Length -gt 0 -and
            $_.Extension -in '.svg', '.dot', '.gv', '.mmd', '.mermaid', '.png', '.html'
        })
        if (-not $graphs.Count) { throw "$Name produced no fresh graph (runner exit $code); see $runnerLog" }
        $verdict += '; graph generated'
    }
    Write-Host "${Name}: $verdict (runner exit $code)"
}

if (Test-Path -LiteralPath $OutPrefix) {
    throw "OutPrefix already exists: $OutPrefix. Choose a fresh -OutPrefix to retry."
}
$null = New-Item -ItemType Directory -Path $OutPrefix

$previousJar = $env:TLA2TOOLS
$previousJava = $env:JAVA
Push-Location -LiteralPath $root
try {
    $env:TLA2TOOLS = $jar
    $env:JAVA = $java
    foreach ($name in 'Normal', 'Boundary30', 'NoGate') { Invoke-Scenario $name }
} finally {
    $env:TLA2TOOLS = $previousJar
    $env:JAVA = $previousJava
    Pop-Location
}
