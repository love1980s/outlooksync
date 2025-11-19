"""
健康检查端点模块
提供HTTP健康检查接口，支持多维度健康状态检查
"""
import os
import sys
import time
import json
import psutil
import socket
import threading
from typing import Dict, List, Optional, Any, Callable
from datetime import datetime, timedelta
from dataclasses import dataclass, field
from enum import Enum
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import ssl

from logger import get_logger


class HealthStatus(Enum):
    """健康状态"""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


class CheckType(Enum):
    """检查类型"""
    LIVENESS = "liveness"
    READINESS = "readiness"
    STARTUP = "startup"
    HEALTH = "health"


@dataclass
class HealthCheckResult:
    """健康检查结果"""
    name: str
    status: HealthStatus
    message: str = ""
    duration_ms: float = 0.0
    timestamp: datetime = field(default_factory=datetime.utcnow)
    details: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None


@dataclass
class HealthCheckConfig:
    """健康检查配置"""
    name: str
    check_type: CheckType
    timeout: float = 5.0
    interval: float = 30.0
    enabled: bool = True
    critical: bool = False
    details: Dict[str, Any] = field(default_factory=dict)


class HealthChecker:
    """健康检查器基类"""
    
    def __init__(self, name: str, check_type: CheckType = CheckType.HEALTH):
        self.name = name
        self.check_type = check_type
        self.last_result: Optional[HealthCheckResult] = None
        self.last_check: Optional[datetime] = None
    
    def check(self) -> HealthCheckResult:
        """执行健康检查"""
        start_time = time.time()
        
        try:
            result = self._perform_check()
            duration = (time.time() - start_time) * 1000
            
            health_result = HealthCheckResult(
                name=self.name,
                status=result.get("status", HealthStatus.UNKNOWN),
                message=result.get("message", ""),
                duration_ms=duration,
                details=result.get("details", {}),
                error=result.get("error")
            )
            
            self.last_result = health_result
            self.last_check = datetime.utcnow()
            
            return health_result
            
        except Exception as e:
            duration = (time.time() - start_time) * 1000
            
            health_result = HealthCheckResult(
                name=self.name,
                status=HealthStatus.UNHEALTHY,
                message="Check failed",
                duration_ms=duration,
                error=str(e)
            )
            
            self.last_result = health_result
            self.last_check = datetime.utcnow()
            
            return health_result
    
    def _perform_check(self) -> Dict[str, Any]:
        """执行具体的检查逻辑 - 子类实现"""
        return {
            "status": HealthStatus.HEALTHY,
            "message": "Check completed"
        }


class SystemHealthChecker(HealthChecker):
    """系统健康检查器"""
    
    def __init__(self, cpu_threshold: float = 80.0, memory_threshold: float = 85.0, disk_threshold: float = 90.0):
        super().__init__("system", CheckType.HEALTH)
        self.cpu_threshold = cpu_threshold
        self.memory_threshold = memory_threshold
        self.disk_threshold = disk_threshold
    
    def _perform_check(self) -> Dict[str, Any]:
        # CPU 使用率
        cpu_percent = psutil.cpu_percent(interval=1)
        
        # 内存使用率
        memory = psutil.virtual_memory()
        memory_percent = memory.percent
        
        # 磁盘使用率
        disk = psutil.disk_usage('/')
        disk_percent = (disk.used / disk.total) * 100
        
        # 负载平均值
        load_avg = psutil.getloadavg()[0] if hasattr(psutil, 'getloadavg') else 0
        
        details = {
            "cpu_percent": cpu_percent,
            "cpu_cores": psutil.cpu_count(),
            "memory_percent": memory_percent,
            "memory_available_gb": memory.available / (1024**3),
            "disk_percent": disk_percent,
            "disk_free_gb": disk.free / (1024**3),
            "load_average": load_avg
        }
        
        # 判断健康状态
        if cpu_percent > self.cpu_threshold * 1.5 or memory_percent > self.memory_threshold * 1.5:
            status = HealthStatus.UNHEALTHY
            message = f"System resources critically high: CPU {cpu_percent:.1f}%, Memory {memory_percent:.1f}%"
        elif cpu_percent > self.cpu_threshold or memory_percent > self.memory_threshold or disk_percent > self.disk_threshold:
            status = HealthStatus.DEGRADED
            message = f"System resources high: CPU {cpu_percent:.1f}%, Memory {memory_percent:.1f}%, Disk {disk_percent:.1f}%"
        else:
            status = HealthStatus.HEALTHY
            message = f"System resources normal: CPU {cpu_percent:.1f}%, Memory {memory_percent:.1f}%, Disk {disk_percent:.1f}%"
        
        return {
            "status": status,
            "message": message,
            "details": details
        }


