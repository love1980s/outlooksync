using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Diagnostics.HealthChecks;

namespace WindowsServiceTemplate
{
    /// <summary>
    /// 健康检查服务，提供HTTP健康端点和内部健康状态监控
    /// </summary>
    public class HealthCheckService : BackgroundService
    {
        private readonly ILogger<HealthCheckService> _logger;
        private readonly ServiceConfiguration _config;
        private HttpListener _httpListener;
        private readonly HealthStatusProvider _healthStatusProvider;

        public HealthCheckService(ILogger<HealthCheckService> logger, ServiceConfiguration config)
        {
            _logger = logger;
            _config = config;
            _healthStatusProvider = new HealthStatusProvider();
        }

        protected override async Task ExecuteAsync(CancellationToken stoppingToken)
        {
            if (!_config.EnableHealthEndpoints)
            {
                _logger.LogInformation("Health endpoints disabled, health check service will not start");
                return;
            }

            try
            {
                await StartHealthHttpServer(stoppingToken);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error in health check service");
                throw;
            }
        }

        private async Task StartHealthHttpServer(CancellationToken stoppingToken)
        {
            _httpListener = new HttpListener();
            var healthUrl = $"http://localhost:{_config.HealthCheckPort}/health/";
            _httpListener.Prefixes.Add(healthUrl);
            
            try
            {
                _httpListener.Start();
                _logger.LogInformation($"Health check HTTP server started on {healthUrl}");
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, $"Failed to start health check HTTP server on port {_config.HealthCheckPort}");
                return;
            }

            var buffer = new byte[4096];

            while (!stoppingToken.IsCancellationRequested && _httpListener.IsListening)
            {
                try
                {
                    var context = await _httpListener.GetContextAsync();
                    var request = context.Request;
                    var response = context.Response;

                    _logger.LogDebug($"Health check request received: {request.Url}");

                    // 处理请求
                    await HandleHealthCheckRequest(request, response, buffer, stoppingToken);
                }
                catch (OperationCanceledException)
                {
                    // 正常取消
                    break;
                }
                catch (Exception ex)
                {
                    _logger.LogError(ex, "Error handling health check request");
                }
            }
        }

        private async Task HandleHealthCheckRequest(HttpListenerRequest request, HttpListenerResponse response, byte[] buffer, CancellationToken cancellationToken)
        {
            try
            {
                // 只处理GET请求
                if (request.HttpMethod != "GET")
                {
                    await WriteErrorResponse(response, HttpStatusCode.MethodNotAllowed, "Only GET method is allowed");
                    return;
                }

                var path = request.Url.AbsolutePath.ToLower();

                // 处理不同健康检查端点
                switch (path)
                {
                    case "/health/":
                    case "/health":
                        await HandleHealthEndpoint(response, buffer, cancellationToken);
                        break;
                    case "/health/status":
                        await HandleStatusEndpoint(response, buffer, cancellationToken);
                        break;
                    case "/health/config":
                        await HandleConfigEndpoint(response, buffer, cancellationToken);
                        break;
                    case "/health/metrics":
                        await HandleMetricsEndpoint(response, buffer, cancellationToken);
                        break;
                    default:
                        await WriteErrorResponse(response, HttpStatusCode.NotFound, "Endpoint not found");
                        break;
                }
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error handling health check request");
                await WriteErrorResponse(response, HttpStatusCode.InternalServerError, "Internal server error");
            }
        }

        private async Task HandleHealthEndpoint(HttpListenerResponse response, byte[] buffer, CancellationToken cancellationToken)
        {
            try
            {
                var healthStatus = await GetCurrentHealthStatus(cancellationToken);
                var isHealthy = healthStatus.IsHealthy && healthStatus.Status == "Running";
                
                response.StatusCode = isHealthy ? (int)HttpStatusCode.OK : (int)HttpStatusCode.ServiceUnavailable;
                response.ContentType = "application/json";

                var responseData = System.Text.Json.JsonSerializer.Serialize(new
                {
                    status = healthStatus.Status,
                    isHealthy = isHealthy,
                    timestamp = healthStatus.Timestamp,
                    details = healthStatus.Details,
                    uptime = (DateTime.Now - healthStatus.ServiceStartTime).ToString(@"hh\:mm\:ss")
                });

                var responseBytes = System.Text.Encoding.UTF8.GetBytes(responseData);
                await response.OutputStream.WriteAsync(responseBytes, 0, responseBytes.Length, cancellationToken);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error getting health status");
                await WriteErrorResponse(response, HttpStatusCode.InternalServerError, "Health check failed");
            }
        }

