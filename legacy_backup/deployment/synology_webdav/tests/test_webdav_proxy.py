#!/usr/bin/env python3
"""
WebDAV代理服务测试套件
"""

import pytest
import asyncio
import aiohttp
import tempfile
import os
from unittest.mock import AsyncMock, patch, MagicMock
import sys
import os

# 添加src路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from webdav_proxy import WebDAVProxy
from cache_manager import CacheManager, MemoryCache
from auth_manager import AuthManager
from config import Settings

class TestWebDAVProxy:
    """WebDAV代理测试"""
    
    @pytest.fixture
    def mock_config(self):
        """模拟配置"""
        config = MagicMock()
        config.host = "localhost"
        config.port = 8000
        config.debug = False
        config.connection_pool_size = 100
        config.request_timeout = 30
        return config
    
    @pytest.fixture
    async def proxy(self, mock_config):
        """创建代理实例"""
        proxy = WebDAVProxy(mock_config)
        yield proxy
        if proxy.session:
            await proxy.session.close()
    
    @pytest.mark.asyncio
    async def test_proxy_initialization(self, proxy):
        """测试代理初始化"""
        assert proxy.config is not None
        assert proxy.running == False
        assert proxy.request_count == 0
    
    @pytest.mark.asyncio
    async def test_health_check_endpoint(self, proxy):
        """测试健康检查端点"""
        # 模拟请求
        request = MagicMock()
        request.method = "GET"
        request.path = "/health"
        request.headers = {}
        
        # 测试健康检查处理器
        response = await proxy.handle_health_check(request)
        assert response is not None

class TestCacheManager:
    """缓存管理测试"""
    
    @pytest.fixture
    def cache(self):
        """创建内存缓存实例"""
        return MemoryCache(max_size=100, ttl=300)
    
    def test_memory_cache_basic_operations(self, cache):
        """测试内存缓存基本操作"""
        # 测试设置和获取
        cache.set("test_key", "test_value")
        assert cache.get("test_key") == "test_value"
        
        # 测试不存在的键
        assert cache.get("nonexistent") is None
        
        # 测试过期
        cache.ttl = 1
        cache.set("expire_key", "expire_value")
        import time
        time.sleep(1.1)
        assert cache.get("expire_key") is None
    
    def test_cache_statistics(self, cache):
        """测试缓存统计"""
        cache.set("key1", "value1")
        cache.get("key1")  # 命中
        cache.get("key2")  # 未命中
        
        assert cache.hits == 1
        assert cache.misses == 1

class TestAuthManager:
    """认证管理测试"""
    
    @pytest.fixture
    def auth_manager(self):
        """创建认证管理器"""
        config = MagicMock()
        config.auth.jwt_secret_key = "test_secret_key"
        config.auth.jwt_algorithm = "HS256"
        config.auth.session_timeout = 3600
        return AuthManager(config)
    
    @pytest.mark.asyncio
    async def test_auth_manager_initialization(self, auth_manager):
        """测试认证管理器初始化"""
        assert auth_manager.config is not None
    
    def test_password_validation(self, auth_manager):
        """测试密码验证"""
        # 测试有效密码
        assert auth_manager.validate_password("StrongPass123!") == True
        
        # 测试无效密码
        assert auth_manager.validate_password("weak") == False
        assert auth_manager.validate_password("123456") == False

class TestIntegration:
    """集成测试"""
    
    @pytest.mark.asyncio
    async def test_end_to_end_request(self):
        """端到端请求测试"""
        # 创建临时配置文件
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            f.write("""
host: "localhost"
port: 0  # 使用随机端口
debug: true
cache:
  l1_enabled: true
  l1_max_size: 100
  l1_ttl: 300
auth:
  jwt_enabled: false
  basic_auth_enabled: false
""")
            config_path = f.name
        
        try:
            # 这里可以添加更完整的集成测试
            # 暂时跳过实际的端到端测试，因为需要真实的WebDAV后端
            assert True  # 占位符
        finally:
            os.unlink(config_path)

# 测试配置和工具函数
def pytest_configure(config):
    """pytest配置"""
    config.addinivalue_line(
        "markers", "slow: 标记慢速测试"
    )
    config.addinivalue_line(
        "markers", "integration: 标记集成测试"
    )

if __name__ == "__main__":
    # 运行测试
    pytest.main([__file__, "-v", "--tb=short"])