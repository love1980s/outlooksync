param(
    [switch]$RequireTagPlan,
    [switch]$SkipMarkdown
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "python_runtime.ps1")

$projectRoot = Split-Path -Parent $PSScriptRoot
$digestMarkdown = Join-Path $projectRoot "latest_digest.md"
$digestJson = Join-Path $projectRoot "latest_digest.json"
$statePatch = Join-Path $projectRoot "state_patch.json"
$tagPlan = Join-Path $projectRoot "tag_plan.json"
$validator = Join-Path $PSScriptRoot "validate_result.py"
$python = Get-OutlookAiPython

$required = @($digestJson, $statePatch)
if (-not $SkipMarkdown) {
    $required = @($digestMarkdown) + $required
}

foreach ($path in $required) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required output is missing: $path"
    }
}

$arguments = @(
    $validator,
    "--digest", $digestJson,
    "--patch", $statePatch
)
if ($RequireTagPlan) {
    if (-not (Test-Path -LiteralPath $tagPlan -PathType Leaf)) {
        throw "Required output is missing: $tagPlan"
    }
    $arguments += @("--tag-plan", $tagPlan)
}

& $python @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Output validation exited with code $LASTEXITCODE."
}
