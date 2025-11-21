# 安全配置指南

## 安全架构概述

群晖NAS WebDAV中转服务采用多层安全防护体系，确保数据传输、存储和访问的全程安全。

## 安全层级架构

```
┌─────────────────────────────────────────────────────────────┐
│                    网络安全层 (Network Security)              │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │    防火墙     │  │   TLS/SSL   │  │   DDoS防护   │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                    认证授权层 (Authentication & Authorization)│
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   多因子认证   │  │  JWT Token  │  │   权限管理   │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                    数据安全层 (Data Security)                │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   数据加密    │  │   数据完整性  │  │   数据备份    │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                    审计监控层 (Audit & Monitoring)           │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   访问日志    │  │   安全监控    │  │   告警系统    │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
```

## 1. 网络安全配置

### 1.1 防火墙配置

#### 群晖NAS防火墙
```bash
# 进入DSM管理界面
控制面板 → 安全性 → 防火墙

# 创建安全规则
规则名称: WebDAV-Secure
协议: TCP
端口: 5006 (HTTPS)
源IP: 192.168.1.0/24 (内网限制)
动作: 允许

# 拒绝其他访问
规则名称: WebDAV-Deny-All
协议: TCP
端口: 5005, 5006
源IP: 全部
动作: 拒绝
```

#### 操作系统防火墙
```bash
# Ubuntu/Debian UFW配置
sudo ufw allow from 192.168.1.0/24 to any port 5006
sudo ufw deny 5005
sudo ufw enable

# CentOS/RHEL Firewalld配置
sudo firewall-cmd --permanent --add-rich-rule="rule family='ipv4' source address='192.168.1.0/24' port protocol='tcp' port='5006' accept"
sudo firewall-cmd --permanent --remove-port=5005/tcp
sudo firewall-cmd --reload

# iptables配置
sudo iptables -A INPUT -p tcp --dport 5006 -s 192.168.1.0/24 -j ACCEPT
sudo iptables -A INPUT -p tcp --dport 5005 -j DROP
sudo iptables -A INPUT -p tcp --dport 5006 -m limit --limit 25/minute --limit-burst 100 -j ACCEPT
```

### 1.2 SSL/TLS配置

#### 生成SSL证书
```bash
# 生成自签名证书 (开发环境)
openssl req -x509 -newkey rsa:4096 -keyout key.pem -out cert.pem -days 365 -nodes

# 生成Let's Encrypt证书 (生产环境)
sudo certbot certonly --standalone -d your-domain.com

# 证书链验证
openssl x509 -in cert.pem -text -noout | grep -A 2 "Subject:"
openssl verify -CAfile ca.pem cert.pem
```

#### WebDAV代理SSL配置
```yaml
# config/ssl_config.yaml
ssl:
  enabled: true
  port: 5443
  certificate_file: "/etc/ssl/certs/webdav.crt"
  private_key_file: "/etc/ssl/private/webdav.key"
  
  # TLS配置
  min_tls_version: "1.2"
  cipher_suites:
    - "ECDHE-RSA-AES256-GCM-SHA384"
    - "ECDHE-RSA-AES128-GCM-SHA256"
    - "ECDHE-RSA-AES256-SHA384"
    - "ECDHE-RSA-AES128-SHA256"
  
  # HSTS配置
  hsts:
    enabled: true
    max_age: 31536000
    include_subdomains: true
    preload: true
  
  # OCSP Stapling
  ocsp_stapling: true
  
  # 证书自动续期
  auto_renewal:
    enabled: true
    renewal_days: 30
```

### 1.3 DDoS防护

