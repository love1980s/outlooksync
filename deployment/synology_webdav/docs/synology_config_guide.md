# 群晖NAS WebDAV服务配置指南

## 目录
1. [准备工作](#准备工作)
2. [启用WebDAV服务](#启用webdav服务)
3. [用户权限配置](#用户权限配置)
4. [SSL/TLS配置](#ssltls配置)
5. [防火墙设置](#防火墙设置)
6. [性能优化](#性能优化)
7. [故障排除](#故障排除)

## 准备工作

### 系统要求
- 群晖NAS型号：DS218、DS418、DS918+ 或更高型号
- DSM版本：6.0 或更高版本
- 内存：建议2GB以上
- 网络：稳定的网络连接

### 端口准备
确保以下端口可用：
- **WebDAV端口**: 5005 (HTTP) / 5006 (HTTPS)
- **Web管理端口**: 5000 (HTTP) / 5001 (HTTPS)

## 启用WebDAV服务

### 方法一：通过Web管理界面

1. **登录DSM管理界面**
   ```
   打开浏览器，访问: http://your-nas-ip:5000
   或 https://your-nas-ip:5001 (推荐使用HTTPS)
   ```

2. **安装WebDAV Server套件**
   ```
   控制面板 → 套件中心 → 搜索"WebDAV Server" → 安装
   ```

3. **启动WebDAV服务**
   ```
   主菜单 → WebDAV Server → 启用WebDAV服务
   ```

### 方法二：通过命令行

1. **SSH连接群晖NAS**
   ```bash
   ssh admin@your-nas-ip
   ```

2. **安装WebDAV Server**
   ```bash
   sudo synopkg install WebDAVServer
   ```

3. **启动服务**
   ```bash
   sudo synopkg start WebDAVServer
   ```

## 用户权限配置

### 创建专用WebDAV用户

1. **创建用户**
   ```
   控制面板 → 用户账号 → 新增
   用户名: webdav_user
   密码: 设置强密码
   ```

2. **配置用户权限**
   ```
   用户账号 → webdav_user → 编辑
   - 勾选"WebDAV Server"权限
   - 设置访问的共享文件夹权限
   ```

### 设置文件夹权限

1. **共享文件夹权限**
   ```
   控制面板 → 共享文件夹
   选择要共享的文件夹 → 编辑
   ```
   
2. **权限设置**
   ```
   webdav_user:
   - 读取: ✓
   - 写入: ✓
   - 删除: ✓ (根据需求)
   ```

## SSL/TLS配置

### 启用HTTPS (推荐)

1. **获取SSL证书**
   ```
   控制面板 → 安全性 → 证书
   - 申请Let's Encrypt证书 (推荐)
   - 或上传自有证书
   ```

2. **配置WebDAV HTTPS**
   ```
   主菜单 → WebDAV Server → 设置
   - 启用HTTPS: ✓
   - 端口: 5006
   - 选择SSL证书
   ```

### 强制HTTPS访问

```nginx
# nginx配置示例 (在WebDAV代理服务器上)
server {
    listen 80;
    server_name your-domain.com;
    return 301 https://$server_name$request_uri;
}

server {
    listen 443 ssl;
    server_name your-domain.com;
    
    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;
    
    location /webdav/ {
        proxy_pass http://nas-ip:5006/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

## 防火墙设置

### 群晖防火墙配置

1. **创建防火墙规则**
   ```
   控制面板 → 安全性 → 防火墙
   规则 → 新增
   ```

2. **允许WebDAV端口**
   ```
   端口: 5005,5006
   源IP: 允许访问的IP范围
   动作: 允许
   ```

### 网络防火墙配置

```bash
# iptables配置示例
# 允许WebDAV访问
iptables -A INPUT -p tcp --dport 5005 -j ACCEPT
iptables -A INPUT -p tcp --dport 5006 -j ACCEPT

# 限制访问频率
iptables -A INPUT -p tcp --dport 5006 -m limit --limit 25/minute --limit-burst 100 -j ACCEPT
```

## 性能优化

### 连接数优化

1. **调整最大连接数**
   ```
   WebDAV Server → 设置 → 高级
   最大并发连接数: 50-100
   ```

### 缓存配置

1. **启用客户端缓存**
   ```
   WebDAV Server → 设置 → 缓存
   启用客户端缓存: ✓
   缓存时间: 3600秒
   ```

### 压缩配置

1. **启用Gzip压缩**
   ```
   WebDAV Server → 设置 → 压缩
   启用压缩: ✓
   压缩级别: 6
   ```

## 验证配置

### 功能测试

1. **使用WebDAV客户端测试**
   ```bash
   # Linux/macOS
   cadaver http://your-nas-ip:5006/
   
   # Windows
   # 映射网络驱动器: \\your-nas-ip@5006\webdav\
   ```

2. **命令行测试**
   ```bash
   curl -u webdav_user:password \
        -X PROPFIND http://your-nas-ip:5006/ \
        -H "Depth: 1"
   ```

### 性能测试

```bash
# 安装测试工具
pip install webdav-client2

# 运行性能测试
python3 -c "
import time
import requests
from requests.auth import HTTPBasicAuth

start_time = time.time()
response = requests.options(
    'http://your-nas-ip:5006/',
    auth=HTTPBasicAuth('webdav_user', 'password')
)
end_time = time.time()

print(f'Response time: {end_time - start_time:.3f}s')
print(f'Status code: {response.status_code}')
print(f'Supported methods: {response.headers.get(\"DAV\", \"N/A\")}')
"
```

## 故障排除

### 常见问题及解决方案

#### 1. 连接被拒绝
```bash
# 检查服务状态
sudo synopkg status WebDAVServer

# 重启服务
sudo synopkg restart WebDAVServer

# 检查端口监听
netstat -tlnp | grep 5005
```

#### 2. 认证失败
```bash
# 检查用户权限
curl -i -X OPTIONS http://your-nas-ip:5006/ \
     -u webdav_user:password

# 验证用户配置
# 在DSM控制面板中检查用户权限
```

#### 3. SSL证书问题
```bash
# 重新申请证书
sudo cert renew

# 检查证书有效性
openssl x509 -in /usr/local/etc/certificate/webdav/cert.pem -text -noout
```

#### 4. 性能问题
```bash
# 检查资源使用
top | grep webdav
iotop

# 调整连接限制
echo "max_connections=100" > /usr/local/etc/webdav.conf
```

### 日志查看

```bash
# 查看WebDAV服务日志
tail -f /var/log/webdav.log

# 查看系统日志
tail -f /var/log/messages | grep webdav

# 查看认证日志
tail -f /var/log/auth.log | grep webdav
```

## 安全最佳实践

### 1. 密码策略
- 使用强密码 (最少12位，包含大小写字母、数字、特殊字符)
- 定期更换密码
- 启用双因素认证

### 2. 访问控制
```bash
# 限制访问IP
echo "allowed_ips=192.168.1.0/24,10.0.0.0/8" >> /etc/webdav.conf

# 启用访问日志
echo "log_access=true" >> /etc/webdav.conf
```

### 3. 定期维护
```bash
# 每周检查服务状态
sudo synopkg status WebDAVServer

# 每月更新DSM和套件
sudo synoupgrade

# 定期清理日志
sudo logrotate -f /etc/logrotate.d/webdav
```

## 备份配置

### 配置文件备份
```bash
# 备份WebDAV配置
cp -r /usr/local/etc/webdav/ /backup/webdav_config_$(date +%Y%m%d)/

# 备份用户配置
synouser --dump > /backup/webdav_users_$(date +%Y%m%d).json
```

### 定期备份脚本
```bash
#!/bin/bash
# backup_webdav.sh

DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="/backup/webdav/$DATE"

mkdir -p $BACKUP_DIR

# 备份配置
cp -r /usr/local/etc/webdav/ $BACKUP_DIR/config/

# 备份日志
cp /var/log/webdav.log $BACKUP_DIR/

# 备份证书
cp /usr/local/etc/certificate/webdav/* $BACKUP_DIR/certs/

echo "WebDAV backup completed: $BACKUP_DIR"
```

---

**注意**: 请根据您的具体网络环境和安全要求调整配置。建议定期更新DSM系统和WebDAV Server套件以获得最新的安全补丁。