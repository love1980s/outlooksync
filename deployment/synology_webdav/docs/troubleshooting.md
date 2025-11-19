# 故障排除和维护指南

## 故障诊断架构

群晖NAS WebDAV中转服务采用分层故障诊断体系，快速定位和解决问题。

## 故障诊断流程图

```
问题报告 → 初步诊断 → 问题分类 → 详细分析 → 解决方案 → 验证和预防
    ↓           ↓           ↓           ↓           ↓           ↓
  日志收集    症状识别    优先级判断   根因分析    实施修复    效果验证
    ↓           ↓           ↓           ↓           ↓           ↓
  监控查看    系统检查    影响评估   深度调查    修复验证    文档更新
```

## 1. 常见问题及解决方案

### 1.1 连接问题

#### 问题1：WebDAV客户端无法连接
```bash
# 症状
- 客户端连接超时
- 401 Unauthorized错误
- 503 Service Unavailable

# 诊断步骤
# 1. 检查服务状态
curl -I http://webdav-proxy:5000/health

# 2. 检查端口监听
netstat -tlnp | grep 5000

# 3. 检查防火墙规则
iptables -L -n | grep 5000

# 4. 检查服务日志
tail -f /var/log/webdav/webdav.log | grep ERROR

# 5. 测试网络连通性
ping webdav-proxy
telnet webdav-proxy 5000

# 解决方案
# 1. 重启服务
sudo systemctl restart webdav-proxy

# 2. 检查配置
sudo -u webdav python3 /opt/webdav/src/webdav_proxy.py --check-config

# 3. 修复端口占用
sudo lsof -i :5000
sudo kill -9 <PID>

# 4. 更新防火墙规则
sudo ufw allow 5000
sudo ufw reload
```

#### 问题2：SSL证书问题
```bash
# 症状
- SSL握手失败
- 证书过期警告
- 浏览器安全警告

# 诊断步骤
# 1. 检查证书有效期
openssl x509 -in /etc/ssl/certs/webdav.crt -text -noout | grep "Not After"

# 2. 验证证书链
openssl verify -CAfile /etc/ssl/certs/ca.pem /etc/ssl/certs/webdav.crt

# 3. 测试SSL连接
openssl s_client -connect webdav-proxy:5443 -servername webdav-proxy

# 解决方案
# 1. 续期Let's Encrypt证书
sudo certbot renew --cert-name webdav-proxy

# 2. 重新生成自签名证书
sudo openssl req -x509 -newkey rsa:4096 -keyout /etc/ssl/private/webdav.key -out /etc/ssl/certs/webdav.crt -days 365 -nodes

# 3. 重新加载Nginx配置
sudo nginx -t && sudo nginx -s reload
```

### 1.2 认证问题

#### 问题3：用户认证失败
```python
# 症状
- 401 Unauthorized
- 用户密码错误
- Token过期

# 诊断脚本
#!/usr/bin/env python3
import requests
import json

def diagnose_auth_issue(username, password):
    """认证问题诊断"""
    print("=== 认证问题诊断 ===")
    
    # 1. 检查用户是否存在
    response = requests.get(f"http://localhost:8000/api/users/{username}")
    if response.status_code == 200:
        print(f"✓ 用户 {username} 存在")
    else:
        print(f"✗ 用户 {username} 不存在")
        return
    
    # 2. 测试Basic认证
    auth_response = requests.get(
        "http://localhost:8000/webdav/test/",
        auth=(username, password)
    )
    print(f"Basic认证状态: {auth_response.status_code}")
    
    # 3. 测试JWT Token认证
    token = get_jwt_token(username, password)
    if token:
        token_response = requests.get(
            "http://localhost:8000/webdav/test/",
            headers={"Authorization": f"Bearer {token}"}
        )
        print(f"Token认证状态: {token_response.status_code}")
    else:
        print("✗ Token获取失败")
    
    # 4. 检查权限
    check_user_permissions(username)
    
    # 5. 查看认证日志
    check_auth_logs(username)

def get_jwt_token(username, password):
    """获取JWT Token"""
    try:
        response = requests.post(
            "http://localhost:8000/api/auth/token",
            json={"username": username, "password": password}
        )
        if response.status_code == 200:
            return response.json().get("access_token")
    except Exception as e:
        print(f"Token获取错误: {e}")
    return None

def check_user_permissions(username):
    """检查用户权限"""
    response = requests.get(f"http://localhost:8000/api/users/{username}/permissions")
    if response.status_code == 200:
        permissions = response.json()
        print(f"用户权限: {permissions}")
    else:
        print("无法获取用户权限")

def check_auth_logs(username):
    """查看认证日志"""
    import subprocess
    try:
        result = subprocess.run([
            "grep", username, "/var/log/webdav/auth.log"
        ], capture_output=True, text=True)
        
        if result.stdout:
            print("最近的认证日志:")
            for line in result.stdout.split('\n')[-10:]:
                if line.strip():
                    print(f"  {line}")
        else:
            print("无认证日志记录")
    except Exception as e:
        print(f"读取日志失败: {e}")

# 使用示例
diagnose_auth_issue("admin", "password123")
```

