# 备份和恢复策略

## 备份策略概述

群晖NAS WebDAV中转服务采用多层备份策略，确保数据安全和服务连续性。

## 备份架构

```
┌─────────────────────────────────────────────────────────────┐
│                     本地备份 (Local Backup)                   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   实时备份    │  │   日备份     │  │   周备份     │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                   远程备份 (Remote Backup)                    │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │    S3存储     │  │   另一个NAS   │  │   云备份服务   │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                   灾难恢复 (Disaster Recovery)                │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   快速恢复    │  │   完整重建    │  │   业务连续性   │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
```

## 1. 数据分类和备份优先级

### 1.1 关键数据识别

#### 高优先级数据 (每小时备份)
- 用户认证数据库
- 系统配置文件
- 访问日志
- 缓存索引

#### 中优先级数据 (每日备份)
- WebDAV文件内容
- 用户上传文件
- 同步状态数据
- 监控数据

#### 低优先级数据 (每周备份)
- 应用程序日志
- 临时文件
- 缓存文件
- 调试信息

### 1.2 数据量评估

```bash
# 评估数据量
du -sh /var/lib/webdav/*
df -h

# 评估日志数据量
find /var/log/webdav/ -name "*.log" -type f -exec du -sh {} \;

# 评估配置数据量
find /etc/webdav/ -type f -exec du -sh {} \;
```

## 2. 备份策略设计

### 2.1 3-2-1备份规则

```
3 份数据副本
├── 1 份在生产服务器
├── 1 份在本地备份设备
└── 1 份在远程位置

2 种不同存储介质
├── 存储介质1: 本地磁盘
└── 存储介质2: 网络存储/云存储

1 份异地备份
└── 地理分离的备份位置
```

### 2.2 备份计划

| 数据类型 | 备份频率 | 保留期限 | 存储位置 |
|---------|---------|----------|----------|
| 认证数据库 | 每小时 | 30天 | 本地+远程 |
| 配置文件 | 实时 | 90天 | 本地+远程 |
| 用户文件 | 每日 | 90天 | 本地+远程 |
| 系统日志 | 每周 | 365天 | 本地+云存储 |
| 应用程序 | 安装时 | 永久 | 文档仓库 |

## 3. 备份实现方案

### 3.1 本地备份系统

#### 实时备份脚本
```bash
#!/bin/bash
# realtime_backup.sh

BACKUP_DIR="/backup/realtime/$(date +%Y%m%d)"
SOURCE_DIRS=(
    "/etc/webdav/"
    "/var/lib/webdav/auth/"
    "/var/lib/webdav/config/"
)

# 创建备份目录
mkdir -p "$BACKUP_DIR"

# 实时同步关键文件
for source_dir in "${SOURCE_DIRS[@]}"; do
    if [ -d "$source_dir" ]; then
        rsync -av --delete "$source_dir" "$BACKUP_DIR/"
    fi
done

# 备份数据库
pg_dump webdav_auth > "$BACKUP_DIR/auth_database.sql"

# 创建压缩包
tar -czf "$BACKUP_DIR.tar.gz" -C "$BACKUP_DIR" .
rm -rf "$BACKUP_DIR"

# 清理过期备份
find /backup/realtime/ -name "*.tar.gz" -mtime +7 -delete
```

#### 日度备份脚本
```bash
#!/bin/bash
# daily_backup.sh

DATE=$(date +%Y%m%d)
BACKUP_DIR="/backup/daily/$DATE"
LOG_FILE="/var/log/backup/daily_$DATE.log"

# 创建日志目录
mkdir -p "$(dirname "$LOG_FILE")"

# 创建备份目录
mkdir -p "$BACKUP_DIR"

echo "Starting daily backup at $(date)" | tee -a "$LOG_FILE"

# 备份WebDAV数据
echo "Backing up WebDAV data..." | tee -a "$LOG_FILE"
rsync -av --delete --progress \
    /var/lib/webdav/data/ \
    "$BACKUP_DIR/data/" 2>&1 | tee -a "$LOG_FILE"

# 备份配置文件
echo "Backing up configurations..." | tee -a "$LOG_FILE"
cp -r /etc/webdav/ "$BACKUP_DIR/config/"

# 备份日志文件 (最近7天)
echo "Backing up logs..." | tee -a "$LOG_FILE"
find /var/log/webdav/ -name "*.log" -mtime -7 -exec cp {} "$BACKUP_DIR/logs/" \;

# 备份系统信息
echo "Backing up system information..." | tee -a "$LOG_FILE"
{
    systeminfo > "$BACKUP_DIR/system_info.txt"
    netstat -tuln > "$BACKUP_DIR/network_status.txt"
    ps aux > "$BACKUP_DIR/process_list.txt"
} 2>&1 | tee -a "$LOG_FILE"

# 创建备份验证
echo "Verifying backup..." | tee -a "$LOG_FILE"
if tar -tzf "$BACKUP_DIR.tar.gz" > /dev/null 2>&1; then
    echo "Backup verification successful" | tee -a "$LOG_FILE"
else
    echo "Backup verification failed!" | tee -a "$LOG_FILE"
    exit 1
fi

echo "Daily backup completed at $(date)" | tee -a "$LOG_FILE"
```

