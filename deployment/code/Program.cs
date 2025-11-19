using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.ServiceProcess;
using System.Threading.Tasks;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using WindowsServiceTemplate;

namespace WindowsServiceTemplate
{
    /// <summary>
    /// Windows服务主程序入口
    /// </summary>
    class Program
    {
        private static ServiceConfiguration _serviceConfig;

        static async Task Main(string[] args)
        {
            // 加载配置
            _serviceConfig = LoadServiceConfiguration(args);

            // 设置服务名称
            ServiceBase[] ServicesToRun = new ServiceBase[]
            {
                new WindowsServiceHost(_serviceConfig)
            };

            // 如果直接运行参数，尝试作为控制台应用运行
            if (args.Length > 0 && (args[0].ToLower() == "--console" || args[0].ToLower() == "console"))
            {
                Console.WriteLine("Starting Windows Service in console mode...");
                await RunAsConsoleApplication(_serviceConfig);
                return;
            }

            // 检查是否需要安装服务
            if (args.Length > 0)
            {
                switch (args[0].ToLower())
                {
                    case "--install":
                    case "install":
                        InstallService(_serviceConfig);
                        return;
                    case "--uninstall":
                    case "uninstall":
                        UninstallService(_serviceConfig.ServiceName);
                        return;
                    case "--status":
                    case "status":
                        CheckServiceStatus(_serviceConfig.ServiceName);
                        return;
                    default:
                        break;
                }
            }

            // 作为Windows服务运行
            ServiceBase.Run(ServicesToRun);
        }

        private static ServiceConfiguration LoadServiceConfiguration(string[] args)
        {
            // 优先从配置文件加载
            var config = ServiceConfiguration.LoadFromFile();

            // 从环境变量加载（覆盖配置文件）
            config = ServiceConfiguration.LoadFromEnvironment(config);

            // 从命令行参数加载（最高优先级）
            foreach (var arg in args)
            {
                if (arg.StartsWith("--config="))
                {
                    var configPath = arg.Substring("--config=".Length);
                    if (File.Exists(configPath))
                    {
                        config = ServiceConfiguration.LoadFromFile(configPath);
                    }
                    break;
                }
            }

            // 验证配置
            var validationResult = config.Validate();
            if (!validationResult.IsValid)
            {
                Console.WriteLine("Configuration validation failed:");
                foreach (var error in validationResult.Errors)
                {
                    Console.WriteLine($"  - {error}");
                }
                throw new InvalidOperationException("Invalid service configuration");
            }

            return config;
        }

        private static async Task RunAsConsoleApplication(ServiceConfiguration config)
        {
            Console.WriteLine($"Starting {config.ServiceDisplayName}");
            Console.WriteLine($"Version: {GetAssemblyVersion()}");
            Console.WriteLine($"Log Path: {config.LogPath}");
            Console.WriteLine("Press Ctrl+C to stop...");
            Console.WriteLine();

            // 创建宿主
            var host = Host.CreateDefaultBuilder()
                .ConfigureServices((hostContext, services) =>
                {
                    // 注册主服务
                    services.AddSingleton(config);
                    services.AddHostedService<ServiceMain>();
                })
                .ConfigureLogging(logging =>
                {
                    logging.ClearProviders();
                    logging.AddConsole();
                    logging.AddDebug();
                    logging.SetMinimumLevel(config.EnableDebugLogging ? LogLevel.Debug : LogLevel.Information);
                })
                .UseWindowsService()
                .Build();

            try
            {
                await host.RunAsync();
            }
            catch (Exception ex)
            {
                Console.WriteLine($"Service error: {ex.Message}");
                Console.WriteLine($"Stack trace: {ex.StackTrace}");
            }

            Console.WriteLine("Service stopped.");
        }

        private static string GetAssemblyVersion()
        {
            var assembly = Assembly.GetExecutingAssembly();
            var version = assembly.GetName().Version;
            return version?.ToString() ?? "Unknown";
        }

