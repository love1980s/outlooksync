#!/usr/bin/env python3
"""
WebDAV代理服务健康检查
"""

import asyncio
import aiohttp
import sys
import time
from datetime import datetime
from typing import Dict, Any

# 健康检查配置
HEALTH_CHECK_URL = "http://localhost:8000/health"
METRICS_URL = "http://localhost:8001/metrics"
TIMEOUT = 10
MAX_RETRIES = 3

class HealthChecker:
    """健康检查器"""
    
    def __init__(self):
        self.start_time = time.time()
        self.checks_passed = 0
        self.checks_failed = 0
    
    async def check_service_health(self) -> bool:
        """检查服务健康状态"""
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as session:
                async with session.get(HEALTH_CHECK_URL) as response:
                    if response.status == 200:
                        data = await response.json()
                        print(f"✅ 服务健康检查通过: {data.get('status', 'unknown')}")
                        self.checks_passed += 1
                        return True
                    else:
                        print(f"❌ 服务健康检查失败: HTTP {response.status}")
                        self.checks_failed += 1
                        return False
        except Exception as e:
            print(f"❌ 服务健康检查异常: {e}")
            self.checks_failed += 1
            return False
    
    async def check_metrics_endpoint(self) -> bool:
        """检查监控指标端点"""
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as session:
                async with session.get(METRICS_URL) as response:
                    if response.status == 200:
                        content = await response.text()
                        if "webdav_proxy_" in content:
                            print("✅ 监控指标端点正常")
                            self.checks_passed += 1
                            return True
                        else:
                            print("❌ 监控指标格式异常")
                            self.checks_failed += 1
                            return False
                    else:
                        print(f"❌ 监控指标端点异常: HTTP {response.status}")
                        self.checks_failed += 1
                        return False
        except Exception as e:
            print(f"❌ 监控指标端点异常: {e}")
            self.checks_failed += 1
            return False
    
    async def check_memory_usage(self) -> bool:
        """检查内存使用情况"""
        try:
            import psutil
            import os
            
            # 查找WebDAV进程
            webdav_processes = []
            for proc in psutil.process_iter(['pid', 'name', 'memory_percent']):
                if 'python' in proc.info['name'].lower() and 'webdav' in ' '.join(proc.cmdline()):
                    webdav_processes.append(proc)
            
            if not webdav_processes:
                print("❌ 未找到WebDAV进程")
                self.checks_failed += 1
                return False
            
            total_memory = 0
            for proc in webdav_processes:
                memory_mb = proc.memory_info().rss / 1024 / 1024
                total_memory += memory_mb
                if memory_mb > 100:  # 超过100MB告警
                    print(f"⚠️  进程内存使用较高: PID {proc.pid}, {memory_mb:.1f}MB")
                else:
                    print(f"✅ 进程内存使用正常: PID {proc.pid}, {memory_mb:.1f}MB")
            
            print(f"📊 总内存使用: {total_memory:.1f}MB")
            self.checks_passed += 1
            return True
            
        except ImportError:
            print("⚠️  psutil未安装，跳过内存检查")
            return True
        except Exception as e:
            print(f"❌ 内存检查异常: {e}")
            self.checks_failed += 1
            return False
    
    async def check_disk_usage(self) -> bool:
        """检查磁盘使用情况"""
        try:
            import psutil
            
            # 检查缓存目录磁盘使用
            cache_usage = psutil.disk_usage('./cache')
            cache_percent = (cache_usage.used / cache_usage.total) * 100
            
            print(f"📁 缓存目录使用率: {cache_percent:.1f}%")
            
            if cache_percent > 90:
                print("❌ 缓存目录使用率过高")
                self.checks_failed += 1
                return False
            elif cache_percent > 80:
                print("⚠️  缓存目录使用率较高")
            else:
                print("✅ 缓存目录使用率正常")
            
            self.checks_passed += 1
            return True
            
        except ImportError:
            print("⚠️  psutil未安装，跳过磁盘检查")
            return True
        except Exception as e:
            print(f"❌ 磁盘检查异常: {e}")
            self.checks_failed += 1
            return False
    
    def check_log_errors(self) -> bool:
        """检查日志错误"""
        try:
            import subprocess
            
            # 检查最近的错误日志
            result = subprocess.run(
                ['journalctl', '-u', 'webdav-proxy', '--since', '10 minutes ago', '--priority=err', '--no-pager'],
                capture_output=True,
                text=True
            )
            
            if result.returncode == 0 and result.stdout.strip():
                print("⚠️  发现错误日志:")
                print(result.stdout)
                self.checks_failed += 1
                return False
            else:
                print("✅ 未发现最近的错误日志")
                self.checks_passed += 1
                return True
                
        except Exception as e:
            print(f"⚠️  日志检查异常: {e}")
            return True  # 日志检查失败不视为严重错误
    
    async def run_all_checks(self) -> Dict[str, Any]:
        """运行所有健康检查"""
        print("🔍 开始WebDAV代理服务健康检查...")
        print(f"⏰ 检查时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("-" * 50)
        
        # 运行各项检查
        await self.check_service_health()
        await self.check_metrics_endpoint()
        await self.check_memory_usage()
        await self.check_disk_usage()
        self.check_log_errors()
        
        print("-" * 50)
        print(f"📊 检查结果:")
        print(f"   通过: {self.checks_passed}")
        print(f"   失败: {self.checks_failed}")
        print(f"   总用时: {time.time() - self.start_time:.2f}s")
        
        # 返回检查结果
        return {
            'success': self.checks_failed == 0,
            'passed': self.checks_passed,
            'failed': self.checks_failed,
            'duration': time.time() - self.start_time
        }

async def main():
    """主函数"""
    checker = HealthChecker()
    result = await checker.run_all_checks()
    
    if result['success']:
        print("\n🎉 健康检查通过 - 服务运行正常")
        sys.exit(0)
    else:
        print(f"\n⚠️  健康检查失败 - 发现 {result['failed']} 个问题")
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())