#### Nginx限流配置
```nginx
# /etc/nginx/nginx.conf
http {
    # 基础限流
    limit_req_zone $binary_remote_addr zone=webdav_limit:10m rate=10r/s;
    limit_conn_zone $binary_remote_addr zone=webdav_conn:10m;
    
    # 限制连接数
    limit_conn webdav_conn 20;
    
    # 限制请求频率
    limit_req zone=webdav_limit burst=20 nodelay;
    
    # 限制上传大小
    client_max_body_size 100M;
    
    # 安全头
    add_header X-Frame-Options "SAMEORIGIN" always;
    add_header X-XSS-Protection "1; mode=block" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header Referrer-Policy "no-referrer-when-downgrade" always;
    
    server {
        listen 80;
        server_name your-domain.com;
        
        # 强制HTTPS
        return 301 https://$server_name$request_uri;
    }
    
    server {
        listen 443 ssl http2;
        server_name your-domain.com;
        
        # SSL配置
        ssl_certificate /etc/ssl/certs/webdav.crt;
        ssl_certificate_key /etc/ssl/private/webdav.key;
        
        # WebDAV代理配置
        location /webdav/ {
            # 限流
            limit_req zone=webdav_limit burst=10 nodelay;
            limit_conn webdav_conn 20;
            
            # 代理设置
            proxy_pass http://nas_ip:5006/;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            
            # WebDAV特定配置
            proxy_set_header Destination $http_destination;
            proxy_set_header Range $http_range;
            
            # 超时设置
            proxy_connect_timeout 30s;
            proxy_send_timeout 30s;
            proxy_read_timeout 60s;
            
            # 缓冲设置
            proxy_buffering off;
            proxy_request_buffering off;
        }
    }
}
```

## 2. 认证授权配置

### 2.1 多重认证配置

#### Basic Authentication + JWT
```python
# config/auth_config.yaml
auth:
  # Basic认证配置
  basic_auth:
    enabled: true
    users:
      - username: "admin"
        password_hash: "$2b$12$..."
        permissions: ["read", "write", "admin"]
      - username: "user1"
        password_hash: "$2b$12$..."
        permissions: ["read", "write"]
  
  # JWT Token配置
  jwt:
    enabled: true
    secret_key: "${JWT_SECRET_KEY}"
    algorithm: "HS256"
    access_token_expire_minutes: 30
    refresh_token_expire_days: 7
    
  # API Key认证
  api_key:
    enabled: true
    keys:
      - key: "sk-1234567890abcdef"
        user_id: "user1"
        permissions: ["read"]
        expires: "2024-12-31"
    
  # OAuth2配置
  oauth2:
    enabled: false
    provider: "google"
    client_id: "${OAUTH_CLIENT_ID}"
    client_secret: "${OAUTH_CLIENT_SECRET}"
```

#### 认证实现代码
```python
class AuthManager:
    def __init__(self, config):
        self.config = config
        self.password_hasher = bcrypt.PasswordHasher()
        self.jwt_handler = JWTHandler(config.jwt_secret)
        self.user_db = UserDatabase(config.user_db_path)
    
    async def authenticate_request(self, request):
        """多层级认证"""
        # 1. API Key认证
        api_key = request.headers.get('X-API-Key')
        if api_key and await self.verify_api_key(api_key):
            return await self.get_user_by_api_key(api_key)
        
        # 2. JWT Token认证
        auth_header = request.headers.get('Authorization')
        if auth_header and auth_header.startswith('Bearer '):
            token = auth_header[7:]
            try:
                payload = self.jwt_handler.decode(token)
                return await self.user_db.get_user(payload['user_id'])
            except JWTError:
                pass
        
        # 3. Basic认证
        if request.headers.get('Authorization'):
            user = await self.basic_authenticate(request)
            if user:
                return user
        
        return None
    
    async def basic_authenticate(self, request):
        """Basic认证验证"""
        auth_header = request.headers['Authorization']
        if not auth_header.startswith('Basic '):
            return None
        
        import base64
        credentials = base64.b64decode(auth_header[6:]).decode('ascii')
        username, password = credentials.split(':', 1)
        
        user = await self.user_db.get_user_by_username(username)
        if user and self.password_hasher.verify(user.password_hash, password):
            return user
        
        return None
    
    async def authorize(self, user, resource, action):
        """权限验证"""
        # 检查用户权限
        user_permissions = set(user.permissions)
        
        # 资源访问控制矩阵
        resource_permissions = {
            'files:read': ['read'],
            'files:write': ['write'],
            'files:delete': ['delete'],
            'admin:config': ['admin'],
            'admin:users': ['admin'],
            'admin:logs': ['admin']
        }
        
        required_permissions = resource_permissions.get(f"{resource}:{action}", [])
        
        return any(perm in user_permissions for perm in required_permissions)
```

### 2.2 权限管理

