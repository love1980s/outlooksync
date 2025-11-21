# 维护指南

## 维护架构概述

群晖NAS WebDAV中转服务采用系统化的维护策略，确保服务持续稳定运行。

## 维护流程图

```
计划维护 → 执行维护 → 验证功能 → 文档更新 → 经验总结
    ↓           ↓           ↓           ↓           ↓
  维护计划    实施步骤    功能测试    更新文档    改进流程
    ↓           ↓           ↓           ↓           ↓
  风险评估    备份数据    性能测试    知识库      标准化
    ↓           ↓           ↓           ↓           ↓
  时间安排    执行操作    监控验证    培训材料    自动化
```

## 1. 定期维护任务

### 1.1 日维护任务

#### 每日健康检查脚本
```bash
#!/bin/bash
# daily_maintenance.sh

MAINTENANCE_LOG="/var/log/webdav/daily_maintenance.log"
DATE=$(date '+%Y-%m-%d')

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$MAINTENANCE_LOG"
}

# 1. 系统状态检查
check_system_status() {
    log "开始系统状态检查"
    
    # 检查服务状态
    services=("webdav-proxy" "nginx" "redis" "postgresql")
    for service in "${services[@]}"; do
        if systemctl is-active --quiet "$service"; then
            log "✓ $service 运行正常"
        else
            log "✗ $service 状态异常"
            # 尝试重启故障服务
            systemctl restart "$service"
        fi
    done
    
    # 检查端口监听
    ports=(5000 5006 80 443 6379 5432)
    for port in "${ports[@]}"; do
        if netstat -tlnp | grep -q ":$port "; then
            log "✓ 端口 $port 监听正常"
        else
            log "✗ 端口 $port 未监听"
        fi
    done
    
    log "系统状态检查完成"
}

# 2. 磁盘空间检查
check_disk_space() {
    log "检查磁盘空间"
    
    # 检查各个分区
    df -h | grep -E '/(boot|var|/)$' | while read line; do
        usage=$(echo "$line" | awk '{print $5}' | sed 's/%//')
        mount_point=$(echo "$line" | awk '{print $6}')
        
        if [ "$usage" -gt 90 ]; then
            log "⚠ 警告: $mount_point 磁盘使用率 $usage%"
        else
            log "✓ $mount_point 磁盘使用率: $usage%"
        fi
    done
    
    # 清理临时文件
    find /tmp -type f -atime +7 -delete 2>/dev/null
    find /var/tmp -type f -atime +7 -delete 2>/dev/null
    
    log "磁盘空间检查完成"
}

# 3. 日志文件检查
check_log_files() {
    log "检查日志文件"
    
    # 检查错误日志
    error_count=$(grep -c "$(date '+%Y-%m-%d')" /var/log/webdav/errors.log 2>/dev/null || echo "0")
    if [ "$error_count" -gt 10 ]; then
        log "⚠ 今天发现 $error_count 个错误"
    else
        log "✓ 日志文件正常"
    fi
    
    # 清理旧日志
    find /var/log/webdav/ -name "*.log" -mtime +30 -exec gzip {} \; 2>/dev/null
    find /var/log/webdav/ -name "*.gz" -mtime +90 -delete 2>/dev/null
    
    log "日志文件检查完成"
}

# 4. 数据库维护
maintain_database() {
    log "开始数据库维护"
    
    # 连接测试
    if sudo -u postgres psql -c "SELECT 1;" > /dev/null 2>&1; then
        log "✓ 数据库连接正常"
    else
        log "✗ 数据库连接失败"
        return
    fi
    
    # 清理过期会话
    sudo -u postgres psql webdav_auth -c "
        DELETE FROM user_sessions WHERE expires_at < NOW() - INTERVAL '7 days';
        DELETE FROM audit_logs WHERE created_at < NOW() - INTERVAL '30 days';
    " > /dev/null 2>&1
    
    # 重新统计表
    sudo -u postgres psql webdav_auth -c "ANALYZE;" > /dev/null 2>&1
    
    log "数据库维护完成"
}

# 5. 缓存维护
maintain_cache() {
    log "开始缓存维护"
    
    # Redis连接测试
    if redis-cli ping > /dev/null 2>&1; then
        log "✓ Redis连接正常"
        
        # 获取缓存统计
        info=$(redis-cli info)
        memory_used=$(echo "$info" | grep "used_memory_human" | cut -d: -f2 | tr -d '\r')
        keyspace_hits=$(echo "$info" | grep "keyspace_hits" | cut -d: -f2 | tr -d '\r')
        keyspace_misses=$(echo "$info" | grep "keyspace_misses" | cut -d: -f2 | tr -d '\r')
        
        log "缓存内存使用: $memory_used"
        log "缓存命中: $keyspace_hits, 未命中: $keyspace_misses"
        
        # 清理过期键
        redis-cli --scan --pattern "*:expired:*" | xargs redis-cli del > /dev/null 2>&1
        
    else
        log "✗ Redis连接失败"
    fi
    
    log "缓存维护完成"
}

# 6. 性能指标收集
collect_performance_metrics() {
    log "收集性能指标"
    
    # 响应时间测试
    response_time=$(curl -s -o /dev/null -w "%{time_total}" http://localhost:8000/health)
    log "响应时间: ${response_time}秒"
    
    # 内存使用
    memory_usage=$(ps -p $(pgrep -f webdav_proxy) -o %mem --no-headers | tr -d ' ')
    log "内存使用率: ${memory_usage}%"
    
    # CPU使用
    cpu_usage=$(ps -p $(pgrep -f webdav_proxy) -o %cpu --no-headers | tr -d ' ')
    log "CPU使用率: ${cpu_usage}%"
    
    log "性能指标收集完成"
}

# 主函数
main() {
    log "开始日维护任务: $DATE"
    
    check_system_status
    check_disk_space
    check_log_files
    maintain_database
    maintain_cache
    collect_performance_metrics
    
    log "日维护任务完成: $DATE"
}

# 运行维护任务
main "$@"
```

