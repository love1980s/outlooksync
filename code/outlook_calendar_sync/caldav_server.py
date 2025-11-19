"""
CalDAV服务器包装器模块
封装Radicale CalDAV服务器的启动、管理和监控
"""

import os
import sys
import subprocess
import time
import threading
import signal
import socket
from typing import Optional, Dict, Any, List
from pathlib import Path
import requests
import json
from radicale_config import RadicaleConfig


class CalDAVServer:
    """CalDAV服务器管理类"""
    
    def __init__(self, config_manager: RadicaleConfig):
        """
        初始化CalDAV服务器
        
        Args:
            config_manager: Radicale配置管理器
        """
        self.config_manager = config_manager
        self.process: Optional[subprocess.Popen] = None
        self.server_thread: Optional[threading.Thread] = None
        self.is_running = False
        self.port = 5232
        self.base_url = f"http://127.0.0.1:{self.port}"
        
        # 服务器状态回调
        self.status_callbacks = []
        
    def start_server(self, host: str = '127.0.0.1', port: int = 5232, 
                    config_file: Optional[str] = None) -> bool:
        """
        启动CalDAV服务器
        
        Args:
            host: 监听主机
            port: 监听端口
            config_file: 配置文件路径，如果为None则使用config_manager中的配置
            
        Returns:
            是否启动成功
        """
        if self.is_running:
            print("服务器已在运行中")
            return True
        
        try:
            # 创建或加载配置
            if config_file and Path(config_file).exists():
                self.config_file = config_file
            else:
                config = self.config_manager.create_config()
                self.config_manager.save_config(config)
                self.config_file = str(self.config_manager.config_file)
            
            # 检查端口是否被占用
            if self._is_port_in_use(host, port):
                print(f"端口 {port} 已被占用")
                return False
            
            # 启动服务器
            cmd = [
                sys.executable, '-m', 'radicale',
                '--config', self.config_file,
                '--foreground'  # 前台运行模式
            ]
            
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                universal_newlines=True
            )
            
            # 等待服务器启动
            if self._wait_for_server(host, port, timeout=30):
                self.is_running = True
                self.host = host
                self.port = port
                self.base_url = f"http://{host}:{port}"
                
                # 启动状态监控线程
                self._start_status_monitor()
                
                # 通知状态回调
                self._notify_status_change('started')
                
                print(f"CalDAV服务器已启动: {self.base_url}")
                return True
            else:
                self._stop_process()
                return False
                
        except Exception as e:
            print(f"启动服务器失败: {e}")
            return False
    
    def stop_server(self) -> bool:
        """
        停止CalDAV服务器
        
        Returns:
            是否停止成功
        """
        if not self.is_running:
            return True
        
        try:
            self.is_running = False
            
            # 停止进程
            if self.process:
                self._stop_process()
            
            # 通知状态回调
            self._notify_status_change('stopped')
            
            print("CalDAV服务器已停止")
            return True
            
        except Exception as e:
            print(f"停止服务器失败: {e}")
            return False
    
    def restart_server(self) -> bool:
        """
        重启CalDAV服务器
        
        Returns:
            是否重启成功
        """
        print("正在重启CalDAV服务器...")
        
        if self.is_running:
            self.stop_server()
            time.sleep(2)
        
        return self.start_server(host=self.host, port=self.port)
    
    def get_server_info(self) -> Dict[str, Any]:
        """
        获取服务器信息
        
        Returns:
            服务器信息字典
        """
        info = {
            'is_running': self.is_running,
            'host': getattr(self, 'host', '127.0.0.1'),
            'port': getattr(self, 'port', 5232),
            'base_url': getattr(self, 'base_url', ''),
            'config_file': getattr(self, 'config_file', ''),
            'uptime': 0,
            'version': 'Unknown'
        }
        
        if self.is_running:
            # 获取运行时间
            try:
                if self.process:
                    info['uptime'] = time.time() - self.process_start_time
            except:
                pass
            
            # 获取版本信息
            try:
                version_output = subprocess.check_output(
                    [sys.executable, '-m', 'radicale', '--version'],
                    text=True
                )
                info['version'] = version_output.strip()
            except:
                pass
        
        return info
    
    def get_server_status(self) -> Dict[str, Any]:
        """
        获取服务器详细状态
        
        Returns:
            详细状态信息
        """
        status = {
            'running': self.is_running,
            'health': 'unknown',
            'connections': 0,
            'last_check': time.time(),
            'errors': []
        }
        
        if self.is_running:
            # 健康检查
            try:
                response = requests.get(f"{self.base_url}/", timeout=5)
                if response.status_code in [200, 207, 301, 302, 401]:
                    status['health'] = 'healthy'
                else:
                    status['health'] = 'degraded'
                    status['errors'].append(f"HTTP状态码: {response.status_code}")
            except Exception as e:
                status['health'] = 'unhealthy'
                status['errors'].append(str(e))
        
        return status
    
    def test_connection(self, username: str, password: str) -> bool:
        """
        测试用户连接
        
        Args:
            username: 用户名
            password: 密码
            
        Returns:
            是否连接成功
        """
        if not self.is_running:
            return False
        
        try:
            # 尝试访问principal URL
            url = f"{self.base_url}/{username}/principals/users/{username}/"
            response = requests.get(
                url,
                auth=(username, password),
                timeout=10
            )
            
            return response.status_code in [200, 207]
            
        except Exception as e:
            print(f"连接测试失败: {e}")
            return False
    
    def get_calendars(self, username: str) -> List[Dict[str, Any]]:
        """
        获取用户的日历列表
        
        Args:
            username: 用户名
            
        Returns:
            日历列表
        """
        if not self.is_running:
            return []
        
        try:
            url = f"{self.base_url}/{username}/"
            response = requests.get(url, timeout=10)
            
            calendars = []
            if response.status_code == 207:  # Multi-Status
                # 解析WebDAV响应
                # 这里简化处理，实际应该解析XML响应
                calendars.append({
                    'name': 'calendar',
                    'path': f"{username}/calendars/calendar/",
                    'url': f"{self.base_url}/{username}/calendars/calendar/"
                })
            
            return calendars
            
        except Exception as e:
            print(f"获取日历列表失败: {e}")
            return []
    
    def create_calendar(self, username: str, calendar_name: str) -> bool:
        """
        创建新日历
        
        Args:
            username: 用户名
            calendar_name: 日历名称
            
        Returns:
            是否创建成功
        """
        if not self.is_running:
            return False
        
        try:
            calendar_path = self.config_manager.get_calendar_path(username, calendar_name)
            url = f"{self.base_url}/{calendar_path}"
            
            # 创建日历集合
            response = requests.mkcalendar(
                url,
                headers={'Content-Type': 'text/calendar'},
                timeout=10
            )
            
            return response.status_code in [200, 201, 204]
            
        except Exception as e:
            print(f"创建日历失败: {e}")
            return False
    
    def get_server_logs(self, lines: int = 50) -> List[str]:
        """
        获取服务器日志
        
        Args:
            lines: 获取的行数
            
        Returns:
            日志行列表
        """
        log_file = self.config_manager.default_config['logging']['file']
        
        if not Path(log_file).exists():
            return []
        
        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                all_lines = f.readlines()
                return all_lines[-lines:] if len(all_lines) > lines else all_lines
        except Exception as e:
            print(f"读取日志失败: {e}")
            return []
    
    def add_status_callback(self, callback):
        """
        添加状态变化回调函数
        
        Args:
            callback: 回调函数，接收状态字符串参数
        """
        self.status_callbacks.append(callback)
    
    def _is_port_in_use(self, host: str, port: int) -> bool:
        """检查端口是否被占用"""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(1)
                result = s.connect_ex((host, port))
                return result == 0
        except:
            return False
    
    def _wait_for_server(self, host: str, port: int, timeout: int = 30) -> bool:
        """等待服务器启动"""
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            try:
                response = requests.get(f"http://{host}:{port}/", timeout=5)
                return True
            except:
                time.sleep(1)
        
        return False
    
    def _stop_process(self):
        """停止进程"""
        if self.process:
            try:
                # 先尝试优雅关闭
                self.process.terminate()
                
                # 等待进程结束
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    # 强制杀死进程
                    self.process.kill()
                    self.process.wait()
                    
            except Exception as e:
                print(f"停止进程失败: {e}")
            finally:
                self.process = None
    
    def _start_status_monitor(self):
        """启动状态监控线程"""
        def monitor():
            self.process_start_time = time.time()
            
            while self.is_running and self.process:
                # 检查进程是否仍在运行
                if self.process.poll() is not None:
                    # 进程意外退出
                    print("服务器进程意外退出")
                    self.is_running = False
                    self._notify_status_change('crashed')
                    break
                
                time.sleep(5)
        
        self.server_thread = threading.Thread(target=monitor, daemon=True)
        self.server_thread.start()
    
    def _notify_status_change(self, status: str):
        """通知状态变化"""
        for callback in self.status_callbacks:
            try:
                callback(status)
            except Exception as e:
                print(f"状态回调执行失败: {e}")
    
    def __enter__(self):
        """上下文管理器入口"""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.stop_server()