#### 细粒度权限控制
```yaml
# config/permissions.yaml
permissions:
  # 角色定义
  roles:
    admin:
      - "files:read"
      - "files:write"
      - "files:delete"
      - "admin:*"
      - "config:read"
      - "config:write"
    
    user:
      - "files:read"
      - "files:write"
    
    readonly:
      - "files:read"
  
  # 资源访问控制
  resources:
    "/shared/docs":
      - role: "admin" -> "files:*"
      - role: "user" -> "files:read,write"
      - role: "readonly" -> "files:read"
    
    "/private/data":
      - role: "admin" -> "files:*"
      - user: "user1" -> "files:read,write"
  
  # IP访问控制
  ip_restrictions:
    "/admin/*":
      - "192.168.1.0/24"
      - "10.0.0.0/8"
    
    "/api/*":
      - "192.168.1.0/24"
      - allow_all: false
```

### 2.3 双因素认证

#### TOTP实现
```python
import pyotp
import qrcode

class TwoFactorAuth:
    def __init__(self):
        self.totp = pyotp.TOTP('base32secret3232')
    
    def generate_secret(self, user_id):
        """为用户生成TOTP密钥"""
        secret = pyotp.random_base32()
        # 保存到数据库
        self.save_secret(user_id, secret)
        return secret
    
    def generate_qr_code(self, user_id, secret):
        """生成二维码"""
        uri = self.totp.provisioning_uri(
            name=f"user_{user_id}@webdav.com",
            issuer_name="WebDAV Proxy"
        )
        
        qr = qrcode.QRCode(version=1, box_size=10, border=5)
        qr.add_data(uri)
        qr.make(fit=True)
        
        img = qr.make_image(fill_color="black", back_color="white")
        return img
    
    async def verify_token(self, user_id, token):
        """验证TOTP令牌"""
        secret = await self.get_user_secret(user_id)
        totp = pyotp.TOTP(secret)
        return totp.verify(token, valid_window=1)
```

## 3. 数据安全配置

### 3.1 数据加密

#### 静态数据加密
```python
from cryptography.fernet import Fernet
import hashlib

class DataEncryption:
    def __init__(self, key):
        self.key = self._generate_key(key)
        self.cipher = Fernet(self.key)
    
    def _generate_key(self, password):
        """从密码生成加密密钥"""
        password_bytes = password.encode()
        salt = b'webdav_salt_2024'  # 固定盐值，生产环境应随机生成
        key = hashlib.pbkdf2_hmac('sha256', password_bytes, salt, 100000)
        return Fernet.generate_key()
    
    def encrypt(self, data):
        """加密数据"""
        if isinstance(data, str):
            data = data.encode()
        return self.cipher.encrypt(data)
    
    def decrypt(self, encrypted_data):
        """解密数据"""
        return self.cipher.decrypt(encrypted_data).decode()

# 配置文件加密
class ConfigEncryption:
    def __init__(self, config_file):
        self.config_file = config_file
        self.encryption = DataEncryption(get_encryption_key())
    
    def encrypt_config(self, config_data):
        """加密配置文件"""
        config_json = json.dumps(config_data)
        return self.encryption.encrypt(config_json)
    
    def decrypt_config(self, encrypted_data):
        """解密配置文件"""
        decrypted_json = self.encryption.decrypt(encrypted_data)
        return json.loads(decrypted_json)
```

### 3.2 数据完整性验证

#### 哈希验证
```python
import hashlib
import hmac

class DataIntegrity:
    def __init__(self, secret_key):
        self.secret_key = secret_key.encode()
    
    def calculate_hash(self, data):
        """计算数据哈希"""
        return hashlib.sha256(data.encode()).hexdigest()
    
    def calculate_hmac(self, data):
        """计算HMAC"""
        return hmac.new(self.secret_key, data.encode(), hashlib.sha256).hexdigest()
    
    def verify_integrity(self, data, expected_hash, expected_hmac):
        """验证数据完整性"""
        actual_hash = self.calculate_hash(data)
        actual_hmac = self.calculate_hmac(data)
        
        return (actual_hash == expected_hash and 
                hmac.compare_digest(actual_hmac, expected_hmac))
```

### 3.3 敏感信息脱敏

