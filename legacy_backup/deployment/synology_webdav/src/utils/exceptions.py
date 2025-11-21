#!/usr/bin/env python3
"""
异常定义模块
定义WebDAV代理中使用的自定义异常类
"""


class WebDAVProxyError(Exception):
    """WebDAV代理基础异常"""
    pass


class AuthenticationError(WebDAVProxyError):
    """认证异常"""
    pass


class AuthorizationError(WebDAVProxyError):
    """授权异常"""
    pass


class CacheError(WebDAVProxyError):
    """缓存异常"""
    pass


class ConfigurationError(WebDAVProxyError):
    """配置异常"""
    pass


class BackendError(WebDAVProxyError):
    """后端服务器异常"""
    pass


class LoadBalancerError(WebDAVProxyError):
    """负载均衡器异常"""
    pass


class DatabaseError(WebDAVProxyError):
    """数据库异常"""
    pass


class MonitoringError(WebDAVProxyError):
    """监控异常"""
    pass


class SecurityError(WebDAVProxyError):
    """安全异常"""
    pass


class ValidationError(WebDAVProxyError):
    """验证异常"""
    pass


class RateLimitError(WebDAVProxyError):
    """速率限制异常"""
    pass


class TimeoutError(WebDAVProxyError):
    """超时异常"""
    pass


class ConnectionError(WebDAVProxyError):
    """连接异常"""
    pass


class FileOperationError(WebDAVProxyError):
    """文件操作异常"""
    pass


class SyncError(WebDAVProxyError):
    """同步异常"""
    pass


class BackupError(WebDAVProxyError):
    """备份异常"""
    pass


class RecoveryError(WebDAVProxyError):
    """恢复异常"""
    pass
