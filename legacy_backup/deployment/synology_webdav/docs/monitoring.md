# 监控和日志管理指南

## 监控架构概述

群晖NAS WebDAV中转服务采用全方位的监控体系，通过实时监控、日志分析、性能指标收集，确保系统稳定运行。

## 监控架构图

```
┌─────────────────────────────────────────────────────────────┐
│                    数据收集层 (Data Collection)               │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   指标收集    │  │   日志收集    │  │   事件收集    │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                    数据存储层 (Data Storage)                  │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   Prometheus │  │  Elasticsearch│  │   InfluxDB  │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                    可视化展示层 (Visualization)               │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   Grafana   │  │   Kibana    │  │   自定义面板   │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────┐
│                    告警通知层 (Alerting)                      │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐           │
│  │   邮件告警    │  │   短信告警    │  │   Webhook   │           │
│  └─────────────┘  └─────────────┘  └─────────────┘           │
└─────────────────────────────────────────────────────────────┘
```

## 1. 系统监控

### 1.1 Prometheus监控配置

#### Prometheus配置文件
```yaml
# prometheus.yml
global:
  scrape_interval: 15s
  evaluation_interval: 15s

rule_files:
  - "webdav_rules.yml"

alerting:
  alertmanagers:
    - static_configs:
        - targets:
          - alertmanager:9093

scrape_configs:
  - job_name: 'webdav-proxy'
    static_configs:
      - targets: ['localhost:8000']
    metrics_path: '/metrics'
    scrape_interval: 5s
    
  - job_name: 'nginx-exporter'
    static_configs:
      - targets: ['localhost:9113']
    metrics_path: '/metrics'
    
  - job_name: 'redis-exporter'
    static_configs:
      - targets: ['localhost:9121']
    metrics_path: '/metrics'
    
  - job_name: 'postgres-exporter'
    static_configs:
      - targets: ['localhost:9187']
    metrics_path: '/metrics'
    
  - job_name: 'node-exporter'
    static_configs:
      - targets: ['localhost:9100']
    metrics_path: '/metrics'
```

#### WebDAV服务指标定义
```python
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST
import time
import psutil

class WebDAVMetrics:
    def __init__(self):
        # 请求指标
        self.request_count = Counter(
            'webdav_requests_total',
            'Total WebDAV requests',
            ['method', 'status', 'endpoint']
        )
        
        self.request_duration = Histogram(
            'webdav_request_duration_seconds',
            'WebDAV request duration',
            ['method', 'endpoint'],
            buckets=(0.1, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0, float('inf'))
        )
        
        # 系统指标
        self.active_connections = Gauge(
            'webdav_active_connections',
            'Number of active connections'
        )
        
        self.cache_hit_rate = Gauge(
            'webdav_cache_hit_rate',
            'Cache hit rate (0-1)'
        )
        
        self.memory_usage = Gauge(
            'webdav_memory_usage_bytes',
            'Memory usage in bytes'
        )
        
        self.cpu_usage = Gauge(
            'webdav_cpu_usage_percent',
            'CPU usage percentage'
        )
        
        # 业务指标
        self.files_uploaded = Counter(
            'webdav_files_uploaded_total',
            'Total files uploaded'
        )
        
        self.files_downloaded = Counter(
            'webdav_files_downloaded_total',
            'Total files downloaded'
        )
        
        self.storage_used = Gauge(
            'webdav_storage_used_bytes',
            'Storage space used in bytes'
        )
    
    def record_request(self, method, endpoint, status_code, duration):
        """记录请求指标"""
        self.request_count.labels(
            method=method,
            endpoint=endpoint,
            status=status_code
        ).inc()
        
        self.request_duration.labels(
            method=method,
            endpoint=endpoint
        ).observe(duration)
    
    def update_system_metrics(self):
        """更新系统指标"""
        process = psutil.Process()
        memory_info = process.memory_info()
        
        self.memory_usage.set(memory_info.rss)
        self.cpu_usage.set(process.cpu_percent())
        
        # 连接数统计
        connections = len(psutil.net_connections())
        self.active_connections.set(connections)

# Prometheus指标端点
@app.route('/metrics')
def metrics():
    metrics.update_system_metrics()
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
```

