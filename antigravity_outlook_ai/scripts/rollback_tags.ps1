param(
    [Parameter(Mandatory = $true)]
    [string]$AuditFile,
    [switch]$Apply
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "python_runtime.ps1")

$projectRoot = Split-Path -Parent $PSScriptRoot
$auditRoot = [System.IO.Path]::GetFullPath(
    (Join-Path $projectRoot "history\tag-audits")
)
$resolvedAudit = [System.IO.Path]::GetFullPath($AuditFile)
$auditPrefix = $auditRoot.TrimEnd('\') + '\'
if (-not $resolvedAudit.StartsWith(
    $auditPrefix,
    [System.StringComparison]::OrdinalIgnoreCase
)) {
    throw "AuditFile must be inside $auditRoot"
}
if (-not (Test-Path -LiteralPath $resolvedAudit -PathType Leaf)) {
    throw "Audit file does not exist: $resolvedAudit"
}

$python = Get-OutlookAiPython
$script = Join-Path $PSScriptRoot "rollback_tags.py"
$result = Join-Path $projectRoot "work\tag_rollback_result.json"
$arguments = @(
    $script,
    "--audit", $resolvedAudit,
    "--result", $result,
    "--audit-dir", $auditRoot
)
if ($Apply) {
    $arguments += "--apply"
}

& $python @arguments
if ($LASTEXITCODE -ne 0) {
    throw "Rollback operation exited with code $LASTEXITCODE. Review $result."
}

if (-not $Apply) {
    Write-Host "Dry-run only. Outlook was not changed."
}
