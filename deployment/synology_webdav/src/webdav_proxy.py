#!/usr/bin/env python3
"""
WebDAV Proxy - 主要的WebDAV代理服务
提供高性能、安全的WebDAV代理和缓存服务
"""

import asyncio
import logging
import signal
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, Any, Optional

import aiohttp
import uvloop
from aiohttp import web, ClientTimeout, ClientSession
from aiohttp.web import Request, Response
from rich.console import Console
from rich.logging import RichHandler
from rich.panel import Panel

from .config import Settings, load_config
from .auth_manager import AuthManager
from .cache_manager import CacheManager
from .monitoring import MetricsCollector
from .load_balancer import LoadBalancer
from .utils.logger import setup_logging
from .utils.exceptions import WebDAVProxyError


class WebDAVProxy:
    """WebDAV代理主服务"""
    
    def __init__(self, config: Settings):
        self.config = config
        self.app: Optional[web.Application] = None
        self.session: Optional[ClientSession] = None
        
        # 核心组件
        self.auth_manager: Optional[AuthManager] = None
        self.cache_manager: Optional[CacheManager] = None
        self.metrics_collector: Optional[MetricsCollector] = None
        self.load_balancer: Optional[LoadBalancer] = None
        
        # 服务状态
        self.running = False
        self.startup_time = None
        
        # 性能统计
        self.request_count = 0
        self.error_count = 0
        self.total_response_time = 0.0
        
    async def initialize(self):
        """初始化服务组件"""
        console = Console()
        console.print(Panel.fit(
            "🚀 初始化WebDAV代理服务",
            subtitle="启动中...",
            style="bold blue"
        ))
        
        try:
            # 设置异步IO性能
            asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
            
            # 初始化HTTP会话
            connector = aiohttp.TCPConnector(
                limit=self.config.connection_pool_size,
                limit_per_host=self.config.connection_pool_per_host,
                ttl_dns_cache=300,
                use_dns_cache=True,
                keepalive_timeout=30,
                enable_cleanup_closed=True
            )
            
            timeout = ClientTimeout(
                total=self.config.request_timeout,
                connect=10,
                sock_read=self.config.socket_read_timeout
            )
            
            self.session = ClientSession(
                connector=connector,
                timeout=timeout,
                headers={'User-Agent': f'WebDAV-Proxy/{self.config.version}'}
            )
            
            # 初始化核心组件
            self.auth_manager = AuthManager(self.config)
            await self.auth_manager.initialize()
            
            self.cache_manager = CacheManager(self.config)
            await self.cache_manager.initialize()
            
            self.metrics_collector = MetricsCollector(self.config)
            await self.metrics_collector.initialize()
            
            self.load_balancer = LoadBalancer(self.config)
            await self.load_balancer.initialize()
            
            # 创建Web应用
            self.app = web.Application(
                client_max_size=self.config.max_request_size * 1024 * 1024,  # MB to bytes
                debug=self.config.debug
            )
            
            # 设置路由
            self.setup_routes()
            
            # 设置中间件
            self.setup_middleware()
            
            # 设置信号处理
            self.setup_signal_handlers()
            
            console.print("✅ 服务初始化完成", style="bold green")
            
        except Exception as e:
            console.print(f"❌ 服务初始化失败: {e}", style="bold red")
            raise
    
    def setup_routes(self):
        """设置WebDAV路由"""
        # WebDAV核心端点
        self.app.router.add_route('*', '/webdav/{path:.*}', self.handle_webdav_request)
        
        # API端点
        self.app.router.add_route('GET', '/health', self.health_check)
        self.app.router.add_route('GET', '/metrics', self.metrics_endpoint)
        self.app.router.add_route('GET', '/status', self.status_endpoint)
        
        # 管理端点
        self.app.router.add_route('GET', '/admin/cache/stats', self.cache_stats)
        self.app.router.add_route('POST', '/admin/cache/clear', self.clear_cache)
        self.app.router.add_route('GET', '/admin/auth/users', self.list_users)
        
        # 静态文件
        self.app.router.add_static('/static', self.config.static_path)
        
        # CORS设置
        if self.config.cors_enabled:
            from aiohttp_cors import setup, ResourceOptions
            cors = setup(self.app, defaults={
                "*": ResourceOptions(
                    allow_credentials=True,
                    expose_headers="*",
                    allow_headers="*",
                    allow_methods="*"
                )
            })
            
            # 为所有资源添加CORS
            for resource in self.app.router.resources():
                cors.add(resource)
    
    def setup_middleware(self):
        """设置中间件"""
        
        @web.middleware
        async def cors_middleware(request, handler):
            """CORS中间件"""
            response = await handler(request)
            response.headers['Access-Control-Allow-Origin'] = '*'
            response.headers['Access-Control-Allow-Methods'] = 'GET, POST, PUT, DELETE, PROPFIND, MKCOL, MOVE, COPY'
            response.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, Depth, Destination'
            return response
        
        @web.middleware
        async def auth_middleware(request, handler):
            """认证中间件"""
            # 跳过认证的路径
            if request.path.startswith(('/health', '/metrics', '/static')):
                return await handler(request)
            
            # 检查认证
            user = await self.auth_manager.authenticate_request(request)
            if not user:
                return web.Response(text="Unauthorized", status=401)
            
            request['user'] = user
            return await handler(request)
        
        @web.middleware
        async def logging_middleware(request, handler):
            """日志中间件"""
            start_time = asyncio.get_event_loop().time()
            
            try:
                response = await handler(request)
                
                # 记录请求
                end_time = asyncio.get_event_loop().time()
                duration = end_time - start_time
                
                self.log_request(request, response, duration)
                return response
                
            except Exception as e:
                self.logger.error(f"请求处理错误: {e}")
                return web.Response(text="Internal Server Error", status=500)
        
        @web.middleware
        async def rate_limit_middleware(request, handler):
            """限流中间件"""
            client_ip = request.remote
            
            if not await self.auth_manager.check_rate_limit(client_ip):
                return web.Response(text="Rate limit exceeded", status=429)
            
            return await handler(request)
        
        # 添加中间件到应用
        self.app.middlewares.append(cors_middleware)
        self.app.middlewares.append(logging_middleware)
        self.app.middlewares.append(auth_middleware)
        self.app.middlewares.append(rate_limit_middleware)
    
    async def handle_webdav_request(self, request: Request) -> Response:
        """处理WebDAV请求"""
        start_time = asyncio.get_event_loop().time()
        client_ip = request.remote
        user = request.get('user')
        
        try:
            # 1. 检查缓存
            cache_key = await self.cache_manager.get_cache_key(request)
            cached_response = await self.cache_manager.get(cache_key)
            
            if cached_response and self.cache_manager.is_response_cacheable(request, cached_response):
                self.logger.info(f"缓存命中: {request.method} {request.path}")
                return cached_response
            
            # 2. 选择后端服务器
            backend = await self.load_balancer.select_backend(request)
            if not backend:
                return web.Response(text="No backend available", status=503)
            
            # 3. 构建请求
            target_url = f"{backend.url}{request.path_qs}"
            request_data = await self.build_backend_request(request, target_url)
            
            # 4. 转发请求
            async with self.session.request(**request_data) as backend_response:
                response_data = await backend_response.read()
                
                # 5. 构建响应
                response = web.Response(
                    body=response_data,
                    status=backend_response.status,
                    headers=dict(backend_response.headers)
                )
                
                # 6. 缓存响应
                if self.cache_manager.should_cache_response(request, response):
                    await self.cache_manager.set(cache_key, response)
                
                # 7. 记录统计
                await self.record_metrics(request, response, start_time)
                
                return response
                
        except Exception as e:
            self.error_count += 1
            self.logger.error(f"WebDAV请求处理失败: {e}")
            return web.Response(text="Internal Server Error", status=500)
    
    async def build_backend_request(self, request: Request, target_url: str) -> Dict[str, Any]:
        """构建后端请求"""
        request_data = {
            'url': target_url,
            'method': request.method,
            'headers': dict(request.headers),
        }
        
        # 添加认证头
        user = request.get('user')
        if user and self.config.use_backend_auth:
            auth = await self.auth_manager.get_backend_auth(user)
            request_data['headers']['Authorization'] = f'Basic {auth}'
        
        # 添加WebDAV特定头
        if 'Destination' in request.headers:
            request_data['headers']['Destination'] = request.headers['Destination']
        
        if 'Depth' in request.headers:
            request_data['headers']['Depth'] = request.headers['Depth']
        
        if 'Content-Range' in request.headers:
            request_data['headers']['Content-Range'] = request.headers['Content-Range']
        
        # 读取请求体
        if request.can_read_body:
            request_data['data'] = await request.read()
        
        return request_data
    
    async def record_metrics(self, request: Request, response: Response, start_time: float):
        """记录性能指标"""
        end_time = asyncio.get_event_loop().time()
        duration = end_time - start_time
        
        self.request_count += 1
        self.total_response_time += duration
        
        # 记录Prometheus指标
        await self.metrics_collector.record_request(
            method=request.method,
            endpoint=request.path,
            status_code=response.status,
            duration=duration
        )
        
        # 记录缓存命中率
        cache_hit = await self.cache_manager.check_cache_hit(request)
        await self.metrics_collector.record_cache_hit(cache_hit)
    
    def log_request(self, request: Request, response: Response, duration: float):
        """记录请求日志"""
        user = request.get('user')
        user_id = user.id if user else 'anonymous'
        
        self.logger.info(
            f"{request.method} {request.path} - {response.status} "
            f"({duration:.3f}s) - User: {user_id} - IP: {request.remote}"
        )
    
    async def health_check(self, request: Request) -> Response:
        """健康检查端点"""
        try:
            # 检查组件状态
            checks = {
                'auth_manager': await self.auth_manager.health_check(),
                'cache_manager': await self.cache_manager.health_check(),
                'load_balancer': await self.load_balancer.health_check(),
                'database': await self.auth_manager.check_database(),
                'session': self.session is not None
            }
            
            failed_checks = [k for k, v in checks.items() if not v]
            
            if failed_checks:
                return web.json_response({
                    'status': 'unhealthy',
                    'checks': checks,
                    'timestamp': asyncio.get_event_loop().time()
                }, status=503)
            
            return web.json_response({
                'status': 'healthy',
                'checks': checks,
                'uptime': asyncio.get_event_loop().time() - self.startup_time,
                'timestamp': asyncio.get_event_loop().time()
            })
            
        except Exception as e:
            return web.json_response({
                'status': 'error',
                'error': str(e),
                'timestamp': asyncio.get_event_loop().time()
            }, status=500)
    
    async def metrics_endpoint(self, request: Request) -> Response:
        """Prometheus指标端点"""
        if self.metrics_collector:
            metrics = await self.metrics_collector.generate_metrics()
            return Response(text=metrics, content_type='text/plain')
        else:
            return Response(text="", content_type='text/plain')
    
    async def status_endpoint(self, request: Request) -> Response:
        """状态端点"""
        uptime = asyncio.get_event_loop().time() - self.startup_time
        avg_response_time = self.total_response_time / max(self.request_count, 1)
        error_rate = self.error_count / max(self.request_count, 1)
        
        return web.json_response({
            'status': 'running' if self.running else 'stopped',
            'version': self.config.version,
            'uptime': uptime,
            'requests_total': self.request_count,
            'errors_total': self.error_count,
            'avg_response_time': avg_response_time,
            'error_rate': error_rate,
            'cache_stats': await self.cache_manager.get_stats(),
            'backend_stats': await self.load_balancer.get_stats()
        })
    
    async def cache_stats(self, request: Request) -> Response:
        """缓存统计"""
        return web.json_response(await self.cache_manager.get_stats())
    
    async def clear_cache(self, request: Request) -> Response:
        """清除缓存"""
        await self.cache_manager.clear_all()
        return web.json_response({'status': 'cleared'})
    
    async def list_users(self, request: Request) -> Response:
        """列出用户"""
        users = await self.auth_manager.list_users()
        return web.json_response([{
            'id': user.id,
            'username': user.username,
            'created_at': user.created_at,
            'last_login': user.last_login,
            'permissions': user.permissions
        } for user in users])
    
    def setup_signal_handlers(self):
        """设置信号处理器"""
        def signal_handler(signum, frame):
            self.logger.info(f"收到信号 {signum}, 正在优雅关闭...")
            asyncio.create_task(self.shutdown())
        
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
    
    async def start(self):
        """启动服务"""
        self.running = True
        self.startup_time = asyncio.get_event_loop().time()
        
        console = Console()
        console.print(Panel.fit(
            f"🌟 WebDAV代理服务启动成功",
            subtitle=f"监听端口: {self.config.host}:{self.config.port}",
            style="bold green"
        ))
        
        # 启动Web服务器
        runner = web.AppRunner(self.app)
        await runner.setup()
        
        site = web.TCPSite(runner, self.config.host, self.config.port)
        await site.start()
        
        # 启动后台任务
        asyncio.create_task(self.background_tasks())
        
        self.logger.info(f"WebDAV代理服务启动成功，监听 {self.config.host}:{self.config.port}")
        
        # 保持运行
        try:
            while self.running:
                await asyncio.sleep(1)
        except KeyboardInterrupt:
            await self.shutdown()
    
    async def background_tasks(self):
        """后台任务"""
        while self.running:
            try:
                # 更新指标
                await self.metrics_collector.update_system_metrics()
                
                # 健康检查
                await self.health_check_internal()
                
                # 清理过期缓存
                await self.cache_manager.cleanup_expired()
                
                await asyncio.sleep(30)  # 30秒执行一次
                
            except Exception as e:
                self.logger.error(f"后台任务错误: {e}")
                await asyncio.sleep(10)
    
    async def health_check_internal(self):
        """内部健康检查"""
        # 检查组件健康状态
        if not await self.auth_manager.health_check():
            self.logger.warning("认证管理器健康检查失败")
        
        if not await self.cache_manager.health_check():
            self.logger.warning("缓存管理器健康检查失败")
    
    async def shutdown(self):
        """优雅关闭服务"""
        self.logger.info("开始优雅关闭WebDAV代理服务...")
        self.running = False
        
        try:
            # 关闭HTTP会话
            if self.session:
                await self.session.close()
            
            # 关闭组件
            if self.auth_manager:
                await self.auth_manager.shutdown()
            
            if self.cache_manager:
                await self.cache_manager.shutdown()
            
            if self.load_balancer:
                await self.load_balancer.shutdown()
            
            self.logger.info("WebDAV代理服务已关闭")
            
        except Exception as e:
            self.logger.error(f"关闭服务时出错: {e}")
        
        finally:
            sys.exit(0)