#### 监控规则配置
```yaml
# webdav_rules.yml
groups:
  - name: webdav_alerts
    rules:
      - alert: HighRequestRate
        expr: rate(webdav_requests_total[5m]) > 100
        for: 2m
        labels:
          severity: warning
        annotations:
          summary: "High request rate detected"
          description: "Request rate is {{ $value }} requests/sec"
      
      - alert: HighResponseTime
        expr: histogram_quantile(0.95, rate(webdav_request_duration_seconds_bucket[5m])) > 2
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "High response time detected"
          description: "95th percentile response time is {{ $value }}s"
      
      - alert: HighErrorRate
        expr: rate(webdav_requests_total{status=~"5.."}[5m]) / rate(webdav_requests_total[5m]) > 0.1
        for: 2m
        labels:
          severity: critical
        annotations:
          summary: "High error rate detected"
          description: "Error rate is {{ $value | humanizePercentage }}"
      
      - alert: LowCacheHitRate
        expr: webdav_cache_hit_rate < 0.8
        for: 5m
        labels:
          severity: warning
        annotations:
          summary: "Low cache hit rate"
          description: "Cache hit rate is {{ $value }}"
      
      - alert: HighMemoryUsage
        expr: webdav_memory_usage_bytes > 1073741824  # 1GB
        for: 2m
        labels:
          severity: warning
        annotations:
          summary: "High memory usage"
          description: "Memory usage is {{ $value | humanizeBytes }}"
      
      - alert: ServiceDown
        expr: up{job="webdav-proxy"} == 0
        for: 1m
        labels:
          severity: critical
        annotations:
          summary: "WebDAV service is down"
          description: "WebDAV service has been down for more than 1 minute"
```

### 1.2 Grafana仪表板配置

#### Grafana仪表板JSON
```json
{
  "dashboard": {
    "id": null,
    "title": "WebDAV Proxy Monitoring",
    "tags": ["webdav", "monitoring"],
    "timezone": "browser",
    "panels": [
      {
        "id": 1,
        "title": "Request Rate",
        "type": "graph",
        "targets": [
          {
            "expr": "rate(webdav_requests_total[5m])",
            "legendFormat": "{{method}} - {{endpoint}}"
          }
        ],
        "yAxes": [
          {
            "label": "Requests/sec"
          }
        ]
      },
      {
        "id": 2,
        "title": "Response Time",
        "type": "graph",
        "targets": [
          {
            "expr": "histogram_quantile(0.95, rate(webdav_request_duration_seconds_bucket[5m]))",
            "legendFormat": "95th percentile"
          },
          {
            "expr": "histogram_quantile(0.50, rate(webdav_request_duration_seconds_bucket[5m]))",
            "legendFormat": "50th percentile"
          }
        ]
      },
      {
        "id": 3,
        "title": "Error Rate",
        "type": "singlestat",
        "targets": [
          {
            "expr": "rate(webdav_requests_total{status=~\"5..\"}[5m]) / rate(webdav_requests_total[5m]) * 100"
          }
        ],
        "valueName": "current"
      },
      {
        "id": 4,
        "title": "Cache Hit Rate",
        "type": "singlestat",
        "targets": [
          {
            "expr": "webdav_cache_hit_rate * 100"
          }
        ],
        "valueName": "current"
      },
      {
        "id": 5,
        "title": "System Resources",
        "type": "graph",
        "targets": [
          {
            "expr": "webdav_memory_usage_bytes / 1024 / 1024",
            "legendFormat": "Memory (MB)"
          },
          {
            "expr": "webdav_cpu_usage_percent",
            "legendFormat": "CPU (%)"
          }
        ]
      }
    ],
    "time": {
      "from": "now-1h",
      "to": "now"
    },
    "refresh": "5s"
  }
}
```

## 2. 日志管理

### 2.1 结构化日志配置

