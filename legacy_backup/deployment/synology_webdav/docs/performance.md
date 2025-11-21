# 性能优化和负载均衡指南

## 性能架构概览

群晖NAS WebDAV中转服务采用多层性能优化策略，通过缓存、连接池、负载均衡等技术实现高性能。

## 性能优化架构

```
┌─────────────────────────────────────────────────────────────┐
│                    客户端优化 (Client Optimization)           │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   连接复用    │  │   压缩传输    │  │   批量操作    │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                   负载均衡层 (Load Balancing)                 │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   Nginx LB   │  │  HAProxy   │  │  LVS    │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                   应用优化 (Application Optimization)         │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   异步IO     │  │   连接池     │  │   批处理     │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                   缓存层优化 (Cache Optimization)             │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   L1缓存     │  │   L2缓存     │  │   L3缓存     │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                   网络优化 (Network Optimization)             │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   TCP优化    │  │   HTTP/2    │  │   Keep-Alive │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
```

## 1. 应用层性能优化

### 1.1 异步架构优化

#### 异步WebDAV代理实现
```python
import asyncio
import aiohttp
from aiohttp import web
import uvloop  # 高性能事件循环

class AsyncWebDAVProxy:
    def __init__(self, config):
        self.config = config
        self.session = None
        self.connection_pool = aiohttp.TCPConnector(
            limit=100,           # 总连接池大小
            limit_per_host=10,   # 每个主机的连接限制
            ttl_dns_cache=300,   # DNS缓存TTL
            use_dns_cache=True,
            keepalive_timeout=30,
            enable_cleanup_closed=True
        )
        self.timeout = aiohttp.ClientTimeout(total=30)
    
    async def initialize(self):
        """初始化异步组件"""
        # 使用uvloop提升性能
        asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
        
        # 创建HTTP会话
        self.session = aiohttp.ClientSession(
            connector=self.connection_pool,
            timeout=self.timeout,
            headers={'User-Agent': 'WebDAV-Proxy/1.0'}
        )
    
    async def handle_request(self, request):
        """异步处理WebDAV请求"""
        try:
            # 1. 预验证
            if not await self.pre_validate(request):
                return web.Response(status=401, text="Unauthorized")
            
            # 2. 缓存检查
            cache_key = self.get_cache_key(request)
            cached_response = await self.get_from_cache(cache_key)
            
            if cached_response:
                return cached_response
            
            # 3. 异步转发
            response = await self.forward_request_async(request)
            
            # 4. 缓存响应
            if response.status == 200:
                await self.cache_response(cache_key, response)
            
            return response
            
        except asyncio.TimeoutError:
            return web.Response(status=504, text="Gateway Timeout")
        except Exception as e:
            logger.error(f"Request handling error: {e}")
            return web.Response(status=500, text="Internal Server Error")
    
    async def forward_request_async(self, request):
        """异步转发请求"""
        # 构建目标URL
        target_url = f"{self.config.target_base_url}{request.path}"
        
        # 准备请求参数
        request_data = {
            'url': target_url,
            'method': request.method,
            'headers': dict(request.headers),
            'data': await request.read() if request.can_read_body else None
        }
        
        # 异步发送请求
        async with self.session.request(**request_data) as response:
            # 读取响应内容
            response_data = await response.read()
            
            # 构建响应
            return web.Response(
                body=response_data,
                status=response.status,
                headers=dict(response.headers)
            )
```

#### 批量操作优化
```python
class BatchProcessor:
    def __init__(self, config):
        self.config = config
        self.batch_size = config.get('batch_size', 100)
        self.max_concurrent = config.get('max_concurrent', 10)
        self.semaphore = asyncio.Semaphore(self.max_concurrent)
    
    async def batch_upload(self, files):
        """批量上传文件"""
        # 将文件分批处理
        batches = [files[i:i + self.batch_size] 
                  for i in range(0, len(files), self.batch_size)]
        
        results = []
        for batch in batches:
            # 并发处理每批文件
            tasks = [self.upload_single_file(file) for file in batch]
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)
            results.extend(batch_results)
            
            # 控制并发数量
            await asyncio.sleep(0.1)
        
        return results
    
    async def upload_single_file(self, file):
        """上传单个文件"""
        async with self.semaphore:
            try:
                # 实现文件上传逻辑
                return await self._upload_file(file)
            except Exception as e:
                return {'error': str(e), 'file': file}
```

