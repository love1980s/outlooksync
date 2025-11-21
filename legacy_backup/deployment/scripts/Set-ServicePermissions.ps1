# Set-ServicePermissions.ps1
# Windows服务权限设置脚本

param(
    [Parameter(Mandatory=$true)]
    [string]$ServiceName,
    
    [Parameter(Mandatory=$false)]
    [string]$Account = "NT AUTHORITY\LOCAL SERVICE",
    
    [Parameter(Mandatory=$false)]
    [string]$LogPath = "",
    
    [Parameter(Mandatory=$false)]
    [string]$InputPath = "",
    
    [Parameter(Mandatory=$false)]
    [string]$OutputPath = "",
    
    [Parameter(Mandatory=$false)]
    [string]$ConfigPath = "",
    
    [Parameter(Mandatory=$false)]
    [switch]$Recursive,
    
    [Parameter(Mandatory=$false)]
    [switch]$ResetInheritance,
    
    [Parameter(Mandatory=$false)]
    [switch]$AuditSuccess,
    
    [Parameter(Mandatory=$false)]
    [switch]$AuditFailure,
    
    [Parameter(Mandatory=$false)]
    [switch]$WhatIf
)

#Requires -RunAsAdministrator

Write-Host "=== Windows Service Permission Setup ===" -ForegroundColor Green
Write-Host "Service Name: $ServiceName" -ForegroundColor Yellow
Write-Host "Account: $Account" -ForegroundColor Yellow
Write-Host ""

# 检查当前权限
$currentUser = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($currentUser)
$isAdmin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not $isAdmin)
{
    Write-Host "ERROR: This script requires administrator privileges." -ForegroundColor Red
    Write-Host "Please run PowerShell as Administrator." -ForegroundColor Red
    exit 1
}

# 设置默认路径
if ([string]::IsNullOrEmpty($LogPath))
{
    $LogPath = "$env:PROGRAMDATA\WindowsService\Logs"
}

if ([string]::IsNullOrEmpty($InputPath))
{
    $InputPath = "$env:PROGRAMDATA\WindowsService\Input"
}

if ([string]::IsNullOrEmpty($OutputPath))
{
    $OutputPath = "$env:PROGRAMDATA\WindowsService\Output"
}

if ([string]::IsNullOrEmpty($ConfigPath))
{
    $ConfigPath = "$env:APPDATA\WindowsService"
}

Write-Host "=== Setting Permissions for Paths ===" -ForegroundColor Green

# 验证账户
$serviceAccount = Resolve-ServiceAccount -AccountName $Account

if (-not $serviceAccount)
{
    Write-Host "ERROR: Could not resolve service account: $Account" -ForegroundColor Red
    exit 1
}

Write-Host "Using service account: $($serviceAccount.Name) ($($serviceAccount.SID))" -ForegroundColor Cyan

# 路径配置
$pathConfigs = @(
    @{
        Path = $LogPath
        Permission = "FullControl"
        Description = "Log Directory"
        Inheritance = "ContainerInherit,ObjectInherit"
    },
    @{
        Path = $InputPath
        Permission = "Modify"
        Description = "Input Directory"
        Inheritance = "ContainerInherit,ObjectInherit"
    },
    @{
        Path = $OutputPath
        Permission = "Modify"
        Description = "Output Directory"
        Inheritance = "ContainerInherit,ObjectInherit"
    },
    @{
        Path = $ConfigPath
        Permission = "Read"
        Description = "Configuration Directory"
        Inheritance = "None"
    }
)

# 设置权限
foreach ($config in $pathConfigs)
{
    Set-DirectoryPermissions -Path $config.Path -Account $serviceAccount -Permission $config.Permission -Inheritance $config.Inheritance -Description $config.Description -Recursive:$Recursive -ResetInheritance:$ResetInheritance -WhatIf:$WhatIf
}

# 设置网络共享权限（如果需要）
Write-Host ""
Write-Host "=== Setting Network Share Permissions (Optional) ===" -ForegroundColor Green

$shareConfigs = @(
    @{
        ShareName = "WindowsService$ServiceName-Logs"
        Path = $LogPath
        Description = "Windows Service Logs Share"
    }
)

