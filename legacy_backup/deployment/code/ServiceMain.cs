using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.ServiceProcess;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;

namespace WindowsServiceTemplate
{
    /// <summary>
    /// Windows服务主程序类，继承自BackgroundService
    /// </summary>
    public class ServiceMain : BackgroundService
    {
        private readonly ILogger<ServiceMain> _logger;
        private readonly IServiceProvider _serviceProvider;
        private readonly ServiceConfiguration _config;

        public ServiceMain(ILogger<ServiceMain> logger, IServiceProvider serviceProvider, ServiceConfiguration config)
        {
            _logger = logger;
            _serviceProvider = serviceProvider;
            _config = config;
        }

        protected override async Task ExecuteAsync(CancellationToken stoppingToken)
        {
            _logger.LogInformation("Windows Service starting at {Time}", DateTimeOffset.Now);

            try
            {
                // 服务初始化
                await InitializeServiceAsync();

                // 主工作循环
                await MainWorkingLoop(stoppingToken);
            }
            catch (Exception ex)
            {
                _logger.LogCritical(ex, "Critical error in service execution");
                throw;
            }
        }

        private async Task InitializeServiceAsync()
        {
            _logger.LogInformation("Initializing Windows service...");

            // 记录服务启动信息
            WriteEventLog("Windows Service Starting", EventLogEntryType.Information);

            // 初始化配置文件
            if (string.IsNullOrEmpty(_config.LogPath))
            {
                _config.LogPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "WindowsServiceLogs");
            }

            // 创建日志目录
            if (!Directory.Exists(_config.LogPath))
            {
                Directory.CreateDirectory(_config.LogPath);
                _logger.LogInformation("Created log directory: {LogPath}", _config.LogPath);
            }

            // 启动配置文件监控
            StartConfigurationWatcher();

            // 启动日志管理
            StartLogManagement();

            // 验证服务依赖
            await ValidateServiceDependencies();

            _logger.LogInformation("Service initialization completed");
        }

        private async Task MainWorkingLoop(CancellationToken stoppingToken)
        {
            var workCycle = 0;
            
            while (!stoppingToken.IsCancellationRequested)
            {
                workCycle++;

                try
                {
                    _logger.LogDebug("Starting work cycle {Cycle}", workCycle);

                    // 执行主要工作
                    await PerformMainWork();

                    // 执行周期性任务
                    await PerformPeriodicTasks(workCycle);

                    // 健康检查
                    await PerformHealthCheck();

                    // 更新服务状态
                    UpdateServiceStatus();

                    _logger.LogDebug("Completed work cycle {Cycle}", workCycle);
                }
                catch (Exception ex)
                {
                    _logger.LogError(ex, "Error in work cycle {Cycle}", workCycle);
                    WriteEventLog($"Work cycle {workCycle} failed: {ex.Message}", EventLogEntryType.Error);
                }

                // 等待下一个工作周期
                await Task.Delay(_config.WorkIntervalMs, stoppingToken);
            }

            _logger.LogInformation("Service main loop stopped");
        }

        private async Task PerformMainWork()
        {
            // 主要业务逻辑
            // 这里可以放置实际的服务功能代码
            
            // 示例：简单的文件处理任务
            if (_config.FileProcessingEnabled)
            {
                await ProcessFiles();
            }

            // 示例：数据同步任务
            if (_config.DataSyncEnabled)
            {
                await SyncData();
            }

            await Task.CompletedTask;
        }