### 1.2 内存管理和优化

#### 内存池管理
```python
import gc
from memory_profiler import profile

class MemoryManager:
    def __init__(self):
        self.memory_pools = {
            'small': [],    # < 1KB
            'medium': [],   # 1KB - 64KB
            'large': []     # > 64KB
        }
        self.max_pool_size = {
            'small': 1000,
            'medium': 100,
            'large': 10
        }
    
    def get_buffer(self, size):
        """获取内存缓冲区"""
        pool_type = self.get_pool_type(size)
        
        if self.memory_pools[pool_type]:
            return self.memory_pools[pool_type].pop()
        else:
            return bytearray(size)
    
    def return_buffer(self, buffer, pool_type):
        """归还内存缓冲区"""
        if len(self.memory_pools[pool_type]) < self.max_pool_size[pool_type]:
            self.memory_pools[pool_type].append(buffer)
        else:
            # 清理多余的缓冲区
            del buffer
            gc.collect()
    
    def get_pool_type(self, size):
        """确定内存池类型"""
        if size < 1024:
            return 'small'
        elif size < 65536:
            return 'medium'
        else:
            return 'large'
    
    def optimize_memory(self):
        """内存优化"""
        # 强制垃圾回收
        gc.collect()
        
        # 清理内存池
        for pool_type in self.memory_pools:
            if len(self.memory_pools[pool_type]) > self.max_pool_size[pool_type]:
                self.memory_pools[pool_type] = \
                    self.memory_pools[pool_type][-self.max_pool_size[pool_type]:]
        
        # 记录内存使用情况
        self.log_memory_usage()
    
    def log_memory_usage(self):
        """记录内存使用情况"""
        import psutil
        process = psutil.Process()
        memory_info = process.memory_info()
        
        logger.info(f"Memory Usage: RSS={memory_info.rss / 1024 / 1024:.2f}MB, "
                   f"VMS={memory_info.vms / 1024 / 1024:.2f}MB")
```

## 2. 缓存层优化

### 2.1 多级缓存策略

#### 缓存实现
```python
import redis
import pickle
import hashlib
from functools import wraps

class MultiLevelCache:
    def __init__(self, config):
        self.l1_cache = {}  # 内存缓存
        self.l2_cache = redis.Redis(
            host=config['redis_host'],
            port=config['redis_port'],
            db=config['redis_db'],
            password=config.get('redis_password'),
            decode_responses=False
        )
        self.l3_cache_path = config['disk_cache_path']
        
        # 缓存配置
        self.l1_max_size = config.get('l1_max_size', 1000)
        self.l1_ttl = config.get('l1_ttl', 300)  # 5分钟
        self.l2_ttl = config.get('l2_ttl', 3600)  # 1小时
        self.l3_ttl = config.get('l3_ttl', 86400)  # 24小时
    
    def get_cache_key(self, request):
        """生成缓存键"""
        key_data = f"{request.method}:{request.path}:{hash(str(request.headers))}"
        return hashlib.md5(key_data.encode()).hexdigest()
    
    async def get(self, key):
        """获取缓存 - 多级查找"""
        # L1 缓存 (内存)
        if key in self.l1_cache:
            value, timestamp = self.l1_cache[key]
            if time.time() - timestamp < self.l1_ttl:
                return value
            else:
                del self.l1_cache[key]
        
        # L2 缓存 (Redis)
        try:
            value = self.l2_cache.get(key)
            if value:
                deserialized = pickle.loads(value)
                # 回写到L1缓存
                await self._set_l1_cache(key, deserialized)
                return deserialized
        except Exception as e:
            logger.warning(f"Redis cache error: {e}")
        
        # L3 缓存 (磁盘)
        disk_value = await self._get_disk_cache(key)
        if disk_value:
            # 回写到上层缓存
            await self._set_l2_cache(key, disk_value)
            await self._set_l1_cache(key, disk_value)
            return disk_value
        
        return None
    
    async def set(self, key, value, ttl=None):
        """设置缓存 - 多级存储"""
        # L1 缓存
        await self._set_l1_cache(key, value)
        
        # L2 缓存
        await self._set_l2_cache(key, value, ttl or self.l2_ttl)
        
        # L3 缓存
        await self._set_disk_cache(key, value, ttl or self.l3_ttl)
    
    async def _set_l1_cache(self, key, value):
        """设置L1缓存"""
        # 内存使用超过限制时清理
        if len(self.l1_cache) >= self.l1_max_size:
            # LRU清理策略
            oldest_key = min(self.l1_cache.keys(), 
                           key=lambda k: self.l1_cache[k][1])
            del self.l1_cache[oldest_key]
        
        self.l1_cache[key] = (value, time.time())
    
    async def _set_l2_cache(self, key, value, ttl):
        """设置L2缓存"""
        try:
            serialized = pickle.dumps(value)
            self.l2_cache.setex(key, ttl, serialized)
        except Exception as e:
            logger.warning(f"Redis set error: {e}")
    
    async def _get_disk_cache(self, key):
        """获取L3缓存"""
        try:
            cache_file = os.path.join(self.l3_cache_path, f"{key}.cache")
            if os.path.exists(cache_file):
                with open(cache_file, 'rb') as f:
                    data = pickle.load(f)
                    if time.time() - data['timestamp'] < self.l3_ttl:
                        return data['value']
                    else:
                        os.remove(cache_file)
        except Exception as e:
            logger.warning(f"Disk cache error: {e}")
        return None
```