#### 日志配置
```python
import logging
import json
import sys
from datetime import datetime

class StructuredLogger:
    def __init__(self, name, log_level=logging.INFO):
        self.logger = logging.getLogger(name)
        self.logger.setLevel(log_level)
        
        # 移除默认处理器
        self.logger.handlers.clear()
        
        # JSON格式化器
        json_handler = logging.StreamHandler(sys.stdout)
        json_formatter = JSONFormatter()
        json_handler.setFormatter(json_formatter)
        self.logger.addHandler(json_handler)
        
        # 文件处理器 (错误日志)
        error_handler = logging.FileHandler('/var/log/webdav/errors.log')
        error_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        error_handler.setFormatter(error_formatter)
        error_handler.setLevel(logging.ERROR)
        self.logger.addHandler(error_handler)
    
    def info(self, message, **kwargs):
        self.logger.info(message, extra=kwargs)
    
    def warning(self, message, **kwargs):
        self.logger.warning(message, extra=kwargs)
    
    def error(self, message, **kwargs):
        self.logger.error(message, extra=kwargs)
    
    def critical(self, message, **kwargs):
        self.logger.critical(message, extra=kwargs)

class JSONFormatter(logging.Formatter):
    def format(self, record):
        log_entry = {
            'timestamp': datetime.utcnow().isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
        }
        
        # 添加额外的字段
        for key, value in record.__dict__.items():
            if key not in ['name', 'msg', 'args', 'levelname', 'levelno', 
                          'pathname', 'filename', 'module', 'exc_info', 
                          'exc_text', 'stack_info', 'lineno', 'funcName', 
                          'created', 'msecs', 'relativeCreated', 'thread', 
                          'threadName', 'processName', 'process', 'getMessage', 'message']:
                log_entry[key] = value
        
        return json.dumps(log_entry, ensure_ascii=False)

# 使用示例
logger = StructuredLogger('webdav_proxy')

# 记录WebDAV请求
logger.info(
    "WebDAV request",
    method="PROPFIND",
    path="/webdav/documents/",
    user_id="user123",
    client_ip="192.168.1.100",
    user_agent="Cyberduck/7.1.0"
)

# 记录缓存命中
logger.info(
    "Cache hit",
    cache_key="abc123def456",
    cache_level="L2",
    response_size=1024
)

# 记录错误
logger.error(
    "Authentication failed",
    error_type="InvalidCredentials",
    username="admin",
    client_ip="192.168.1.200"
)
```

### 2.2 ELK Stack集成

#### Filebeat配置
```yaml
# /etc/filebeat/filebeat.yml

filebeat.inputs:
- type: log
  enabled: true
  paths:
    - /var/log/webdav/*.log
  fields:
    service: webdav-proxy
    environment: production
  fields_under_root: true
  multiline.pattern: '^\d{4}-\d{2}-\d{2}'
  multiline.negate: true
  multiline.match: after

processors:
- add_host_metadata:
    when.not.contains.tags: forwarded
- add_docker_metadata: ~
- add_kubernetes_metadata: ~

output.elasticsearch:
  hosts: ["elasticsearch:9200"]
  index: "webdav-logs-%{+yyyy.MM.dd}"
  template.pattern: "webdav-logs-*"
  template.name: "webdav-logs"
  template.overwrite: false

setup.kibana:
  host: "kibana:5601"

logging.level: info
logging.to_files: true
logging.files:
  path: /var/log/filebeat
  name: filebeat
  keepfiles: 7
  permissions: 0644
```

#### Elasticsearch索引模板
```json
{
  "index_patterns": ["webdav-logs-*"],
  "version": 1,
  "settings": {
    "number_of_shards": 1,
    "number_of_replicas": 1,
    "index.refresh_interval": "5s",
    "index.codec": "best_compression",
    "analysis": {
      "analyzer": {
        "webdav_analyzer": {
          "type": "custom",
          "tokenizer": "standard",
          "filter": [
            "lowercase",
            "stop",
            "webdav_synonym"
          ]
        }
      }
    }
  },
  "mappings": {
    "properties": {
      "timestamp": {
        "type": "date",
        "format": "strict_date_optional_time||epoch_millis"
      },
      "level": {
        "type": "keyword"
      },
      "message": {
        "type": "text",
        "analyzer": "webdav_analyzer"
      },
      "method": {
        "type": "keyword"
      },
      "path": {
        "type": "keyword"
      },
      "user_id": {
        "type": "keyword"
      },
      "client_ip": {
        "type": "ip"
      },
      "response_time": {
        "type": "float"
      },
      "status_code": {
        "type": "integer"
      },
      "user_agent": {
        "type": "keyword"
      }
    }
  }
}
```