class ProcessHealthChecker(HealthChecker):
    """进程健康检查器"""
    
    def __init__(self, pid: Optional[int] = None):
        super().__init__("process", CheckType.LIVENESS)
        self.pid = pid or os.getpid()
    
    def _perform_check(self) -> Dict[str, Any]:
        try:
            process = psutil.Process(self.pid)
            
            # 基本信息
            cpu_percent = process.cpu_percent()
            memory_info = process.memory_info()
            memory_percent = process.memory_percent()
            num_threads = process.num_threads()
            create_time = process.create_time()
            status = process.status()
            
            # 计算运行时间
            uptime = time.time() - create_time
            
            details = {
                "pid": self.pid,
                "cpu_percent": cpu_percent,
                "memory_rss_mb": memory_info.rss / (1024 * 1024),
                "memory_vms_mb": memory_info.vms / (1024 * 1024),
                "memory_percent": memory_percent,
                "num_threads": num_threads,
                "status": status,
                "uptime_seconds": uptime
            }
            
            # 健康状态判断
            if memory_percent > 90 or cpu_percent > 90:
                status = HealthStatus.UNHEALTHY
                message = f"Process resources critically high: CPU {cpu_percent:.1f}%, Memory {memory_percent:.1f}%"
            elif memory_percent > 70 or cpu_percent > 70:
                status = HealthStatus.DEGRADED
                message = f"Process resources high: CPU {cpu_percent:.1f}%, Memory {memory_percent:.1f}%"
            else:
                status = HealthStatus.HEALTHY
                message = f"Process normal: CPU {cpu_percent:.1f}%, Memory {memory_percent:.1f}%"
            
            return {
                "status": status,
                "message": message,
                "details": details
            }
            
        except psutil.NoSuchProcess:
            return {
                "status": HealthStatus.UNHEALTHY,
                "message": f"Process {self.pid} not found",
                "error": f"No such process with PID {self.pid}"
            }
        except Exception as e:
            return {
                "status": HealthStatus.UNHEALTHY,
                "message": "Process check failed",
                "error": str(e)
            }


class NetworkHealthChecker(HealthChecker):
    """网络健康检查器"""
    
    def __init__(self, host: str = "localhost", port: int = 80, timeout: float = 5.0):
        super().__init__("network", CheckType.HEALTH)
        self.host = host
        self.port = port
        self.timeout = timeout
    
    def _perform_check(self) -> Dict[str, Any]:
        try:
            # 测试网络连接
            start_time = time.time()
            
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(self.timeout)
            
            result = sock.connect_ex((self.host, self.port))
            sock.close()
            
            connect_time = (time.time() - start_time) * 1000
            
            details = {
                "host": self.host,
                "port": self.port,
                "connect_time_ms": connect_time
            }
            
            if result == 0:
                status = HealthStatus.HEALTHY
                message = f"Connection to {self.host}:{self.port} successful"
            else:
                status = HealthStatus.UNHEALTHY
                message = f"Connection to {self.host}:{self.port} failed"
            
            return {
                "status": status,
                "message": message,
                "details": details
            }
            
        except Exception as e:
            return {
                "status": HealthStatus.UNHEALTHY,
                "message": "Network check failed",
                "error": str(e)
            }


class CustomHealthChecker(HealthChecker):
    """自定义健康检查器"""
    
    def __init__(self, name: str, check_function: Callable[[], Dict[str, Any]], check_type: CheckType = CheckType.HEALTH):
        super().__init__(name, check_type)
        self.check_function = check_function
    
    def _perform_check(self) -> Dict[str, Any]:
        try:
            result = self.check_function()
            
            # 验证结果格式
            status = result.get("status", HealthStatus.UNKNOWN)
            message = result.get("message", "")
            details = result.get("details", {})
            error = result.get("error")
            
            return {
                "status": status,
                "message": message,
                "details": details,
                "error": error
            }
            
        except Exception as e:
            return {
                "status": HealthStatus.UNHEALTHY,
                "message": f"Custom check failed: {self.name}",
                "error": str(e)
            }