#### 缓存预热
```python
class CacheWarmer:
    def __init__(self, cache_manager):
        self.cache = cache_manager
        self.preload_paths = [
            '/webdav/common/',
            '/webdav/admin/',
            '/webdav/public/'
        ]
    
    async def warm_up_cache(self):
        """缓存预热"""
        logger.info("Starting cache warm-up...")
        
        # 预加载常见路径
        for path in self.preload_paths:
            await self._preload_path(path)
        
        # 预加载用户数据
        await self._preload_user_data()
        
        logger.info("Cache warm-up completed")
    
    async def _preload_path(self, path):
        """预加载路径缓存"""
        try:
            # 模拟获取目录内容请求
            response = await self._fetch_directory_content(path)
            cache_key = self.cache.get_cache_key_for_path(path)
            await self.cache.set(cache_key, response)
        except Exception as e:
            logger.warning(f"Failed to preload path {path}: {e}")
    
    async def _preload_user_data(self):
        """预加载用户数据"""
        try:
            # 获取活跃用户列表
            users = await self._get_active_users()
            
            # 为每个用户预加载个人数据
            for user in users:
                user_paths = [f"/webdav/users/{user['id']}/"]
                for path in user_paths:
                    await self._preload_path(path)
        except Exception as e:
            logger.warning(f"Failed to preload user data: {e}")
```

### 2.2 缓存优化策略

#### 智能缓存策略
```python
class IntelligentCache:
    def __init__(self):
        self.access_patterns = {}
        self.cache_hits = 0
        self.cache_misses = 0
    
    def should_cache(self, request):
        """智能判断是否应该缓存"""
        # 1. 方法过滤
        if request.method not in ['GET', 'HEAD']:
            return False
        
        # 2. 路径过滤
        if any(pattern in request.path for pattern in ['/temp/', '/cache/']):
            return False
        
        # 3. 访问频率分析
        access_count = self.access_patterns.get(request.path, 0)
        self.access_patterns[request.path] = access_count + 1
        
        # 访问频率高才缓存
        return access_count > 5
    
    def get_cache_ttl(self, request, response):
        """动态确定缓存TTL"""
        # 基于HTTP状态码
        status_ttl_map = {
            200: 3600,   # 1小时
            301: 86400,  # 24小时
            404: 300,    # 5分钟
            500: 60      # 1分钟
        }
        
        base_ttl = status_ttl_map.get(response.status, 300)
        
        # 基于内容大小调整
        content_length = response.headers.get('Content-Length', 0)
        if content_length:
            content_length = int(content_length)
            if content_length > 10 * 1024 * 1024:  # > 10MB
                base_ttl *= 2  # 大文件缓存更久
        
        # 基于访问模式调整
        access_count = self.access_patterns.get(request.path, 0)
        if access_count > 100:
            base_ttl *= 2  # 热点数据缓存更久
        
        return min(base_ttl, 86400)  # 最大24小时
```

## 3. 负载均衡配置

### 3.1 Nginx负载均衡

