param(
    [switch]$Apply,
    [ValidateRange(1, 30)]
    [int]$MaxItems = 10,
    [switch]$KeepMarkdown
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "python_runtime.ps1")

$projectRoot = Split-Path -Parent $PSScriptRoot
$workDir = Join-Path $projectRoot "work"
$draft = Join-Path $workDir "analysis_draft.json"
$mailInput = Join-Path $workDir "mail_input.json"
$stateFile = Join-Path $workDir "processed_state.json"

$digestJson = Join-Path $projectRoot "latest_digest.json"
$digestMd = Join-Path $projectRoot "latest_digest.md"
$tagPlan = Join-Path $projectRoot "tag_plan.json"
$statePatch = Join-Path $projectRoot "state_patch.json"

$builder = Join-Path $PSScriptRoot "build_outputs.py"
$validateScript = Join-Path $PSScriptRoot "validate_run.ps1"
$applyScript = Join-Path $PSScriptRoot "apply_tags.ps1"
$python = Get-OutlookAiPython

foreach ($path in @($draft, $mailInput)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required input is missing: $path"
    }
}

$buildArgs = @(
    $builder,
    "--draft", $draft,
    "--mail-input", $mailInput,
    "--digest-json", $digestJson,
    "--tag-plan", $tagPlan,
    "--state-patch", $statePatch
)
if ($KeepMarkdown) {
    $buildArgs += @("--digest-md", $digestMd)
} else {
    $buildArgs += "--no-markdown"
}

& $python @buildArgs
if ($LASTEXITCODE -ne 0) {
    throw "build_outputs.py exited with code $LASTEXITCODE."
}

$validateParams = @{ RequireTagPlan = $true }
if (-not $KeepMarkdown) {
    $validateParams["SkipMarkdown"] = $true
}
& $validateScript @validateParams
if ($LASTEXITCODE -ne 0) {
    throw "validate_run.ps1 exited with code $LASTEXITCODE."
}

& $applyScript -MaxItems $MaxItems
if ($LASTEXITCODE -ne 0) {
    throw "Tag dry-run exited with code $LASTEXITCODE."
}

if ($Apply) {
    & $applyScript -Apply -MaxItems $MaxItems
    if ($LASTEXITCODE -ne 0) {
        throw "Tag apply exited with code $LASTEXITCODE."
    }
    & $python $builder --only-update-state --mail-input $mailInput --state-file $stateFile
    if ($LASTEXITCODE -ne 0) {
        throw "State update exited with code $LASTEXITCODE."
    }
}

if ((-not $KeepMarkdown) -and (Test-Path -LiteralPath $digestMd -PathType Leaf)) {
    Remove-Item -LiteralPath $digestMd -Force
}

Write-Host "Finalize completed (Apply=$Apply, KeepMarkdown=$KeepMarkdown)."
