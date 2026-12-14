param(
    [switch]$Apply,
    [ValidateRange(1, 30)]
    [int]$MaxItems = 10
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "python_runtime.ps1")

$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Get-OutlookAiPython
$script = Join-Path $PSScriptRoot "apply_tags.py"
$plan = Join-Path $projectRoot "tag_plan.json"
$mailInput = Join-Path $projectRoot "work\mail_input.json"
$result = Join-Path $projectRoot "work\tag_apply_result.json"
$auditDir = Join-Path $projectRoot "history\tag-audits"

foreach ($path in @($plan, $mailInput)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required input is missing: $path"
    }
}

$arguments = @(
    $script,
    "--plan", $plan,
    "--mail-input", $mailInput,
    "--result", $result,
    "--audit-dir", $auditDir,
    "--max-items", $MaxItems
)
if ($Apply) {
    $arguments += "--apply"
}

& $python @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Tag operation exited with code $LASTEXITCODE. Review $result."
}

if (-not $Apply) {
    Write-Host "Dry-run only. Outlook was not changed."
}