        private static void InstallService(ServiceConfiguration config)
        {
            try
            {
                Console.WriteLine("Installing Windows Service...");

                // 获取当前可执行文件路径
                var serviceExePath = Process.GetCurrentProcess().MainModule?.FileName;
                if (string.IsNullOrEmpty(serviceExePath))
                {
                    throw new InvalidOperationException("Unable to determine service executable path");
                }

                Console.WriteLine($"Service executable: {serviceExePath}");
                Console.WriteLine($"Service name: {config.ServiceName}");
                Console.WriteLine($"Display name: {config.ServiceDisplayName}");

                // 使用sc命令安装服务
                var installArgs = $"create \"{config.ServiceName}\" binPath= \"\\\"{serviceExePath}\\\"\" DisplayName= \"{config.ServiceDisplayName}\" start= auto";

                if (!string.IsNullOrEmpty(config.ServiceDescription))
                {
                    installArgs += $" Description= \"{config.ServiceDescription}\"";
                }

                RunCommand("sc", installArgs);

                // 设置服务描述
                if (!string.IsNullOrEmpty(config.ServiceDescription))
                {
                    RunCommand("sc", $"description \"{config.ServiceName}\" \"{config.ServiceDescription}\"");
                }

                // 设置失败恢复动作
                RunCommand("sc", $"failure \"{config.ServiceName}\" reset= 86400 actions= restart/60000/restart/60000");

                // 创建默认配置文件
                config.SaveToFile();

                Console.WriteLine($"Service '{config.ServiceName}' installed successfully.");
                Console.WriteLine($"You can start it with: net start \"{config.ServiceName}\"");
            }
            catch (Exception ex)
            {
                Console.WriteLine($"Failed to install service: {ex.Message}");
                Environment.Exit(1);
            }
        }

        private static void UninstallService(string serviceName)
        {
            try
            {
                Console.WriteLine($"Uninstalling Windows Service: {serviceName}");

                // 停止服务
                RunCommand("sc", $"stop \"{serviceName}\"", waitForExit: false);

                // 等待服务停止
                System.Threading.Thread.Sleep(2000);

                // 删除服务
                RunCommand("sc", $"delete \"{serviceName}\"");

                Console.WriteLine($"Service '{serviceName}' uninstalled successfully.");
            }
            catch (Exception ex)
            {
                Console.WriteLine($"Failed to uninstall service: {ex.Message}");
                Environment.Exit(1);
            }
        }

        private static void CheckServiceStatus(string serviceName)
        {
            try
            {
                var serviceController = new ServiceController(serviceName);
                
                Console.WriteLine($"Service: {serviceController.ServiceName}");
                Console.WriteLine($"Display Name: {serviceController.DisplayName}");
                Console.WriteLine($"Status: {serviceController.Status}");
                Console.WriteLine($"Start Type: {GetServiceStartType(serviceName)}");
                Console.WriteLine($"Dependent Services: {serviceController.DependentServices.Length}");
                Console.WriteLine($"Services Depends On: {serviceController.ServicesDependedOn.Length}");
            }
            catch (Exception ex)
            {
                Console.WriteLine($"Failed to check service status: {ex.Message}");
            }
        }

        private static string GetServiceStartType(string serviceName)
        {
            try
            {
                var process = new Process();
                var startInfo = new ProcessStartInfo
                {
                    FileName = "sc",
                    Arguments = $"qc \"{serviceName}\"",
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    CreateNoWindow = true
                };

                process.StartInfo = startInfo;
                process.Start();
                var output = process.StandardOutput.ReadToEnd();
                process.WaitForExit();

                // 解析启动类型
                var lines = output.Split('\n');
                foreach (var line in lines)
                {
                    if (line.Trim().StartsWith("START_TYPE"))
                    {
                        var parts = line.Split(':', StringSplitOptions.RemoveEmptyEntries);
                        if (parts.Length > 1)
                        {
                            var startType = parts[1].Trim();
                            return startType switch
                            {
                                "2" => "Auto",
                                "3" => "Manual",
                                "4" => "Disabled",
                                _ => $"Unknown ({startType})"
                            };
                        }
                    }
                }
            }
            catch
            {
                // 忽略错误
            }

            return "Unknown";
        }

