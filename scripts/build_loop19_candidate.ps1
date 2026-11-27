#requires -Version 7.0
<#
Creates a local, allowlisted candidate using a private index. No checkout, push,
clone, tests, or Unity execution is performed. Git writes objects and the one
explicit local ref; scratch index files live under the ignored package directory.

First inspect and retain the TREE value:
  pwsh -File scripts/build_loop19_candidate.ps1 -ExpectedHead <full-oid> -CheckOnly
Then explicitly approve that exact tree:
  pwsh -File scripts/build_loop19_candidate.ps1 -ExpectedHead <full-oid> -ApprovedTree <tree-oid>
For a follow-on, supply -PreviousCandidate <full-commit-oid> to BOTH calls.
Supply -Loop19DataOutputs with the same three exact data/loop19 output paths
on BOTH calls; their names must be confirmed before packaging.
The existing branch must equal that commit, and the new commit has it as parent.
A failed preflight must not be treated as an approval. Scanners are conservative
heuristics, not a guarantee that data is free of secrets or sensitive records.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $ExpectedHead,
    [switch] $CheckOnly,
    [string] $ApprovedTree,
    [string] $PreviousCandidate,
    [string[]] $Loop19DataOutputs = @()
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Do not let inherited Git redirection select another repository or object store.
foreach ($name in @('GIT_DIR','GIT_WORK_TREE','GIT_COMMON_DIR','GIT_INDEX_FILE',
        'GIT_OBJECT_DIRECTORY','GIT_ALTERNATE_OBJECT_DIRECTORIES','GIT_NAMESPACE',
        'GIT_CONFIG','GIT_REPLACE_REF_BASE',
        'GIT_SHALLOW_FILE','GIT_CEILING_DIRECTORIES','GIT_DISCOVERY_ACROSS_FILESYSTEM')) {
    if ([Environment]::GetEnvironmentVariable($name)) { throw "Unset $name before running." }
}
if ($CheckOnly -and $ApprovedTree) { throw 'Do not supply ApprovedTree with CheckOnly.' }
if (-not $CheckOnly -and -not $ApprovedTree) { throw 'Run CheckOnly first and supply its TREE as ApprovedTree.' }
# The three output names are supplied explicitly rather than inferred from the
# worktree. Never silently admit every file matching a loop19 prefix.
$dataAllowlist = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
[void]$dataAllowlist.Add('data/README.md')
[void]$dataAllowlist.Add('data/gps_calls_sample.csv')
if ($Loop19DataOutputs.Count -ne 3) { throw 'Supply the three exact data/loop19 output paths using Loop19DataOutputs.' }
foreach ($path in $Loop19DataOutputs) {
    if ($path -cnotmatch '^data/loop19(?:[A-Za-z0-9_.-]*|/[A-Za-z0-9_.-]+)$' -or
        $path -cmatch '(?:^|/)\.\.?$' -or -not $dataAllowlist.Add($path)) {
        throw 'Loop19DataOutputs must contain three distinct exact data/loop19 output paths.'
    }
}
foreach ($oid in @($ExpectedHead, $ApprovedTree, $PreviousCandidate)) {
    if ($oid -and $oid -cnotmatch '^(?:[0-9a-f]{40}|[0-9a-f]{64})$') { throw 'Object IDs must be full lowercase hexadecimal IDs.' }
}

