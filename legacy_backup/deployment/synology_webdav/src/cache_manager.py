#!/usr/bin/env python3
"""
缓存管理模块
实现多级缓存系统（L1内存缓存、L2 Redis缓存、L3磁盘缓存）
"""

import asyncio
import hashlib
import json
import pickle
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Any, Dict, List
from collections import OrderedDict
from contextlib import asynccontextmanager

import aioredis
import diskcache as dc
from aiohttp import web
from prometheus_client import Counter, Histogram, Gauge

from .config import Settings
from .utils.exceptions import CacheError


class MemoryCache:
    """L1 内存缓存实现"""
    
    def __init__(self, max_size: int = 1000, ttl: int = 300):
        self.cache = OrderedDict()
        self.max_size = max_size
        self.ttl = ttl
        self.hits = 0
        self.misses = 0
    
    def get(self, key: str) -> Optional[Any]:
        """获取缓存"""
        if key not in self.cache:
            self.misses += 1
            return None
        
        value, timestamp = self.cache[key]
        
        # 检查是否过期
        if time.time() - timestamp > self.ttl:
            del self.cache[key]
            self.misses += 1
            return None
        
        # 将访问的键移动到末尾（LRU）
        self.cache.move_to_end(key)
        self.hits += 1
        return value
    
    def set(self, key: str, value: Any, ttl: Optional[int] = None):
        """设置缓存"""
        # 如果超过最大容量，删除最旧的项
        if len(self.cache) >= self.max_size and key not in self.cache:
            self.cache.popitem(last=False)
        
        self.cache[key] = (value, time.time() if ttl is None else time.time() + ttl)
    
    def delete(self, key: str) -> bool:
        """删除缓存"""
        if key in self.cache:
            del self.cache[key]
            return True
        return False
    
    def clear(self):
        """清空缓存"""
        self.cache.clear()
        self.hits = 0
        self.misses = 0
    
    def size(self) -> int:
        """缓存大小"""
        return len(self.cache)
    
    def hit_rate(self) -> float:
        """命中率"""
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0


class RedisCache:
    """L2 Redis缓存实现"""
    
    def __init__(self, host: str = "localhost", port: int = 6379, db: int = 0, 
                 password: Optional[str] = None, ttl: int = 3600, max_connections: int = 50):
        self.host = host
        self.port = port
        self.db = db
        self.password = password
        self.ttl = ttl
        self.max_connections = max_connections
        self.redis: Optional[aioredis.Redis] = None
        self.hits = 0
        self.misses = 0
    
    async def initialize(self):
        """初始化Redis连接"""
        self.redis = aioredis.from_url(
            f"redis://{self.host}:{self.port}/{self.db}",
            password=self.password,
            max_connections=self.max_connections,
            retry_on_timeout=True,
            socket_keepalive=True,
            socket_keepalive_options={}
        )
    
    async def get(self, key: str) -> Optional[Any]:
        """获取缓存"""
        if not self.redis:
            self.misses += 1
            return None
        
        try:
            value = await self.redis.get(key)
            if value is None:
                self.misses += 1
                return None
            
            # 反序列化数据
            if isinstance(value, bytes):
                value = pickle.loads(value)
            
            self.hits += 1
            return value
            
        except Exception as e:
            self.misses += 1
            raise CacheError(f"Redis获取缓存失败: {e}")
    
    async def set(self, key: str, value: Any, ttl: Optional[int] = None):
        """设置缓存"""
        if not self.redis:
            return
        
        try:
            # 序列化数据
            if not isinstance(value, bytes):
                serialized_value = pickle.dumps(value)
            else:
                serialized_value = value
            
            expire_time = ttl or self.ttl
            await self.redis.setex(key, expire_time, serialized_value)
            
        except Exception as e:
            raise CacheError(f"Redis设置缓存失败: {e}")
    
    async def delete(self, key: str) -> bool:
        """删除缓存"""
        if not self.redis:
            return False
        
        try:
            result = await self.redis.delete(key)
            return bool(result)
        except Exception:
            return False
    
    async def clear(self):
        """清空缓存"""
        if not self.redis:
            return
        
        try:
            await self.redis.flushdb()
            self.hits = 0
            self.misses = 0
        except Exception as e:
            raise CacheError(f"Redis清空缓存失败: {e}")
    
    async def exists(self, key: str) -> bool:
        """检查键是否存在"""
        if not self.redis:
            return False
        
        try:
            return bool(await self.redis.exists(key))
        except Exception:
            return False
    
    async def close(self):
        """关闭Redis连接"""
        if self.redis:
            await self.redis.close()
    
    def hit_rate(self) -> float:
        """命中率"""
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0