### 2.3 日志分析查询

#### Kibana查询示例
```json
{
  "query": {
    "bool": {
      "must": [
        {
          "range": {
            "timestamp": {
              "gte": "now-1h",
              "lte": "now"
            }
          }
        },
        {
          "match": {
            "level": "ERROR"
          }
        }
      ]
    }
  },
  "aggs": {
    "error_count_by_type": {
      "terms": {
        "field": "error_type",
        "size": 10
      }
    },
    "error_rate_per_minute": {
      "date_histogram": {
        "field": "timestamp",
        "calendar_interval": "minute"
      }
    }
  }
}
```

## 3. 告警系统

### 3.1 Alertmanager配置

#### Alertmanager配置
```yaml
# alertmanager.yml

global:
  smtp_smarthost: 'smtp.gmail.com:587'
  smtp_from: 'alerts@company.com'
  smtp_auth_username: 'alerts@company.com'
  smtp_auth_password: 'app_password'

route:
  group_by: ['alertname', 'service']
  group_wait: 10s
  group_interval: 10s
  repeat_interval: 1h
  receiver: 'default'
  routes:
    - match:
        severity: critical
      receiver: 'critical-alerts'
    - match:
        severity: warning
      receiver: 'warning-alerts'

receivers:
  - name: 'default'
    email_configs:
      - to: 'admin@company.com'
        subject: 'WebDAV Alert: {{ .GroupLabels.alertname }}'
        body: |
          {{ range .Alerts }}
          Alert: {{ .Annotations.summary }}
          Description: {{ .Annotations.description }}
          Time: {{ .StartsAt }}
          {{ end }}

  - name: 'critical-alerts'
    email_configs:
      - to: 'admin@company.com,oncall@company.com'
        subject: 'CRITICAL: {{ .GroupLabels.alertname }}'
        body: |
          CRITICAL ALERT DETECTED!
          
          {{ range .Alerts }}
          Alert: {{ .Annotations.summary }}
          Description: {{ .Annotations.description }}
          Time: {{ .StartsAt }}
          Severity: {{ .Labels.severity }}
          Instance: {{ .Labels.instance }}
          {{ end }}
    
    # Slack通知
    slack_configs:
      - api_url: 'https://hooks.slack.com/services/YOUR/SLACK/WEBHOOK'
        channel: '#alerts'
        title: 'Critical WebDAV Alert'
        text: |
          {{ range .Alerts }}
          *Alert:* {{ .Annotations.summary }}
          *Description:* {{ .Annotations.description }}
          *Time:* {{ .StartsAt }}
          *Instance:* {{ .Labels.instance }}
          {{ end }}
    
    # Webhook通知
    webhook_configs:
      - url: 'http://pagerduty-webhook/service_integration_key'
        send_resolved: true

  - name: 'warning-alerts'
    email_configs:
      - to: 'admin@company.com'
        subject: 'Warning: {{ .GroupLabels.alertname }}'
        body: |
          {{ range .Alerts }}
          Alert: {{ .Annotations.summary }}
          Description: {{ .Annotations.description }}
          Time: {{ .StartsAt }}
          {{ end }}

inhibit_rules:
  - source_match:
      severity: 'critical'
    target_match:
      severity: 'warning'
    equal: ['alertname', 'instance']
```

### 3.2 自定义告警脚本