#### WebDAV负载均衡配置
```nginx
# /etc/nginx/conf.d/webdav_upstream.conf

upstream webdav_backend {
    # 权重负载均衡
    server 192.168.1.10:8080 weight=3 max_fails=3 fail_timeout=30s;
    server 192.168.1.11:8080 weight=2 max_fails=3 fail_timeout=30s;
    server 192.168.1.12:8080 weight=1 max_fails=3 fail_timeout=30s;
    
    # 备用服务器
    server 192.168.1.20:8080 backup;
    
    # 连接保持
    keepalive 32;
    keepalive_requests 100;
    keepalive_timeout 60s;
}

# WebDAV负载均衡配置
server {
    listen 80;
    listen 443 ssl http2;
    server_name webdav.yourdomain.com;
    
    # SSL配置
    ssl_certificate /etc/ssl/certs/webdav.crt;
    ssl_certificate_key /etc/ssl/private/webdav.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-RSA-AES256-GCM-SHA384:ECDHE-RSA-AES128-GCM-SHA256;
    ssl_prefer_server_ciphers off;
    
    # HTTP/2优化
    http2_max_field_size 16k;
    http2_max_header_size 32k;
    
    # WebDAV特定配置
    location /webdav/ {
        # 负载均衡
        proxy_pass http://webdav_backend;
        proxy_next_upstream error timeout invalid_header http_500 http_502 http_503 http_504;
        proxy_next_upstream_tries 3;
        proxy_next_upstream_timeout 10s;
        
        # 连接优化
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # WebDAV方法支持
        proxy_set_header Destination $http_destination;
        proxy_set_header Range $http_range;
        proxy_set_header Content-Range $http_content_range;
        
        # 超时设置
        proxy_connect_timeout 5s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
        
        # 缓冲区设置
        proxy_buffering on;
        proxy_buffer_size 4k;
        proxy_buffers 8 4k;
        proxy_busy_buffers_size 8k;
        
        # 客户端请求限制
        client_max_body_size 100M;
        client_body_buffer_size 1M;
        
        # 压缩设置
        gzip on;
        gzip_vary on;
        gzip_min_length 1024;
        gzip_comp_level 6;
        gzip_types
            text/plain
            text/css
            text/xml
            text/javascript
            application/xml
            application/xml+rss
            application/json;
    }
    
    # 健康检查端点
    location /health {
        access_log off;
        return 200 "healthy\n";
        add_header Content-Type text/plain;
    }
    
    # 性能监控
    location /nginx_status {
        stub_status on;
        access_log off;
        allow 127.0.0.1;
        allow 192.168.1.0/24;
        deny all;
    }
}
```

### 3.2 HAProxy负载均衡

#### HAProxy配置文件
```bash
# /etc/haproxy/haproxy.cfg

global
    log stdout local0
    chroot /var/lib/haproxy
    stats socket /run/haproxy/admin.sock mode 660 level admin
    stats timeout 30s
    user haproxy
    group haproxy
    daemon
    
    # 性能调优
    nbproc 4
    cpu-map 1 0
    cpu-map 2 1
    cpu-map 3 2
    cpu-map 4 3

defaults
    mode http
    log global
    option httplog
    option dontlognull
    option redispatch
    retries 3
    timeout connect 5000
    timeout client 50000
    timeout server 50000
    
    # 负载均衡算法
    balance roundrobin
    
    # 连接复用
    option httpclose
    option http-server-close
    option forceclose
    
    # 压缩
    compression algo gzip
    compression type text/plain text/css application/json

frontend webdav_frontend
    bind *:80
    bind *:443 ssl crt /etc/ssl/certs/webdav.pem
    redirect scheme https if !{ ssl_fc }
    
    # WebDAV路径路由
    acl is_webdav path_beg /webdav/
    use_backend webdav_backend if is_webdav
    default_backend webdav_backend

backend webdav_backend
    option httpchk GET /health
    http-check expect status 200
    
    # 服务器配置
    server webdav1 192.168.1.10:8080 check inter 5s rise 2 fall 3
    server webdav2 192.168.1.11:8080 check inter 5s rise 2 fall 3
    server webdav3 192.168.1.12:8080 check inter 5s rise 2 fall 3
    
    # 备用服务器
    server webdav_backup 192.168.1.20:8080 check backup
    
    # 连接优化
    option httpclose
    option http-server-close
    option forceclose

# 统计页面
listen stats
    bind *:8080
    stats enable
    stats uri /haproxy_stats
    stats refresh 30s
    stats admin if TRUE
```