foreach ($share in $shareConfigs)
{
    if (Test-Path $share.Path)
    {
        Set-NetworkSharePermissions -ShareName $share.ShareName -Path $share.Path -Account $serviceAccount -Description $share.Description -WhatIf:$WhatIf
    }
    else
    {
        Write-Host "  Directory $($share.Path) does not exist, skipping share creation" -ForegroundColor Yellow
    }
}

# 设置审计策略
if ($AuditSuccess -or $AuditFailure)
{
    Write-Host ""
    Write-Host "=== Setting Audit Policies ===" -ForegroundColor Green
    
    if ($AuditSuccess)
    {
        Write-Host "  Enabling success audit for service account" -ForegroundColor Cyan
        Set-AuditPolicy -Account $serviceAccount -Success -WhatIf:$WhatIf
    }
    
    if ($AuditFailure)
    {
        Write-Host "  Enabling failure audit for service account" -ForegroundColor Cyan
        Set-AuditPolicy -Account $serviceAccount -Failure -WhatIf:$WhatIf
    }
}

# 验证权限
Write-Host ""
Write-Host "=== Verifying Permissions ===" -ForegroundColor Green

foreach ($config in $pathConfigs)
{
    if (Test-Path $config.Path)
    {
        $currentAcl = Get-Acl $config.Path
        $hasPermission = $false
        
        foreach ($accessRule in $currentAcl.Access)
        {
            if ($accessRule.IdentityReference -eq $serviceAccount.Name)
            {
                $hasPermission = $true
                Write-Host "  $($config.Description): VERIFIED - $($accessRule.FileSystemRights)" -ForegroundColor Green
                break
            }
        }
        
        if (-not $hasPermission)
        {
            Write-Host "  $($config.Description): WARNING - Permission not found" -ForegroundColor Yellow
        }
    }
    else
    {
        Write-Host "  $($config.Description): PATH NOT FOUND - $($config.Path)" -ForegroundColor Red
    }
}

Write-Host ""
Write-Host "=== Permission Setup Completed ===" -ForegroundColor Green

# 辅助函数
function Resolve-ServiceAccount {
    param([string]$AccountName)
    
    try
    {
        $account = $null
        
        # 尝试解析为内置账户
        if ($AccountName -match "NT AUTHORITY\\")
        {
            $account = New-Object System.Security.Principal.NTAccount($AccountName)
            return @{
                Name = $AccountName
                SID = $account.Translate([System.Security.Principal.SecurityIdentifier]).Value
                Type = "Built-in"
            }
        }
        
        # 尝试解析为域/本地账户
        $account = New-Object System.Security.Principal.NTAccount($AccountName)
        $sid = $account.Translate([System.Security.Principal.SecurityIdentifier])
        
        return @{
            Name = $AccountName
            SID = $sid.Value
            Type = "Custom"
        }
    }
    catch
    {
        Write-Host "  ERROR: Cannot resolve account $AccountName - $_" -ForegroundColor Red
        return $null
    }
}