#### 日志脱敏
```python
import re

class LogSanitizer:
    def __init__(self):
        # 敏感信息正则表达式
        self.patterns = {
            'password': re.compile(r'password["\s]*[:=]["\s]*([^"\s,]+)', re.IGNORECASE),
            'token': re.compile(r'(?:token|auth|authorization)["\s]*[:=]["\s]*([^"\s,]+)', re.IGNORECASE),
            'api_key': re.compile(r'(?:api[_-]?key)["\s]*[:=]["\s]*([^"\s,]+)', re.IGNORECASE),
            'email': re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'),
            'ip': re.compile(r'\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b'),
            'ssn': re.compile(r'\b\d{3}-?\d{2}-?\d{4}\b')
        }
    
    def sanitize(self, log_message):
        """脱敏日志消息"""
        sanitized = log_message
        
        for name, pattern in self.patterns.items():
            sanitized = pattern.sub(f'***REDACTED_{name.upper()}***', sanitized)
        
        return sanitized
    
    def mask_email(self, email):
        """邮箱脱敏"""
        parts = email.split('@')
        if len(parts) == 2:
            username, domain = parts
            if len(username) > 2:
                return f'{username[0]}***@{domain}'
        return '***@***.com'
```

## 4. 审计监控配置

### 4.1 访问日志

#### 详细访问日志
```python
import logging
import json
from datetime import datetime

class SecurityLogger:
    def __init__(self, config):
        self.logger = logging.getLogger('security')
        self.logger.setLevel(logging.INFO)
        
        # 文件处理器
        file_handler = logging.FileHandler(config.security_log_file)
        file_handler.setLevel(logging.INFO)
        
        # JSON格式化器
        formatter = logging.Formatter('%(message)s')
        file_handler.setFormatter(formatter)
        
        self.logger.addHandler(file_handler)
    
    def log_access(self, user, request, result):
        """记录访问日志"""
        log_entry = {
            'timestamp': datetime.utcnow().isoformat(),
            'user_id': user.id,
            'username': user.username,
            'ip_address': request.client_ip,
            'method': request.method,
            'path': request.path,
            'user_agent': request.headers.get('User-Agent'),
            'result': result,  # 'success', 'denied', 'error'
            'status_code': getattr(request, 'status_code', None)
        }
        
        self.logger.info(json.dumps(log_entry))
    
    def log_auth_event(self, event_type, user, details):
        """记录认证事件"""
        log_entry = {
            'timestamp': datetime.utcnow().isoformat(),
            'event_type': event_type,  # 'login', 'logout', 'failed_login', 'password_change'
            'user_id': user.id if user else None,
            'username': user.username if user else None,
            'ip_address': details.get('ip_address'),
            'details': details
        }
        
        self.logger.info(json.dumps(log_entry))
    
    def log_security_event(self, event_type, details):
        """记录安全事件"""
        log_entry = {
            'timestamp': datetime.utcnow().isoformat(),
            'event_type': event_type,  # 'suspicious_activity', 'ddos_attack', 'brute_force'
            'details': details,
            'severity': self.get_severity(event_type)
        }
        
        self.logger.critical(json.dumps(log_entry))
```

### 4.2 安全监控

#### 异常检测
```python
class SecurityMonitor:
    def __init__(self, config):
        self.config = config
        self.failed_attempts = {}
        self.suspicious_ips = set()
    
    async def monitor_request(self, request):
        """监控请求"""
        ip = request.client_ip
        
        # 检测暴力破解
        await self.detect_brute_force(ip, request)
        
        # 检测异常频率
        await self.detect_rate_anomaly(ip, request)
        
        # 检测异常路径访问
        await self.detect_path_anomaly(ip, request)
    
    async def detect_brute_force(self, ip, request):
        """检测暴力破解攻击"""
        if ip not in self.failed_attempts:
            self.failed_attempts[ip] = []
        
        current_time = datetime.utcnow()
        
        # 清理旧记录 (1小时前)
        self.failed_attempts[ip] = [
            attempt_time for attempt_time in self.failed_attempts[ip]
            if (current_time - attempt_time).seconds < 3600
        ]
        
        if request.status_code == 401:
            self.failed_attempts[ip].append(current_time)
            
            # 1小时内超过10次失败
            if len(self.failed_attempts[ip]) > 10:
                await self.block_ip(ip, "Brute force detected")
                self.suspicious_ips.add(ip)
        else:
            # 认证成功，清除失败记录
            self.failed_attempts[ip] = []
    
    async def detect_rate_anomaly(self, ip, request):
        """检测频率异常"""
        # 实现请求频率检测
        pass
    
    async def block_ip(self, ip, reason):
        """封禁IP"""
        # 添加到黑名单
        self.add_to_blacklist(ip)
        
        # 记录安全事件
        logger.critical(f"IP {ip} blocked: {reason}")
        
        # 发送告警
        await self.send_security_alert(ip, reason)
```

