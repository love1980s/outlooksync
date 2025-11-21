#!/usr/bin/env python3
"""
Outlook日历同步服务 - 主程序入口
提供Windows服务和控制台运行模式，支持进程管理和健康检查
"""
import os
import sys
import time
import signal
import platform
import argparse
from typing import Optional

# 添加当前目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from config import Config
    from logger import setup_logging, get_logger
    from signal_handler import create_signal_handler, wait_for_signal
    from service import OutlookCalendarSyncService, create_outlook_calendar_service
    from health_check import start_health_server, create_default_health_manager
    from windows_service import (
        WindowsService, run_windows_service, 
        WindowsServiceWrapper, create_windows_service_class
    )
    WINDOWS_SERVICE_AVAILABLE = True
except ImportError as e:
    WINDOWS_SERVICE_AVAILABLE = False
    print(f"Warning: Some dependencies not available: {e}")


class ServiceRunner:
    """服务运行器"""
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config.from_environment()
        self.logger = None
        self.service: Optional[OutlookCalendarSyncService] = None
        self.signal_handler = None
        self.is_running = False
    
    def setup_logging(self):
        """设置日志系统"""
        log_level = self.config.logging.level
        log_path = os.path.join(
            self.config.service.log_path, 
            f"{self.config.service.service_name.lower()}.log"
        )
        
        setup_logging(
            service_name=self.config.service.service_name,
            level=log_level,
            log_path=log_path,
            max_file_size=self.config.service.max_log_size_mb * 1024 * 1024,
            backup_count=10,
            console_output=True,
            structured_output=(self.config.logging.format == "json")
        )
        
        self.logger = get_logger("main")
    
    def run_console(self):
        """控制台模式运行"""
        try:
            self.setup_logging()
            self.logger.info("Starting in console mode")
            
            # 创建服务实例
            self.service = create_outlook_calendar_service(self.config)
            
            # 设置信号处理
            self.signal_handler = create_signal_handler(
                shutdown_timeout=self.config.service.shutdown_timeout
            )
            
            # 注册服务关闭处理器
            self.signal_handler.register_shutdown_handler(
                self._service_shutdown_handler
            )
            
            # 启动服务
            self.is_running = True
            self.service.start()
            
        except KeyboardInterrupt:
            self.logger.info("Received keyboard interrupt")
        except Exception as e:
            self.logger.error(f"Console mode error: {e}", exc_info=True)
            raise
        finally:
            self._cleanup()
    
    def run_service(self):
        """Windows服务模式运行"""
        try:
            self.setup_logging()
            self.logger.info("Starting in service mode")
            
            # 创建服务类
            service_class = self._create_windows_service_class()
            
            # 运行Windows服务
            if WINDOWS_SERVICE_AVAILABLE:
                run_windows_service(service_class, self.config)
            else:
                self.logger.warning("Windows service not available, running as console")
                self.run_console()
                
        except Exception as e:
            if self.logger:
                self.logger.error(f"Service mode error: {e}", exc_info=True)
            else:
                print(f"Service mode error: {e}")
            raise
    
    def _create_windows_service_class(self):
        """创建Windows服务类"""
        class MainWindowsService(WindowsService):
            _svc_name_ = self.config.service.service_name
            _svc_display_name_ = self.config.service.display_name
            _svc_description_ = self.config.service.description
            
            def __init__(self, args=None):
                super().__init__(args)
                self.main_service = None
            
            def _service_startup(self):
                """服务启动处理"""
                super()._service_startup()
                
                # 创建主服务实例
                self.main_service = create_outlook_calendar_service(self.config)
                self.main_service.is_initialized = True
            
            def _execute_work_cycle(self):
                """执行工作周期"""
                if self.main_service:
                    self.main_service._execute_work_cycle()
                else:
                    super()._execute_work_cycle()
            
            def _service_shutdown_handler(self, context):
                """服务关闭处理器"""
                super()._service_shutdown_handler(context)
                
                if self.main_service:
                    self.main_service._service_shutdown_handler(context)
        
        return MainWindowsService
    
    def _service_shutdown_handler(self, context):
        """服务关闭处理器"""
        if self.logger:
            self.logger.info(
                "Service shutdown requested",
                phase=context.phase.value
            )
        
        self.is_running = False
        
        if self.service:
            self.service.stop()
    
    def _cleanup(self):
        """清理资源"""
        try:
            if self.service:
                self.service.stop()
            self.is_running = False
            
            if self.logger:
                self.logger.info("Service cleanup completed")
                
        except Exception as e:
            if self.logger:
                self.logger.error(f"Cleanup error: {e}")
            else:
                print(f"Cleanup error: {e}")