### 3.3 Python负载均衡实现

#### 智能负载均衡器
```python
import asyncio
import aiohttp
from collections import defaultdict, deque
import time

class SmartLoadBalancer:
    def __init__(self, backends):
        self.backends = backends
        self.current_weights = {backend: 1.0 for backend in backends}
        self.request_counts = defaultdict(int)
        self.response_times = defaultdict(deque)
        self.health_status = {backend: True for backend in backends}
        
        # 性能参数
        self.max_response_time = 5.0  # 秒
        self.health_check_interval = 30  # 秒
        self.max_requests_per_minute = 1000
    
    async def select_backend(self, request):
        """智能选择后端服务器"""
        # 1. 健康检查
        healthy_backends = await self.get_healthy_backends()
        if not healthy_backends:
            raise ServiceUnavailableException("No healthy backends available")
        
        # 2. 负载均衡算法
        if self.should_use_weighted_round_robin():
            return self.weighted_round_robin(healthy_backends)
        elif self.should_use_least_connections():
            return self.least_connections(healthy_backends)
        else:
            return self.response_time_based(healthy_backends)
    
    def weighted_round_robin(self, backends):
        """加权轮询算法"""
        total_weight = sum(self.current_weights[b] for b in backends)
        
        # 随机选择权重范围
        import random
        random_weight = random.uniform(0, total_weight)
        
        current_sum = 0
        for backend in backends:
            current_sum += self.current_weights[backend]
            if current_sum >= random_weight:
                # 更新权重
                self.current_weights[backend] -= 1
                
                # 重置权重
                for b in backends:
                    self.current_weights[b] = min(
                        self.current_weights[b] + 0.1, 1.0
                    )
                
                return backend
        
        return backends[0]
    
    def least_connections(self, backends):
        """最少连接算法"""
        return min(backends, key=lambda b: self.request_counts[b])
    
    def response_time_based(self, backends):
        """基于响应时间的算法"""
        best_backend = backends[0]
        best_score = float('inf')
        
        for backend in backends:
            # 计算平均响应时间
            recent_times = list(self.response_times[backend])
            if recent_times:
                avg_response_time = sum(recent_times) / len(recent_times)
            else:
                avg_response_time = 0
            
            # 计算负载分数 (连接数 + 响应时间权重)
            score = (self.request_counts[backend] * 0.5 + 
                    avg_response_time * 0.5)
            
            if score < best_score:
                best_score = score
                best_backend = backend
        
        return best_backend
    
    async def get_healthy_backends(self):
        """获取健康的后端服务器"""
        healthy = []
        for backend in self.backends:
            if self.health_status[backend]:
                healthy.append(backend)
        return healthy
    
    async def health_check(self):
        """定期健康检查"""
        while True:
            for backend in self.backends:
                try:
                    async with aiohttp.ClientSession() as session:
                        async with session.get(f"{backend}/health", 
                                              timeout=aiohttp.ClientTimeout(total=5)) as resp:
                            if resp.status == 200:
                                if not self.health_status[backend]:
                                    logger.info(f"Backend {backend} is now healthy")
                                self.health_status[backend] = True
                            else:
                                logger.warning(f"Backend {backend} health check failed: {resp.status}")
                                self.health_status[backend] = False
                except Exception as e:
                    logger.error(f"Health check error for {backend}: {e}")
                    self.health_status[backend] = False
            
            await asyncio.sleep(self.health_check_interval)
    
    def record_request(self, backend, response_time):
        """记录请求统计"""
        self.request_counts[backend] += 1
        
        # 记录响应时间
        self.response_times[backend].append(response_time)
        
        # 保持最近100次的响应时间记录
        if len(self.response_times[backend]) > 100:
            self.response_times[backend].popleft()
```

## 4. 网络层优化

### 4.1 TCP优化