### 1.2 周维护任务

#### 每周维护脚本
```bash
#!/bin/bash
# weekly_maintenance.sh

WEEK=$(date '+%Y%U')
WEEKLY_LOG="/var/log/webdav/weekly_maintenance_$WEEK.log"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$WEEKLY_LOG"
}

# 1. 安全更新检查
check_security_updates() {
    log "检查安全更新"
    
    # 系统更新
    sudo apt update > /dev/null 2>&1
    security_updates=$(apt list --upgradable 2>/dev/null | grep -i security | wc -l)
    
    if [ "$security_updates" -gt 0 ]; then
        log "⚠ 发现 $security_updates 个安全更新"
        # 记录但不自动安装
        apt list --upgradable 2>/dev/null | grep -i security >> "$WEEKLY_LOG"
    else
        log "✓ 系统安全更新检查完成"
    fi
}

# 2. 性能基准测试
performance_benchmark() {
    log "执行性能基准测试"
    
    # 并发连接测试
    python3 /opt/webdav/scripts/performance_test.py --concurrent 10 --requests 100 > /tmp/benchmark_$WEEK.txt 2>&1
    
    if [ -f "/tmp/benchmark_$WEEK.txt" ]; then
        avg_response_time=$(grep "avg_response_time" /tmp/benchmark_$WEEK.txt | awk '{print $2}')
        log "平均响应时间: ${avg_response_time}s"
        
        throughput=$(grep "requests_per_second" /tmp/benchmark_$WEEK.txt | awk '{print $2}')
        log "吞吐量: ${throughput} requests/sec"
    fi
}

# 3. 备份完整性验证
verify_backups() {
    log "验证备份完整性"
    
    backup_dir="/backup/daily"
    recent_backups=$(find "$backup_dir" -name "*.tar.gz" -mtime -7)
    
    for backup in $recent_backups; do
        log "验证备份: $(basename "$backup")"
        
        # 测试备份文件完整性
        if tar -tzf "$backup" > /dev/null 2>&1; then
            log "✓ 备份文件完整"
        else
            log "✗ 备份文件损坏: $backup"
        fi
    done
}

# 4. 数据库优化
optimize_database() {
    log "数据库优化"
    
    # 重建索引
    sudo -u postgres psql webdav_auth -c "REINDEX DATABASE webdav_auth;" > /dev/null 2>&1
    
    # 清理碎片
    sudo -u postgres psql webdav_auth -c "VACUUM FULL;" > /dev/null 2>&1
    
    log "数据库优化完成"
}

# 5. 磁盘清理
cleanup_disk() {
    log "磁盘清理"
    
    # 清理旧的崩溃报告
    find /var/crash -type f -mtime +7 -delete 2>/dev/null
    
    # 清理包缓存
    sudo apt-get clean > /dev/null 2>&1
    
    # 清理日志轮转文件
    sudo find /var/log -name "*.gz" -mtime +90 -delete 2>/dev/null
    
    # 清理core文件
    find / -name "core" -mtime +7 -delete 2>/dev/null
    
    log "磁盘清理完成"
}

# 6. 配置备份
backup_configuration() {
    log "备份配置"
    
    config_backup_dir="/backup/config/$WEEK"
    mkdir -p "$config_backup_dir"
    
    # 备份应用配置
    tar -czf "$config_backup_dir/webdav_config.tar.gz" /etc/webdav/ 2>/dev/null
    
    # 备份系统配置
    tar -czf "$config_backup_dir/system_config.tar.gz" /etc/nginx/nginx.conf /etc/redis/redis.conf /etc/postgresql/ 2>/dev/null
    
    log "配置备份完成: $config_backup_dir"
}

# 7. 生成周报
generate_weekly_report() {
    log "生成周报"
    
    report_file="/var/log/webdav/weekly_report_$WEEK.txt"
    
    {
        echo "WebDAV服务周报 - $WEEK"
        echo "=============================="
        echo ""
        
        echo "服务状态:"
        systemctl status webdav-proxy --no-pager | grep "Active:"
        echo ""
        
        echo "性能指标:"
        if [ -f "/tmp/benchmark_$WEEK.txt" ]; then
            cat /tmp/benchmark_$WEEK.txt
        fi
        echo ""
        
        echo "磁盘使用情况:"
        df -h | grep -E '/(boot|var|/)$'
        echo ""
        
        echo "数据库大小:"
        sudo -u postgres psql webdav_auth -c "SELECT pg_size_pretty(pg_database_size('webdav_auth'));"
        echo ""
        
        echo "缓存统计:"
        redis-cli info | grep -E "(keyspace_hits|keyspace_misses|used_memory_human)"
        echo ""
        
        echo "本周错误统计:"
        error_count=$(grep "$(date '+%Y-%m-%d')" /var/log/webdav/errors.log 2>/dev/null | wc -l)
        echo "错误数量: $error_count"
        
    } > "$report_file"
    
    log "周报生成完成: $report_file"
}

# 主函数
main() {
    log "开始周维护任务: $WEEK"
    
    check_security_updates
    performance_benchmark
    verify_backups
    optimize_database
    cleanup_disk
    backup_configuration
    generate_weekly_report
    
    log "周维护任务完成: $WEEK"
}

main "$@"
```