        private async Task ProcessFiles()
        {
            try
            {
                var inputDir = _config.InputPath;
                var outputDir = _config.OutputPath;

                if (!Directory.Exists(inputDir) || !Directory.Exists(outputDir))
                {
                    _logger.LogWarning("Input or output directory does not exist. Input: {InputDir}, Output: {OutputDir}", 
                        inputDir, outputDir);
                    return;
                }

                var files = Directory.GetFiles(inputDir, "*.txt")
                    .Where(f => !f.EndsWith(".processing") && !f.EndsWith(".error"));

                foreach (var file in files.Take(5)) // 每次最多处理5个文件
                {
                    try
                    {
                        await ProcessFileAsync(file, outputDir);
                    }
                    catch (Exception ex)
                    {
                        _logger.LogError(ex, "Error processing file: {File}", file);
                    }
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error in file processing");
            }
        }

        private async Task ProcessFileAsync(string inputFile, string outputDir)
        {
            var fileName = Path.GetFileNameWithoutExtension(inputFile);
            var processingFile = Path.Combine(Path.GetDirectoryName(inputFile), $"{fileName}.processing");
            var outputFile = Path.Combine(outputDir, $"{fileName}.processed");

            // 创建处理中标记文件
            File.WriteAllText(processingFile, "Processing started");

            try
            {
                var content = await File.ReadAllTextAsync(inputFile);
                
                // 模拟文件处理
                await Task.Delay(100);
                var processedContent = $"[PROCESSED] {content}";

                await File.WriteAllTextAsync(outputFile, processedContent);
                
                // 删除原文件
                File.Delete(inputFile);
                
                _logger.LogInformation("Successfully processed file: {File}", inputFile);
            }
            catch (Exception ex)
            {
                var errorFile = Path.Combine(outputDir, $"{fileName}.error");
                await File.WriteAllTextAsync(errorFile, $"Error: {ex.Message}");
                throw;
            }
            finally
            {
                // 清理处理中标记文件
                if (File.Exists(processingFile))
                {
                    File.Delete(processingFile);
                }
            }
        }

        private async Task SyncData()
        {
            try
            {
                _logger.LogDebug("Starting data synchronization...");
                
                // 模拟数据同步操作
                await Task.Delay(200);
                
                _logger.LogDebug("Data synchronization completed");
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error during data synchronization");
            }
        }

        private async Task PerformPeriodicTasks(int cycle)
        {
            // 每100个周期执行一次统计任务
            if (cycle % 100 == 0)
            {
                await PerformStatistics();
            }
            
            // 每10个周期执行一次清理任务
            if (cycle % 10 == 0)
            {
                await CleanupOldFiles();
            }
        }

        private async Task PerformStatistics()
        {
            try
            {
                var stats = GenerateStatistics();
                _logger.LogInformation("Service Statistics: {@Stats}", stats);
                WriteEventLog($"Statistics: Files Processed={stats.FilesProcessed}, UpTime={stats.UpTime:hh\\:mm\\:ss}", EventLogEntryType.Information);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error generating statistics");
            }
        }

        private async Task CleanupOldFiles()
        {
            try
            {
                if (Directory.Exists(_config.OutputPath))
                {
                    var cutoffDate = DateTime.Now.AddDays(-_config.LogRetentionDays);
                    var oldFiles = Directory.GetFiles(_config.OutputPath, "*.error")
                        .Where(f => File.GetLastWriteTime(f) < cutoffDate);

                    foreach (var file in oldFiles)
                    {
                        File.Delete(file);
                    }
                    
                    _logger.LogDebug("Cleaned up {Count} old error files", oldFiles.Count());
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error during cleanup");
            }
        }

        private async Task PerformHealthCheck()
        {
            var healthStatus = new HealthStatus
            {
                Timestamp = DateTime.UtcNow,
                IsHealthy = true,
                Status = "Running",
                Details = new System.Collections.Generic.Dictionary<string, object>()
            };

            try
            {
                // 检查磁盘空间
                var driveInfo = new DriveInfo(Path.GetPathRoot(Environment.SystemDirectory));
                var freeSpacePercentage = (double)driveInfo.AvailableFreeSpace / driveInfo.TotalSize * 100;
                
                if (freeSpacePercentage < _config.MinDiskSpacePercentage)
                {
                    healthStatus.IsHealthy = false;
                    healthStatus.Status = "DiskSpaceLow";
                    healthStatus.Details["FreeSpacePercentage"] = freeSpacePercentage;
                }

                // 检查内存使用
                var process = Process.GetCurrentProcess();
                var memoryMB = process.WorkingSet64 / 1024 / 1024;
                
                if (memoryMB > _config.MaxMemoryUsageMB)
                {
                    healthStatus.IsHealthy = false;
                    healthStatus.Status = "HighMemoryUsage";
                    healthStatus.Details["MemoryUsageMB"] = memoryMB;
                }

                healthStatus.Details["MemoryUsageMB"] = memoryMB;
                healthStatus.Details["FreeDiskSpacePercentage"] = freeSpacePercentage;

                _logger.LogDebug("Health check completed: {Status}", healthStatus.Status);

                if (!healthStatus.IsHealthy)
                {
                    WriteEventLog($"Health check failed: {healthStatus.Status}", EventLogEntryType.Warning);
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error during health check");
                healthStatus.IsHealthy = false;
                healthStatus.Status = "HealthCheckError";
                healthStatus.Details["Error"] = ex.Message;
            }
        }

        private void UpdateServiceStatus()
        {
            try
            {
                var status = new ServiceStatus
                {
                    LastUpdate = DateTime.Now,
                    CycleCount = Environment.TickCount,
                    IsResponding = true
                };

                // 这里可以更新共享状态，供外部查询
                ServiceStatusProvider.SetStatus(status);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error updating service status");
            }
        }

        private void StartConfigurationWatcher()
        {
            var configFile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), 
                "WindowsService", "config.json");
            
            if (File.Exists(configFile))
            {
                var watcher = new FileSystemWatcher(Path.GetDirectoryName(configFile))
                {
                    Filter = Path.GetFileName(configFile),
                    EnableRaisingEvents = true
                };

                watcher.Changed += (s, e) =>
                {
                    _logger.LogInformation("Configuration file changed, reloading...");
                    // 这里可以重新加载配置
                };
            }
        }

        private void StartLogManagement()
        {
            // 启动日志管理任务
            _ = Task.Run(async () =>
            {
                while (true)
                {
                    try
                    {
                        await ManageLogRotation();
                        await Task.Delay(TimeSpan.FromMinutes(1));
                    }
                    catch (Exception ex)
                    {
                        _logger.LogError(ex, "Error in log management");
                        await Task.Delay(TimeSpan.FromMinutes(5));
                    }
                }
            });
        }

        private async Task ManageLogRotation()
        {
            try
            {
                var logDirectory = _config.LogPath;
                if (!Directory.Exists(logDirectory)) return;

                var logFiles = Directory.GetFiles(logDirectory, "*.log");
                var cutoffDate = DateTime.Now.AddDays(-_config.LogRetentionDays);

                foreach (var logFile in logFiles)
                {
                    var fileInfo = new FileInfo(logFile);
                    if (fileInfo.CreationTime < cutoffDate && fileInfo.Length > _config.MaxLogSizeMB * 1024 * 1024)
                    {
                        await RotateLogFile(logFile);
                    }
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error in log rotation");
            }
        }

        private async Task RotateLogFile(string logFile)
        {
            var fileInfo = new FileInfo(logFile);
            var baseName = fileInfo.Name.Replace(fileInfo.Extension, "");
            var directory = fileInfo.DirectoryName;
            
            var existingRotated = Directory.GetFiles(directory, $"{baseName}.*.log")
                .Select(f => new FileInfo(f))
                .OrderBy(f => f.Name)
                .ToList();

            // 限制旋转文件数量
            var maxRotatedFiles = 5;
            if (existingRotated.Count >= maxRotatedFiles)
            {
                // 删除最老的文件
                File.Delete(existingRotated.First().FullName);
            }

            var timestamp = DateTime.Now.ToString("yyyyMMdd_HHmmss");
            var newFileName = $"{baseName}.{timestamp}.log";
            var newFilePath = Path.Combine(directory, newFileName);

            await Task.Run(() => File.Move(logFile, newFilePath));
            
            _logger.LogInformation("Rotated log file: {OldFile} -> {NewFile}", logFile, newFilePath);
        }

        private async Task ValidateServiceDependencies()
        {
            // 验证服务依赖
            try
            {
                if (_config.ValidateDependencies)
                {
                    _logger.LogInformation("Validating service dependencies...");
                    
                    // 这里可以检查数据库连接、外部服务等
                    await Task.Delay(100);
                    
                    _logger.LogInformation("Service dependencies validated successfully");
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Failed to validate service dependencies");
                WriteEventLog($"Service dependencies validation failed: {ex.Message}", EventLogEntryType.Warning);
            }
        }

        private void WriteEventLog(string message, EventLogEntryType type)
        {
            try
            {
                var eventLog = new EventLog();
                eventLog.Source = "WindowsServiceTemplate";
                eventLog.WriteEntry(message, type);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Failed to write to event log: {Message}", message);
            }
        }

        private object GenerateStatistics()
        {
            return new
            {
                FilesProcessed = _stats.FilesProcessed,
                UpTime = DateTime.Now - _stats.ServiceStartTime,
                LastHealthCheck = _stats.LastHealthCheck,
                ErrorsCount = _stats.ErrorsCount
            };
        }

        private readonly Statistics _stats = new Statistics();

        public override async Task StartAsync(CancellationToken cancellationToken)
        {
            _stats.ServiceStartTime = DateTime.Now;
            WriteEventLog("Windows Service Start requested", EventLogEntryType.Information);
            await base.StartAsync(cancellationToken);
        }

        public override async Task StopAsync(CancellationToken cancellationToken)
        {
            WriteEventLog("Windows Service Stop requested", EventLogEntryType.Information);
            await base.StopAsync(cancellationToken);
            WriteEventLog("Windows Service Stopped", EventLogEntryType.Information);
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing)
            {
                // 清理资源
            }
            base.Dispose(disposing);
        }
    }

    public class Statistics
    {
        public DateTime ServiceStartTime { get; set; }
        public int FilesProcessed { get; set; }
        public DateTime LastHealthCheck { get; set; }
        public int ErrorsCount { get; set; }
    }
}