class HealthCheckManager:
    """健康检查管理器"""
    
    def __init__(self):
        self.logger = get_logger("health_check")
        self.checkers: Dict[str, HealthChecker] = {}
        self.configs: Dict[str, HealthCheckConfig] = {}
        self._lock = threading.Lock()
    
    def add_checker(self, checker: HealthChecker, config: Optional[HealthCheckConfig] = None):
        """添加健康检查器"""
        with self._lock:
            self.checkers[checker.name] = checker
            
            if config:
                self.configs[checker.name] = config
            else:
                # 创建默认配置
                self.configs[checker.name] = HealthCheckConfig(
                    name=checker.name,
                    check_type=checker.check_type,
                    enabled=True
                )
            
            self.logger.info(
                "Health checker added",
                checker_name=checker.name,
                check_type=checker.check_type.value
            )
    
    def remove_checker(self, name: str):
        """移除健康检查器"""
        with self._lock:
            self.checkers.pop(name, None)
            self.configs.pop(name, None)
            
            self.logger.info(
                "Health checker removed",
                checker_name=name
            )
    
    def run_check(self, name: str) -> Optional[HealthCheckResult]:
        """运行指定检查"""
        checker = self.checkers.get(name)
        if not checker:
            return None
        
        return checker.check()
    
    def run_all_checks(self, check_type: Optional[CheckType] = None) -> List[HealthCheckResult]:
        """运行所有检查"""
        results = []
        
        for name, checker in self.checkers.items():
            config = self.configs.get(name)
            
            # 检查是否启用
            if config and not config.enabled:
                continue
            
            # 检查类型过滤
            if check_type and checker.check_type != check_type:
                continue
            
            result = checker.check()
            results.append(result)
        
        return results
    
    def get_overall_status(self, check_type: Optional[CheckType] = None) -> HealthStatus:
        """获取总体健康状态"""
        results = self.run_all_checks(check_type)
        
        if not results:
            return HealthStatus.UNKNOWN
        
        # 优先级：UNHEALTHY > DEGRADED > HEALTHY > UNKNOWN
        for result in results:
            if result.status == HealthStatus.UNHEALTHY:
                return HealthStatus.UNHEALTHY
        
        for result in results:
            if result.status == HealthStatus.DEGRADED:
                return HealthStatus.DEGRADED
        
        for result in results:
            if result.status == HealthStatus.HEALTHY:
                return HealthStatus.HEALTHY
        
        return HealthStatus.UNKNOWN
    
    def get_status_summary(self, check_type: Optional[CheckType] = None) -> Dict[str, Any]:
        """获取状态摘要"""
        results = self.run_all_checks(check_type)
        overall_status = self.get_overall_status(check_type)
        
        # 按状态分组
        status_groups = {
            HealthStatus.HEALTHY: [],
            HealthStatus.DEGRADED: [],
            HealthStatus.UNHEALTHY: [],
            HealthStatus.UNKNOWN: []
        }
        
        for result in results:
            status_groups[result.status].append(result.name)
        
        return {
            "overall_status": overall_status.value,
            "total_checks": len(results),
            "healthy_count": len(status_groups[HealthStatus.HEALTHY]),
            "degraded_count": len(status_groups[HealthStatus.DEGRADED]),
            "unhealthy_count": len(status_groups[HealthStatus.UNHEALTHY]),
            "unknown_count": len(status_groups[HealthStatus.UNKNOWN]),
            "status_groups": {
                status.value: names for status, names in status_groups.items()
            },
            "timestamp": datetime.utcnow().isoformat()
        }