### 1.3 月维护任务

#### 每月维护脚本
```bash
#!/bin/bash
# monthly_maintenance.sh

MONTH=$(date '+%Y%m')
MONTHLY_LOG="/var/log/webdav/monthly_maintenance_$MONTH.log"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$MONTHLY_LOG"
}

# 1. 安全漏洞扫描
security_audit() {
    log "执行安全审计"
    
    # 检查文件权限
    find /etc/webdav -type f ! -perm 644 -exec ls -l {} \; >> "$MONTHLY_LOG"
    
    # 检查用户权限
    sudo -u postgres psql webdav_auth -c "
        SELECT username, created_at FROM users 
        WHERE created_at < NOW() - INTERVAL '90 days' 
        AND last_login < NOW() - INTERVAL '30 days';
    " >> "$MONTHLY_LOG"
    
    log "安全审计完成"
}

# 2. 容量规划
capacity_planning() {
    log "容量规划分析"
    
    # 磁盘增长趋势
    echo "磁盘使用趋势:" >> "$MONTHLY_LOG"
    df -h | grep -E '/(boot|var|/)$' >> "$MONTHLY_LOG"
    
    # 数据库增长
    db_size=$(sudo -u postgres psql webdav_auth -t -c "SELECT pg_size_pretty(pg_database_size('webdav_auth'));")
    echo "数据库大小: $db_size" >> "$MONTHLY_LOG"
    
    # 用户增长
    user_count=$(sudo -u postgres psql webdav_auth -t -c "SELECT COUNT(*) FROM users;")
    echo "用户数量: $user_count" >> "$MONTHLY_LOG"
    
    log "容量规划分析完成"
}

# 3. 性能趋势分析
performance_analysis() {
    log "性能趋势分析"
    
    # 收集本月所有基准测试结果
    find /tmp -name "benchmark_*.txt" -mtime -30 -exec cat {} \; > /tmp/performance_data_$MONTH.txt 2>/dev/null
    
    # 分析趋势
    if [ -f "/tmp/performance_data_$MONTH.txt" ]; then
        echo "性能趋势分析:" >> "$MONTHLY_LOG"
        echo "平均响应时间变化:" >> "$MONTHLY_LOG"
        awk '/avg_response_time/ {sum+=$2; count++} END {print "平均:", sum/count, "秒"}' /tmp/performance_data_$MONTH.txt >> "$MONTHLY_LOG"
        
        echo "吞吐量变化:" >> "$MONTHLY_LOG"
        awk '/requests_per_second/ {sum+=$2; count++} END {print "平均:", sum/count, "req/s"}' /tmp/performance_data_$MONTH.txt >> "$MONTHLY_LOG"
    fi
    
    log "性能趋势分析完成"
}

# 4. 配置更新
update_configuration() {
    log "配置更新"
    
    # 检查配置文件是否有更新
    if [ -f "/opt/webdav/config/webdav_proxy.yaml.example" ]; then
        diff /opt/webdav/config/webdav_proxy.yaml.example /etc/webdav/webdav_proxy.yaml > /tmp/config_diff_$MONTH.txt 2>&1
        
        if [ -s "/tmp/config_diff_$MONTH.txt" ]; then
            log "发现配置差异，需要手动检查"
        else
            log "配置文件为最新版本"
        fi
    fi
    
    log "配置更新检查完成"
}

# 5. 文档更新
update_documentation() {
    log "更新文档"
    
    # 更新系统文档
    {
        echo "# 系统文档更新 - $MONTH"
        echo ""
        echo "## 维护记录"
        tail -20 "$MONTHLY_LOG"
        echo ""
        echo "## 性能指标"
        if [ -f "/tmp/performance_data_$MONTH.txt" ]; then
            cat /tmp/performance_data_$MONTH.txt
        fi
        echo ""
        echo "## 配置变更"
        if [ -f "/tmp/config_diff_$MONTH.txt" ]; then
            cat /tmp/config_diff_$MONTH.txt
        fi
    } > "/var/www/html/system_documentation_$MONTH.md"
    
    log "文档更新完成"
}

# 6. 年度维护检查
annual_maintenance_check() {
    current_month=$(date '+%m')
    
    if [ "$current_month" = "01" ]; then
        log "执行年度维护检查"
        
        # 证书更新检查
        cert_expiry=$(openssl x509 -in /etc/ssl/certs/webdav.crt -noout -dates | grep "notAfter" | cut -d= -f2)
        echo "SSL证书到期时间: $cert_expiry" >> "$MONTHLY_LOG"
        
        # 密码策略检查
        echo "检查密码策略:" >> "$MONTHLY_LOG"
        sudo -u postgres psql webdav_auth -c "
            SELECT COUNT(*) FROM users 
            WHERE password_changed < NOW() - INTERVAL '90 days';
        " >> "$MONTHLY_LOG"
        
        # 备份恢复测试
        log "执行备份恢复测试"
        /opt/webdav/scripts/test_recovery.sh >> "$MONTHLY_LOG" 2>&1
        
        log "年度维护检查完成"
    fi
}

# 7. 生成月度报告
generate_monthly_report() {
    log "生成月度报告"
    
    report_file="/var/log/webdav/monthly_report_$MONTH.txt"
    
    {
        echo "WebDAV服务月度报告 - $MONTH"
        echo "=========================================="
        echo ""
        
        echo "系统状态摘要:"
        systemctl status webdav-proxy --no-pager | grep "Active:"
        echo ""
        
        echo "容量使用情况:"
        df -h | grep -E '/(boot|var|/)$'
        echo ""
        
        echo "性能摘要:"
        if [ -f "/tmp/performance_data_$MONTH.txt" ]; then
            awk '/avg_response_time/ {sum+=$2; count++} END {if(count>0) print "平均响应时间:", sum/count, "秒"}' /tmp/performance_data_$MONTH.txt
            awk '/requests_per_second/ {sum+=$2; count++} END {if(count>0) print "平均吞吐量:", sum/count, "req/s"}' /tmp/performance_data_$MONTH.txt
        fi
        echo ""
        
        echo "维护活动:"
        grep "$(date '+%Y-%m')" "$MONTHLY_LOG" | tail -10
        
    } > "$report_file"
    
    log "月度报告生成完成: $report_file"
    
    # 发送报告邮件
    if command -v mail > /dev/null 2>&1; then
        cat "$report_file" | mail -s "WebDAV月度报告 - $MONTH" admin@company.com
    fi
}

# 主函数
main() {
    log "开始月度维护任务: $MONTH"
    
    security_audit
    capacity_planning
    performance_analysis
    update_configuration
    update_documentation
    annual_maintenance_check
    generate_monthly_report
    
    log "月度维护任务完成: $MONTH"
}

main "$@"
```