$utf8 = [System.Text.UTF8Encoding]::new($false, $true)
$privateIndex = $null
$repo = $null
function GitBytes {
    param([string[]] $Arguments, [switch] $Private, [int[]] $AllowedExitCodes = @(0), [byte[]] $InputBytes = $null)
    $p = [System.Diagnostics.Process]::new()
    $si = [System.Diagnostics.ProcessStartInfo]::new()
    $si.FileName = 'git'
    $si.UseShellExecute = $false
    $si.RedirectStandardOutput = $true
    $si.RedirectStandardError = $true
    if ($null -ne $InputBytes) { $si.RedirectStandardInput = $true }
    $si.CreateNoWindow = $true
    if ($script:repo) { $si.WorkingDirectory = $script:repo }
    foreach ($a in @('-c','core.fsmonitor=false','-c','commit.gpgsign=false') + $Arguments) { [void]$si.ArgumentList.Add($a) }
    $si.Environment['GIT_OPTIONAL_LOCKS'] = '0'
    $si.Environment['GIT_TERMINAL_PROMPT'] = '0'
    $si.Environment['GIT_NO_REPLACE_OBJECTS'] = '1'
    # check-ignore rejects the global literal-pathspec setting. Its only caller
    # uses a fixed probe path; never pass user-controlled pathspecs to it.
    if ($Arguments[0] -ceq 'check-ignore') {
        [void]$si.Environment.Remove('GIT_LITERAL_PATHSPECS')
    } else {
        $si.Environment['GIT_LITERAL_PATHSPECS'] = '1'
    }
    if ($Private) { $si.Environment['GIT_INDEX_FILE'] = $script:privateIndex }
    $p.StartInfo = $si
    if (-not $p.Start()) { throw 'Could not start Git.' }
    $ms = [System.IO.MemoryStream]::new()
    try {
        $outTask = $p.StandardOutput.BaseStream.CopyToAsync($ms)
        $errTask = $p.StandardError.ReadToEndAsync()
        if ($null -ne $InputBytes) {
            try {
                $inputTask = $p.StandardInput.BaseStream.WriteAsync($InputBytes, 0, $InputBytes.Length)
                [void]$inputTask.GetAwaiter().GetResult()
            } finally { $p.StandardInput.Close() }
        }
        $p.WaitForExit()
        [void]$outTask.GetAwaiter().GetResult()
        [void]$errTask.GetAwaiter().GetResult()
        if ($p.ExitCode -notin $AllowedExitCodes) {
            # Do not relay Git diagnostics, which can contain file content or secrets.
            throw "Git command failed: $($Arguments[0]) (exit $($p.ExitCode))."
        }
        return ,$ms.ToArray()
    } finally { $ms.Dispose(); $p.Dispose() }
}
function GitText {
    param([string[]] $Arguments, [switch] $Private)
    $bytes = GitBytes -Arguments $Arguments -Private:$Private
    return $utf8.GetString($bytes).TrimEnd("`r", "`n")
}
function SplitZero([byte[]] $Bytes) {
    if ($Bytes.Length -eq 0) { return @() }
    $text = $utf8.GetString($Bytes)
    if (-not $text.EndsWith("`0")) { throw 'Malformed NUL-delimited Git output.' }
    return @($text.Substring(0, $text.Length - 1).Split([char]0))
}
function IndexFingerprint([string] $Path) {
    if (-not [System.IO.File]::Exists($Path)) { return 'ABSENT' }
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
}
function AssertNoLink([string] $Path) {
    $item = Get-Item -LiteralPath $Path -Force
    if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'Package path contains a link or reparse point.' }
    if (-not $item.PSIsContainer) { throw 'Package path component is not a directory.' }
}
function Allowed([string] $Path) {
    if ($Path -ceq 'scripts/pleum_readonly_review.py') { return $false }
    if ($Path -cmatch '^(data|module1_simulation|module2_preprocessing|module3_prediction|module4_dispatch|notebooks|docs|scripts|formal)/.+') { return $true }
    return $Path -cin @('README.md','REPORT.md','requirements.txt','.gitignore','.gitattributes')
}
function Forbidden([string] $Path) {
    # Case-insensitive on purpose, including on case-sensitive filesystems.
    $parts = $Path -split '/'
    foreach ($part in $parts) {
        if ($part -match '^(?:output|outputs|log|logs|library|checkpoints?|\.venv|\.git|__pycache__)$') { return $true }
        if ($part -match '^\.env(?:\..*)?$') { return $true }
        if ($part -match '(?:^|[._-])(?:secret|secrets|credential|credentials|password|passwd|token|tokens|private[_-]?key|api[_-]?key)(?:[._-]|$)') { return $true }
        if ($part -match '\.(?:parquet|pq|zip|7z|rar|tar|tgz|gz|bz2|xz|zst|cab|iso|unitypackage|ckpt|checkpoint|pth|pt|pkl|pickle|joblib|safetensors|onnx|h5|hdf5|keras|pem|key|p12|pfx|jks|keystore|log)$') { return $true }
    }
    if ($Path -match '^module1_simulation/Assets/(?:00_Model|Map|object|effect|animation)(?:/|\.meta$|$)') { return $true }
    return $false
}
function CheckHead([string] $Expected) {
    $actual = GitText @('rev-parse','--verify','HEAD^{commit}')
    if ($actual -cne $Expected) { throw 'HEAD does not match ExpectedHead.' }
}