class HealthCheckRunner:
    """健康检查运行器"""
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config.from_environment()
    
    def run_standalone_health_server(self):
        """运行独立的健康检查服务器"""
        print("Starting standalone health check server...")
        
        # 设置日志
        setup_logging(
            service_name="HealthCheckServer",
            level="INFO",
            console_output=True
        )
        
        # 启动健康检查服务器
        start_health_server(
            host="127.0.0.1",
            port=self.config.service.health_check_port
        )


class StatusChecker:
    """状态检查器"""
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config.from_environment()
    
    def check_status(self):
        """检查服务状态"""
        print("Checking service status...")
        
        try:
            # 创建临时服务实例以获取状态
            service = create_outlook_calendar_service(self.config)
            status = service.get_service_status()
            
            print("\nService Status:")
            print("=" * 50)
            
            for key, value in status.items():
                if isinstance(value, dict):
                    print(f"\n{key.upper()}:")
                    for sub_key, sub_value in value.items():
                        print(f"  {sub_key}: {sub_value}")
                else:
                    print(f"{key}: {value}")
            
            # 检查健康端点
            if self.config.service.enable_health_endpoints:
                self._check_health_endpoint()
            
        except Exception as e:
            print(f"Status check failed: {e}")
            return False
        
        return True
    
    def _check_health_endpoint(self):
        """检查健康端点"""
        try:
            import urllib.request
            import json
            
            health_url = f"http://127.0.0.1:{self.config.service.health_check_port}/health/"
            
            print(f"\nChecking health endpoint: {health_url}")
            
            with urllib.request.urlopen(health_url, timeout=5) as response:
                health_data = json.loads(response.read().decode('utf-8'))
                
                print(f"Health Status: {health_data.get('status', 'unknown')}")
                
                if 'checks' in health_data:
                    print("\nHealth Checks:")
                    for check_name, check_data in health_data['checks'].items():
                        status_icon = "✓" if check_data['status'] == 'healthy' else "✗"
                        print(f"  {status_icon} {check_name}: {check_data['status']}")
        
        except Exception as e:
            print(f"Health endpoint check failed: {e}")


def check_dependencies():
    """检查依赖"""
    required_modules = []
    optional_modules = []
    
    if platform.system() == "Windows":
        required_modules.extend([
            'win32serviceutil',
            'win32service',
            'win32event',
            'pywintypes'
        ])
    
    required_modules.extend([
        'psutil',
        'pydantic',
        'structlog'
    ])
    
    optional_modules.extend([
        'aiohttp',
        'icalendar'
    ])
    
    missing_required = []
    missing_optional = []
    
    for module in required_modules:
        try:
            __import__(module)
        except ImportError:
            missing_required.append(module)
    
    for module in optional_modules:
        try:
            __import__(module)
        except ImportError:
            missing_optional.append(module)
    
    if missing_required:
        print("ERROR: Missing required dependencies:")
        for module in missing_required:
            print(f"  - {module}")
        print("\nInstall with: pip install " + " ".join(missing_required))
        return False
    
    if missing_optional:
        print("WARNING: Missing optional dependencies:")
        for module in missing_optional:
            print(f"  - {module}")
        print("Install with: pip install " + " ".join(missing_optional))
    
    return True