### 3.2 远程备份系统

#### S3备份脚本
```bash
#!/bin/bash
# s3_backup.sh

S3_BUCKET="webdav-backups"
AWS_ACCESS_KEY_ID="${AWS_ACCESS_KEY_ID}"
AWS_SECRET_ACCESS_KEY="${AWS_SECRET_ACCESS_KEY}"

DATE=$(date +%Y%m%d)
LOCAL_BACKUP="/backup/daily/$DATE.tar.gz"
S3_KEY="backups/$DATE/webdav_backup.tar.gz"

# 验证备份文件存在
if [ ! -f "$LOCAL_BACKUP" ]; then
    echo "Error: Local backup file not found: $LOCAL_BACKUP"
    exit 1
fi

# 上传到S3
echo "Uploading backup to S3..." | tee -a /var/log/backup/s3_$DATE.log
aws s3 cp "$LOCAL_BACKUP" "s3://$S3_BUCKET/$S3_KEY" --storage-class STANDARD_IA

# 验证上传
if aws s3 ls "s3://$S3_BUCKET/$S3_KEY" > /dev/null 2>&1; then
    echo "S3 upload successful" | tee -a /var/log/backup/s3_$DATE.log
    
    # 清理本地备份 (可选)
    # rm "$LOCAL_BACKUP"
else
    echo "S3 upload failed!" | tee -a /var/log/backup/s3_$DATE.log
    exit 1
fi

# 清理S3上的过期备份 (保留30天)
aws s3 ls "s3://$S3_BUCKET/backups/" --recursive | \
    awk '$1 < "'$(date -d '30 days ago' '+%Y-%m-%d')'" {print $4}' | \
    xargs -I {} aws s3 rm "s3://$S3_BUCKET/{}"
```

#### 群晖NAS到群晖NAS备份
```bash
#!/bin/bash
# synology_to_synology_backup.sh

REMOTE_NAS_IP="192.168.1.100"
REMOTE_NAS_USER="admin"
REMOTE_NAS_SHARE="backup"
LOCAL_SOURCE="/backup/daily"

# 创建远程备份目录
ssh "$REMOTE_NAS_USER@$REMOTE_NAS_IP" \
    "mkdir -p /volume1/$REMOTE_NAS_SHARE/webdav/$(date +%Y%m%d)"

# 同步备份文件
rsync -avz --progress \
    --rsh="ssh -o StrictHostKeyChecking=no" \
    "$LOCAL_SOURCE/" \
    "$REMOTE_NAS_USER@$REMOTE_NAS_IP:/volume1/$REMOTE_NAS_SHARE/webdav/$(date +%Y%m%d)/"

# 验证远程备份
echo "Verifying remote backup..."
REMOTE_CHECK=$(ssh "$REMOTE_NAS_USER@$REMOTE_NAS_IP" \
    "find /volume1/$REMOTE_NAS_SHARE/webdav/$(date +%Y%m%d)/ -type f | wc -l")

LOCAL_CHECK=$(find "$LOCAL_SOURCE" -type f | wc -l)

if [ "$REMOTE_CHECK" -eq "$LOCAL_CHECK" ]; then
    echo "Remote backup verification successful"
else
    echo "Remote backup verification failed!"
    exit 1
fi
```

### 3.3 数据库备份