#### 问题4：权限问题
```bash
# 症状
- 403 Forbidden
- 访问拒绝错误
- 文件权限不足

# 诊断步骤
# 1. 检查用户角色
curl -u admin:password http://localhost:8000/api/users/admin/role

# 2. 检查资源权限
curl -u admin:password -X GET http://localhost:8000/api/auth/check \
     -H "Content-Type: application/json" \
     -d '{"resource": "/webdav/private/", "action": "read"}'

# 3. 检查文件系统权限
sudo ls -la /var/lib/webdav/data/

# 解决方案
# 1. 重新设置用户权限
curl -u admin:password -X POST http://localhost:8000/api/users/user1/permissions \
     -H "Content-Type: application/json" \
     -d '{"permissions": ["files:read", "files:write"]}'

# 2. 修复文件权限
sudo chown -R webdav:webdav /var/lib/webdav/data/
sudo chmod -R 755 /var/lib/webdav/data/

# 3. 重置ACL权限
sudo setfacl -R -m u:webdav:rwx /var/lib/webdav/data/
sudo setfacl -R -d -m u:webdav:rwx /var/lib/webdav/data/
```

### 1.3 性能问题

#### 问题5：高响应时间
```python
# 症状
- 页面加载缓慢
- 超时错误增加
- 用户投诉响应慢

# 性能诊断工具
#!/usr/bin/env python3
import time
import requests
import statistics
import asyncio
import aiohttp

class PerformanceDiagnostics:
    def __init__(self, base_url):
        self.base_url = base_url
    
    def measure_response_time(self, endpoint, method='GET', iterations=10):
        """测量响应时间"""
        response_times = []
        
        for i in range(iterations):
            start_time = time.time()
            try:
                if method == 'GET':
                    response = requests.get(f"{self.base_url}{endpoint}")
                else:
                    response = requests.post(f"{self.base_url}{endpoint}")
                
                end_time = time.time()
                duration = end_time - start_time
                response_times.append(duration)
                
                if response.status_code != 200:
                    print(f"请求失败: {response.status_code}")
                    
            except Exception as e:
                print(f"请求异常: {e}")
        
        return response_times
    
    def analyze_performance(self, response_times):
        """分析性能指标"""
        if not response_times:
            print("无有效的响应时间数据")
            return
        
        print(f"响应时间分析 (基于{len(response_times)}个样本):")
        print(f"  平均响应时间: {statistics.mean(response_times):.3f}秒")
        print(f"  中位数响应时间: {statistics.median(response_times):.3f}秒")
        print(f"  最小响应时间: {min(response_times):.3f}秒")
        print(f"  最大响应时间: {max(response_times):.3f}秒")
        print(f"  标准差: {statistics.stdev(response_times):.3f}秒")
        
        # 百分位数
        p95 = statistics.quantiles(response_times, n=20)[18]
        p99 = statistics.quantiles(response_times, n=100)[98]
        print(f"  95百分位数: {p95:.3f}秒")
        print(f"  99百分位数: {p99:.3f}秒")
        
        # 性能判断
        avg_time = statistics.mean(response_times)
        if avg_time < 0.1:
            print("✓ 性能良好")
        elif avg_time < 0.5:
            print("⚠ 性能一般")
        else:
            print("✗ 性能较差")
    
    async def concurrent_load_test(self, endpoint, concurrent_users=10, requests_per_user=5):
        """并发负载测试"""
        print(f"并发负载测试: {concurrent_users}用户, 每用户{requests_per_user}请求")
        
        async def simulate_user(user_id):
            """模拟用户行为"""
            async with aiohttp.ClientSession() as session:
                user_times = []
                for i in range(requests_per_user):
                    try:
                        start_time = time.time()
                        async with session.get(f"{self.base_url}{endpoint}") as response:
                            await response.read()
                        end_time = time.time()
                        user_times.append(end_time - start_time)
                    except Exception as e:
                        print(f"用户{user_id}请求{i}失败: {e}")
                
                return user_times
        
        start_time = time.time()
        tasks = [simulate_user(i) for i in range(concurrent_users)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        end_time = time.time()
        
        # 收集所有响应时间
        all_times = []
        for result in results:
            if isinstance(result, list):
                all_times.extend(result)
        
        total_duration = end_time - start_time
        successful_requests = len(all_times)
        requests_per_second = successful_requests / total_duration
        
        print(f"测试结果:")
        print(f"  总测试时间: {total_duration:.2f}秒")
        print(f"  成功请求数: {successful_requests}")
        print(f"  请求/秒: {requests_per_second:.2f}")
        
        if all_times:
            self.analyze_performance(all_times)
    
    def check_resource_usage(self):
        """检查资源使用情况"""
        import psutil
        import os
        
        print("=== 系统资源使用情况 ===")
        
        # CPU使用率
        cpu_percent = psutil.cpu_percent(interval=1)
        print(f"CPU使用率: {cpu_percent}%")
        
        # 内存使用
        memory = psutil.virtual_memory()
        print(f"内存使用率: {memory.percent}%")
        print(f"可用内存: {memory.available / 1024 / 1024 / 1024:.2f}GB")
        
        # 磁盘使用
        disk = psutil.disk_usage('/')
        print(f"磁盘使用率: {disk.percent}%")
        print(f"可用磁盘空间: {disk.free / 1024 / 1024 / 1024:.2f}GB")
        
        # 网络连接数
        connections = len(psutil.net_connections())
        print(f"网络连接数: {connections}")
        
        # 进程信息
        try:
            process = psutil.Process(os.getpid())
            process_memory = process.memory_info()
            process_cpu = process.cpu_percent()
            
            print(f"当前进程内存使用: {process_memory.rss / 1024 / 1024:.2f}MB")
            print(f"当前进程CPU使用: {process_cpu}%")
        except Exception as e:
            print(f"无法获取进程信息: {e}")
    
    def check_cache_performance(self):
        """检查缓存性能"""
        import redis
        
        try:
            r = redis.Redis(host='localhost', port=6379, db=0)
            
            # 缓存统计
            info = r.info()
            
            print("=== 缓存性能 ===")
            print(f"缓存命中率: {info.get('keyspace_hits', 0) / max(info.get('keyspace_hits', 1) + info.get('keyspace_misses', 1), 1) * 100:.2f}%")
            print(f"缓存命中次数: {info.get('keyspace_hits', 0)}")
            print(f"缓存未命中次数: {info.get('keyspace_misses', 0)}")
            print(f"缓存内存使用: {info.get('used_memory_human', 'N/A')}")
            print(f"缓存连接数: {info.get('connected_clients', 0)}")
            
            # 键统计
            keyspace_info = r.info('keyspace')
            for db, db_info in keyspace_info.items():
                print(f"数据库{db}: {db_info}")
                
        except Exception as e:
            print(f"无法连接Redis: {e}")

# 使用示例
if __name__ == "__main__":
    diagnostics = PerformanceDiagnostics("http://localhost:5000")
    
    # 检查资源使用
    diagnostics.check_resource_usage()
    
    # 检查缓存性能
    diagnostics.check_cache_performance()
    
    # 性能测试
    response_times = diagnostics.measure_response_time("/webdav/test/", iterations=50)
    diagnostics.analyze_performance(response_times)
    
    # 并发测试
    asyncio.run(diagnostics.concurrent_load_test("/webdav/test/", concurrent_users=20, requests_per_user=10))
```