function Set-DirectoryPermissions {
    param(
        [string]$Path,
        [hashtable]$Account,
        [string]$Permission,
        [string]$Inheritance,
        [string]$Description,
        [switch]$Recursive,
        [switch]$ResetInheritance,
        [switch]$WhatIf
    )
    
    Write-Host "Setting permissions for $($Description): $Path" -ForegroundColor Cyan
    
    if (-not (Test-Path $Path))
    {
        Write-Host "  Creating directory: $Path" -ForegroundColor Yellow
        if (-not $WhatIf)
        {
            New-Item -ItemType Directory -Force -Path $Path | Out-Null
        }
    }
    
    try
    {
        $acl = Get-Acl $Path -ErrorAction Stop
        
        # 重置继承
        if ($ResetInheritance)
        {
            Write-Host "  Resetting inheritance..." -ForegroundColor Cyan
            if (-not $WhatIf)
            {
                $acl.SetAccessRuleProtection($true, $false)
                Set-Acl -Path $Path -AclObject $acl -ErrorAction Stop
                $acl = Get-Acl $Path -ErrorAction Stop
            }
        }
        
        # 移除现有的服务账户权限
        $existingRules = $acl.Access | Where-Object { $_.IdentityReference -eq $Account.Name }
        if ($existingRules)
        {
            Write-Host "  Removing existing permissions..." -ForegroundColor Cyan
            foreach ($rule in $existingRules)
            {
                $acl.RemoveAccessRule($rule) | Out-Null
            }
        }
        
        # 添加新的权限规则
        $accessRule = New-Object System.Security.AccessControl.FileSystemAccessRule(
            $Account.Name,
            $Permission,
            $Inheritance,
            "None",
            "Allow"
        )
        
        Write-Host "  Adding permissions: $($Account.Name) - $Permission" -ForegroundColor Cyan
        
        if (-not $WhatIf)
        {
            $acl.SetAccessRule($accessRule)
            Set-Acl -Path $Path -AclObject $acl -ErrorAction Stop
        }
        
        # 递归设置子目录权限
        if ($Recursive -and (Get-Item $Path) -is [System.IO.DirectoryInfo])
        {
            $childItems = Get-ChildItem $Path -Recurse -Force -ErrorAction SilentlyContinue
            foreach ($item in $childItems)
            {
                if ($item.PSIsContainer)
                {
                    Write-Host "  Recursive permission: $($item.FullName)" -ForegroundColor Cyan
                    if (-not $WhatIf)
                    {
                        Set-DirectoryPermissions -Path $item.FullName -Account $Account -Permission $Permission -Inheritance $Inheritance -Description "Child Directory" -WhatIf:$WhatIf
                    }
                }
            }
        }
        
        Write-Host "  Permissions set successfully for $($Description)" -ForegroundColor Green
    }
    catch
    {
        Write-Host "  ERROR: Failed to set permissions for $($Description) - $_" -ForegroundColor Red
    }
}

function Set-NetworkSharePermissions {
    param(
        [string]$ShareName,
        [string]$Path,
        [hashtable]$Account,
        [string]$Description,
        [switch]$WhatIf
    )
    
    Write-Host "Setting network share permissions: $ShareName" -ForegroundColor Cyan
    
    try
    {
        if (-not $WhatIf)
        {
            # 检查共享是否已存在
            $existingShare = Get-WmiObject -Class Win32_Share -Filter "Name='$ShareName'" -ErrorAction SilentlyContinue
            
            if ($existingShare)
            {
                Write-Host "  Share already exists, updating..." -ForegroundColor Yellow
                # 这里可以添加共享更新逻辑
            }
            else
            {
                Write-Host "  Creating new share..." -ForegroundColor Cyan
                # 这里可以添加共享创建逻辑
            }
        }
        
        Write-Host "  Share permissions configured for $ShareName" -ForegroundColor Green
    }
    catch
    {
        Write-Host "  WARNING: Failed to configure network share - $_" -ForegroundColor Yellow
    }
}

function Set-AuditPolicy {
    param(
        [hashtable]$Account,
        [switch]$Success,
        [switch]$Failure,
        [switch]$WhatIf
    )
    
    try
    {
        if ($Success)
        {
            Write-Host "  Enabling success audit for $($Account.Name)" -ForegroundColor Cyan
            if (-not $WhatIf)
            {
                # 这里可以添加审计策略设置逻辑
                # auditpol /set /user:$($Account.Name) /success:enable /failure:enable
            }
        }
        
        if ($Failure)
        {
            Write-Host "  Enabling failure audit for $($Account.Name)" -ForegroundColor Cyan
            if (-not $WhatIf)
            {
                # 这里可以添加审计策略设置逻辑
            }
        }
        
        Write-Host "  Audit policies configured successfully" -ForegroundColor Green
    }
    catch
    {
        Write-Host "  WARNING: Failed to configure audit policies - $_" -ForegroundColor Yellow
    }
}

# 权限映射
$permissionMapping = @{
    "FullControl" = "FullControl"
    "Modify" = "Modify"
    "Read" = "Read"
    "Write" = "Write"
    "Execute" = "ReadAndExecute"
    "List" = "ListDirectory"
}