        private static void RunCommand(string command, string arguments, bool waitForExit = true)
        {
            var process = new Process();
            var startInfo = new ProcessStartInfo
            {
                FileName = command,
                Arguments = arguments,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true
            };

            process.StartInfo = startInfo;
            
            Console.WriteLine($"Running: {command} {arguments}");
            
            process.Start();

            if (waitForExit)
            {
                var output = process.StandardOutput.ReadToEnd();
                var error = process.StandardError.ReadToEnd();
                process.WaitForExit();

                if (!string.IsNullOrEmpty(output))
                {
                    Console.WriteLine($"Output: {output}");
                }

                if (!string.IsNullOrEmpty(error))
                {
                    Console.WriteLine($"Error: {error}");
                }

                if (process.ExitCode != 0)
                {
                    throw new InvalidOperationException($"Command failed with exit code {process.ExitCode}");
                }
            }
        }
    }

    /// <summary>
    /// Windows服务宿主类，包装BackgroundService
    /// </summary>
    public class WindowsServiceHost : ServiceBase
    {
        private readonly ServiceConfiguration _config;
        private IHost _host;
        private readonly ILogger<WindowsServiceHost> _logger;

        public WindowsServiceHost(ServiceConfiguration config)
        {
            _config = config;
            _logger = CreateLogger();

            // 设置服务属性
            ServiceName = _config.ServiceName;
            CanStop = true;
            CanPauseAndContinue = false;
            AutoLog = _config.EnableEventLog;
        }

        protected override void OnStart(string[] args)
        {
            _logger.LogInformation("Windows Service starting...");

            try
            {
                // 创建宿主
                _host = Host.CreateDefaultBuilder(args)
                    .ConfigureServices((hostContext, services) =>
                    {
                        // 注册配置
                        services.AddSingleton(_config);
                        
                        // 注册主服务
                        services.AddHostedService<ServiceMain>();
                        
                        // 注册健康检查服务
                        services.AddHostedService<HealthCheckService>();
                    })
                    .ConfigureLogging(logging =>
                    {
                        logging.ClearProviders();
                        logging.AddConsole();
                        logging.AddDebug();
                        logging.AddEventLog(new Microsoft.Extensions.Logging.EventLog.EventLogSettings
                        {
                            SourceName = _config.ServiceName,
                            LogName = "Application"
                        });
                        logging.SetMinimumLevel(_config.EnableDebugLogging ? LogLevel.Debug : LogLevel.Information);
                    })
                    .UseWindowsService()
                    .Build();

                // 启动宿主
                _host.Start();

                _logger.LogInformation("Windows Service started successfully");
            }
            catch (Exception ex)
            {
                _logger.LogCritical(ex, "Failed to start Windows Service");
                throw;
            }
        }

        protected override void OnStop()
        {
            _logger.LogInformation("Windows Service stopping...");

            try
            {
                _host?.StopAsync().Wait(TimeSpan.FromSeconds(30));
                _host?.Dispose();
                _logger.LogInformation("Windows Service stopped successfully");
            }
            catch (Exception ex)
            {
                _logger.LogError(ex, "Error while stopping Windows Service");
            }
        }

        private ILogger<WindowsServiceHost> CreateLogger()
        {
            var loggerFactory = LoggerFactory.Create(builder =>
            {
                builder.AddConsole();
                builder.AddDebug();
                builder.AddEventLog(new Microsoft.Extensions.Logging.EventLog.EventLogSettings
                {
                    SourceName = _config.ServiceName,
                    LogName = "Application"
                });
            });

            return loggerFactory.CreateLogger<WindowsServiceHost>();
        }
    }
}