$rootText = GitText @('rev-parse','--show-toplevel')
$repo = [System.IO.Path]::GetFullPath($rootText)
$head = GitText @('rev-parse','--verify','HEAD^{commit}')
if ($head -cne $ExpectedHead) { throw 'HEAD does not match ExpectedHead.' }
if ($head.Length -ne $ExpectedHead.Length) { throw 'ExpectedHead must be a full object ID.' }
if ($PreviousCandidate -and $PreviousCandidate.Length -ne $head.Length) { throw 'PreviousCandidate has the wrong object format.' }
if ($ApprovedTree -and $ApprovedTree.Length -ne $head.Length) { throw 'ApprovedTree has the wrong object format.' }
$indexPath = GitText @('rev-parse','--git-path','index')
if (-not [System.IO.Path]::IsPathRooted($indexPath)) { $indexPath = Join-Path $repo $indexPath }
$indexPath = [System.IO.Path]::GetFullPath($indexPath)
$originalFingerprint = IndexFingerprint $indexPath
$branch = 'refs/heads/loop19-submission'
$expectedRef = if ($PreviousCandidate) { $PreviousCandidate } else { '0' * $head.Length }
if ($PreviousCandidate) {
    $resolved = GitText @('rev-parse','--verify',"$PreviousCandidate^{commit}")
    if ($resolved -cne $PreviousCandidate) { throw 'PreviousCandidate must identify a commit directly.' }
}
# Verify the branch expectation before doing work. update-ref repeats this check atomically.
$refBytes = GitBytes -Arguments @('rev-parse','--verify','--quiet',$branch) -AllowedExitCodes @(0,1)
$refValue = $utf8.GetString($refBytes).Trim()
if ($PreviousCandidate) {
    if ($refValue -cne $PreviousCandidate) { throw 'Candidate branch does not match PreviousCandidate.' }
} elseif ($refValue) { throw 'Candidate branch already exists; supply PreviousCandidate explicitly.' }