class HealthCheckHandler(BaseHTTPRequestHandler):
    """健康检查HTTP处理器"""
    
    def __init__(self, health_manager: HealthCheckManager, *args, **kwargs):
        self.health_manager = health_manager
        super().__init__(*args, **kwargs)
    
    def do_GET(self):
        """处理GET请求"""
        try:
            parsed_path = urlparse(self.path)
            path = parsed_path.path
            query_params = parse_qs(parsed_path.query)
            
            # 健康检查端点
            if path == "/health" or path == "/health/":
                self._handle_health_check(query_params)
            elif path == "/health/live" or path == "/health/liveness":
                self._handle_liveness_check()
            elif path == "/health/ready" or path == "/health/readiness":
                self._handle_readiness_check()
            elif path == "/health/startup":
                self._handle_startup_check()
            elif path == "/health/details":
                self._handle_detailed_check(query_params)
            elif path == "/health/metrics":
                self._handle_metrics_check()
            else:
                self._handle_404()
                
        except Exception as e:
            self.logger.error(
                "Error handling health check request",
                path=self.path,
                error=str(e),
                exc_info=True
            )
            self._send_response(500, {"error": "Internal server error"})
    
    def _handle_health_check(self, query_params: Dict[str, List[str]]):
        """处理健康检查"""
        # 检查类型参数
        check_type = query_params.get("type", ["health"])[0]
        
        try:
            if check_type == "live":
                check_enum = CheckType.LIVENESS
            elif check_type == "ready":
                check_enum = CheckType.READINESS
            elif check_type == "startup":
                check_enum = CheckType.STARTUP
            else:
                check_enum = CheckType.HEALTH
        except:
            check_enum = CheckType.HEALTH
        
        # 运行检查
        results = self.health_manager.run_all_checks(check_enum)
        overall_status = self.health_manager.get_overall_status(check_enum)
        
        # 准备响应
        response = {
            "status": overall_status.value,
            "timestamp": datetime.utcnow().isoformat(),
            "checks": {
                result.name: {
                    "status": result.status.value,
                    "message": result.message,
                    "duration_ms": result.duration_ms,
                    "timestamp": result.timestamp.isoformat(),
                    "details": result.details
                }
                for result in results
            }
        }
        
        # 确定HTTP状态码
        if overall_status == HealthStatus.HEALTHY:
            status_code = 200
        elif overall_status == HealthStatus.DEGRADED:
            status_code = 200  # 仍返回200，但标记为降级
        else:
            status_code = 503
        
        self._send_response(status_code, response)
    
    def _handle_liveness_check(self):
        """处理存活检查"""
        results = self.health_manager.run_all_checks(CheckType.LIVENESS)
        overall_status = self.health_manager.get_overall_status(CheckType.LIVENESS)
        
        response = {
            "status": overall_status.value,
            "timestamp": datetime.utcnow().isoformat(),
            "check_type": "liveness"
        }
        
        if overall_status == HealthStatus.HEALTHY:
            self._send_response(200, response)
        else:
            self._send_response(503, response)
    
    def _handle_readiness_check(self):
        """处理就绪检查"""
        results = self.health_manager.run_all_checks(CheckType.READINESS)
        overall_status = self.health_manager.get_overall_status(CheckType.READINESS)
        
        response = {
            "status": overall_status.value,
            "timestamp": datetime.utcnow().isoformat(),
            "check_type": "readiness"
        }
        
        if overall_status == HealthStatus.HEALTHY:
            self._send_response(200, response)
        else:
            self._send_response(503, response)
    
    def _handle_startup_check(self):
        """处理启动检查"""
        results = self.health_manager.run_all_checks(CheckType.STARTUP)
        overall_status = self.health_manager.get_overall_status(CheckType.STARTUP)
        
        response = {
            "status": overall_status.value,
            "timestamp": datetime.utcnow().isoformat(),
            "check_type": "startup"
        }
        
        if overall_status == HealthStatus.HEALTHY:
            self._send_response(200, response)
        else:
            self._send_response(503, response)
    
    def _handle_detailed_check(self, query_params: Dict[str, List[str]]):
        """处理详细检查"""
        check_name = query_params.get("check", [""])[0]
        
        if not check_name:
            self._send_response(400, {"error": "Missing 'check' parameter"})
            return
        
        result = self.health_manager.run_check(check_name)
        if not result:
            self._send_response(404, {"error": f"Check '{check_name}' not found"})
            return
        
        response = {
            "name": result.name,
            "status": result.status.value,
            "message": result.message,
            "duration_ms": result.duration_ms,
            "timestamp": result.timestamp.isoformat(),
            "details": result.details,
            "error": result.error
        }
        
        status_code = 200 if result.status in [HealthStatus.HEALTHY, HealthStatus.DEGRADED] else 503
        self._send_response(status_code, response)
    
    def _handle_metrics_check(self):
        """处理指标检查"""
        summary = self.health_manager.get_status_summary()
        
        response = {
            "summary": summary,
            "timestamp": datetime.utcnow().isoformat()
        }
        
        self._send_response(200, response)
    
    def _handle_404(self):
        """处理404"""
        self._send_response(404, {
            "error": "Not found",
            "available_endpoints": [
                "/health",
                "/health/live",
                "/health/ready", 
                "/health/startup",
                "/health/details?check=<name>",
                "/health/metrics"
            ]
        })
    
    def _send_response(self, status_code: int, data: Dict[str, Any]):
        """发送响应"""
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET')
        self.end_headers()
        
        response_json = json.dumps(data, indent=2, ensure_ascii=False)
        self.wfile.write(response_json.encode('utf-8'))
    
    def log_message(self, format, *args):
        """重写日志方法"""
        # 减少HTTP请求日志噪音
        if not self.path.startswith('/health'):
            self.logger.info(format % args)