#### 内核参数优化
```bash
# /etc/sysctl.d/99-webdav-performance.conf

# TCP连接优化
net.core.somaxconn = 65535
net.core.netdev_max_backlog = 5000
net.core.rmem_default = 262144
net.core.rmem_max = 16777216
net.core.wmem_default = 262144
net.core.wmem_max = 16777216

# TCP缓冲区优化
net.ipv4.tcp_rmem = 4096 65536 16777216
net.ipv4.tcp_wmem = 4096 65536 16777216

# TCP连接管理
net.ipv4.tcp_fin_timeout = 30
net.ipv4.tcp_keepalive_time = 300
net.ipv4.tcp_keepalive_probes = 5
net.ipv4.tcp_keepalive_intvl = 15

# TCP拥塞控制
net.ipv4.tcp_congestion_control = bbr
net.core.default_qdisc = fq

# 网络设备队列
net.core.netdev_max_backlog = 30000

# 启用TCP时间戳
net.ipv4.tcp_timestamps = 1

# 启用TCP选择确认
net.ipv4.tcp_sack = 1

# 启用TCP窗口缩放
net.ipv4.tcp_window_scaling = 1

# 应用设置
sysctl -p /etc/sysctl.d/99-webdav-performance.conf
```

### 4.2 HTTP/2优化

#### Nginx HTTP/2配置
```nginx
server {
    listen 443 ssl http2;
    server_name webdav.yourdomain.com;
    
    # HTTP/2优化
    http2_max_field_size 16k;
    http2_max_header_size 32k;
    http2_max_requests 1000;
    
    # SSL会话缓存
    ssl_session_cache shared:SSL:10m;
    ssl_session_timeout 10m;
    ssl_session_tickets off;
    
    # OCSP装订
    ssl_stapling on;
    ssl_stapling_verify on;
    ssl_trusted_certificate /path/to/root_CA_cert_plus_intermediates;
    
    # 前端代理
    location / {
        proxy_pass http://webdav_backend;
        proxy_http_version 2.0;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

## 5. 性能监控

### 5.1 性能指标收集

#### 性能监控实现
```python
import time
import psutil
import asyncio
from prometheus_client import Counter, Histogram, Gauge, start_http_server

class PerformanceMonitor:
    def __init__(self):
        # Prometheus指标
        self.request_count = Counter('webdav_requests_total', 'Total requests', ['method', 'status'])
        self.request_duration = Histogram('webdav_request_duration_seconds', 'Request duration')
        self.active_connections = Gauge('webdav_active_connections', 'Active connections')
        self.cache_hit_rate = Gauge('webdav_cache_hit_rate', 'Cache hit rate')
        self.memory_usage = Gauge('webdav_memory_usage_bytes', 'Memory usage')
        
        # 内部统计
        self.cache_hits = 0
        self.cache_misses = 0
    
    async def collect_metrics(self):
        """收集性能指标"""
        while True:
            try:
                # 收集系统指标
                process = psutil.Process()
                memory_info = process.memory_info()
                
                self.memory_usage.set(memory_info.rss)
                
                # 计算缓存命中率
                total_cache_requests = self.cache_hits + self.cache_misses
                if total_cache_requests > 0:
                    hit_rate = self.cache_hits / total_cache_requests
                    self.cache_hit_rate.set(hit_rate)
                
                # 收集连接数统计
                connections = len(psutil.net_connections())
                self.active_connections.set(connections)
                
            except Exception as e:
                logger.error(f"Error collecting metrics: {e}")
            
            await asyncio.sleep(5)  # 每5秒收集一次
    
    def record_request(self, method, status, duration):
        """记录请求指标"""
        self.request_count.labels(method=method, status=status).inc()
        self.request_duration.observe(duration)
    
    def record_cache_hit(self, hit):
        """记录缓存命中"""
        if hit:
            self.cache_hits += 1
        else:
            self.cache_misses += 1
```

### 5.2 性能基准测试

#### 压力测试脚本
```python
import asyncio
import aiohttp
import time
import statistics
from concurrent.futures import ThreadPoolExecutor