class DiskCache:
    """L3 磁盘缓存实现"""
    
    def __init__(self, path: str = "./cache", max_size: int = 1073741824, ttl: int = 86400):
        self.path = Path(path)
        self.max_size = max_size
        self.ttl = ttl
        self.cache = dc.Cache(str(self.path))
        self.hits = 0
        self.misses = 0
        
        # 确保目录存在
        self.path.mkdir(parents=True, exist_ok=True)
    
    def get(self, key: str) -> Optional[Any]:
        """获取缓存"""
        try:
            value = self.cache.get(key)
            if value is None:
                self.misses += 1
                return None
            
            # 检查是否过期
            expire_time = self.cache.get(f"{key}_expire", default=0)
            if time.time() > expire_time:
                self.delete(key)
                self.misses += 1
                return None
            
            self.hits += 1
            return value
            
        except Exception as e:
            self.misses += 1
            raise CacheError(f"磁盘缓存获取失败: {e}")
    
    def set(self, key: str, value: Any, ttl: Optional[int] = None):
        """设置缓存"""
        try:
            expire_time = time.time() + (ttl or self.ttl)
            
            self.cache[key] = value
            self.cache[f"{key}_expire"] = expire_time
            
            # 检查缓存大小限制
            self._enforce_size_limit()
            
        except Exception as e:
            raise CacheError(f"磁盘缓存设置失败: {e}")
    
    def delete(self, key: str) -> bool:
        """删除缓存"""
        try:
            self.cache.delete(key)
            self.cache.delete(f"{key}_expire")
            return True
        except Exception:
            return False
    
    def clear(self):
        """清空缓存"""
        try:
            self.cache.clear()
            self.hits = 0
            self.misses = 0
        except Exception as e:
            raise CacheError(f"磁盘缓存清空失败: {e}")
    
    def _enforce_size_limit(self):
        """强制执行大小限制"""
        current_size = self.cache.volume()
        
        if current_size > self.max_size:
            # 按访问时间排序，删除最旧的项
            items = list(self.cache.iterkeys())
            
            for key in items:
                if current_size <= self.max_size:
                    break
                
                self.delete(key)
                current_size = self.cache.volume()
    
    def size(self) -> int:
        """缓存大小"""
        return self.cache.volume()
    
    def count(self) -> int:
        """缓存项数量"""
        return len(self.cache)
    
    def hit_rate(self) -> float:
        """命中率"""
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0