class CalDAVServerManager:
    """CalDAV服务器管理器，管理多个服务器实例"""
    
    def __init__(self):
        """初始化服务器管理器"""
        self.servers: Dict[str, CalDAVServer] = {}
        self.config_manager = RadicaleConfig()
    
    def create_server(self, server_name: str, config: Dict[str, Any] = None) -> CalDAVServer:
        """
        创建新的服务器实例
        
        Args:
            server_name: 服务器名称
            config: 配置字典
            
        Returns:
            CalDAVServer实例
        """
        if server_name in self.servers:
            raise ValueError(f"服务器 '{server_name}' 已存在")
        
        # 创建配置
        if config:
            server_config = self.config_manager.create_config(config)
        else:
            server_config = self.config_manager.create_config()
        
        self.config_manager.save_config(server_config)
        
        # 创建服务器实例
        server = CalDAVServer(self.config_manager)
        self.servers[server_name] = server
        
        return server
    
    def get_server(self, server_name: str) -> Optional[CalDAVServer]:
        """
        获取服务器实例
        
        Args:
            server_name: 服务器名称
            
        Returns:
            CalDAVServer实例或None
        """
        return self.servers.get(server_name)
    
    def start_server(self, server_name: str, **kwargs) -> bool:
        """
        启动指定的服务器
        
        Args:
            server_name: 服务器名称
            **kwargs: 启动参数
            
        Returns:
            是否启动成功
        """
        server = self.get_server(server_name)
        if not server:
            return False
        
        return server.start_server(**kwargs)
    
    def stop_server(self, server_name: str) -> bool:
        """
        停止指定的服务器
        
        Args:
            server_name: 服务器名称
            
        Returns:
            是否停止成功
        """
        server = self.get_server(server_name)
        if not server:
            return False
        
        return server.stop_server()
    
    def stop_all_servers(self):
        """停止所有服务器"""
        for server_name in list(self.servers.keys()):
            self.stop_server(server_name)
    
    def get_all_servers_status(self) -> Dict[str, Dict[str, Any]]:
        """
        获取所有服务器状态
        
        Returns:
            服务器状态字典
        """
        status = {}
        for name, server in self.servers.items():
            status[name] = server.get_server_status()
        return status
    
    def remove_server(self, server_name: str) -> bool:
        """
        移除服务器实例
        
        Args:
            server_name: 服务器名称
            
        Returns:
            是否移除成功
        """
        server = self.get_server(server_name)
        if not server:
            return False
        
        # 停止服务器
        server.stop_server()
        
        # 移除实例
        del self.servers[server_name]
        
        return True