### 1.4 数据同步问题

#### 问题6：文件同步失败
```bash
# 症状
- 同步状态异常
- 文件版本冲突
- 数据不一致

# 诊断脚本
#!/bin/bash
# sync_diagnostics.sh

echo "=== 文件同步诊断 ==="

# 1. 检查同步服务状态
echo "1. 检查同步服务状态"
sudo systemctl status sync-engine

# 2. 查看同步日志
echo "2. 查看同步日志"
tail -20 /var/log/webdav/sync.log

# 3. 检查数据库连接
echo "3. 检查数据库连接"
sudo -u postgres psql -c "SELECT count(*) FROM sync_jobs WHERE status='pending';"

# 4. 检查队列状态
echo "4. 检查同步队列"
redis-cli llen sync_queue

# 5. 手动触发同步测试
echo "5. 手动触发同步测试"
curl -X POST http://localhost:8000/api/sync/test \
     -H "Content-Type: application/json" \
     -d '{"source": "/test/", "target": "/backup/"}'

# 6. 检查文件差异
echo "6. 检查文件差异"
diff -r /var/lib/webdav/data/test/ /var/lib/webdav/data/backup/ 2>/dev/null || echo "发现文件差异"

# 7. 清理同步缓存
echo "7. 清理同步缓存"
redis-cli del sync_cache_*

echo "=== 诊断完成 ==="
```