        private async Task HandleStatusEndpoint(HttpListenerResponse response, byte[] buffer, CancellationToken cancellationToken)
        {
            try
            {
                var serviceStatus = ServiceStatusProvider.GetStatus();
                response.ContentType = "application/json";

                var responseData = System.Text.Json.JsonSerializer.Serialize(new
                {
                    serviceName = _config.ServiceName,
                    version = "1.0.0",
                    status = serviceStatus?.IsResponding == true ? "Running" : "Not Responding",
                    lastUpdate = serviceStatus?.LastUpdate,
                    cycleCount = serviceStatus?.CycleCount ?? 0,
                    timestamp = DateTime.UtcNow
                });

                var responseBytes = System.Text.Encoding.UTF8.GetBytes(responseData);
                await response.OutputStream.WriteAsync(responseBytes, 0, responseBytes.Length, cancellationToken);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error getting service status");
                await WriteErrorResponse(response, HttpStatusCode.InternalServerError, "Status check failed");
            }
        }

        private async Task HandleConfigEndpoint(HttpListenerResponse response, byte[] buffer, CancellationToken cancellationToken)
        {
            try
            {
                // 只返回安全的配置信息
                var safeConfig = new
                {
                    serviceName = _config.ServiceName,
                    serviceDisplayName = _config.ServiceDisplayName,
                    workIntervalMs = _config.WorkIntervalMs,
                    fileProcessingEnabled = _config.FileProcessingEnabled,
                    dataSyncEnabled = _config.DataSyncEnabled,
                    enableDebugLogging = _config.EnableDebugLogging,
                    enableEventLog = _config.EnableEventLog,
                    healthCheckPort = _config.HealthCheckPort,
                    validateDependencies = _config.ValidateDependencies
                };

                response.ContentType = "application/json";

                var responseData = System.Text.Json.JsonSerializer.Serialize(safeConfig);
                var responseBytes = System.Text.Encoding.UTF8.GetBytes(responseData);
                await response.OutputStream.WriteAsync(responseBytes, 0, responseBytes.Length, cancellationToken);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error getting config");
                await WriteErrorResponse(response, HttpStatusCode.InternalServerError, "Config check failed");
            }
        }

        private async Task HandleMetricsEndpoint(HttpListenerResponse response, byte[] buffer, CancellationToken cancellationToken)
        {
            try
            {
                var process = System.Diagnostics.Process.GetCurrentProcess();
                var memoryMB = process.WorkingSet64 / 1024 / 1024;
                var cpuTime = process.TotalProcessorTime.TotalMilliseconds;

                var metrics = new
                {
                    timestamp = DateTime.UtcNow,
                    uptime = (DateTime.Now - process.StartTime).ToString(@"hh\:mm\:ss"),
                    memoryUsageMB = memoryMB,
                    threadCount = process.Threads.Count,
                    handleCount = process.HandleCount,
                    cpuTimeMs = cpuTime,
                    workingSet = process.WorkingSet64,
                    pagedMemory = process.PagedMemorySize64,
                    nonPagedSystemMemorySize64 = process.NonPagedSystemMemorySize64,
                    peakWorkingSet = process.PeakWorkingSet64
                };

                response.ContentType = "application/json";

                var responseData = System.Text.Json.JsonSerializer.Serialize(metrics);
                var responseBytes = System.Text.Encoding.UTF8.GetBytes(responseData);
                await response.OutputStream.WriteAsync(responseBytes, 0, responseBytes.Length, cancellationToken);
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error getting metrics");
                await WriteErrorResponse(response, HttpStatusCode.InternalServerError, "Metrics check failed");
            }
        }

        private async Task WriteErrorResponse(HttpListenerResponse response, HttpStatusCode statusCode, string message)
        {
            response.StatusCode = (int)statusCode;
            response.ContentType = "application/json";

            var errorResponse = new { error = message, timestamp = DateTime.UtcNow };
            var responseBytes = System.Text.Encoding.UTF8.GetBytes(System.Text.Json.JsonSerializer.Serialize(errorResponse));
            await response.OutputStream.WriteAsync(responseBytes, 0, responseBytes.Length);
        }