#### PostgreSQL备份脚本
```bash
#!/bin/bash
# database_backup.sh

DB_NAME="webdav_auth"
DB_USER="webdav_user"
BACKUP_DIR="/backup/database"
DATE=$(date +%Y%m%d_%H%M%S)

# 创建备份目录
mkdir -p "$BACKUP_DIR"

# 逻辑备份
echo "Creating logical backup..."
pg_dump -U "$DB_USER" -h localhost "$DB_NAME" | \
    gzip > "$BACKUP_DIR/${DB_NAME}_${DATE}.sql.gz"

# 物理备份 (需要数据库服务停止)
echo "Creating physical backup..."
systemctl stop postgresql
tar -czf "$BACKUP_DIR/pgdata_${DATE}.tar.gz" -C /var/lib/postgresql/data .
systemctl start postgresql

# 验证备份
echo "Verifying backup..."
if gunzip -t "$BACKUP_DIR/${DB_NAME}_${DATE}.sql.gz"; then
    echo "Database backup successful"
else
    echo "Database backup failed!"
    exit 1
fi

# 清理旧备份 (保留7天)
find "$BACKUP_DIR" -name "${DB_NAME}_*.sql.gz" -mtime +7 -delete
find "$BACKUP_DIR" -name "pgdata_*.tar.gz" -mtime +7 -delete
```

## 4. 恢复策略

### 4.1 快速恢复方案

#### 配置文件恢复
```bash
#!/bin/bash
# restore_config.sh

BACKUP_FILE="$1"
RESTORE_DIR="/etc/webdav"

if [ -z "$BACKUP_FILE" ]; then
    echo "Usage: $0 <backup_file>"
    exit 1
fi

echo "Starting configuration restore..."

# 停止WebDAV服务
systemctl stop webdav-proxy

# 备份当前配置
cp -r "$RESTORE_DIR" "${RESTORE_DIR}.backup.$(date +%Y%m%d_%H%M%S)"

# 解压备份
tar -xzf "$BACKUP_FILE" -C "$RESTORE_DIR"

# 恢复权限
chown -R webdav:webdav "$RESTORE_DIR"
chmod -R 755 "$RESTORE_DIR"

# 重启服务
systemctl start webdav-proxy

echo "Configuration restore completed"
```

#### 数据恢复脚本
```bash
#!/bin/bash
# restore_data.sh

BACKUP_FILE="$1"
TARGET_DIR="/var/lib/webdav/data"

if [ -z "$BACKUP_FILE" ]; then
    echo "Usage: $0 <backup_file>"
    exit 1
fi

echo "Starting data restore from: $BACKUP_FILE"

# 停止相关服务
systemctl stop webdav-proxy
systemctl stop redis

# 备份当前数据
cp -r "$TARGET_DIR" "${TARGET_DIR}.backup.$(date +%Y%m%d_%H%M%S)"

# 解压数据备份
tar -xzf "$BACKUP_FILE" -C "$(dirname "$TARGET_DIR")"

# 恢复权限
chown -R webdav:webdav "$TARGET_DIR"
chmod -R 755 "$TARGET_DIR"

# 重启服务
systemctl start redis
systemctl start webdav-proxy

echo "Data restore completed"
```

### 4.2 数据库恢复

#### PostgreSQL恢复脚本
```bash
#!/bin/bash
# restore_database.sh

BACKUP_FILE="$1"
DB_NAME="webdav_auth"
DB_USER="webdav_user"

if [ -z "$BACKUP_FILE" ]; then
    echo "Usage: $0 <backup_file>"
    exit 1
fi

echo "Starting database restore from: $BACKUP_FILE"

# 停止相关服务
systemctl stop webdav-proxy

# 恢复逻辑备份
echo "Restoring logical backup..."
gunzip -c "$BACKUP_FILE" | psql -U "$DB_USER" -h localhost "$DB_NAME"

# 如果需要物理恢复
if [[ "$BACKUP_FILE" == *"pgdata"* ]]; then
    echo "Restoring physical backup..."
    systemctl stop postgresql
    rm -rf /var/lib/postgresql/data/*
    tar -xzf "$BACKUP_FILE" -C /var/lib/postgresql/data
    chown -R postgres:postgres /var/lib/postgresql/data
    systemctl start postgresql
fi

# 重启服务
systemctl start webdav-proxy

echo "Database restore completed"
```