#### 邮件告警脚本
```python
#!/usr/bin/env python3
import smtplib
import json
from email.mime.text import MimeText
from email.mime.multipart import MimeMultipart
from datetime import datetime

class EmailAlertSender:
    def __init__(self, config):
        self.smtp_server = config['smtp_server']
        self.smtp_port = config['smtp_port']
        self.username = config['username']
        self.password = config['password']
        self.from_email = config['from_email']
        self.to_emails = config['to_emails']
    
    def send_alert(self, alert_data):
        """发送告警邮件"""
        try:
            # 创建邮件
            msg = MimeMultipart()
            msg['From'] = self.from_email
            msg['To'] = ', '.join(self.to_emails)
            msg['Subject'] = self.get_subject(alert_data)
            
            # 邮件内容
            body = self.generate_email_body(alert_data)
            msg.attach(MimeText(body, 'html', 'utf-8'))
            
            # 发送邮件
            with smtplib.SMTP(self.smtp_server, self.smtp_port) as server:
                server.starttls()
                server.login(self.username, self.password)
                server.send_message(msg)
            
            return True
        except Exception as e:
            print(f"Failed to send email alert: {e}")
            return False
    
    def get_subject(self, alert_data):
        """生成邮件主题"""
        severity = alert_data.get('severity', 'info').upper()
        alert_name = alert_data.get('alertname', 'Unknown Alert')
        instance = alert_data.get('instance', '')
        
        if severity == 'CRITICAL':
            return f"🔴 CRITICAL: {alert_name} on {instance}"
        elif severity == 'WARNING':
            return f"🟡 WARNING: {alert_name} on {instance}"
        else:
            return f"ℹ️ INFO: {alert_name} on {instance}"
    
    def generate_email_body(self, alert_data):
        """生成邮件内容"""
        template = """
        <html>
        <body>
            <h2 style="color: {color};">{severity} Alert</h2>
            
            <table border="1" cellpadding="10" style="border-collapse: collapse;">
                <tr>
                    <td><strong>Alert Name:</strong></td>
                    <td>{alertname}</td>
                </tr>
                <tr>
                    <td><strong>Instance:</strong></td>
                    <td>{instance}</td>
                </tr>
                <tr>
                    <td><strong>Description:</strong></td>
                    <td>{description}</td>
                </tr>
                <tr>
                    <td><strong>Time:</strong></td>
                    <td>{timestamp}</td>
                </tr>
                <tr>
                    <td><strong>Severity:</strong></td>
                    <td>{severity}</td>
                </tr>
                <tr>
                    <td><strong>Summary:</strong></td>
                    <td>{summary}</td>
                </tr>
            </table>
            
            <p><em>This alert was generated at {timestamp}.</em></p>
        </body>
        </html>
        """
        
        # 颜色映射
        color_map = {
            'CRITICAL': 'red',
            'WARNING': 'orange',
            'INFO': 'blue'
        }
        
        return template.format(
            color=color_map.get(alert_data.get('severity', 'info'), 'gray'),
            **alert_data,
            timestamp=datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')
        )

# 使用示例
if __name__ == "__main__":
    alert_data = {
        'alertname': 'HighErrorRate',
        'instance': 'webdav-proxy-1',
        'description': 'Error rate exceeded 10%',
        'severity': 'critical',
        'summary': 'WebDAV service error rate is 15%',
        'timestamp': datetime.now().isoformat()
    }
    
    config = {
        'smtp_server': 'smtp.gmail.com',
        'smtp_port': 587,
        'username': 'alerts@company.com',
        'password': 'app_password',
        'from_email': 'alerts@company.com',
        'to_emails': ['admin@company.com', 'oncall@company.com']
    }
    
    sender = EmailAlertSender(config)
    sender.send_alert(alert_data)
```

## 4. 实时监控面板

### 4.1 Web界面监控

