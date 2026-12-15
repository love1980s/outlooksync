param(
    [ValidateRange(1, 30)]
    [int]$Days = 3,
    [ValidateRange(0, 720)]
    [int]$Hours = 0,
    [switch]$Incremental,
    [switch]$Force,
    [ValidateRange(300, 6000)]
    [int]$CompactBodyChars = 1500
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "python_runtime.ps1")

$projectRoot = Split-Path -Parent $PSScriptRoot
$workDir = Join-Path $projectRoot "work"
$collector = Join-Path $PSScriptRoot "collect_mail.py"
$scope = Join-Path $projectRoot "config\mail_scope.json"
$mailInput = Join-Path $workDir "mail_input.json"
$mailCompact = Join-Path $workDir "mail_compact.json"
$stateFile = Join-Path $workDir "processed_state.json"
$runRequest = Join-Path $workDir "run_request.md"
$python = Get-OutlookAiPython

New-Item -ItemType Directory -Path $workDir -Force | Out-Null

$collectorArgs = @(
    $collector,
    "--days", $Days,
    "--scope", $scope,
    "--output", $mailInput,
    "--compact-output", $mailCompact,
    "--compact-body-chars", $CompactBodyChars,
    "--state-file", $stateFile
)
if ($Hours -gt 0) {
    $collectorArgs += @("--hours", $Hours)
}
if ($Incremental) {
    $collectorArgs += "--incremental"
}
if ($Force) {
    $collectorArgs += "--force"
}

& $python @collectorArgs
if ($LASTEXITCODE -ne 0) {
    throw "Outlook collector exited with code $LASTEXITCODE."
}

$request = @"
# Outlook AI manual run request

- mode: recent
- days: $Days
- hours: $Hours
- incremental: $Incremental
- mail_input: work/mail_input.json
- mail_compact: work/mail_compact.json
- context: context/current_context.md
- digest_markdown_output: latest_digest.md
- digest_json_output: latest_digest.json
- tag_plan_output: tag_plan.json
- state_patch_output: state_patch.json
- language: zh-CN
- mailbox_changes_allowed: false
- tag_apply_requires_separate_user_confirmation: true
- external_network_allowed: false

Follow .agents/skills/outlook-email-digest/SKILL.md exactly.
"@

Set-Content -LiteralPath $runRequest -Value $request -Encoding UTF8
Write-Host "Prepared a recent-mail run for the last $Days day(s)."
Write-Host "Mail input: $mailInput"
Write-Host "Compact input: $mailCompact"
Write-Host "Run request: $runRequest"