class HealthCheckServer:
    """健康检查服务器"""
    
    def __init__(self, 
                 host: str = "127.0.0.1", 
                 port: int = 8081,
                 health_manager: Optional[HealthCheckManager] = None,
                 enable_ssl: bool = False,
                 ssl_cert_file: Optional[str] = None,
                 ssl_key_file: Optional[str] = None):
        self.host = host
        self.port = port
        self.health_manager = health_manager or HealthCheckManager()
        self.enable_ssl = enable_ssl
        self.ssl_cert_file = ssl_cert_file
        self.ssl_key_file = ssl_key_file
        self.server: Optional[HTTPServer] = None
        self.logger = get_logger("health_check_server")
        
        # 添加默认检查器
        self._add_default_checkers()
    
    def _add_default_checkers(self):
        """添加默认检查器"""
        # 系统检查
        self.health_manager.add_checker(SystemHealthChecker())
        
        # 进程检查
        self.health_manager.add_checker(ProcessHealthChecker())
        
        # 本地网络检查
        self.health_manager.add_checker(NetworkHealthChecker("127.0.0.1", self.port))
    
    def create_handler(self, *args, **kwargs):
        """创建HTTP处理器"""
        return lambda *args, **kwargs: HealthCheckHandler(self.health_manager, *args, **kwargs)
    
    def start(self):
        """启动服务器"""
        try:
            # 创建HTTP服务器
            handler = self.create_handler()
            self.server = HTTPServer((self.host, self.port), handler)
            
            # 配置SSL
            if self.enable_ssl and self.ssl_cert_file and self.ssl_key_file:
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                context.load_cert_chain(self.ssl_cert_file, self.ssl_key_file)
                self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
                self.logger.info("SSL enabled for health check server")
            
            self.logger.info(
                "Health check server starting",
                host=self.host,
                port=self.port,
                ssl_enabled=self.enable_ssl
            )
            
            # 启动服务器
            self.server.serve_forever()
            
        except KeyboardInterrupt:
            self.logger.info("Health check server interrupted")
        except Exception as e:
            self.logger.error(
                "Health check server error",
                error=str(e),
                exc_info=True
            )
        finally:
            self.stop()
    
    def stop(self):
        """停止服务器"""
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.logger.info("Health check server stopped")
    
    def get_status(self) -> Dict[str, Any]:
        """获取服务器状态"""
        return {
            "host": self.host,
            "port": self.port,
            "running": self.server is not None,
            "health_summary": self.health_manager.get_status_summary()
        }


# 便捷函数
def create_default_health_manager() -> HealthCheckManager:
    """创建默认健康检查管理器"""
    manager = HealthCheckManager()
    
    # 添加系统检查
    manager.add_checker(SystemHealthChecker())
    
    # 添加进程检查
    manager.add_checker(ProcessHealthChecker())
    
    return manager


def start_health_server(host: str = "127.0.0.1", 
                       port: int = 8081,
                       health_manager: Optional[HealthCheckManager] = None):
    """启动健康检查服务器"""
    server = HealthCheckServer(host, port, health_manager)
    server.start()