#### 监控面板前端
```html
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>WebDAV 监控面板</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <script src="https://cdn.jsdelivr.net/npm/socket.io-client/dist/socket.io.js"></script>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.1.3/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        .metric-card {
            border-radius: 10px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            padding: 20px;
            margin: 10px 0;
        }
        .metric-value {
            font-size: 2em;
            font-weight: bold;
        }
        .status-online { color: #28a745; }
        .status-warning { color: #ffc107; }
        .status-critical { color: #dc3545; }
        .chart-container {
            position: relative;
            height: 400px;
            margin: 20px 0;
        }
    </style>
</head>
<body>
    <div class="container-fluid">
        <h1 class="mt-3">WebDAV Proxy 监控面板</h1>
        
        <!-- 关键指标卡片 -->
        <div class="row">
            <div class="col-md-3">
                <div class="metric-card">
                    <h5>请求数/秒</h5>
                    <div class="metric-value status-online" id="requestRate">0</div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="metric-card">
                    <h5>平均响应时间</h5>
                    <div class="metric-value" id="avgResponseTime">0ms</div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="metric-card">
                    <h5>错误率</h5>
                    <div class="metric-value" id="errorRate">0%</div>
                </div>
            </div>
            <div class="col-md-3">
                <div class="metric-card">
                    <h5>缓存命中率</h5>
                    <div class="metric-value status-online" id="cacheHitRate">0%</div>
                </div>
            </div>
        </div>
        
        <!-- 图表区域 -->
        <div class="row">
            <div class="col-md-8">
                <div class="metric-card">
                    <h5>请求趋势</h5>
                    <div class="chart-container">
                        <canvas id="requestChart"></canvas>
                    </div>
                </div>
            </div>
            <div class="col-md-4">
                <div class="metric-card">
                    <h5>服务状态</h5>
                    <div id="serviceStatus">
                        <div class="mb-2">
                            <span class="status-indicator status-online"></span>
                            WebDAV Proxy
                        </div>
                        <div class="mb-2">
                            <span class="status-indicator status-online"></span>
                            Redis Cache
                        </div>
                        <div class="mb-2">
                            <span class="status-indicator status-warning"></span>
                            Database
                        </div>
                    </div>
                </div>
            </div>
        </div>
        
        <!-- 实时日志 -->
        <div class="row">
            <div class="col-12">
                <div class="metric-card">
                    <h5>实时日志</h5>
                    <div id="logContainer" style="height: 300px; overflow-y: auto; background: #f8f9fa; padding: 10px; font-family: monospace;">
                    </div>
                </div>
            </div>
        </div>
    </div>

    <script>
        // WebSocket连接
        const socket = io();
        
        // 图表配置
        const requestChartCtx = document.getElementById('requestChart').getContext('2d');
        const requestChart = new Chart(requestChartCtx, {
            type: 'line',
            data: {
                labels: [],
                datasets: [{
                    label: '请求数/秒',
                    data: [],
                    borderColor: 'rgb(75, 192, 192)',
                    tension: 0.1
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        beginAtZero: true
                    }
                }
            }
        });
        
        // 更新指标
        function updateMetrics(data) {
            document.getElementById('requestRate').textContent = data.requestRate.toFixed(2);
            document.getElementById('avgResponseTime').textContent = (data.avgResponseTime * 1000).toFixed(0) + 'ms';
            document.getElementById('errorRate').textContent = (data.errorRate * 100).toFixed(2) + '%';
            document.getElementById('cacheHitRate').textContent = (data.cacheHitRate * 100).toFixed(1) + '%';
        }
        
        // 更新图表
        function updateChart(data) {
            const time = new Date().toLocaleTimeString();
            requestChart.data.labels.push(time);
            requestChart.data.datasets[0].data.push(data.requestRate);
            
            // 保持最近30个数据点
            if (requestChart.data.labels.length > 30) {
                requestChart.data.labels.shift();
                requestChart.data.datasets[0].data.shift();
            }
            
            requestChart.update('none');
        }
        
        // 添加日志
        function addLog(logEntry) {
            const logContainer = document.getElementById('logContainer');
            const logElement = document.createElement('div');
            logElement.innerHTML = `
                <span style="color: #6c757d;">[${logEntry.timestamp}]</span>
                <span style="color: ${getLogLevelColor(logEntry.level)};">[${logEntry.level}]</span>
                <span>${logEntry.message}</span>
            `;
            logContainer.appendChild(logElement);
            logContainer.scrollTop = logContainer.scrollHeight;
        }
        
        function getLogLevelColor(level) {
            switch(level) {
                case 'ERROR': return '#dc3545';
                case 'WARNING': return '#ffc107';
                case 'INFO': return '#28a745';
                default: return '#6c757d';
            }
        }
        
        // 接收实时数据
        socket.on('metrics', function(data) {
            updateMetrics(data);
            updateChart(data);
        });
        
        socket.on('log', function(logEntry) {
            addLog(logEntry);
        });
        
        socket.on('status', function(statusData) {
            updateServiceStatus(statusData);
        });
        
        // 初始加载数据
        fetch('/api/metrics')
            .then(response => response.json())
            .then(data => {
                updateMetrics(data);
                updateChart(data);
            });
    </script>
</body>
</html>
```