### 4.3 实时告警

#### 告警配置
```yaml
# config/alert_config.yaml
alerts:
  # 告警通道
  channels:
    email:
      enabled: true
      smtp_server: "smtp.gmail.com"
      smtp_port: 587
      username: "${ALERT_EMAIL_USER}"
      password: "${ALERT_EMAIL_PASS}"
      recipients: ["admin@company.com", "security@company.com"]
    
    webhook:
      enabled: true
      url: "https://hooks.slack.com/services/YOUR/SLACK/WEBHOOK"
      channel: "#security-alerts"
    
    sms:
      enabled: false
      api_key: "${SMS_API_KEY}"
      phone_numbers: ["+1234567890"]
  
  # 告警规则
  rules:
    - name: "Multiple Failed Logins"
      condition: "failed_login_attempts > 5 in 1 hour"
      severity: "high"
      channels: ["email", "webhook"]
    
    - name: "DDoS Attack Detected"
      condition: "request_rate > 1000 per minute"
      severity: "critical"
      channels: ["email", "webhook", "sms"]
    
    - name: "Unauthorized Access Attempt"
      condition: "status_code == 403"
      severity: "medium"
      channels: ["email"]
    
    - name: "Suspicious IP Activity"
      condition: "ip_in_suspicious_list"
      severity: "high"
      channels: ["email", "webhook"]
```

## 5. 安全维护

### 5.1 定期安全检查

#### 安全扫描脚本
```bash
#!/bin/bash
# security_scan.sh

echo "Starting security scan..."

# 1. 端口扫描
echo "Scanning open ports..."
nmap -sS -O localhost

# 2. SSL证书检查
echo "Checking SSL certificates..."
openssl s_client -connect localhost:5443 -servername localhost

# 3. 弱密码检查
echo "Checking for weak passwords..."
hydra -l webdav_user -P /usr/share/wordlists/rockyou.txt localhost http-get /webdav/

# 4. 文件权限检查
echo "Checking file permissions..."
find /etc/webdav/ -type f -perm /o+w

# 5. 日志分析
echo "Analyzing security logs..."
grep -i "failed\|error\|attack" /var/log/webdav_security.log

echo "Security scan completed."
```

### 5.2 漏洞管理

#### 依赖漏洞扫描
```bash
#!/bin/bash
# vulnerability_scan.sh

# 使用safety检查Python依赖漏洞
pip install safety
safety check --json --output vulnerability_report.json

# 使用trivy检查容器镜像漏洞
trivy image --format json -o container_vulnerabilities.json webdav-proxy:latest

# 生成漏洞报告
python3 generate_vuln_report.py
```

### 5.3 应急响应

#### 事件响应流程
```python
class IncidentResponse:
    def __init__(self):
        self.response_team = [
            "security@company.com",
            "admin@company.com",
            "oncall@company.com"
        ]
    
    async def handle_security_incident(self, incident):
        """处理安全事件"""
        # 1. 立即响应
        await self.immediate_response(incident)
        
        # 2. 影响评估
        await self.assess_impact(incident)
        
        # 3. 遏制措施
        await self.containment(incident)
        
        # 4. 根除威胁
        await self.eradication(incident)
        
        # 5. 恢复服务
        await self.recovery(incident)
        
        # 6. 事后总结
        await self.post_incident_review(incident)
    
    async def immediate_response(self, incident):
        """立即响应"""
        # 发送告警
        await self.send_alert(incident)
        
        # 临时封禁攻击源
        if incident.severity == 'critical':
            await self.emergency_block(incident.source_ip)
        
        # 启动事件日志
        incident.start_logging()
```

---

## 安全最佳实践

1. **最小权限原则**: 用户只获得必要的最小权限
2. **纵深防御**: 多层安全防护，不依赖单一安全措施
3. **定期更新**: 及时更新系统和依赖包
4. **监控告警**: 建立完善的监控和告警机制
5. **备份恢复**: 定期备份并测试恢复流程
6. **安全培训**: 定期进行安全意识培训
7. **渗透测试**: 定期进行安全测试
8. **应急响应**: 建立完善的事件响应流程

通过实施这些安全配置，可以有效保护WebDAV中转服务的安全性和可靠性。