async def create_app(config_path: Optional[str] = None) -> WebDAVProxy:
    """创建WebDAV代理应用"""
    # 加载配置
    config = await load_config(config_path)
    
    # 设置日志
    await setup_logging(config.log_level, config.log_file)
    
    # 创建代理实例
    proxy = WebDAVProxy(config)
    
    # 初始化
    await proxy.initialize()
    
    return proxy


async def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description="WebDAV Proxy Server")
    parser.add_argument("--config", "-c", help="配置文件路径")
    parser.add_argument("--host", "-h", help="绑定主机")
    parser.add_argument("--port", "-p", type=int, help="绑定端口")
    parser.add_argument("--debug", "-d", action="store_true", help="调试模式")
    parser.add_argument("--version", "-v", action="store_true", help="显示版本")
    
    args = parser.parse_args()
    
    if args.version:
        from .config import __version__
        print(f"WebDAV Proxy v{__version__}")
        return
    
    # 创建应用
    proxy = await create_app(args.config)
    
    # 应用命令行参数
    if args.host:
        proxy.config.host = args.host
    if args.port:
        proxy.config.port = args.port
    if args.debug:
        proxy.config.debug = True
    
    # 设置logger
    proxy.logger = logging.getLogger("webdav_proxy")
    
    # 启动服务
    await proxy.start()


if __name__ == "__main__":
    asyncio.run(main())