#### WebSocket服务器
```python
from aiohttp import web
import socketio
import asyncio
import json

sio = socketio.AsyncServer(cors_allowed_origins="*")

class MonitoringWebSocket:
    def __init__(self, app):
        self.app = app
        self.setup_routes()
        
    def setup_routes(self):
        """设置WebSocket路由"""
        # HTML页面
        self.app.router.add_get('/', self.dashboard)
        self.app.router.add_get('/metrics', self.get_metrics)
        
        # WebSocket事件
        sio.on('connect', self.on_connect)
        sio.on('disconnect', self.on_disconnect)
        
    async def dashboard(self, request):
        """返回监控面板页面"""
        with open('monitoring_dashboard.html', 'r', encoding='utf-8') as f:
            return web.Response(text=f.read(), content_type='text/html')
    
    async def get_metrics(self, request):
        """获取当前指标"""
        metrics = {
            'requestRate': self.get_request_rate(),
            'avgResponseTime': self.get_avg_response_time(),
            'errorRate': self.get_error_rate(),
            'cacheHitRate': self.get_cache_hit_rate(),
            'timestamp': time.time()
        }
        return web.json_response(metrics)
    
    async def on_connect(self, sid, environ):
        """WebSocket连接"""
        print(f"Client {sid} connected")
        
        # 发送初始数据
        await sio.emit('metrics', self.get_current_metrics())
        await sio.emit('status', self.get_service_status())
    
    async def on_disconnect(self, sid):
        """WebSocket断开连接"""
        print(f"Client {sid} disconnected")
    
    async def broadcast_metrics(self, metrics):
        """广播指标数据"""
        await sio.emit('metrics', metrics)
    
    async def broadcast_log(self, log_entry):
        """广播日志数据"""
        await sio.emit('log', log_entry)
    
    async def broadcast_status(self, status_data):
        """广播状态数据"""
        await sio.emit('status', status_data)

# 后台任务：定期发送数据
async def monitoring_task(ws_server):
    """后台监控任务"""
    while True:
        try:
            # 收集指标
            metrics = ws_server.get_current_metrics()
            await ws_server.broadcast_metrics(metrics)
            
            # 广播服务状态
            status = ws_server.get_service_status()
            await ws_server.broadcast_status(status)
            
            await asyncio.sleep(5)  # 每5秒发送一次
        except Exception as e:
            print(f"Monitoring task error: {e}")
            await asyncio.sleep(5)

# 使用示例
if __name__ == "__main__":
    app = web.Application()
    ws_server = MonitoringWebSocket(app)
    
    # 挂载socket.io
    sio.attach(app, socketio_path='/socket.io')
    
    # 启动后台任务
    asyncio.create_task(monitoring_task(ws_server))
    
    web.run_app(app, host='0.0.0.0', port=8080)
```

---

## 监控最佳实践

### 1. 关键监控指标
- **性能指标**: 响应时间、吞吐量、错误率
- **资源指标**: CPU、内存、磁盘、网络
- **业务指标**: 缓存命中率、用户访问量
- **安全指标**: 失败登录、异常访问

### 2. 告警策略
- **阈值告警**: 超出预设阈值
- **趋势告警**: 指标趋势异常
- **组合告警**: 多指标关联告警
- **静态告警**: 服务状态变化

### 3. 日志管理
- **结构化日志**: 便于查询和分析
- **日志级别**: 合理设置日志级别
- **日志轮转**: 防止日志文件过大
- **敏感信息**: 避免记录敏感数据

### 4. 性能优化
- **异步监控**: 不影响服务性能
- **采样策略**: 合理的数据采样
- **压缩存储**: 节省存储空间
- **定期清理**: 清理过期监控数据

通过实施这套完整的监控和日志管理体系，可以实时掌握WebDAV中转服务的运行状态，及时发现问题并进行处理。