## 2. 系统恢复

### 2.1 服务恢复流程

#### 自动恢复脚本
```bash
#!/bin/bash
# auto_recovery.sh

LOG_FILE="/var/log/webdav/recovery.log"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

check_service_health() {
    # 检查WebDAV服务
    if ! curl -f http://localhost:8000/health > /dev/null 2>&1; then
        log "ERROR: WebDAV服务健康检查失败"
        return 1
    fi
    
    # 检查数据库连接
    if ! sudo -u postgres psql -c "SELECT 1;" > /dev/null 2>&1; then
        log "ERROR: 数据库连接失败"
        return 1
    fi
    
    # 检查Redis连接
    if ! redis-cli ping > /dev/null 2>&1; then
        log "ERROR: Redis连接失败"
        return 1
    fi
    
    log "INFO: 所有服务健康检查通过"
    return 0
}

restart_service() {
    local service=$1
    log "INFO: 重启服务: $service"
    
    case $service in
        "webdav-proxy")
            sudo systemctl restart webdav-proxy
            ;;
        "postgres")
            sudo systemctl restart postgresql
            ;;
        "redis")
            sudo systemctl restart redis
            ;;
        "nginx")
            sudo systemctl restart nginx
            ;;
        *)
            log "ERROR: 未知服务: $service"
            return 1
            ;;
    esac
    
    # 等待服务启动
    sleep 5
    
    if systemctl is-active --quiet $service; then
        log "INFO: 服务 $service 重启成功"
        return 0
    else
        log "ERROR: 服务 $service 重启失败"
        return 1
    fi
}

fix_permissions() {
    log "INFO: 修复文件权限"
    
    # 修复WebDAV数据目录权限
    sudo chown -R webdav:webdav /var/lib/webdav/
    sudo chmod -R 755 /var/lib/webdav/
    
    # 修复配置文件权限
    sudo chown -R webdav:webdav /etc/webdav/
    sudo chmod -R 644 /etc/webdav/*.yaml
    
    log "INFO: 文件权限修复完成"
}

clear_cache() {
    log "INFO: 清理缓存"
    
    # 清理Redis缓存
    redis-cli flushall
    
    # 清理应用缓存
    sudo rm -rf /tmp/webdav_cache/*
    sudo rm -rf /var/lib/webdav/cache/*
    
    log "INFO: 缓存清理完成"
}

emergency_recovery() {
    log "WARN: 启动紧急恢复流程"
    
    # 停止所有服务
    sudo systemctl stop webdav-proxy
    sudo systemctl stop nginx
    
    # 修复权限
    fix_permissions
    
    # 清理缓存
    clear_cache
    
    # 重启服务
    restart_service "redis"
    restart_service "postgres"
    restart_service "webdav-proxy"
    restart_service "nginx"
    
    # 验证恢复
    if check_service_health; then
        log "INFO: 紧急恢复成功"
        return 0
    else
        log "ERROR: 紧急恢复失败，需要人工干预"
        return 1
    fi
}

main() {
    log "INFO: 开始系统健康检查"
    
    # 初始健康检查
    if check_service_health; then
        log "INFO: 系统运行正常"
        exit 0
    fi
    
    log "WARN: 系统健康检查失败，尝试修复"
    
    # 尝试重启故障服务
    for service in redis postgres webdav-proxy; do
        if ! systemctl is-active --quiet $service; then
            restart_service "$service"
        fi
    done
    
    # 重新检查
    sleep 10
    if check_service_health; then
        log "INFO: 服务恢复成功"
        exit 0
    fi
    
    # 修复权限
    fix_permissions
    
    # 清理缓存
    clear_cache
    
    # 等待服务恢复
    sleep 10
    if check_service_health; then
        log "INFO: 权限修复和缓存清理后恢复成功"
        exit 0
    fi
    
    # 紧急恢复
    if emergency_recovery; then
        log "INFO: 紧急恢复成功"
        exit 0
    else
        log "CRITICAL: 恢复失败，需要人工干预"
        exit 1
    fi
}

# 运行主函数
main "$@"
```