## 2. 自动化维护

### 2.1 Cron任务配置

```bash
# /etc/cron.d/webdav-maintenance

# 每日维护 (每天凌晨3点)
0 3 * * * root /opt/webdav/scripts/daily_maintenance.sh

# 每周维护 (每周日凌晨4点)
0 4 * * 0 root /opt/webdav/scripts/weekly_maintenance.sh

# 每月维护 (每月1号凌晨5点)
0 5 1 * * root /opt/webdav/scripts/monthly_maintenance.sh

# 健康检查 (每5分钟)
*/5 * * * * root /opt/webdav/scripts/health_monitor.sh

# 日志轮转 (每天凌晨2点)
0 2 * * * root /usr/sbin/logrotate /etc/logrotate.d/webdav

# SSL证书检查 (每周一凌晨6点)
0 6 * * 1 root /opt/webdav/scripts/check_ssl_cert.sh

# 性能测试 (每周三凌晨3点)
0 3 * * 3 root /opt/webdav/scripts/performance_test.sh --auto

# 备份验证 (每周五凌晨4点)
0 4 * * 5 root /opt/webdav/scripts/verify_backups.sh

# 安全扫描 (每月15号凌晨2点)
0 2 15 * * root /opt/webdav/scripts/security_scan.sh
```

### 2.2 Systemd服务配置