try {
    # Ensure output components are actual directories, not links. Only create under output/.
    $dir = $repo
    foreach ($component in @('output','sdlc','loop19','package')) {
        $dir = Join-Path $dir $component
        if (-not (Test-Path -LiteralPath $dir)) { [void](New-Item -ItemType Directory -Path $dir) }
        AssertNoLink $dir
    }
    $ignored = GitBytes -Arguments @('check-ignore','--no-index','--','output/sdlc/loop19/package/probe') -AllowedExitCodes @(0,1)
    if (-not $utf8.GetString($ignored)) { throw 'Package directory is not ignored.' }
    $privateIndex = Join-Path $dir ('index-' + [guid]::NewGuid().ToString('N'))
    [void](GitBytes -Private -Arguments @('read-tree','HEAD'))

    # Explicitly remove historical directory names, regardless of worktree state.
    [void](GitBytes -Private -Arguments @('rm','-r','--cached','--ignore-unmatch','--','taxi-preprocessor','taxi-simulation'))
    # read-tree starts from HEAD; prune every other non-allowlisted tracked entry.
    $tracked = SplitZero (GitBytes -Private -Arguments @('ls-files','-z'))
    foreach ($path in $tracked) {
        if (-not (Allowed $path)) {
            [void](GitBytes -Private -Arguments @('update-index','--force-remove','--',$path))
        }
    }
    $attributesPath = Join-Path $repo '.gitattributes'
    if (-not (Test-Path -LiteralPath $attributesPath -PathType Leaf)) { throw 'Required root .gitattributes file missing.' }
    $attributesItem = Get-Item -LiteralPath $attributesPath -Force
    if ($attributesItem.PSIsContainer -or ($attributesItem.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw 'Root .gitattributes must be a real file.'
    }
    $targets = @('data','module1_simulation','module2_preprocessing','module3_prediction',
        'module4_dispatch','notebooks','docs','scripts','formal','README.md','REPORT.md',
        'requirements.txt','.gitignore','.gitattributes')
    # git add can run configured clean filters. Refuse any path with a filter
    # attribute, rather than executing repository- or user-configured commands.
    $addTargets = [System.Collections.Generic.List[string]]::new()
    $filterPaths = [System.Collections.Generic.List[string]]::new()
    foreach ($target in $targets) {
        $entries = @(SplitZero (GitBytes -Private -Arguments @('ls-files','-z','--cached','--others','--exclude-standard','--',$target)))
        if ((Test-Path -LiteralPath (Join-Path $repo $target)) -or $entries.Count -gt 0) {
            $addTargets.Add($target)
        }
        foreach ($path in $entries) { $filterPaths.Add($path) }
    }
    if ($filterPaths.Count -gt 0) {
        # NUL-delimited stdin avoids command-line limits and preserves unusual names.
        $inputBytes = $utf8.GetBytes([string]::Join("`0", $filterPaths.ToArray()) + "`0")
        $attrs = @(SplitZero (GitBytes -Private -Arguments @('check-attr','-z','--stdin','filter') -InputBytes $inputBytes))
        if ($attrs.Count -ne 3 * $filterPaths.Count) { throw 'Malformed filter attribute output.' }
        for ($i = 0; $i -lt $filterPaths.Count; $i++) {
            $offset = 3 * $i
            if ($attrs[$offset] -cne $filterPaths[$i] -or $attrs[$offset + 1] -cne 'filter') {
                throw 'Malformed filter attribute output.'
            }
            if ($attrs[$offset + 2] -cnotin @('unspecified','unset')) {
                Write-Host "Blocked filter path: $($filterPaths[$i])"
                throw 'A clean-filter attribute is present; no filters will be run.'
            }
        }
    }
    if ($addTargets.Count -gt 0) {
        [void](GitBytes -Private -Arguments (@('add','-A','--') + $addTargets.ToArray()))
    }
    # Adding the scripts directory can reintroduce the private review tool.
    # Remove only from the private index, leaving working files untouched.
    [void](GitBytes -Private -Arguments @('rm','--cached','--ignore-unmatch','--',
        'scripts/pleum_readonly_review.py','AGENTS.md','WORK_LOG.md'))
    $tree = GitText -Private -Arguments @('write-tree')
    $entries = SplitZero (GitBytes -Arguments @('ls-tree','-r','-z','-l','--full-tree',$tree))
    $violations = [System.Collections.Generic.List[string]]::new()
    $seen = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::Ordinal)
    [long]$totalBytes = 0
    [long]$largestBytes = 0
    $largestPath = ''
    # Credential checks are intentionally conservative; never print blob contents.
    $secretPattern = '(?im)-----BEGIN (?:[A-Z0-9 ]* )?PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b|\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}\b|\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b|(?:password|passwd|secret|api[_-]?key|access[_-]?token)\s*[:=]\s*["''][^"''\r\n]{12,}["'']'
    foreach ($entry in $entries) {
        $tab = $entry.IndexOf("`t")
        if ($tab -lt 0) { throw 'Malformed tree listing.' }
        $meta = $entry.Substring(0, $tab)
        $path = $entry.Substring($tab + 1)
        if ($meta -cnotmatch '^([0-7]{6}) (blob|commit) ([0-9a-f]+) +([0-9]+|-)$') { throw 'Malformed tree entry.' }
        $mode = $Matches[1]; $kind = $Matches[2]; $blob = $Matches[3]; $sizeText = $Matches[4]
        if (-not $seen.Add($path)) { throw 'Duplicate tree path.' }
        $bad = (-not (Allowed $path)) -or (Forbidden $path) -or ($kind -cne 'blob') -or ($mode -cnotin @('100644','100755'))
        if ($sizeText -ne '-') {
            $totalBytes += [long]$sizeText
            if ([long]$sizeText -gt $largestBytes) { $largestBytes = [long]$sizeText; $largestPath = $path }
        }
        if ($sizeText -eq '-' -or [long]$sizeText -gt 10MB) { $bad = $true }
        if ($path.StartsWith('data/', [System.StringComparison]::Ordinal) -and -not $dataAllowlist.Contains($path)) { $bad = $true }
        if (-not $bad) {
            $bytes = GitBytes -Arguments @('cat-file','blob',$blob)
            if ($bytes.Length -ne [long]$sizeText) { throw 'Blob size changed unexpectedly.' }
            # Scan ASCII-compatible and both UTF-16 byte orders, including binary files.
            $text8 = [System.Text.Encoding]::UTF8.GetString($bytes)
            $text16 = [System.Text.Encoding]::Unicode.GetString($bytes)
            $text16be = [System.Text.Encoding]::BigEndianUnicode.GetString($bytes)
            if ($text8 -match $secretPattern -or $text16 -match $secretPattern -or $text16be -match $secretPattern -or
                $text8 -match '^version https://git-lfs.github.com/spec/v1\r?\n') { $bad = $true }
            # Identify trip-level TLC CSVs by a combination of header fields,
            # not by file name. Aggregate fixtures need not be excluded by path.
            if ($path -match '\.csv$' -and $path -cne 'module2_preprocessing/synthetic_tlc.csv') {
                $header = ($text8 -split "`r?`n", 2)[0].TrimStart([char]0xFEFF)
                $fields = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
                foreach ($field in ($header -split ',')) { [void]$fields.Add($field.Trim().Trim('"')) }
                $pickup = $fields.Contains('pickup_datetime') -or $fields.Contains('tpep_pickup_datetime') -or
                    $fields.Contains('lpep_pickup_datetime') -or $fields.Contains('request_datetime')
                $dropoff = $fields.Contains('dropoff_datetime') -or $fields.Contains('tpep_dropoff_datetime') -or
                    $fields.Contains('lpep_dropoff_datetime')
                $pu = $fields.Contains('PULocationID')
                $do = $fields.Contains('DOLocationID')
                $tripField = $fields.Contains('VendorID') -or $fields.Contains('hvfhs_license_num') -or
                    $fields.Contains('trip_distance') -or $fields.Contains('trip_miles') -or $fields.Contains('fare_amount')
                if (($pickup -and $pu -and $do) -or ($pickup -and $dropoff -and ($pu -or $do -or $tripField))) { $bad = $true }
            }
        }
        if ($bad) { $violations.Add($path) }
    }
    if ($violations.Count -gt 0) {
        foreach ($path in $violations) { Write-Host "Blocked path: $path" }
        throw 'Candidate failed path, mode, size, or credential checks.'
    }
    foreach ($required in @('README.md','REPORT.md','.gitattributes')) {
        if (-not $seen.Contains($required)) { throw "Required candidate file missing: $required" }
    }
    foreach ($module in @('module1_simulation','module2_preprocessing','module3_prediction','module4_dispatch')) {
        $readme = "$module/README.md"
        if ((Test-Path -LiteralPath (Join-Path $repo $readme) -PathType Leaf) -and -not $seen.Contains($readme)) {
            throw "Existing module README missing from candidate: $readme"
        }
    }
    foreach ($required in @('data','module1_simulation','module2_preprocessing','module3_prediction','module4_dispatch','notebooks','docs')) {
        if (-not (@($seen | Where-Object { $_.StartsWith("$required/", [System.StringComparison]::Ordinal) }).Count)) {
            throw "Required directory has no candidate files: $required"
        }
    }
    CheckHead $ExpectedHead
    if ((IndexFingerprint $indexPath) -cne $originalFingerprint) { throw 'Original index fingerprint changed.' }
    Write-Host "HEAD $head"
    Write-Host "PARENT $(if ($PreviousCandidate) { $PreviousCandidate } else { $head })"
    Write-Host "TREE $tree"
    Write-Host "Original index SHA256 $originalFingerprint"
    if ($CheckOnly) {
        Write-Host "SIZE $($seen.Count) files, $totalBytes bytes; largest $largestBytes bytes: $largestPath"
        $diffBase = if ($PreviousCandidate) { $PreviousCandidate } else { $head }
        Write-Host "DIFF against $diffBase"
        $diffSummary = GitText -Arguments @('diff','--stat=80,50,20','--summary','--no-ext-diff','--no-textconv','--no-renames',$diffBase,$tree,'--')
        if ($diffSummary) { Write-Host $diffSummary } else { Write-Host '(no changes)' }
        foreach ($path in $seen | Sort-Object) { Write-Host "PATH $path" }
        Write-Host 'Preflight only: no commit or branch update. Review paths and approve the TREE explicitly.'
    } else {
        if ($tree -cne $ApprovedTree) { throw 'Tree differs from ApprovedTree; repeat CheckOnly and review.' }
        $parent = if ($PreviousCandidate) { $PreviousCandidate } else { $head }
        $commit = GitText -Arguments @('commit-tree',$tree,'-p',$parent,'-m','Loop19 local submission candidate')
        CheckHead $ExpectedHead
        if ((IndexFingerprint $indexPath) -cne $originalFingerprint) { throw 'Original index fingerprint changed; branch not updated.' }
        [void](GitBytes -Arguments @('update-ref',$branch,$commit,$expectedRef))
        Write-Host "COMMIT $commit"
        Write-Host "Updated local $branch using compare-and-swap; publication remains pending."
    }
} finally {
    if ($privateIndex) {
        foreach ($file in @($privateIndex, "$privateIndex.lock")) {
            if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file -Force }
        }
    }
    $after = IndexFingerprint $indexPath
    Write-Host "Original index SHA256 after $after"
    if ($after -cne $originalFingerprint) { throw 'Original index fingerprint changed during packaging.' }
}