### 2.2 数据库恢复

#### 数据库恢复工具
```python
#!/usr/bin/env python3
# db_recovery_tool.py

import os
import sys
import subprocess
import shutil
import tempfile
from datetime import datetime

class DatabaseRecovery:
    def __init__(self, db_name="webdav_auth"):
        self.db_name = db_name
        self.backup_dir = "/backup/database"
        self.temp_dir = tempfile.mkdtemp()
    
    def find_latest_backup(self):
        """查找最新备份"""
        if not os.path.exists(self.backup_dir):
            print(f"备份目录不存在: {self.backup_dir}")
            return None
        
        backups = [f for f in os.listdir(self.backup_dir) if f.endswith('.sql.gz')]
        if not backups:
            print("未找到数据库备份")
            return None
        
        # 按修改时间排序
        backups.sort(key=lambda x: os.path.getmtime(os.path.join(self.backup_dir, x)), reverse=True)
        latest_backup = os.path.join(self.backup_dir, backups[0])
        
        print(f"找到最新备份: {latest_backup}")
        return latest_backup
    
    def verify_backup(self, backup_file):
        """验证备份文件"""
        if not os.path.exists(backup_file):
            print(f"备份文件不存在: {backup_file}")
            return False
        
        file_size = os.path.getsize(backup_file)
        if file_size < 1024:
            print(f"备份文件过小: {file_size} bytes")
            return False
        
        # 测试解压
        try:
            with tempfile.NamedTemporaryFile() as tmp:
                subprocess.run(['gunzip', '-t', backup_file], check=True, stdout=tmp, stderr=subprocess.STDOUT)
            print("✓ 备份文件验证通过")
            return True
        except subprocess.CalledProcessError as e:
            print(f"✗ 备份文件损坏: {e}")
            return False
    
    def create_emergency_backup(self):
        """创建紧急备份"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = os.path.join(self.backup_dir, f"emergency_backup_{timestamp}.sql")
        
        try:
            # 创建备份目录
            os.makedirs(self.backup_dir, exist_ok=True)
            
            # 创建数据库备份
            subprocess.run([
                'sudo', '-u', 'postgres', 'pg_dump', self.db_name
            ], stdout=open(backup_file, 'w'), check=True)
            
            # 压缩备份
            subprocess.run(['gzip', backup_file], check=True)
            
            print(f"✓ 紧急备份创建成功: {backup_file}.gz")
            return True
        except subprocess.CalledProcessError as e:
            print(f"✗ 紧急备份创建失败: {e}")
            return False
    
    def restore_database(self, backup_file, verify_only=False):
        """恢复数据库"""
        if not self.verify_backup(backup_file):
            return False
        
        if verify_only:
            return True
        
        # 停止应用服务
        print("停止WebDAV服务...")
        subprocess.run(['sudo', 'systemctl', 'stop', 'webdav-proxy'], check=False)
        
        try:
            # 删除现有数据库
            print(f"删除现有数据库: {self.db_name}")
            subprocess.run([
                'sudo', '-u', 'postgres', 'psql', '-c', f'DROP DATABASE IF EXISTS {self.db_name};'
            ], check=True)
            
            # 创建新数据库
            print(f"创建新数据库: {self.db_name}")
            subprocess.run([
                'sudo', '-u', 'postgres', 'psql', '-c', f'CREATE DATABASE {self.db_name};'
            ], check=True)
            
            # 解压并恢复数据
            print("恢复数据库数据...")
            with tempfile.NamedTemporaryFile() as tmp:
                # 解压备份文件
                subprocess.run(['gunzip', '-c', backup_file], stdout=tmp, check=True)
                tmp.flush()
                
                # 恢复数据
                subprocess.run([
                    'sudo', '-u', 'postgres', 'psql', self.db_name
                ], stdin=open(tmp.name, 'r'), check=True)
            
            print("✓ 数据库恢复成功")
            return True
            
        except subprocess.CalledProcessError as e:
            print(f"✗ 数据库恢复失败: {e}")
            return False
        
        finally:
            # 重启服务
            print("重启WebDAV服务...")
            subprocess.run(['sudo', 'systemctl', 'start', 'webdav-proxy'], check=False)
    
    def verify_database_integrity(self):
        """验证数据库完整性"""
        try:
            # 检查数据库连接
            result = subprocess.run([
                'sudo', '-u', 'postgres', 'psql', self.db_name, '-c', 'SELECT 1;'
            ], capture_output=True, text=True)
            
            if result.returncode != 0:
                print(f"✗ 数据库连接失败: {result.stderr}")
                return False
            
            # 检查表结构
            result = subprocess.run([
                'sudo', '-u', 'postgres', 'psql', self.db_name, '-c', 
                "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public';"
            ], capture_output=True, text=True)
            
            if result.returncode != 0:
                print(f"✗ 表结构检查失败: {result.stderr}")
                return False
            
            table_count = result.stdout.strip().split('\n')[-2]
            print(f"✓ 数据库包含 {table_count} 个表")
            
            # 检查用户数据
            result = subprocess.run([
                'sudo', '-u', 'postgres', 'psql', self.db_name, '-c',
                "SELECT count(*) FROM users;"
            ], capture_output=True, text=True)
            
            user_count = result.stdout.strip().split('\n')[-2]
            print(f"✓ 数据库包含 {user_count} 个用户")
            
            print("✓ 数据库完整性验证通过")
            return True
            
        except subprocess.CalledProcessError as e:
            print(f"✗ 数据库完整性验证失败: {e}")
            return False
    
    def cleanup(self):
        """清理临时文件"""
        try:
            shutil.rmtree(self.temp_dir)
        except Exception as e:
            print(f"清理临时文件失败: {e}")
    
    def run_recovery(self, backup_file=None, verify_only=False):
        """运行恢复流程"""
        print("=== 数据库恢复工具 ===")
        print(f"目标数据库: {self.db_name}")
        
        try:
            # 创建紧急备份
            if not verify_only:
                print("创建紧急备份...")
                if not self.create_emergency_backup():
                    print("警告: 紧急备份创建失败，继续恢复流程")
            
            # 查找备份文件
            if not backup_file:
                backup_file = self.find_latest_backup()
                if not backup_file:
                    print("错误: 未找到可用备份")
                    return False
            
            # 验证备份
            if not self.verify_backup(backup_file):
                return False
            
            # 执行恢复
            if not verify_only:
                print("开始恢复数据库...")
                if not self.restore_database(backup_file):
                    return False
            
            # 验证完整性
            if not self.verify_database_integrity():
                return False
            
            print("✓ 数据库恢复完成")
            return True
            
        except Exception as e:
            print(f"恢复过程出现异常: {e}")
            return False
        
        finally:
            self.cleanup()

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description='数据库恢复工具')
    parser.add_argument('--backup', help='指定备份文件路径')
    parser.add_argument('--verify-only', action='store_true', help='仅验证备份文件')
    parser.add_argument('--db-name', default='webdav_auth', help='数据库名称')
    
    args = parser.parse_args()
    
    recovery = DatabaseRecovery(args.db_name)
    
    success = recovery.run_recovery(
        backup_file=args.backup,
        verify_only=args.verify_only
    )
    
    sys.exit(0 if success else 1)
```

