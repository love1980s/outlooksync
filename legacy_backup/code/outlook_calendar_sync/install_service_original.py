#!/usr/bin/env python3
"""
Windows服务安装脚本
用于安装、配置和卸载Outlook日历同步Windows服务
"""
import os
import sys
import json
import time
import subprocess
import platform
import argparse
from pathlib import Path
from typing import Optional, Dict, Any, List

# 添加当前目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    from config import Config
    from logger import setup_logging
    from windows_service import WindowsService, WindowsServiceInstaller, WindowsServiceWrapper
    from service import OutlookCalendarSyncService
    WINDOWS_SERVICE_AVAILABLE = True
except ImportError as e:
    WINDOWS_SERVICE_AVAILABLE = False
    print(f"Warning: Windows service dependencies not available: {e}")


class ServiceInstaller:
    """服务安装程序"""
    
    def __init__(self, service_name: str = "OutlookCalendarSync"):
        self.service_name = service_name
        self.display_name = "Outlook Calendar Sync Service"
        self.description = "Windows service for Outlook calendar synchronization and data sync"
        
        # 设置路径
        if platform.system() == "Windows":
            self.program_data = os.environ.get('PROGRAMDATA', 'C:\\ProgramData')
            self.app_data = os.environ.get('APPDATA', os.path.expanduser('~\\AppData\\Roaming'))
        else:
            self.program_data = "/var/lib"
            self.app_data = os.path.expanduser('~/.config')
        
        self.service_root = os.path.join(self.program_data, "OutlookCalendarSync")
        self.config_dir = os.path.join(self.service_root, "config")
        self.log_dir = os.path.join(self.service_root, "logs")
        self.data_dir = os.path.join(self.service_root, "data")
        
        # 设置日志
        setup_logging("ServiceInstaller", log_path=os.path.join(self.log_dir, "installer.log"))
        self.logger = self._get_logger()
    
    def _get_logger(self):
        """获取日志器"""
        try:
            from logger import get_logger
            return get_logger("service_installer")
        except:
            return self.logger
    
    def install(self, 
                auto_start: bool = True,
                delayed_start: bool = True,
                account: str = "NT AUTHORITY\\LOCAL SERVICE",
                python_path: Optional[str] = None,
                config_file: Optional[str] = None,
                install_dependencies: bool = True) -> bool:
        """
        安装Windows服务
        
        Args:
            auto_start: 是否自动启动
            delayed_start: 是否延迟启动
            account: 服务运行账户
            python_path: Python可执行文件路径
            config_file: 配置文件路径
            install_dependencies: 是否安装依赖
            
        Returns:
            安装是否成功
        """
        try:
            self.logger.info("Starting Windows service installation")
            
            # 检查平台
            if platform.system() != "Windows":
                self.logger.error("Windows service installation is only available on Windows")
                return False
            
            # 检查管理员权限
            if not self._check_admin_rights():
                self.logger.error("Administrator privileges required for service installation")
                return False
            
            # 安装依赖
            if install_dependencies:
                if not self._install_dependencies():
                    self.logger.error("Failed to install dependencies")
                    return False
            
            # 创建服务目录
            self._create_service_directories()
            
            # 创建配置文件
            config_path = self._create_configuration(config_file)
            
            # 创建服务脚本
            script_path = self._create_service_script(python_path, config_path)
            
            # 创建Windows服务
            if not self._create_windows_service(script_path, python_path, auto_start, delayed_start, account):
                return False
            
            # 配置服务权限
            self._configure_service_permissions(account)
            
            # 启动服务
            if auto_start:
                self._start_service()
            
            # 验证安装
            if not self._verify_installation():
                return False
            
            self.logger.info("Windows service installation completed successfully")
            self._print_installation_summary()
            
            return True
            
        except Exception as e:
            self.logger.error(f"Service installation failed: {e}", exc_info=True)
            return False
    
    def uninstall(self, stop_service: bool = True) -> bool:
        """
        卸载Windows服务
        
        Args:
            stop_service: 是否先停止服务
            
        Returns:
            卸载是否成功
        """
        try:
            self.logger.info("Starting Windows service uninstallation")
            
            # 检查平台
            if platform.system() != "Windows":
                self.logger.error("Windows service uninstallation is only available on Windows")
                return False
            
            # 检查管理员权限
            if not self._check_admin_rights():
                self.logger.error("Administrator privileges required for service uninstallation")
                return False
            
            # 停止服务
            if stop_service:
                self._stop_service()
            
            # 移除Windows服务
            self._remove_windows_service()
            
            # 清理服务文件（可选）
            response = input("Do you want to remove service data directories? (y/N): ")
            if response.lower() in ['y', 'yes']:
                self._cleanup_service_files()
            
            self.logger.info("Windows service uninstallation completed")
            return True
            
        except Exception as e:
            self.logger.error(f"Service uninstallation failed: {e}", exc_info=True)
            return False
    
    def start(self) -> bool:
        """启动服务"""
        try:
            self.logger.info("Starting Windows service")
            
            if platform.system() != "Windows":
                self.logger.error("Service start is only available on Windows")
                return False
            
            return self._start_service()
            
        except Exception as e:
            self.logger.error(f"Service start failed: {e}")
            return False
    
    def stop(self) -> bool:
        """停止服务"""
        try:
            self.logger.info("Stopping Windows service")
            
            if platform.system() != "Windows":
                self.logger.error("Service stop is only available on Windows")
                return False
            
            return self._stop_service()
            
        except Exception as e:
            self.logger.error(f"Service stop failed: {e}")
            return False
    
    def status(self) -> Optional[Dict[str, Any]]:
        """获取服务状态"""
        try:
            if platform.system() != "Windows":
                self.logger.error("Service status is only available on Windows")
                return None
            
            import win32service
            
            # 打开服务管理器
            scm = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_ENUMERATE_SERVICE)
            
            try:
                # 打开服务
                service = win32service.OpenService(
                    scm, 
                    self.service_name, 
                    win32service.SERVICE_QUERY_STATUS
                )
                
                try:
                    # 获取状态
                    status = win32service.QueryServiceStatus(service)
                    
                    # 解析状态
                    status_map = {
                        win32service.SERVICE_CONTINUE_PENDING: "continue_pending",
                        win32service.SERVICE_PAUSE_PENDING: "pause_pending",
                        win32service.SERVICE_PAUSED: "paused",
                        win32service.SERVICE_RUNNING: "running",
                        win32service.SERVICE_START_PENDING: "start_pending",
                        win32service.SERVICE_STOP_PENDING: "stop_pending",
                        win32service.SERVICE_STOPPED: "stopped"
                    }
                    
                    return {
                        "service_name": self.service_name,
                        "status": status_map.get(status[1], "unknown"),
                        "win32_exit_code": status[1],
                        "service_specific_exit_code": status[2],
                        "check_point": status[3],
                        "wait_hint": status[4]
                    }
                    
                finally:
                    service.Close()
            finally:
                scm.Close()
                
        except Exception as e:
            self.logger.error(f"Failed to get service status: {e}")
            return None
    
    def configure(self, config_file: str) -> bool:
        """配置服务"""
        try:
            self.logger.info(f"Configuring service with {config_file}")
            
            # 验证配置文件
            if not os.path.exists(config_file):
                self.logger.error(f"Configuration file not found: {config_file}")
                return False
            
            # 创建配置目录
            os.makedirs(self.config_dir, exist_ok=True)
            
            # 复制配置文件
            import shutil
            config_dest = os.path.join(self.config_dir, "service_config.json")
            shutil.copy2(config_file, config_dest)
            
            self.logger.info("Service configuration updated")
            return True
            
        except Exception as e:
            self.logger.error(f"Service configuration failed: {e}")
            return False
    
    def logs(self, tail: int = 100) -> bool:
        """查看服务日志"""
        try:
            log_file = os.path.join(self.log_dir, "service.log")
            
            if not os.path.exists(log_file):
                self.logger.error(f"Log file not found: {log_file}")
                return False
            
            # 读取并显示日志
            with open(log_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()
                start = max(0, len(lines) - tail)
                
                for line in lines[start:]:
                    print(line.rstrip())
            
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to read logs: {e}")
            return False
    
    def health_check(self) -> bool:
        """健康检查"""
        try:
            if platform.system() != "Windows":
                self.logger.error("Health check is only available on Windows")
                return False
            
            # 检查服务状态
            status = self.status()
            if not status:
                self.logger.error("Service not found or not accessible")
                return False
            
            if status['status'] != 'running':
                self.logger.error(f"Service is not running: {status['status']}")
                return False
            
            # 检查健康端点
            import urllib.request
            
            try:
                with urllib.request.urlopen('http://127.0.0.1:8081/health/', timeout=10) as response:
                    health_data = json.loads(response.read().decode('utf-8'))
                    
                    print(f"Health Status: {health_data.get('status', 'unknown')}")
                    
                    if health_data.get('status') == 'healthy':
                        self.logger.info("Service health check passed")
                        return True
                    else:
                        self.logger.warning(f"Service health check failed: {health_data}")
                        return False
                        
            except Exception as e:
                self.logger.warning(f"Health endpoint not available: {e}")
                # 如果健康端点不可用，检查服务进程
                return True  # 如果服务在运行，认为基本健康
            
        except Exception as e:
            self.logger.error(f"Health check failed: {e}")
            return False
    
    def _check_admin_rights(self) -> bool:
        """检查管理员权限"""
        try:
            if platform.system() != "Windows":
                return True
            
            import ctypes
            return ctypes.windll.shell32.IsUserAnAdmin()
        except:
            return False
    
    def _install_dependencies(self) -> bool:
        """安装依赖"""
        try:
            self.logger.info("Installing service dependencies")
            
            # 检查Python版本
            if sys.version_info < (3, 8):
                self.logger.error("Python 3.8 or higher is required")
                return False
            
            # 检查并安装必要的包
            required_packages = [
                'pywin32',
                'psutil',
                'aiohttp',
                'pydantic',
                'structlog'
            ]
            
            for package in required_packages:
                try:
                    __import__(package.replace('-', '_'))
                except ImportError:
                    self.logger.info(f"Installing {package}")
                    subprocess.check_call([
                        sys.executable, '-m', 'pip', 'install', package
                    ])
            
            self.logger.info("Dependencies installed successfully")
            return True
            
        except Exception as e:
            self.logger.error(f"Dependency installation failed: {e}")
            return False
    
    def _create_service_directories(self):
        """创建服务目录"""
        directories = [
            self.service_root,
            self.config_dir,
            self.log_dir,
            self.data_dir
        ]
        
        for directory in directories:
            os.makedirs(directory, exist_ok=True)
            self.logger.debug(f"Created directory: {directory}")
    
    def _create_configuration(self, config_file: Optional[str] = None) -> str:
        """创建配置文件"""
        if config_file and os.path.exists(config_file):
            # 使用提供的配置文件
            import shutil
            dest_config = os.path.join(self.config_dir, "service_config.json")
            shutil.copy2(config_file, dest_config)
            return dest_config
        
        # 创建默认配置
        config = Config.from_environment()
        config.service.service_name = self.service_name
        config.service.display_name = self.display_name
        config.service.description = self.description
        config.service.log_path = self.log_dir
        config.service.input_path = os.path.join(self.data_dir, "input")
        config.service.output_path = os.path.join(self.data_dir, "output")
        
        # 创建目录
        os.makedirs(config.service.input_path, exist_ok=True)
        os.makedirs(config.service.output_path, exist_ok=True)
        
        # 保存配置
        config_path = os.path.join(self.config_dir, "service_config.json")
        config.save_to_file(config_path)
        
        self.logger.info(f"Default configuration created: {config_path}")
        return config_path
    
    def _create_service_script(self, python_path: Optional[str] = None, config_path: str = None) -> str:
        """创建服务脚本"""
        if not python_path:
            python_path = sys.executable
        
        # 创建服务运行脚本
        script_content = f'''#!/usr/bin/env python3
import sys
import os

# 添加服务模块路径
service_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, service_dir)

try:
    from main import main
    
    if __name__ == "__main__":
        main()
        
except Exception as e:
    print(f"Service script error: {{e}}")
    sys.exit(1)
'''
        
        script_path = os.path.join(self.service_root, "service_runner.py")
        
        with open(script_path, 'w', encoding='utf-8') as f:
            f.write(script_content)
        
        self.logger.info(f"Service script created: {script_path}")
        return script_path
    
    def _create_windows_service(self, script_path: str, python_path: str, auto_start: bool, delayed_start: bool, account: str) -> bool:
        """创建Windows服务"""
        try:
            import win32serviceutil
            
            # 手动配置服务（因为上面的方法有限）
            cmd = [
                'sc', 'create', self.service_name,
                'binPath=', f'"{python_path}" "{script_path}"',
                'DisplayName=', f'"{self.display_name}"',
                'start=', 'auto' if auto_start else 'demand',
                'type=', 'own'
            ]
            
            if account != "NT AUTHORITY\\LOCAL SERVICE":
                cmd.append(f'obj= {account}')
            
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            if result.returncode != 0:
                self.logger.error(f"Failed to create service: {result.stderr}")
                return False
            
            # 配置延迟启动
            if delayed_start:
                subprocess.run([
                    'sc', 'config', self.service_name, 'DelayedAutostart= Yes'
                ], capture_output=True)
            
            # 配置失败恢复
            subprocess.run([
                'sc', 'failure', self.service_name,
                'reset= 86400',  # 24小时重置
                'actions= restart/60000/restart/60000/restart/60000'  # 重启策略
            ], capture_output=True)
            
            self.logger.info("Windows service created successfully")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to create Windows service: {e}")
            return False
    
    def _configure_service_permissions(self, account: str):
        """配置服务权限"""
        try:
            # 为服务账户设置目录权限
            directories = [self.log_dir, self.data_dir]
            
            for directory in directories:
                subprocess.run([
                    'icacls', directory,
                    '/grant', f'{account}:(OI)(CI)F',
                    '/T'
                ], capture_output=True)
            
            self.logger.info("Service permissions configured")
            
        except Exception as e:
            self.logger.warning(f"Failed to configure permissions: {e}")
    
    def _start_service(self) -> bool:
        """启动服务"""
        try:
            import win32serviceutil
            win32serviceutil.StartService(self.service_name)
            
            # 等待服务启动
            time.sleep(5)
            
            # 检查状态
            status = self.status()
            if status and status['status'] == 'running':
                self.logger.info("Service started successfully")
                return True
            else:
                self.logger.error("Service failed to start")
                return False
                
        except Exception as e:
            self.logger.error(f"Failed to start service: {e}")
            return False
    
    def _stop_service(self) -> bool:
        """停止服务"""
        try:
            import win32serviceutil
            win32serviceutil.StopService(self.service_name)
            
            # 等待服务停止
            time.sleep(5)
            
            self.logger.info("Service stopped successfully")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to stop service: {e}")
            return False
    
    def _remove_windows_service(self):
        """移除Windows服务"""
        try:
            import win32serviceutil
            win32serviceutil.RemoveService(self.service_name)
            self.logger.info("Windows service removed")
        except Exception as e:
            self.logger.error(f"Failed to remove Windows service: {e}")
    
    def _cleanup_service_files(self):
        """清理服务文件"""
        try:
            import shutil
            if os.path.exists(self.service_root):
                shutil.rmtree(self.service_root)
                self.logger.info("Service files cleaned up")
        except Exception as e:
            self.logger.warning(f"Failed to cleanup service files: {e}")
    
    def _verify_installation(self) -> bool:
        """验证安装"""
        try:
            # 检查服务是否存在
            status = self.status()
            if not status:
                self.logger.error("Service installation verification failed")
                return False
            
            # 检查配置文件
            config_file = os.path.join(self.config_dir, "service_config.json")
            if not os.path.exists(config_file):
                self.logger.error("Configuration file not found")
                return False
            
            # 检查日志目录
            if not os.path.exists(self.log_dir):
                self.logger.error("Log directory not found")
                return False
            
            self.logger.info("Installation verification passed")
            return True
            
        except Exception as e:
            self.logger.error(f"Installation verification failed: {e}")
            return False
    
    def _print_installation_summary(self):
        """打印安装摘要"""
        print("\n" + "="*60)
        print("OUTLOOK CALENDAR SYNC SERVICE - INSTALLATION COMPLETE")
        print("="*60)
        print(f"Service Name: {self.service_name}")
        print(f"Display Name: {self.display_name}")
        print(f"Service Root: {self.service_root}")
        print(f"Config Directory: {self.config_dir}")
        print(f"Log Directory: {self.log_dir}")
        print()
        print("USAGE COMMANDS:")
        print("  Start service:   net start " + self.service_name)
        print("  Stop service:    net stop " + self.service_name)
        print("  Service status:  sc query " + self.service_name)
        print("  View logs:       installer.py logs")
        print("  Health check:    installer.py health")
        print()
        print("SERVICE ENDPOINTS:")
        print("  Health Check:    http://127.0.0.1:8081/health/")
        print("  Liveness:        http://127.0.0.1:8081/health/live")
        print("  Readiness:       http://127.0.0.1:8081/health/ready")
        print()
        print("UNINSTALLATION:")
        print("  To uninstall:    python installer.py uninstall")
        print("="*60)


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description="Outlook Calendar Sync Service Installer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python installer.py install
  python installer.py install --auto-start --delayed-start
  python installer.py start
  python installer.py stop
  python installer.py status
  python installer.py health
  python installer.py uninstall
        """
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # 安装命令
    install_parser = subparsers.add_parser('install', help='Install Windows service')
    install_parser.add_argument('--auto-start', action='store_true', default=True,
                               help='Start service automatically (default: True)')
    install_parser.add_argument('--no-auto-start', action='store_false', dest='auto_start',
                               help='Do not start service automatically')
    install_parser.add_argument('--delayed-start', action='store_true', default=True,
                               help='Use delayed start (default: True)')
    install_parser.add_argument('--no-delayed-start', action='store_false', dest='delayed_start',
                               help='Do not use delayed start')
    install_parser.add_argument('--account', default='NT AUTHORITY\\LOCAL SERVICE',
                               help='Service account (default: NT AUTHORITY\\LOCAL SERVICE)')
    install_parser.add_argument('--python-path', help='Python executable path')
    install_parser.add_argument('--config-file', help='Service configuration file')
    install_parser.add_argument('--no-deps', action='store_false', dest='install_dependencies',
                               help='Do not install dependencies')
    
    # 卸载命令
    uninstall_parser = subparsers.add_parser('uninstall', help='Uninstall Windows service')
    uninstall_parser.add_argument('--no-stop', action='store_false', dest='stop_service',
                                 help='Do not stop service before uninstalling')
    
    # 其他命令
    subparsers.add_parser('start', help='Start service')
    subparsers.add_parser('stop', help='Stop service')
    subparsers.add_parser('status', help='Get service status')
    subparsers.add_parser('health', help='Perform health check')
    
    # 日志命令
    logs_parser = subparsers.add_parser('logs', help='View service logs')
    logs_parser.add_argument('--tail', type=int, default=100,
                           help='Number of lines to show (default: 100)')
    
    # 配置命令
    config_parser = subparsers.add_parser('configure', help='Configure service')
    config_parser.add_argument('config_file', help='Configuration file path')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return 1
    
    installer = ServiceInstaller()
    
    try:
        if args.command == 'install':
            success = installer.install(
                auto_start=args.auto_start,
                delayed_start=args.delayed_start,
                account=args.account,
                python_path=args.python_path,
                config_file=args.config_file,
                install_dependencies=args.install_dependencies
            )
        elif args.command == 'uninstall':
            success = installer.uninstall(stop_service=args.stop_service)
        elif args.command == 'start':
            success = installer.start()
        elif args.command == 'stop':
            success = installer.stop()
        elif args.command == 'status':
            status = installer.status()
            if status:
                print(json.dumps(status, indent=2))
                success = True
            else:
                success = False
        elif args.command == 'health':
            success = installer.health_check()
        elif args.command == 'logs':
            success = installer.logs(tail=args.tail)
        elif args.command == 'configure':
            success = installer.configure(args.config_file)
        else:
            print(f"Unknown command: {args.command}")
            return 1
        
        return 0 if success else 1
        
    except KeyboardInterrupt:
        print("\nOperation cancelled by user")
        return 1
    except Exception as e:
        print(f"Error: {e}")
        if '--debug' in sys.argv:
            import traceback
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)