```ini
# /etc/systemd/system/webdav-maintenance.service

[Unit]
Description=WebDAV Maintenance Service
After=network.target

[Service]
Type=oneshot
User=webdav
Group=webdav
ExecStart=/opt/webdav/scripts/daily_maintenance.sh
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

### 2.3 维护计划模板

```yaml
# maintenance_schedule.yaml
maintenance_schedule:
  daily:
    time: "03:00"
    tasks:
      - name: "系统健康检查"
        script: "check_system_health.sh"
        duration: "5min"
      - name: "日志清理"
        script: "cleanup_logs.sh"
        duration: "2min"
      - name: "备份验证"
        script: "verify_backups.sh"
        duration: "10min"
      - name: "性能监控"
        script: "collect_metrics.sh"
        duration: "3min"

  weekly:
    time: "04:00"
    day: "Sunday"
    tasks:
      - name: "系统更新检查"
        script: "check_updates.sh"
        duration: "10min"
      - name: "性能基准测试"
        script: "performance_benchmark.sh"
        duration: "30min"
      - name: "数据库优化"
        script: "optimize_database.sh"
        duration: "15min"
      - name: "配置备份"
        script: "backup_config.sh"
        duration: "5min"

  monthly:
    time: "05:00"
    day: "1"
    tasks:
      - name: "安全审计"
        script: "security_audit.sh"
        duration: "30min"
      - name: "容量规划"
        script: "capacity_planning.sh"
        duration: "15min"
      - name: "性能分析"
        script: "performance_analysis.sh"
        duration: "20min"
      - name: "文档更新"
        script: "update_documentation.sh"
        duration: "10min"
```

## 3. 变更管理

### 3.1 配置变更流程

#### 配置变更脚本
```bash
#!/bin/bash
# config_change_management.sh

CHANGE_ID="$1"
CHANGE_DESCRIPTION="$2"
CHANGE_BACKUP_DIR="/backup/config/changes/$CHANGE_ID"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1"
}

backup_current_config() {
    log "备份当前配置"
    
    mkdir -p "$CHANGE_BACKUP_DIR"
    
    # 备份应用配置
    tar -czf "$CHANGE_BACKUP_DIR/webdav_config_backup.tar.gz" /etc/webdav/ 2>/dev/null
    
    # 备份系统配置
    tar -czf "$CHANGE_BACKUP_DIR/system_config_backup.tar.gz" /etc/nginx/nginx.conf /etc/redis/redis.conf 2>/dev/null
    
    # 记录变更信息
    {
        echo "变更ID: $CHANGE_ID"
        echo "变更描述: $CHANGE_DESCRIPTION"
        echo "执行时间: $(date)"
        echo "执行用户: $(whoami)"
    } > "$CHANGE_BACKUP_DIR/change_info.txt"
    
    log "配置备份完成: $CHANGE_BACKUP_DIR"
}

