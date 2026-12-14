[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [int]$Port = 0,
    [switch]$Reset
)

$ErrorActionPreference = "Stop"

$tailscaleCmd = Get-Command tailscale -ErrorAction SilentlyContinue
if (-not $tailscaleCmd) {
    throw "未找到 tailscale CLI，请先安装并登录 Tailscale。"
}

$statusRaw = & tailscale status --json 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "执行 tailscale status 失败：$statusRaw"
}
$status = $statusRaw | ConvertFrom-Json
if ($status.BackendState -ne "Running") {
    throw "Tailscale 当前未处于 Running 状态（BackendState=$($status.BackendState)）。"
}

$dnsName = ([string]$status.Self.DNSName).Trim().TrimEnd(".")
if (-not $dnsName) {
    throw "无法从 Tailscale 获取本机 MagicDNS 域名，请检查 Tailnet DNS/HTTPS 设置。"
}

if ($Reset) {
    if ($PSCmdlet.ShouldProcess("tailscale serve", "Reset Tailscale Serve configuration")) {
        & tailscale serve reset
        if ($LASTEXITCODE -ne 0) { throw "tailscale serve reset 失败。" }
    }
    [ordered]@{
        ok = $true
        reset = $true
        dns_name = $dnsName
        what_if = [bool]$WhatIfPreference
    } | ConvertTo-Json
    return
}

if ($Port -le 0) {
    $serviceFile = Join-Path ([Environment]::GetFolderPath("LocalApplicationData")) "OutlookSync\service.json"
    if (Test-Path -LiteralPath $serviceFile) {
        try {
            $svc = Get-Content -LiteralPath $serviceFile -Raw | ConvertFrom-Json
            if ([int]$svc.port -gt 0) { $Port = [int]$svc.port }
        }
        catch {}
    }
}
if ($Port -le 0) {
    $Port = 18765
}

$targetUrl = "http://127.0.0.1:$Port"
$baseUrl = "https://$dnsName"

if ($PSCmdlet.ShouldProcess($targetUrl, "Expose OutlookSync via Tailscale Serve at $baseUrl")) {
    & tailscale serve --bg $targetUrl
    if ($LASTEXITCODE -ne 0) {
        throw "tailscale serve --bg $targetUrl 执行失败，请确认 Tailnet 已启用 HTTPS Certificates。"
    }
}

[ordered]@{
    ok = $true
    local_target = $targetUrl
    port = $Port
    remote_base_url = $baseUrl
    mcp_url = "$baseUrl/mcp"
    admin_url = "$baseUrl/admin"
    what_if = [bool]$WhatIfPreference
} | ConvertTo-Json