class PerformanceBenchmark:
    def __init__(self, base_url, concurrent_users=10, total_requests=1000):
        self.base_url = base_url
        self.concurrent_users = concurrent_users
        self.total_requests = total_requests
        self.results = []
    
    async def run_benchmark(self):
        """运行性能基准测试"""
        print(f"Starting benchmark: {self.concurrent_users} users, {self.total_requests} requests")
        
        start_time = time.time()
        
        # 创建并发用户
        tasks = []
        for i in range(self.concurrent_users):
            task = asyncio.create_task(self.simulate_user(i))
            tasks.append(task)
        
        # 等待所有任务完成
        await asyncio.gather(*tasks)
        
        end_time = time.time()
        total_time = end_time - start_time
        
        # 生成报告
        self.generate_report(total_time)
    
    async def simulate_user(self, user_id):
        """模拟用户行为"""
        requests_per_user = self.total_requests // self.concurrent_users
        
        async with aiohttp.ClientSession() as session:
            for i in range(requests_per_user):
                await self.make_request(session, user_id, i)
    
    async def make_request(self, session, user_id, request_id):
        """发起请求"""
        start_time = time.time()
        
        try:
            async with session.get(f"{self.base_url}/webdav/test_file.txt") as response:
                await response.read()
                status = response.status
                
                end_time = time.time()
                duration = end_time - start_time
                
                self.results.append({
                    'user_id': user_id,
                    'request_id': request_id,
                    'status': status,
                    'duration': duration,
                    'success': status == 200
                })
        
        except Exception as e:
            end_time = time.time()
            duration = end_time - start_time
            
            self.results.append({
                'user_id': user_id,
                'request_id': request_id,
                'status': 0,
                'duration': duration,
                'success': False,
                'error': str(e)
            })
    
    def generate_report(self, total_time):
        """生成性能报告"""
        successful_requests = [r for r in self.results if r['success']]
        failed_requests = [r for r in self.results if not r['success']]
        
        # 计算统计指标
        if successful_requests:
            durations = [r['duration'] for r in successful_requests]
            
            report = {
                'total_requests': len(self.results),
                'successful_requests': len(successful_requests),
                'failed_requests': len(failed_requests),
                'success_rate': len(successful_requests) / len(self.results) * 100,
                'total_time': total_time,
                'requests_per_second': len(successful_requests) / total_time,
                'avg_response_time': statistics.mean(durations),
                'median_response_time': statistics.median(durations),
                'min_response_time': min(durations),
                'max_response_time': max(durations),
                'p95_response_time': statistics.quantiles(durations, n=20)[18],  # 95th percentile
                'p99_response_time': statistics.quantiles(durations, n=100)[98]   # 99th percentile
            }
            
            print("\n" + "="*50)
            print("PERFORMANCE BENCHMARK REPORT")
            print("="*50)
            print(f"Total Requests: {report['total_requests']}")
            print(f"Successful: {report['successful_requests']}")
            print(f"Failed: {report['failed_requests']}")
            print(f"Success Rate: {report['success_rate']:.2f}%")
            print(f"Total Time: {report['total_time']:.2f}s")
            print(f"Requests/Second: {report['requests_per_second']:.2f}")
            print(f"Avg Response Time: {report['avg_response_time']:.3f}s")
            print(f"Median Response Time: {report['median_response_time']:.3f}s")
            print(f"Min Response Time: {report['min_response_time']:.3f}s")
            print(f"Max Response Time: {report['max_response_time']:.3f}s")
            print(f"P95 Response Time: {report['p95_response_time']:.3f}s")
            print(f"P99 Response Time: {report['p99_response_time']:.3f}s")
            print("="*50)
        else:
            print("No successful requests to report")

if __name__ == "__main__":
    benchmark = PerformanceBenchmark(
        base_url="https://webdav.yourdomain.com",
        concurrent_users=20,
        total_requests=1000
    )
    
    asyncio.run(benchmark.run_benchmark())
```

---

## 性能优化最佳实践

### 1. 监控关键指标
- **响应时间**: P95 < 200ms, P99 < 500ms
- **吞吐量**: > 1000 requests/second
- **缓存命中率**: > 90%
- **错误率**: < 0.1%
- **资源使用**: CPU < 80%, 内存 < 85%

### 2. 优化策略优先级
1. **缓存优化** (最大性能提升)
2. **数据库优化**
3. **网络优化**
4. **应用层优化**
5. **基础设施优化**

### 3. 持续优化
- 定期进行性能基准测试
- 监控性能趋势
- 根据业务增长调整配置
- 实施自动化性能优化

### 4. 容量规划
- 监控资源使用趋势
- 预测容量需求
- 定期进行压力测试
- 制定扩容计划

通过实施这些性能优化策略，可以确保WebDAV中转服务在高并发和大数据量场景下保持稳定的性能表现。