apply_configuration_change() {
    log "应用配置变更"
    
    # 这里应该是实际的配置变更操作
    # 例如: 更新配置文件、重启服务等
    
    # 示例：更新WebDAV配置
    if [ -f "/opt/webdav/config/update_config.py" ]; then
        python3 /opt/webdav/config/update_config.py "$CHANGE_ID"
    fi
    
    log "配置变更应用完成"
}

test_configuration() {
    log "测试配置变更"
    
    # 测试配置语法
    if [ -f "/etc/nginx/nginx.conf" ]; then
        nginx -t
        if [ $? -eq 0 ]; then
            log "Nginx配置测试通过"
        else
            log "Nginx配置测试失败"
            return 1
        fi
    fi
    
    # 重启服务
    systemctl restart webdav-proxy
    
    # 功能测试
    sleep 5
    if curl -f http://localhost:8000/health > /dev/null 2>&1; then
        log "功能测试通过"
    else
        log "功能测试失败"
        return 1
    fi
    
    log "配置测试完成"
}

rollback_configuration() {
    log "回滚配置变更"
    
    if [ -f "$CHANGE_BACKUP_DIR/webdav_config_backup.tar.gz" ]; then
        # 停止服务
        systemctl stop webdav-proxy
        
        # 恢复配置
        tar -xzf "$CHANGE_BACKUP_DIR/webdav_config_backup.tar.gz" -C /
        
        # 重启服务
        systemctl start webdav-proxy
        
        log "配置回滚完成"
    else
        log "找不到备份文件"
        return 1
    fi
}

