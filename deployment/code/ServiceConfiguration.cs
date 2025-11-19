using System;
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace WindowsServiceTemplate
{
    /// <summary>
    /// Windows服务配置类
    /// </summary>
    public class ServiceConfiguration
    {
        // 基本配置
        public string ServiceName { get; set; } = "WindowsServiceTemplate";
        public string ServiceDisplayName { get; set; } = "Windows Service Template";
        public string ServiceDescription { get; set; } = "A template Windows service with comprehensive features";

        // 工作周期配置
        public int WorkIntervalMs { get; set; } = 5000; // 5秒
        public int MaxWorkThreads { get; set; } = 4;

        // 文件处理配置
        public string InputPath { get; set; } = "";
        public string OutputPath { get; set; } = "";
        public bool FileProcessingEnabled { get; set; } = false;
        public int MaxFilesPerCycle { get; set; } = 5;

        // 数据同步配置
        public bool DataSyncEnabled { get; set; } = false;
        public string SyncEndpoint { get; set; } = "";
        public int SyncIntervalMinutes { get; set; } = 15;

        // 日志配置
        public string LogPath { get; set; } = "";
        public int MaxLogSizeMB { get; set; } = 100;
        public int LogRetentionDays { get; set; } = 30;
        public bool EnableDebugLogging { get; set; } = false;
        public bool EnableEventLog { get; set; } = true;

        // 性能配置
        public int MinDiskSpacePercentage { get; set; } = 10;
        public int MaxMemoryUsageMB { get; set; } = 512;

        // 安全配置
        public bool ValidateDependencies { get; set; } = true;
        public bool RequireAdminRights { get; set; } = false;

        // 监控配置
        public bool EnablePerformanceCounters { get; set; } = true;
        public bool EnableHealthEndpoints { get; set; } = true;
        public int HealthCheckPort { get; set; } = 8080;

        // 网络配置
        public int ServicePort { get; set; } = 8080;
        public bool EnableFirewallRules { get; set; } = true;
        public string[] AllowedIPAddresses { get; set; } = new string[0];

        /// <summary>
        /// 从配置文件加载配置
        /// </summary>
        public static ServiceConfiguration LoadFromFile(string configPath = null)
        {
            if (string.IsNullOrEmpty(configPath))
            {
                var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
                configPath = Path.Combine(appData, "WindowsService", "config.json");
            }

            try
            {
                if (File.Exists(configPath))
                {
                    var json = File.ReadAllText(configPath);
                    var config = JsonSerializer.Deserialize<ServiceConfiguration>(json, new JsonSerializerOptions
                    {
                        PropertyNameCaseInsensitive = true,
                        WriteIndented = true
                    });
                    
                    // 设置默认值路径
                    SetDefaultPaths(config);
                    return config;
                }
            }
            catch (Exception ex)
            {
                // 记录配置加载错误，但继续使用默认值
                System.Diagnostics.Debug.WriteLine($"Error loading configuration: {ex.Message}");
            }

            // 返回默认配置
            var defaultConfig = new ServiceConfiguration();
            SetDefaultPaths(defaultConfig);
            return defaultConfig;
        }

        /// <summary>
        /// 将配置保存到文件
        /// </summary>
        public void SaveToFile(string configPath = null)
        {
            if (string.IsNullOrEmpty(configPath))
            {
                var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
                configPath = Path.Combine(appData, "WindowsService", "config.json");
            }

            try
            {
                var directory = Path.GetDirectoryName(configPath);
                if (!Directory.Exists(directory))
                {
                    Directory.CreateDirectory(directory);
                }

                var json = JsonSerializer.Serialize(this, new JsonSerializerOptions
                {
                    WriteIndented = true
                });
                
                File.WriteAllText(configPath, json);
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"Error saving configuration: {ex.Message}");
            }
        }

        private static void SetDefaultPaths(ServiceConfiguration config)
        {
            if (string.IsNullOrEmpty(config.LogPath))
            {
                var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
                config.LogPath = Path.Combine(appData, "WindowsServiceLogs");
            }

            if (string.IsNullOrEmpty(config.InputPath))
            {
                var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
                config.InputPath = Path.Combine(appData, "WindowsService", "Input");
            }

            if (string.IsNullOrEmpty(config.OutputPath))
            {
                var appData = Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData);
                config.OutputPath = Path.Combine(appData, "WindowsService", "Output");
            }
        }

        /// <summary>
        /// 从环境变量获取配置
        /// </summary>
        public static ServiceConfiguration LoadFromEnvironment(ServiceConfiguration baseConfig = null)
        {
            var config = baseConfig ?? new ServiceConfiguration();

            // 从环境变量覆盖配置
            config.ServiceName = Environment.GetEnvironmentVariable("SERVICE_NAME") ?? config.ServiceName;
            config.LogPath = Environment.GetEnvironmentVariable("LOG_PATH") ?? config.LogPath;
            config.InputPath = Environment.GetEnvironmentVariable("INPUT_PATH") ?? config.InputPath;
            config.OutputPath = Environment.GetEnvironmentVariable("OUTPUT_PATH") ?? config.OutputPath;
            config.WorkIntervalMs = int.TryParse(Environment.GetEnvironmentVariable("WORK_INTERVAL_MS"), out var interval) ? interval : config.WorkIntervalMs;
            
            if (int.TryParse(Environment.GetEnvironmentVariable("MAX_FILES_PER_CYCLE"), out var maxFiles))
            {
                config.MaxFilesPerCycle = maxFiles;
            }

            if (int.TryParse(Environment.GetEnvironmentVariable("MAX_LOG_SIZE_MB"), out var logSize))
            {
                config.MaxLogSizeMB = logSize;
            }

            if (int.TryParse(Environment.GetEnvironmentVariable("LOG_RETENTION_DAYS"), out var retentionDays))
            {
                config.LogRetentionDays = retentionDays;
            }

            config.FileProcessingEnabled = bool.TryParse(Environment.GetEnvironmentVariable("FILE_PROCESSING_ENABLED"), out var fileEnabled) && fileEnabled;
            config.DataSyncEnabled = bool.TryParse(Environment.GetEnvironmentVariable("DATA_SYNC_ENABLED"), out var syncEnabled) && syncEnabled;
            config.EnableDebugLogging = bool.TryParse(Environment.GetEnvironmentVariable("ENABLE_DEBUG_LOGGING"), out var debugEnabled) && debugEnabled;
            config.EnableEventLog = bool.TryParse(Environment.GetEnvironmentVariable("ENABLE_EVENT_LOG"), out var eventEnabled) && eventEnabled;
            config.ValidateDependencies = bool.TryParse(Environment.GetEnvironmentVariable("VALIDATE_DEPENDENCIES"), out var validateDeps) && validateDeps;

            return config;
        }

        /// <summary>
        /// 验证配置的有效性
        /// </summary>
        public ValidationResult Validate()
        {
            var result = new ValidationResult { IsValid = true, Errors = new System.Collections.Generic.List<string>() };

            if (string.IsNullOrEmpty(ServiceName))
            {
                result.Errors.Add("ServiceName cannot be empty");
                result.IsValid = false;
            }

            if (WorkIntervalMs < 1000)
            {
                result.Errors.Add("WorkIntervalMs must be at least 1000");
                result.IsValid = false;
            }

            if (MaxFilesPerCycle < 1 || MaxFilesPerCycle > 100)
            {
                result.Errors.Add("MaxFilesPerCycle must be between 1 and 100");
                result.IsValid = false;
            }

            if (MaxLogSizeMB < 1)
            {
                result.Errors.Add("MaxLogSizeMB must be at least 1");
                result.IsValid = false;
            }

            if (LogRetentionDays < 1)
            {
                result.Errors.Add("LogRetentionDays must be at least 1");
                result.IsValid = false;
            }

            if (ServicePort < 1 || ServicePort > 65535)
            {
                result.Errors.Add("ServicePort must be between 1 and 65535");
                result.IsValid = false;
            }

            if (HealthCheckPort < 1 || HealthCheckPort > 65535)
            {
                result.Errors.Add("HealthCheckPort must be between 1 and 65535");
                result.IsValid = false;
            }

            return result;
        }
    }

    public class ValidationResult
    {
        public bool IsValid { get; set; }
        public System.Collections.Generic.List<string> Errors { get; set; }
    }

    public class HealthStatus
    {
        public DateTime Timestamp { get; set; }
        public bool IsHealthy { get; set; }
        public string Status { get; set; }
        public System.Collections.Generic.Dictionary<string, object> Details { get; set; }
    }

    public class ServiceStatus
    {
        public DateTime LastUpdate { get; set; }
        public int CycleCount { get; set; }
        public bool IsResponding { get; set; }
    }
}