        private async Task<HealthStatus> GetCurrentHealthStatus(CancellationToken cancellationToken)
        {
            // 这里可以集成实际的健康检查逻辑
            await Task.Delay(10, cancellationToken); // 模拟健康检查

            var healthStatus = new HealthStatus
            {
                Timestamp = DateTime.UtcNow,
                IsHealthy = true,
                Status = "Running",
                Details = new System.Collections.Generic.Dictionary<string, object>(),
                ServiceStartTime = ServiceStatusProvider.GetStatus()?.ServiceStartTime ?? DateTime.Now
            };

            try
            {
                // 检查磁盘空间
                var driveInfo = new DriveInfo(Path.GetPathRoot(Environment.SystemDirectory));
                var freeSpacePercentage = (double)driveInfo.AvailableFreeSpace / driveInfo.TotalSize * 100;
                healthStatus.Details["freeSpacePercentage"] = freeSpacePercentage;

                if (freeSpacePercentage < _config.MinDiskSpacePercentage)
                {
                    healthStatus.IsHealthy = false;
                    healthStatus.Status = "DiskSpaceLow";
                }

                // 检查内存使用
                var process = System.Diagnostics.Process.GetCurrentProcess();
                var memoryMB = process.WorkingSet64 / 1024 / 1024;
                healthStatus.Details["memoryUsageMB"] = memoryMB;

                if (memoryMB > _config.MaxMemoryUsageMB)
                {
                    healthStatus.IsHealthy = false;
                    healthStatus.Status = "HighMemoryUsage";
                }

                // 检查日志目录
                if (!string.IsNullOrEmpty(_config.LogPath) && !Directory.Exists(_config.LogPath))
                {
                    healthStatus.IsHealthy = false;
                    healthStatus.Status = "LogDirectoryMissing";
                }

                // 检查文件处理配置
                if (_config.FileProcessingEnabled)
                {
                    if (string.IsNullOrEmpty(_config.InputPath) || !Directory.Exists(_config.InputPath))
                    {
                        healthStatus.IsHealthy = false;
                        healthStatus.Status = "InputPathMissing";
                    }
                    
                    if (string.IsNullOrEmpty(_config.OutputPath) || !Directory.Exists(_config.OutputPath))
                    {
                        healthStatus.IsHealthy = false;
                        healthStatus.Status = "OutputPathMissing";
                    }
                }

                // 检查端口可用性
                if (IsPortInUse(_config.HealthCheckPort))
                {
                    healthStatus.IsHealthy = false;
                    healthStatus.Status = "HealthPortInUse";
                }
            }
            catch (Exception ex)
            {
                healthStatus.IsHealthy = false;
                healthStatus.Status = "HealthCheckError";
                healthStatus.Details["error"] = ex.Message;
            }

            return healthStatus;
        }

        private bool IsPortInUse(int port)
        {
            try
            {
                var listener = new System.Net.Sockets.TcpListener(IPAddress.Loopback, port);
                listener.Start();
                listener.Stop();
                return false;
            }
            catch
            {
                return true;
            }
        }

        public override void Dispose()
        {
            _httpListener?.Stop();
            _httpListener?.Close();
            base.Dispose();
        }
    }

    /// <summary>
    /// 健康状态提供器
    /// </summary>
    public class HealthStatusProvider
    {
        private HealthStatus _currentHealthStatus = new HealthStatus
        {
            Timestamp = DateTime.UtcNow,
            IsHealthy = true,
            Status = "Unknown",
            Details = new System.Collections.Generic.Dictionary<string, object>()
        };

        private readonly ReaderWriterLockSlim _lock = new ReaderWriterLockSlim();

        public void UpdateHealthStatus(HealthStatus status)
        {
            _lock.EnterWriteLock();
            try
            {
                _currentHealthStatus = status;
            }
            finally
            {
                _lock.ExitWriteLock();
            }
        }

        public HealthStatus GetHealthStatus()
        {
            _lock.EnterReadLock();
            try
            {
                return _currentHealthStatus;
            }
            finally
            {
                _lock.ExitReadLock();
            }
        }
    }

    /// <summary>
    /// 服务状态提供器
    /// </summary>
    public class ServiceStatusProvider
    {
        private static ServiceStatus _currentStatus = new ServiceStatus
        {
            LastUpdate = DateTime.Now,
            CycleCount = 0,
            IsResponding = true,
            ServiceStartTime = DateTime.Now
        };

        private static readonly object _lock = new object();

        public static void SetStatus(ServiceStatus status)
        {
            lock (_lock)
            {
                _currentStatus = status;
            }
        }

        public static ServiceStatus GetStatus()
        {
            lock (_lock)
            {
                return _currentStatus;
            }
        }

        public static void IncrementCycle()
        {
            lock (_lock)
            {
                _currentStatus.CycleCount++;
                _currentStatus.LastUpdate = DateTime.Now;
            }
        }
    }
}