main() {
    if [ $# -ne 2 ]; then
        echo "用法: $0 <变更ID> <变更描述>"
        exit 1
    fi
    
    log "开始配置变更管理: $CHANGE_ID"
    
    # 备份当前配置
    backup_current_config
    
    # 应用变更
    if apply_configuration_change; then
        # 测试变更
        if test_configuration; then
            log "配置变更成功完成"
            
            # 记录成功
            {
                echo "变更状态: 成功"
                echo "完成时间: $(date)"
            } >> "$CHANGE_BACKUP_DIR/change_info.txt"
        else
            log "配置测试失败，开始回滚"
            rollback_configuration
            
            # 记录失败
            {
                echo "变更状态: 失败并回滚"
                echo "回滚时间: $(date)"
            } >> "$CHANGE_BACKUP_DIR/change_info.txt"
        fi
    else
        log "配置变更应用失败"
        
        # 记录失败
        {
            echo "变更状态: 失败"
            echo "失败时间: $(date)"
        } >> "$CHANGE_BACKUP_DIR/change_info.txt"
    fi
    
    log "配置变更管理完成: $CHANGE_ID"
}

main "$@"
```

### 3.2 版本控制

#### 配置版本管理
```bash
#!/bin/bash
# config_versioning.sh

CONFIG_DIR="/etc/webdav"
VERSION_FILE="$CONFIG_DIR/.version"
GIT_REPO="/opt/webdav/config_repo"

setup_version_control() {
    log "设置配置版本控制"
    
    # 初始化Git仓库
    if [ ! -d "$GIT_REPO" ]; then
        git init "$GIT_REPO"
        cd "$GIT_REPO"
        git config user.email "webdav@company.com"
        git config user.name "WebDAV Maintenance"
    fi
    
    # 创建版本信息
    {
        echo "VERSION=$(date +%Y%m%d_%H%M%S)"
        echo "DATE=$(date)"
        echo "BUILD_USER=$(whoami)"
        echo "BUILD_HOST=$(hostname)"
    } > "$VERSION_FILE"
    
    # 复制配置文件到仓库
    cp -r "$CONFIG_DIR"/* "$GIT_REPO/" 2>/dev/null
    
    # 提交版本
    cd "$GIT_REPO"
    git add .
    git commit -m "Config version $(cat $VERSION_FILE | grep VERSION | cut -d= -f2)"
    
    log "版本控制设置完成"
}

rollback_to_version() {
    local version="$1"
    
    log "回滚到版本: $version"
    
    cd "$GIT_REPO"
    git checkout "$version"
    
    # 复制回配置文件
    cp -r "$GIT_REPO/"* "$CONFIG_DIR/" 2>/dev/null
    
    # 重启服务
    systemctl restart webdav-proxy
    
    log "版本回滚完成"
}

show_version_history() {
    log "版本历史记录"
    
    cd "$GIT_REPO"
    git log --oneline --graph --decorate -10
}

main() {
    case "$1" in
        "setup")
            setup_version_control
            ;;
        "rollback")
            rollback_to_version "$2"
            ;;
        "history")
            show_version_history
            ;;
        *)
            echo "用法: $0 {setup|rollback <version>|history}"
            ;;
    esac
}

main "$@"
```

## 4. 性能优化维护

### 4.1 自动性能调优

#### 性能调优脚本
```bash
#!/bin/bash
# performance_tuning.sh

CURRENT_CONFIG="/etc/webdav/performance.yaml"
TEMP_CONFIG="/tmp/performance_temp.yaml"

optimize_worker_processes() {
    log "优化Worker进程数"
    
    # 根据CPU核心数调整
    cpu_cores=$(nproc)
    worker_processes=$((cpu_cores * 2))
    
    # 更新配置
    sed -i "s/worker_processes:.*/worker_processes: $worker_processes/" "$CURRENT_CONFIG"
    
    log "Worker进程数设置为: $worker_processes"
}

optimize_cache_settings() {
    log "优化缓存设置"
    
    # 根据内存大小调整缓存
    total_memory=$(free -m | awk 'NR==2{print $2}')
    
    if [ "$total_memory" -gt 8192 ]; then
        cache_size=1024  # 1GB
        max_cache=2048   # 2GB
    elif [ "$total_memory" -gt 4096 ]; then
        cache_size=512   # 512MB
        max_cache=1024   # 1GB
    else
        cache_size=256   # 256MB
        max_cache=512    # 512MB
    fi
    
    # 更新缓存配置
    sed -i "s/cache_size:.*/cache_size: $cache_size/" "$CURRENT_CONFIG"
    sed -i "s/max_cache:.*/max_cache: $max_cache/" "$CURRENT_CONFIG"
    
    log "缓存大小设置为: ${cache_size}MB - ${max_cache}MB"
}

optimize_connection_limits() {
    log "优化连接限制"
    
    # 根据系统限制调整
    max_connections=$(ulimit -n)
    worker_connections=$((max_connections / 4))
    
    # 更新配置
    sed -i "s/worker_connections:.*/worker_connections: $worker_connections/" "$CURRENT_CONFIG"
    
    log "Worker连接数设置为: $worker_connections"
}

apply_tuning() {
    log "应用性能调优"
    
    # 应用系统级调优
    echo "
    # 性能调优参数
    net.core.somaxconn = 65535
    net.core.netdev_max_backlog = 5000
    net.ipv4.tcp_max_syn_backlog = 65535
    net.core.netdev_max_backlog = 30000
    " >> /etc/sysctl.d/99-webdav-performance.conf
    
    sysctl -p /etc/sysctl.d/99-webdav-performance.conf
    
    # 重启服务应用配置
    systemctl restart webdav-proxy
    systemctl restart nginx
    
    log "性能调优应用完成"
}

measure_performance() {
    log "测量性能指标"
    
    # 运行基准测试
    python3 /opt/webdav/scripts/performance_test.py --auto > /tmp/performance_measurement.txt 2>&1
    
    # 分析结果
    if [ -f "/tmp/performance_measurement.txt" ]; then
        avg_response_time=$(grep "avg_response_time" /tmp/performance_measurement.txt | awk '{print $2}')
        throughput=$(grep "requests_per_second" /tmp/performance_measurement.txt | awk '{print $2}')
        
        log "平均响应时间: ${avg_response_time}s"
        log "吞吐量: ${throughput} requests/sec"
        
        # 性能判断
        if (( $(echo "$avg_response_time < 0.1" | bc -l) )); then
            log "✓ 性能良好"
        elif (( $(echo "$avg_response_time < 0.5" | bc -l) )); then
            log "⚠ 性能一般"
        else
            log "✗ 性能较差，需要进一步优化"
        fi
    fi
}

main() {
    log "开始自动性能调优"
    
    optimize_worker_processes
    optimize_cache_settings
    optimize_connection_limits
    apply_tuning
    measure_performance
    
    log "自动性能调优完成"
}

main "$@"
```

## 5. 文档维护

### 5.1 自动文档更新

#### 文档生成脚本
```bash
#!/bin/bash
# generate_documentation.sh

DOC_DIR="/var/www/html/docs"
TEMPLATE_DIR="/opt/webdav/docs/templates"
OUTPUT_DIR="$DOC_DIR/generated"

generate_system_info() {
    log "生成系统信息文档"
    
    {
        echo "# WebDAV服务系统信息"
        echo ""
        echo "## 系统信息"
        echo "- 主机名: $(hostname)"
        echo "- 操作系统: $(lsb_release -d | cut -f2)"
        echo "- 内核版本: $(uname -r)"
        echo "- CPU: $(lscpu | grep 'Model name' | cut -d: -f2 | xargs)"
        echo "- 内存: $(free -h | awk 'NR==2{print $2}')"
        echo "- 磁盘空间: $(df -h / | awk 'NR==2{print $4}')"
        echo ""
        
        echo "## 服务信息"
        systemctl status webdav-proxy --no-pager | head -10
        echo ""
        
        echo "## 配置文件信息"
        find /etc/webdav/ -name "*.yaml" -exec echo "### {}" \; -exec head -5 {} \; 2>/dev/null
        echo ""
        
        echo "## 端口信息"
        netstat -tlnp | grep -E "(5000|5006|80|443)"
    } > "$OUTPUT_DIR/system_info.md"
}

generate_performance_report() {
    log "生成性能报告"
    
    # 收集性能数据
    recent_benchmarks=$(find /tmp -name "benchmark_*.txt" -mtime -7)
    
    {
        echo "# WebDAV性能报告"
        echo ""
        echo "## 最近7天性能趋势"
        
        for benchmark in $recent_benchmarks; do
            if [ -f "$benchmark" ]; then
                echo ""
                echo "### $(basename $benchmark)"
                cat "$benchmark"
            fi
        done
    } > "$OUTPUT_DIR/performance_report.md"
}

generate_maintenance_log() {
    log "生成维护日志"
    
    {
        echo "# 维护日志"
        echo ""
        
        # 每日维护日志
        if [ -f "/var/log/webdav/daily_maintenance.log" ]; then
            echo "## 每日维护"
            tail -20 /var/log/webdav/daily_maintenance.log
            echo ""
        fi
        
        # 每周维护日志
        weekly_logs=$(find /var/log/webdav -name "weekly_maintenance_*.log" -mtime -30)
        for log_file in $weekly_logs; do
            echo "## $(basename $log_file)"
            tail -10 "$log_file"
            echo ""
        done
    } > "$OUTPUT_DIR/maintenance_log.md"
}

generate_api_documentation() {
    log "生成API文档"
    
    # 使用Swagger或类似工具生成API文档
    if [ -f "/opt/webdav/docs/api_spec.yaml" ]; then
        # 这里可以集成Swagger UI或其他API文档生成工具
        cp /opt/webdav/docs/api_spec.yaml "$OUTPUT_DIR/api_spec.yaml"
    fi
}

main() {
    log "开始生成文档"
    
    # 创建输出目录
    mkdir -p "$OUTPUT_DIR"
    
    generate_system_info
    generate_performance_report
    generate_maintenance_log
    generate_api_documentation
    
    # 生成索引页
    {
        echo "# WebDAV服务文档"
        echo ""
        echo "## 文档目录"
        echo "- [系统信息](system_info.md)"
        echo "- [性能报告](performance_report.md)"
        echo "- [维护日志](maintenance_log.md)"
        echo "- [API规范](api_spec.yaml)"
        echo ""
        echo "更新时间: $(date)"
    } > "$OUTPUT_DIR/index.md"
    
    log "文档生成完成: $OUTPUT_DIR"
}

main "$@"
```

---

## 维护最佳实践

### 1. 维护计划制定
- **定期维护**: 制定明确的日、周、月维护计划
- **维护窗口**: 在低峰期进行维护操作
- **风险评估**: 评估维护操作的风险和影响
- **回滚计划**: 为每次维护制定回滚方案

### 2. 自动化优先
- **自动化工具**: 尽可能使用自动化工具
- **脚本化操作**: 将重复操作脚本化
- **监控集成**: 将维护与监控系统集成
- **定时执行**: 自动化定时维护任务

### 3. 文档管理
- **变更记录**: 详细记录所有变更
- **操作手册**: 维护标准操作手册
- **知识库**: 建立维护知识库
- **经验分享**: 定期分享维护经验

### 4. 持续改进
- **性能监控**: 持续监控和维护性能
- **流程优化**: 根据经验优化维护流程
- **工具升级**: 定期升级维护工具
- **培训计划**: 制定团队培训计划

### 5. 应急准备
- **应急预案**: 制定详细应急预案
- **快速响应**: 建立快速响应机制
- **恢复方案**: 准备多种恢复方案
- **联系机制**: 建立紧急联系机制

通过建立完善的维护体系，可以确保WebDAV中转服务的长期稳定运行和持续优化。