def create_default_config():
    """创建默认配置文件"""
    config = Config.from_environment()
    
    # 确保目录存在
    config_dir = os.path.join(os.path.expanduser("~"), ".outlook-calendar-sync")
    os.makedirs(config_dir, exist_ok=True)
    
    config_path = os.path.join(config_dir, "config.json")
    config.save_to_file(config_path)
    
    print(f"Default configuration created: {config_path}")
    return config_path


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description="Outlook Calendar Sync Service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py                          # Run in console mode
  python main.py --service                # Run as Windows service
  python main.py --status                 # Check service status
  python main.py --health-server          # Run health check server only
  python main.py --create-config          # Create default configuration
  python main.py --config config.json     # Use custom configuration
        """
    )
    
    parser.add_argument(
        '--config', 
        help='Configuration file path'
    )
    
    parser.add_argument(
        '--service',
        action='store_true',
        help='Run as Windows service (Windows only)'
    )
    
    parser.add_argument(
        '--console',
        action='store_true',
        help='Run in console mode'
    )
    
    parser.add_argument(
        '--status',
        action='store_true',
        help='Check service status and exit'
    )
    
    parser.add_argument(
        '--health-server',
        action='store_true',
        help='Run standalone health check server'
    )
    
    parser.add_argument(
        '--create-config',
        action='store_true',
        help='Create default configuration file and exit'
    )
    
    parser.add_argument(
        '--install-service',
        action='store_true',
        help='Install Windows service (Windows only)'
    )
    
    parser.add_argument(
        '--uninstall-service',
        action='store_true',
        help='Uninstall Windows service (Windows only)'
    )
    
    parser.add_argument(
        '--debug',
        action='store_true',
        help='Enable debug logging'
    )
    
    parser.add_argument(
        '--version',
        action='version',
        version='Outlook Calendar Sync Service 1.0.0'
    )
    
    args = parser.parse_args()
    
    # 检查依赖
    if not check_dependencies():
        return 1
    
    # 加载配置
    config = None
    if args.config and os.path.exists(args.config):
        try:
            config = Config.from_file(args.config)
            print(f"Configuration loaded from: {args.config}")
        except Exception as e:
            print(f"Failed to load configuration: {e}")
            return 1
    else:
        config = Config.from_environment()
    
    # 设置调试模式
    if args.debug:
        config.logging.level = "DEBUG"
        config.service.enable_debug_logging = True
    
    try:
        # 创建配置
        if args.create_config:
            create_default_config()
            return 0
        
        # 安装服务
        if args.install_service:
            if platform.system() != "Windows":
                print("ERROR: Service installation is only available on Windows")
                return 1
            
            try:
                from install_service import ServiceInstaller
                installer = ServiceInstaller()
                success = installer.install()
                return 0 if success else 1
            except Exception as e:
                print(f"Service installation failed: {e}")
                return 1
        
        # 卸载服务
        if args.uninstall_service:
            if platform.system() != "Windows":
                print("ERROR: Service uninstallation is only available on Windows")
                return 1
            
            try:
                from install_service import ServiceInstaller
                installer = ServiceInstaller()
                success = installer.uninstall()
                return 0 if success else 1
            except Exception as e:
                print(f"Service uninstallation failed: {e}")
                return 1
        
        # 检查状态
        if args.status:
            checker = StatusChecker(config)
            success = checker.check_status()
            return 0 if success else 1
        
        # 运行健康检查服务器
        if args.health_server:
            runner = HealthCheckRunner(config)
            runner.run_standalone_health_server()
            return 0
        
        # 运行模式选择
        if args.service:
            # Windows服务模式
            runner = ServiceRunner(config)
            runner.run_service()
        elif args.console or not WINDOWS_SERVICE_AVAILABLE:
            # 控制台模式
            runner = ServiceRunner(config)
            runner.run_console()
        else:
            # 默认模式：Windows服务（如果在Windows上）或控制台模式
            if platform.system() == "Windows":
                runner = ServiceRunner(config)
                runner.run_service()
            else:
                runner = ServiceRunner(config)
                runner.run_console()
        
        return 0
        
    except KeyboardInterrupt:
        print("\nOperation cancelled by user")
        return 0
    except Exception as e:
        print(f"Application error: {e}")
        if args.debug:
            import traceback
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    # 设置异常处理
    try:
        exit_code = main()
        sys.exit(exit_code)
    except Exception as e:
        print(f"Fatal error: {e}")
        if "--debug" in sys.argv:
            import traceback
            traceback.print_exc()
        sys.exit(1)