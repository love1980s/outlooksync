#!/usr/bin/env python3
"""
改进的Windows服务安装脚本 - 添加详细的调试信息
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
        os.makedirs(self.log_dir, exist_ok=True)
        self.logger = setup_logging(
            log_path=os.path.join(self.log_dir, "install_service.log"),
            level="INFO"
        )
        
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
            
            # 设置默认Python路径
            if python_path is None or str(python_path).lower() == 'none':
                python_path = sys.executable
                self.logger.info(f"Using default Python path: {python_path}")
            
            # 检查平台
            if platform.system() != "Windows":
                self.logger.error("Windows service installation is only available on Windows")
                return False
            
            # 检查管理员权限
            if not self._check_admin_rights():
                self.logger.error("Administrator privileges required for service installation")
                return False
            
            # 检查是否已存在服务
            if self._service_exists():
                self.logger.info("Service already exists, removing it first")
                if not self.uninstall():
                    self.logger.error("Failed to remove existing service")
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
    
    def _service_exists(self) -> bool:
        """检查服务是否已存在"""
        try:
            result = subprocess.run([
                'sc', 'query', self.service_name
            ], capture_output=True, text=True)
            
            return result.returncode == 0
        except Exception:
            return False
    
    def _check_admin_rights(self) -> bool:
        """检查管理员权限"""
        try:
            import ctypes
            return ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            return False
    
    def _install_dependencies(self) -> bool:
        """安装依赖"""
        try:
            # 动态检查已安装的包
            installed_packages = {}
            try:
                import pkg_resources
                for pkg in pkg_resources.working_set:
                    installed_packages[pkg.key.lower()] = pkg.version
            except:
                pass
            
            # 检查并安装必要的包
            required_packages = [
                ('pywin32', 'pywin32'),
                ('psutil', 'psutil'),
                ('aiohttp', 'aiohttp'),
                ('pydantic', 'pydantic'),
                ('structlog', 'structlog')
            ]
            
            for python_name, pip_name in required_packages:
                if python_name not in installed_packages:
                    self.logger.info(f"Installing {pip_name}")
                    subprocess.check_call([
                        sys.executable, '-m', 'pip', 'install', pip_name
                    ])
                else:
                    self.logger.info(f"{pip_name} already installed (version: {installed_packages[python_name]})")
            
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
        default_config = {
            "service": {
                "name": self.service_name,
                "log_level": "INFO",
                "log_file": os.path.join(self.log_dir, "service.log"),
                "data_file": os.path.join(self.data_dir, "sync_data.json")
            },
            "sync": {
                "interval": 3600,
                "retry_attempts": 3,
                "retry_delay": 60
            },
            "outlook": {
                "calendar_name": "Personal",
                "sync_deleted_events": False
            },
            "logging": {
                "version": 1,
                "formatters": {
                    "detailed": {
                        "format": "%(asctime)s %(levelname)s %(name)s %(message)s"
                    }
                },
                "handlers": {
                    "file": {
                        "class": "logging.handlers.RotatingFileHandler",
                        "filename": os.path.join(self.log_dir, "service.log"),
                        "maxBytes": 10485760,
                        "backupCount": 5,
                        "formatter": "detailed"
                    }
                },
                "root": {
                    "level": "INFO",
                    "handlers": ["file"]
                }
            }
        }
        
        config_path = os.path.join(self.config_dir, "service_config.json")
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(default_config, f, indent=2, ensure_ascii=False)
        
        self.logger.info(f"Default configuration created: {config_path}")
        return config_path
    
    def _create_service_script(self, python_path: Optional[str] = None, config_path: Optional[str] = None) -> str:
        """创建服务运行脚本"""
        if python_path is None:
            python_path = sys.executable
        
        # 服务运行脚本内容
        script_content = f'''#!/usr/bin/env python3
import sys
import os
import time
import logging
import json
from pathlib import Path

# 添加服务代码路径
service_dir = Path(__file__).parent
sys.path.insert(0, str(service_dir))

def main():
    try:
        # 加载配置
        config_path = r"{config_path}"
        if os.path.exists(config_path):
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
        else:
            config = {{}}
        
        # 设置日志
        log_file = config.get('service', {{}}).get('log_file', 'service.log')
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s %(levelname)s %(name)s %(message)s',
            handlers=[
                logging.FileHandler(log_file),
                logging.StreamHandler()
            ]
        )
        
        logger = logging.getLogger(__name__)
        logger.info("Starting Outlook Calendar Sync Service")
        
        # 导入并启动服务
        from service import OutlookCalendarSyncService
        
        if WINDOWS_SERVICE_AVAILABLE:
            import win32serviceutil
            win32serviceutil.HandleCommandLine(OutlookCalendarSyncService)
        else:
            # 如果不是Windows服务，直接运行
            service = OutlookCalendarSyncService()
            service.run()
            
    except Exception as e:
        print(f"Service startup failed: {{e}}")
        sys.exit(1)

if __name__ == "__main__":
    main()
'''
        
        script_path = os.path.join(self.service_root, "service_runner.py")
        with open(script_path, 'w', encoding='utf-8') as f:
            f.write(script_content)
        
        self.logger.info(f"Service script created: {script_path}")
        return script_path
    
    def _create_windows_service(self, script_path: str, python_path: str, auto_start: bool, delayed_start: bool, account: str) -> bool:
        """创建Windows服务 - 改进版本"""
        try:
            self.logger.info("Creating Windows service...")
            
            # 详细的调试信息
            self.logger.info(f"Service name: {self.service_name}")
            self.logger.info(f"Display name: {self.display_name}")
            self.logger.info(f"Python path: {python_path}")
            self.logger.info(f"Script path: {script_path}")
            self.logger.info(f"Auto start: {auto_start}")
            self.logger.info(f"Delayed start: {delayed_start}")
            self.logger.info(f"Account: {account}")
            
            # 构建sc命令
            cmd = [
                'sc', 'create', self.service_name,
                'binPath=', f'"{python_path}" "{script_path}"',
                'DisplayName=', f'"{self.display_name}"',
                'start=', 'auto' if auto_start else 'demand',
                'type=', 'own'
            ]
            
            if account != "NT AUTHORITY\\LOCAL SERVICE":
                cmd.append(f'obj= {account}')
            
            self.logger.info(f"Executing command: {' '.join(cmd)}")
            
            # 执行命令
            result = subprocess.run(cmd, capture_output=True, text=True)
            
            self.logger.info(f"Command return code: {result.returncode}")
            self.logger.info(f"Command stdout: {result.stdout}")
            self.logger.info(f"Command stderr: {result.stderr}")
            
            if result.returncode != 0:
                self.logger.error(f"Failed to create service. Return code: {result.returncode}")
                self.logger.error(f"Stdout: {result.stdout}")
                self.logger.error(f"Stderr: {result.stderr}")
                
                # 尝试更详细的错误信息
                if "EXISTS" in result.stdout.upper() or "EXISTS" in result.stderr.upper():
                    self.logger.info("Service already exists, attempting to delete and recreate...")
                    
                    # 删除现有服务
                    delete_result = subprocess.run(['sc', 'delete', self.service_name], capture_output=True, text=True)
                    self.logger.info(f"Delete result: {delete_result.returncode}")
                    self.logger.info(f"Delete stdout: {delete_result.stdout}")
                    
                    # 等待服务完全删除
                    time.sleep(2)
                    
                    # 重新尝试创建
                    self.logger.info("Retrying service creation...")
                    result = subprocess.run(cmd, capture_output=True, text=True)
                    
                    if result.returncode != 0:
                        self.logger.error(f"Retry failed. Return code: {result.returncode}")
                        self.logger.error(f"Retry stdout: {result.stdout}")
                        self.logger.error(f"Retry stderr: {result.stderr}")
                        return False
                else:
                    return False
            
            self.logger.info("Service created successfully, configuring...")
            
            # 配置延迟启动
            if delayed_start:
                self.logger.info("Configuring delayed start...")
                delayed_result = subprocess.run([
                    'sc', 'config', self.service_name, 'DelayedAutostart= Yes'
                ], capture_output=True, text=True)
                self.logger.info(f"Delayed start config result: {delayed_result.returncode}")
                if delayed_result.returncode != 0:
                    self.logger.warning(f"Delayed start config failed: {delayed_result.stderr}")
            
            # 配置失败恢复
            self.logger.info("Configuring failure recovery...")
            failure_result = subprocess.run([
                'sc', 'failure', self.service_name,
                'reset= 86400',  # 24小时重置
                'actions= restart/60000/restart/60000/restart/60000'  # 重启策略
            ], capture_output=True, text=True)
            self.logger.info(f"Failure recovery config result: {failure_result.returncode}")
            
            self.logger.info("Windows service created and configured successfully")
            return True
            
        except Exception as e:
            self.logger.error(f"Failed to create Windows service: {e}")
            return False
    
    def _configure_service_permissions(self, account: str):
        """配置服务权限"""
        try:
            self.logger.info("Configuring service permissions...")
            
            # 为服务账户设置目录权限
            directories = [self.log_dir, self.data_dir]
            
            for directory in directories:
                self.logger.info(f"Setting permissions for: {directory}")
                permission_result = subprocess.run([
                    'icacls', directory,
                    '/grant', f'{account}:(OI)(CI)F',
                    '/T'
                ], capture_output=True, text=True)
                
                self.logger.info(f"Permission result for {directory}: {permission_result.returncode}")
                if permission_result.returncode != 0:
                    self.logger.warning(f"Permission config failed for {directory}: {permission_result.stderr}")
            
            self.logger.info("Service permissions configuration completed")
            
        except Exception as e:
            self.logger.warning(f"Failed to configure permissions: {e}")
    
    def _start_service(self) -> bool:
        """启动服务"""
        try:
            self.logger.info("Starting service...")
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
            self.logger.info("Stopping service...")
            import win32serviceutil
            win32serviceutil.StopService(self.service_name)
            time.sleep(3)
            self.logger.info("Service stopped successfully")
            return True
        except Exception as e:
            self.logger.error(f"Failed to stop service: {e}")
            return False
    
    def _verify_installation(self) -> bool:
        """验证安装"""
        try:
            self.logger.info("Verifying installation...")
            
            # 检查服务是否存在
            if not self._service_exists():
                self.logger.error("Service does not exist after installation")
                return False
            
            # 检查服务状态
            status = self.status()
            if not status:
                self.logger.error("Could not get service status")
                return False
            
            self.logger.info(f"Service status: {status}")
            self.logger.info("Installation verification completed")
            return True
            
        except Exception as e:
            self.logger.error(f"Installation verification failed: {e}")
            return False
    
    def _print_installation_summary(self):
        """打印安装摘要"""
        print("\n" + "="*60)
        print("OUTLOOK CALENDAR SYNC SERVICE - 安装完成")
        print("="*60)
        print(f"服务名称: {self.service_name}")
        print(f"显示名称: {self.display_name}")
        print(f"服务路径: {self.service_root}")
        print(f"配置文件: {self.config_dir}")
        print(f"日志目录: {self.log_dir}")
        print(f"数据目录: {self.data_dir}")
        print("\n服务管理命令:")
        print(f"  启动服务: sc start {self.service_name}")
        print(f"  停止服务: sc stop {self.service_name}")
        print(f"  查看状态: sc query {self.service_name}")
        print(f"  删除服务: sc delete {self.service_name}")
        print("\n日志文件:")
        print(f"  安装日志: {os.path.join(self.log_dir, 'install_service.log')}")
        print(f"  服务日志: {os.path.join(self.log_dir, 'service.log')}")
        print("="*60)
    
    def status(self) -> Optional[Dict[str, Any]]:
        """获取服务状态"""
        try:
            result = subprocess.run([
                'sc', 'query', self.service_name
            ], capture_output=True, text=True)
            
            if result.returncode != 0:
                return None
            
            status_info = {}
            for line in result.stdout.split('\n'):
                line = line.strip()
                if ':' in line:
                    key, value = line.split(':', 1)
                    status_info[key.strip()] = value.strip()
            
            return status_info
            
        except Exception as e:
            self.logger.error(f"Failed to get service status: {e}")
            return None
    
    def uninstall(self, stop_service: bool = True) -> bool:
        """
        卸载Windows服务
        
        Args:
            stop_service: 是否先停止服务
            
        Returns:
            卸载是否成功
        """
        try:
            self.logger.info(f"Starting uninstallation of {self.service_name}")
            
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
            
            # 删除服务
            result = subprocess.run([
                'sc', 'delete', self.service_name
            ], capture_output=True, text=True)
            
            if result.returncode != 0:
                self.logger.error(f"Failed to delete service: {result.stderr}")
                return False
            
            self.logger.info("Windows service uninstallation completed successfully")
            print(f"\nService '{self.service_name}' has been successfully uninstalled.")
            
            return True
            
        except Exception as e:
            self.logger.error(f"Service uninstallation failed: {e}", exc_info=True)
            return False


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='Outlook Calendar Sync Service Installer')
    parser.add_argument('command', choices=['install', 'uninstall', 'status', 'start', 'stop'], 
                       help='Command to execute')
    parser.add_argument('--auto-start', action='store_true', default=True,
                       help='Enable automatic service start (default: True)')
    parser.add_argument('--no-auto-start', dest='auto_start', action='store_false',
                       help='Disable automatic service start')
    parser.add_argument('--delayed-start', action='store_true', default=True,
                       help='Enable delayed service start (default: True)')
    parser.add_argument('--no-delayed-start', dest='delayed_start', action='store_false',
                       help='Disable delayed service start')
    parser.add_argument('--account', default='NT AUTHORITY\\LOCAL SERVICE',
                       help='Service account (default: NT AUTHORITY\\LOCAL SERVICE)')
    parser.add_argument('--python-path', default=None,
                       help='Python executable path (default: sys.executable)')
    parser.add_argument('--config', default=None,
                       help='Configuration file path')
    parser.add_argument('--no-deps', dest='install_deps', action='store_false', default=True,
                       help='Skip dependency installation')
    
    args = parser.parse_args()
    
    installer = ServiceInstaller()
    
    try:
        if args.command == 'install':
            success = installer.install(
                auto_start=args.auto_start,
                delayed_start=args.delayed_start,
                account=args.account,
                python_path=args.python_path,
                config_file=args.config,
                install_dependencies=args.install_deps
            )
            sys.exit(0 if success else 1)
            
        elif args.command == 'uninstall':
            success = installer.uninstall()
            sys.exit(0 if success else 1)
            
        elif args.command == 'status':
            status = installer.status()
            if status:
                print(f"Service Status: {status}")
                sys.exit(0)
            else:
                print("Service not found or error occurred")
                sys.exit(1)
                
        elif args.command == 'start':
            success = installer._start_service()
            sys.exit(0 if success else 1)
            
        elif args.command == 'stop':
            success = installer._stop_service()
            sys.exit(0 if success else 1)
            
    except KeyboardInterrupt:
        print("\nOperation cancelled by user")
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