class CacheManager:
    """多级缓存管理器"""
    
    def __init__(self, config: Settings):
        self.config = config
        self.l1_cache: Optional[MemoryCache] = None
        self.l2_cache: Optional[RedisCache] = None
        self.l3_cache: Optional[DiskCache] = None
        
        # Prometheus指标
        self.cache_operations = Counter(
            'webdav_cache_operations_total',
            'Total cache operations',
            ['operation', 'level', 'result']
        )
        
        self.cache_duration = Histogram(
            'webdav_cache_operation_duration_seconds',
            'Cache operation duration',
            ['operation', 'level']
        )
        
        self.cache_hit_rate = Gauge(
            'webdav_cache_hit_rate',
            'Cache hit rate by level',
            ['level']
        )
    
    async def initialize(self):
        """初始化缓存管理器"""
        # 初始化L1内存缓存
        if self.config.cache.l1_enabled:
            self.l1_cache = MemoryCache(
                max_size=self.config.cache.l1_max_size,
                ttl=self.config.cache.l1_ttl
            )
        
        # 初始化L2 Redis缓存
        if self.config.cache.l2_enabled:
            self.l2_cache = RedisCache(
                host=self.config.cache.l2_host,
                port=self.config.cache.l2_port,
                db=self.config.cache.l2_db,
                password=self.config.cache.l2_password,
                ttl=self.config.cache.l2_ttl,
                max_connections=self.config.cache.l2_max_connections
            )
            await self.l2_cache.initialize()
        
        # 初始化L3磁盘缓存
        if self.config.cache.l3_enabled:
            self.l3_cache = DiskCache(
                path=self.config.cache.l3_path,
                max_size=self.config.cache.l3_max_size,
                ttl=self.config.cache.l3_ttl
            )
    
    def get_cache_key(self, request: web.Request) -> str:
        """生成缓存键"""
        key_data = f"{request.method}:{request.path}:{dict(request.headers)}"
        return hashlib.md5(key_data.encode()).hexdigest()
    
    async def get(self, key: str) -> Optional[Any]:
        """获取缓存 - 多级查找"""
        start_time = time.time()
        
        # L1缓存查找
        if self.l1_cache:
            value = self.l1_cache.get(key)
            if value is not None:
                duration = time.time() - start_time
                self.cache_operations.labels(operation='get', level='L1', result='hit').inc()
                self.cache_duration.labels(operation='get', level='L1').observe(duration)
                return value
        
        # L2缓存查找
        if self.l2_cache:
            try:
                value = await self.l2_cache.get(key)
                if value is not None:
                    # 回写到L1缓存
                    if self.l1_cache:
                        self.l1_cache.set(key, value)
                    
                    duration = time.time() - start_time
                    self.cache_operations.labels(operation='get', level='L2', result='hit').inc()
                    self.cache_duration.labels(operation='get', level='L2').observe(duration)
                    return value
            except CacheError:
                pass
        
        # L3缓存查找
        if self.l3_cache:
            try:
                value = self.l3_cache.get(key)
                if value is not None:
                    # 回写到上层缓存
                    if self.l2_cache:
                        await self.l2_cache.set(key, value)
                    if self.l1_cache:
                        self.l1_cache.set(key, value)
                    
                    duration = time.time() - start_time
                    self.cache_operations.labels(operation='get', level='L3', result='hit').inc()
                    self.cache_duration.labels(operation='get', level='L3').observe(duration)
                    return value
            except CacheError:
                pass
        
        # 缓存未命中
        duration = time.time() - start_time
        self.cache_operations.labels(operation='get', level='any', result='miss').inc()
        return None
    
    async def set(self, key: str, value: Any, ttl: Optional[int] = None):
        """设置缓存 - 多级存储"""
        start_time = time.time()
        
        # L1缓存
        if self.l1_cache:
            self.l1_cache.set(key, value, ttl)
            self.cache_operations.labels(operation='set', level='L1', result='success').inc()
        
        # L2缓存
        if self.l2_cache:
            try:
                await self.l2_cache.set(key, value, ttl)
                self.cache_operations.labels(operation='set', level='L2', result='success').inc()
            except CacheError:
                self.cache_operations.labels(operation='set', level='L2', result='error').inc()
        
        # L3缓存
        if self.l3_cache:
            try:
                self.l3_cache.set(key, value, ttl)
                self.cache_operations.labels(operation='set', level='L3', result='success').inc()
            except CacheError:
                self.cache_operations.labels(operation='set', level='L3', result='error').inc()
        
        duration = time.time() - start_time
        self.cache_duration.labels(operation='set', level='any').observe(duration)
    
    async def delete(self, key: str) -> bool:
        """删除缓存"""
        success = False
        
        # L1缓存删除
        if self.l1_cache and self.l1_cache.delete(key):
            success = True
            self.cache_operations.labels(operation='delete', level='L1', result='success').inc()
        
        # L2缓存删除
        if self.l2_cache:
            if await self.l2_cache.delete(key):
                success = True
                self.cache_operations.labels(operation='delete', level='L2', result='success').inc()
        
        # L3缓存删除
        if self.l3_cache and self.l3_cache.delete(key):
            success = True
            self.cache_operations.labels(operation='delete', level='L3', result='success').inc()
        
        if not success:
            self.cache_operations.labels(operation='delete', level='any', result='miss').inc()
        
        return success
    
    async def clear_all(self):
        """清空所有缓存"""
        if self.l1_cache:
            self.l1_cache.clear()
        
        if self.l2_cache:
            await self.l2_cache.clear()
        
        if self.l3_cache:
            self.l3_cache.clear()
        
        self.cache_operations.labels(operation='clear', level='any', result='success').inc()
    
    def is_response_cacheable(self, request: web.Request, response: web.Response) -> bool:
        """判断响应是否可缓存"""
        # 不缓存的HTTP方法
        if request.method not in ['GET', 'HEAD']:
            return False
        
        # 不缓存的状态码
        if response.status not in [200, 301, 302, 304]:
            return False
        
        # 不缓存的响应头
        no_cache_headers = [
            'Cache-Control: no-cache',
            'Cache-Control: no-store',
            'Cache-Control: private'
        ]
        
        for header in response.headers:
            if header in no_cache_headers:
                return False
        
        return True
    
    def should_cache_response(self, request: web.Request, response: web.Response) -> bool:
        """判断是否应该缓存响应"""
        # 检查响应大小
        content_length = response.headers.get('Content-Length')
        if content_length and int(content_length) > 10 * 1024 * 1024:  # 大于10MB
            return False
        
        # 检查缓存控制头
        cache_control = response.headers.get('Cache-Control', '').lower()
        if 'no-cache' in cache_control or 'no-store' in cache_control:
            return False
        
        # 检查ETag存在（静态内容通常有ETag）
        if 'ETag' in response.headers:
            return True
        
        # 默认缓存GET和HEAD请求
        return request.method in ['GET', 'HEAD']
    
    async def check_cache_hit(self, request: web.Request) -> bool:
        """检查是否是缓存命中"""
        key = self.get_cache_key(request)
        
        # 检查L1缓存
        if self.l1_cache and self.l1_cache.get(key) is not None:
            return True
        
        # 检查L2缓存
        if self.l2_cache and await self.l2_cache.exists(key):
            return True
        
        # 检查L3缓存
        if self.l3_cache and self.l3_cache.get(key) is not None:
            return True
        
        return False
    
    async def cleanup_expired(self):
        """清理过期缓存"""
        # L1缓存不需要额外清理（自动清理过期项）
        
        # L2 Redis缓存由Redis自动清理
        
        # L3磁盘缓存需要手动清理过期项
        if self.l3_cache:
            try:
                current_time = time.time()
                keys_to_delete = []
                
                for key in self.l3_cache.cache.iterkeys():
                    if isinstance(key, str) and not key.endswith('_expire'):
                        expire_time = self.l3_cache.cache.get(f"{key}_expire", default=0)
                        if current_time > expire_time:
                            keys_to_delete.append(key)
                
                for key in keys_to_delete:
                    self.l3_cache.delete(key)
                
                if keys_to_delete:
                    print(f"清理了 {len(keys_to_delete)} 个过期的磁盘缓存项")
                
            except Exception as e:
                print(f"清理过期磁盘缓存时出错: {e}")
    
    async def get_stats(self) -> Dict[str, Any]:
        """获取缓存统计信息"""
        stats = {
            "l1": {},
            "l2": {},
            "l3": {}
        }
        
        # L1缓存统计
        if self.l1_cache:
            stats["l1"] = {
                "enabled": True,
                "size": self.l1_cache.size(),
                "hit_rate": self.l1_cache.hit_rate(),
                "max_size": self.l1_cache.max_size,
                "ttl": self.l1_cache.ttl
            }
        else:
            stats["l1"]["enabled"] = False
        
        # L2缓存统计
        if self.l2_cache:
            try:
                redis_info = await self.l2_cache.redis.info()
                stats["l2"] = {
                    "enabled": True,
                    "hit_rate": self.l2_cache.hit_rate(),
                    "connected_clients": redis_info.get("connected_clients", 0),
                    "used_memory_human": redis_info.get("used_memory_human", "N/A"),
                    "keyspace_hits": redis_info.get("keyspace_hits", 0),
                    "keyspace_misses": redis_info.get("keyspace_misses", 0)
                }
            except Exception:
                stats["l2"]["enabled"] = True
                stats["l2"]["error"] = "Redis连接失败"
        else:
            stats["l2"]["enabled"] = False
        
        # L3缓存统计
        if self.l3_cache:
            stats["l3"] = {
                "enabled": True,
                "size": self.l3_cache.size(),
                "count": self.l3_cache.count(),
                "hit_rate": self.l3_cache.hit_rate(),
                "max_size": self.l3_cache.max_size,
                "path": str(self.l3_cache.path)
            }
        else:
            stats["l3"]["enabled"] = False
        
        # 更新Prometheus指标
        self._update_prometheus_metrics()
        
        return stats
    
    def _update_prometheus_metrics(self):
        """更新Prometheus指标"""
        if self.l1_cache:
            self.cache_hit_rate.labels(level='L1').set(self.l1_cache.hit_rate())
        
        if self.l2_cache:
            self.cache_hit_rate.labels(level='L2').set(self.l2_cache.hit_rate())
        
        if self.l3_cache:
            self.cache_hit_rate.labels(level='L3').set(self.l3_cache.hit_rate())
    
    async def health_check(self) -> bool:
        """健康检查"""
        try:
            # 检查L2缓存
            if self.l2_cache and self.l2_cache.redis:
                await self.l2_cache.redis.ping()
            
            # 检查L3缓存
            if self.l3_cache:
                test_key = "health_check_test"
                self.l3_cache.set(test_key, "test", ttl=60)
                value = self.l3_cache.get(test_key)
                self.l3_cache.delete(test_key)
                
                if value != "test":
                    return False
            
            return True
            
        except Exception:
            return False
    
    async def shutdown(self):
        """关闭缓存管理器"""
        # 关闭Redis连接
        if self.l2_cache:
            await self.l2_cache.close()
        
        # 关闭磁盘缓存
        if self.l3_cache:
            self.l3_cache.cache.close()