### 4.3 灾难恢复

#### 完整系统恢复流程
```bash
#!/bin/bash
# disaster_recovery.sh

RECOVERY_SCRIPT="$1"

case "$RECOVERY_SCRIPT" in
    "quick")
        echo "Performing quick recovery..."
        ./restore_config.sh /backup/latest/config.tar.gz
        ;;
    "full")
        echo "Performing full system recovery..."
        ./restore_database.sh /backup/latest/database.sql.gz
        ./restore_data.sh /backup/latest/data.tar.gz
        ;;
    "cluster")
        echo "Performing cluster recovery..."
        # 恢复主节点
        ./restore_database.sh /backup/latest/database.sql.gz
        ./restore_data.sh /backup/latest/data.tar.gz
        
        # 恢复从节点
        ssh node2 "./restore_data.sh /backup/latest/data.tar.gz"
        ssh node3 "./restore_data.sh /backup/latest/data.tar.gz"
        ;;
    *)
        echo "Usage: $0 {quick|full|cluster}"
        exit 1
        ;;
esac

echo "Disaster recovery completed"
```

## 5. 备份验证和测试

### 5.1 备份验证

#### 自动验证脚本
```bash
#!/bin/bash
# verify_backup.sh

BACKUP_FILE="$1"

if [ -z "$BACKUP_FILE" ]; then
    echo "Usage: $0 <backup_file>"
    exit 1
fi

echo "Verifying backup file: $BACKUP_FILE"

# 检查文件存在
if [ ! -f "$BACKUP_FILE" ]; then
    echo "Error: Backup file not found"
    exit 1
fi

# 检查文件大小
FILE_SIZE=$(stat -f%z "$BACKUP_FILE" 2>/dev/null || stat -c%s "$BACKUP_FILE")
if [ "$FILE_SIZE" -lt 1024 ]; then
    echo "Error: Backup file too small"
    exit 1
fi

# 检查压缩文件完整性
if [[ "$BACKUP_FILE" == *.gz ]]; then
    if ! gunzip -t "$BACKUP_FILE"; then
        echo "Error: Corrupted gzip file"
        exit 1
    fi
fi

# 检查tar文件完整性
if [[ "$BACKUP_FILE" == *.tar* ]]; then
    if ! tar -tzf "$BACKUP_FILE" > /dev/null 2>&1; then
        echo "Error: Corrupted tar file"
        exit 1
    fi
fi

# 检查文件内容
echo "Checking backup contents..."
tar -tzf "$BACKUP_FILE" | head -10

echo "Backup verification completed successfully"
```

### 5.2 恢复测试

#### 定期恢复测试
```bash
#!/bin/bash
# test_recovery.sh

TEST_DIR="/tmp/recovery_test_$(date +%Y%m%d_%H%M%S)"
LATEST_BACKUP="/backup/daily/$(ls -1t /backup/daily/ | head -1)"

echo "Starting recovery test..."

# 创建测试环境
mkdir -p "$TEST_DIR"
cd "$TEST_DIR"

# 解压备份到测试目录
echo "Extracting backup to test directory..."
tar -xzf "$LATEST_BACKUP"

# 验证关键文件
echo "Verifying critical files..."
CRITICAL_FILES=(
    "config/webdav_proxy.yaml"
    "auth/users.db"
    "logs/recent.log"
)

for file in "${CRITICAL_FILES[@]}"; do
    if [ ! -f "$file" ]; then
        echo "Error: Critical file missing: $file"
        exit 1
    fi
done

# 模拟配置恢复
echo "Testing configuration restoration..."
cp -r config /tmp/config_test
./restore_config.sh /tmp/config_test

# 清理测试环境
cd /
rm -rf "$TEST_DIR"

echo "Recovery test completed successfully"
```

## 6. 监控和告警

### 6.1 备份监控