## 3. 监控告警

### 3.1 实时监控脚本

#### 健康检查监控
```bash
#!/bin/bash
# health_monitor.sh

ALERT_EMAIL="admin@company.com"
LOG_FILE="/var/log/webdav/health_monitor.log"

# 告警阈值
MAX_RESPONSE_TIME=5
MAX_ERROR_RATE=0.1
MAX_MEMORY_USAGE=80

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" >> "$LOG_FILE"
}

send_alert() {
    local subject="$1"
    local message="$2"
    
    log "ALERT: $subject"
    echo "$message" | mail -s "$subject" "$ALERT_EMAIL"
    
    # 发送Slack告警
    curl -X POST -H 'Content-type: application/json' \
        --data "{\"text\":\"$message\"}" \
        "https://hooks.slack.com/services/YOUR/SLACK/WEBHOOK" 2>/dev/null
}

check_response_time() {
    local start_time=$(date +%s.%N)
    curl -s -o /dev/null -w "%{http_code}" "http://localhost:8000/health" > /dev/null
    local end_time=$(date +%s.%N)
    local response_time=$(echo "$end_time - $start_time" | bc)
    
    if (( $(echo "$response_time > $MAX_RESPONSE_TIME" | bc -l) )); then
        send_alert "High Response Time" "WebDAV响应时间: ${response_time}秒 (阈值: ${MAX_RESPONSE_TIME}秒)"
    fi
    
    echo "$response_time"
}

check_error_rate() {
    local error_count=$(curl -s "http://localhost:8000/metrics" | grep 'webdav_requests_total{status=~"5.."}' | awk '{sum+=$2} END {print sum+0}')
    local total_count=$(curl -s "http://localhost:8000/metrics" | grep 'webdav_requests_total' | awk '{sum+=$2} END {print sum+0}')
    
    if [ "$total_count" -gt 0 ]; then
        local error_rate=$(echo "scale=4; $error_count / $total_count" | bc)
        
        if (( $(echo "$error_rate > $MAX_ERROR_RATE" | bc -l) )); then
            send_alert "High Error Rate" "错误率: ${error_rate} (阈值: ${MAX_ERROR_RATE})"
        fi
    fi
}

check_memory_usage() {
    local memory_usage=$(ps -p $(pgrep -f webdav_proxy) -o %mem --no-headers | tr -d ' ')
    
    if (( $(echo "$memory_usage > $MAX_MEMORY_USAGE" | bc -l) )); then
        send_alert "High Memory Usage" "内存使用率: ${memory_usage}% (阈值: ${MAX_MEMORY_USAGE}%)"
    fi
}

check_disk_space() {
    local disk_usage=$(df / | awk 'NR==2 {print $5}' | sed 's/%//')
    
    if [ "$disk_usage" -gt 90 ]; then
        send_alert "Low Disk Space" "磁盘使用率: ${disk_usage}% (阈值: 90%)"
    fi
}

check_service_status() {
    local service="webdav-proxy"
    
    if ! systemctl is-active --quiet "$service"; then
        send_alert "Service Down" "服务 $service 已停止"
    fi
}

run_health_check() {
    log "开始健康检查"
    
    check_service_status
    check_disk_space
    check_memory_usage
    check_error_rate
    check_response_time
    
    log "健康检查完成"
}

# 主循环
while true; do
    run_health_check
    sleep 300  # 每5分钟检查一次
done
```

---

## 故障排除最佳实践

### 1. 预防性维护
- **定期健康检查**: 每天自动检查系统状态
- **性能基准测试**: 每月进行性能测试
- **备份验证**: 每周验证备份完整性
- **安全扫描**: 每月进行安全漏洞扫描

### 2. 故障响应
- **快速定位**: 利用监控和日志快速定位问题
- **分级处理**: 根据严重程度采取不同响应措施
- **文档记录**: 详细记录故障处理过程
- **事后分析**: 故障解决后进行分析和改进

### 3. 持续改进
- **根因分析**: 深入分析故障根本原因
- **流程优化**: 根据经验优化故障处理流程
- **自动化**: 尽可能自动化常规操作
- **知识库**: 建立完善的故障处理知识库

### 4. 团队协作
- **角色分工**: 明确故障处理责任分工
- **沟通机制**: 建立有效的沟通和协调机制
- **技能培训**: 定期进行技术培训
- **经验分享**: 定期分享故障处理经验

通过建立完善的故障排除和维护体系，可以确保WebDAV中转服务的稳定运行和快速故障恢复。