# Windows Service Deployment Guide

## Overview

This guide provides comprehensive instructions for deploying, configuring, and managing Windows services using the template and scripts provided in this package.

## Prerequisites

- Windows 10 or Windows Server 2016/2019/2022
- .NET Framework 4.7.2 or later (for InstallUtil.exe)
- PowerShell 5.1 or later
- Administrator privileges

## Quick Start

### 1. Install the Windows Service

```powershell
# Basic installation
.\Install-WindowsService.ps1 -ServiceName "MyService" -DisplayName "My Custom Service"

# Advanced installation with custom settings
.\Install-WindowsService.ps1 -ServiceName "MyService" `
    -DisplayName "My Custom Service" `
    -EnableFileProcessing `
    -EnableHealthEndpoints `
    -AutoStartAfterInstall `
    -SetPermissions
```

### 2. Configure the Service

```powershell
# Update configuration
.\Config-WindowsService.ps1 -ServiceName "MyService" -Action Update -Configuration @{
    "workIntervalMs" = 3000
    "enableDebugLogging" = $true
    "maxFilesPerCycle" = 10
}

# View current configuration
.\Config-WindowsService.ps1 -ServiceName "MyService" -Action Show
```

### 3. Set Permissions

```powershell
# Set file system permissions for the service account
.\Set-ServicePermissions.ps1 -ServiceName "MyService" -Account "NT AUTHORITY\LOCAL SERVICE"
```

### 4. Health Check

```powershell
# Perform comprehensive health check
.\Test-WindowsServiceHealth.ps1 -ServiceName "MyService" -CheckAll
```

## Script Descriptions

### Install-WindowsService.ps1

This script handles the complete installation of Windows services including:

- Service registration with Service Control Manager
- Configuration of service properties (startup type, account, recovery actions)
- Creation of required directories
- Setting file system permissions
- Firewall rule configuration
- Performance counter setup

#### Key Parameters:

- `ServiceName`: Unique service identifier
- `DisplayName`: Human-readable service name
- `StartType`: Service startup type (Automatic/Manual/Disabled)
- `EnableFileProcessing`: Enable file processing features
- `EnableHealthEndpoints`: Enable HTTP health check endpoints
- `SetPermissions`: Automatically configure file permissions

### Uninstall-WindowsService.ps1

Completely removes Windows services and associated components:

- Stops and removes the service
- Cleans up directories (optional)
- Removes firewall rules (optional)
- Removes event log sources (optional)

### Config-WindowsService.ps1

Manages service configuration:

- View current configuration
- Update configuration values
- Reset to defaults
- Backup and restore configurations
- Validate configuration changes

### Set-ServicePermissions.ps1

Configures security permissions:

- Sets directory access permissions
- Configures network share permissions
- Sets audit policies
- Validates permission settings

### Test-WindowsServiceHealth.ps1

Provides comprehensive health monitoring:

- Service status verification
- Health endpoint testing
- Performance monitoring
- Dependency checking
- Event log analysis
- Permission validation

## Configuration Reference

### Service Configuration File

The service uses `config.json` located in `%APPDATA%\WindowsService\` for configuration:

```json
{
    "serviceName": "MyService",
    "serviceDisplayName": "My Custom Service",
    "workIntervalMs": 5000,
    "enableDebugLogging": false,
    "enableHealthEndpoints": true,
    "healthCheckPort": 8081,
    "logPath": "%PROGRAMDATA%\\WindowsService\\Logs",
    "inputPath": "%PROGRAMDATA%\\WindowsService\\Input",
    "outputPath": "%PROGRAMDATA%\\WindowsService\\Output"
}
```

### Environment Variables

The service also supports configuration through environment variables:

- `SERVICE_NAME`: Override service name
- `LOG_PATH`: Override log directory path
- `WORK_INTERVAL_MS`: Override work interval in milliseconds
- `ENABLE_DEBUG_LOGGING`: Enable debug logging (true/false)

### Configuration Priority

1. Command line arguments (highest priority)
2. Environment variables
3. Configuration file
4. Default values (lowest priority)

## Security Considerations

### Service Accounts

The service can run under different accounts:

- `NT AUTHORITY\LOCAL SERVICE`: Default, limited privileges
- `NT AUTHORITY\NETWORK SERVICE`: Network access capability
- Custom domain/user account: Full control (requires proper setup)

### File System Permissions

The installer automatically sets appropriate permissions:

- **Log Directory**: Full control for the service account
- **Input/Output Directories**: Modify permissions for the service account
- **Configuration Directory**: Read-only for the service account

### Network Security

- By default, no firewall rules are created
- Use `EnableFirewallRules` parameter to create restrictive rules
- Health check endpoints bind to localhost only

## Monitoring and Health Checks

### Health Endpoints

When enabled, the service provides HTTP health check endpoints:

- `GET /health/`: Overall service health
- `GET /health/status`: Service status information
- `GET /health/config`: Configuration information
- `GET /health/metrics`: Performance metrics

### Event Logging

The service writes to the Windows Event Log:

- Service start/stop events
- Error and warning messages
- Health check status changes
- Configuration changes

### Performance Monitoring

- Memory usage tracking
- CPU time measurement
- Disk space monitoring
- File processing statistics

## Troubleshooting

### Service Won't Start

1. Check event logs for errors
2. Verify file permissions
3. Ensure required directories exist
4. Check configuration file syntax
5. Run health check script for diagnostics

### Health Endpoint Not Responding

1. Verify the service is running
2. Check the configured port is available
3. Test with localhost only
4. Review firewall settings

### File Processing Issues

1. Verify input/output directory permissions
2. Check available disk space
3. Review file format and encoding
4. Check service account access

### Permission Errors

1. Run scripts as Administrator
2. Verify service account exists and has necessary rights
3. Check folder permissions using Set-ServicePermissions.ps1
4. Review audit logs for denied access

## Maintenance Tasks

### Regular Health Checks

```powershell
# Daily automated health check
.\Test-WindowsServiceHealth.ps1 -ServiceName "MyService" -ExportReport -ReportPath "C:\Reports\health_$(Get-Date -Format 'yyyyMMdd').json"
```

### Log Management

Logs are automatically rotated based on configuration. Monitor log sizes and cleanup old logs as needed.

### Configuration Backup

```powershell
# Backup current configuration
.\Config-WindowsService.ps1 -ServiceName "MyService" -Action Backup
```

### Service Updates

To update the service:

1. Stop the service
2. Replace the executable file
3. Update configuration if needed
4. Restart the service

## Advanced Features

### Custom Work Cycles

Modify the service implementation to add custom business logic in `ExecuteAsync` method.

### External Integration

The template supports integration with:
- Database systems
- External APIs
- Email/SMS notifications
- Webhook systems

### Clustering Support

The service template is designed for:
- Load balancing scenarios
- High availability setups
- Disaster recovery configurations

## Best Practices

1. **Always backup configuration** before making changes
2. **Test in development environment** before production deployment
3. **Monitor disk space** for log directories
4. **Regular health checks** using the provided scripts
5. **Keep service accounts** with minimal necessary permissions
6. **Document custom configurations** and modifications
7. **Plan for graceful shutdown** during service updates
8. **Monitor performance metrics** and adjust thresholds as needed

## Support and Documentation

For additional information:

1. Review the deployment plan document: `docs/windows_deployment_plan.md`
2. Examine the source code in the `code/` directory
3. Check the configuration examples in `config/`
4. Run the provided scripts with `-WhatIf` parameter for safe testing

## Version History

- v1.0.0: Initial template with core functionality
- Complete installation, configuration, and monitoring scripts
- Health check and diagnostic capabilities
- Security hardening and permission management
- Performance monitoring and logging features