#### 备份状态监控脚本
```python
#!/usr/bin/env python3
# backup_monitor.py

import os
import smtplib
from datetime import datetime, timedelta
from email.mime.text import MimeText
from email.mime.multipart import MimeMultipart

class BackupMonitor:
    def __init__(self, config):
        self.config = config
        self.backup_dir = config['backup_dir']
        self.alert_email = config['alert_email']
    
    def check_backup_health(self):
        """检查备份健康状态"""
        issues = []
        
        # 检查最新备份
        latest_backup = self.get_latest_backup()
        if not latest_backup:
            issues.append("No backup found in the last 24 hours")
        
        # 检查备份文件大小
        backup_size = os.path.getsize(latest_backup) if latest_backup else 0
        if backup_size < 1024:  # 小于1KB
            issues.append(f"Backup file too small: {backup_size} bytes")
        
        # 检查备份时间
        backup_time = datetime.fromtimestamp(os.path.getmtime(latest_backup))
        if datetime.now() - backup_time > timedelta(hours=25):
            issues.append("Latest backup is older than 25 hours")
        
        return issues
    
    def get_latest_backup(self):
        """获取最新备份文件"""
        backups = [f for f in os.listdir(self.backup_dir) if f.endswith('.tar.gz')]
        if not backups:
            return None
        
        latest = max(backups, key=lambda x: os.path.getmtime(os.path.join(self.backup_dir, x)))
        return os.path.join(self.backup_dir, latest)
    
    def send_alert(self, issues):
        """发送告警邮件"""
        if not issues:
            return
        
        subject = f"WebDAV Backup Alert - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        body = "Backup issues detected:\n\n" + "\n".join(issues)
        
        msg = MimeMultipart()
        msg['From'] = self.alert_email
        msg['To'] = self.alert_email
        msg['Subject'] = subject
        msg.attach(MimeText(body, 'plain'))
        
        try:
            server = smtplib.SMTP('localhost')
            server.send_message(msg)
            server.quit()
        except Exception as e:
            print(f"Failed to send alert email: {e}")

if __name__ == "__main__":
    config = {
        'backup_dir': '/backup/daily',
        'alert_email': 'admin@company.com'
    }
    
    monitor = BackupMonitor(config)
    issues = monitor.check_backup_health()
    
    if issues:
        monitor.send_alert(issues)
        print(f"Alert sent with {len(issues)} issues")
    else:
        print("All backups are healthy")
```

## 7. 自动化调度

### 7.1 Cron任务配置

```bash
# /etc/cron.d/webdav-backup

# 实时备份 (每5分钟)
*/5 * * * * root /opt/webdav/scripts/realtime_backup.sh

# 日度备份 (每天凌晨2点)
0 2 * * * root /opt/webdav/scripts/daily_backup.sh

# 周度备份 (每周日凌晨3点)
0 3 * * 0 root /opt/webdav/scripts/weekly_backup.sh

# 远程备份 (每天凌晨4点)
0 4 * * * root /opt/webdav/scripts/s3_backup.sh

# 备份验证 (每天早上8点)
0 8 * * * root /opt/webdav/scripts/verify_backup.sh /backup/daily/latest.tar.gz

# 恢复测试 (每周日凌晨1点)
0 1 * * 0 root /opt/webdav/scripts/test_recovery.sh

# 清理过期备份 (每周日凌晨5点)
0 5 * * 0 root /opt/webdav/scripts/cleanup_old_backups.sh

# 备份健康检查 (每小时)
0 * * * * root /opt/webdav/scripts/backup_monitor.py
```

### 7.2 systemd服务配置

```ini
# /etc/systemd/system/webdav-backup.service

[Unit]
Description=WebDAV Backup Service
After=network.target

[Service]
Type=oneshot
User=webdav
Group=webdav
ExecStart=/opt/webdav/scripts/daily_backup.sh
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

---

## 备份恢复最佳实践

### 1. 制定明确的RTO/RPO目标
- **RTO (恢复时间目标)**: 4小时内恢复关键服务
- **RPO (恢复点目标)**: 最多丢失1小时数据

### 2. 定期测试恢复流程
- 每月进行一次完整恢复测试
- 记录恢复时间和问题
- 优化恢复流程

### 3. 多重备份验证
- 备份后立即验证完整性
- 定期进行异地恢复测试
- 监控备份存储健康状态

### 4. 文档化恢复流程
- 详细记录恢复步骤
- 制定应急联系清单
- 定期更新文档

### 5. 容量规划
- 监控备份数据增长
- 定期清理过期备份
- 预留足够的存储空间

通过实施这套完整的备份和恢复策略，可以确保WebDAV中转服务的数据安全和业务连续性。