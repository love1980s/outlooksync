# Microsoft Graph Webhook实现代码示例

本文档提供了Microsoft Graph Webhook的完整实现代码示例，涵盖多个编程语言和关键技术点。

---

## 1. 基础Webhook端点实现

### 1.1 Node.js/Express实现

```javascript
const express = require('express');
const crypto = require('crypto');
const app = express();

app.use(express.text({ type: '*/*' }));

// 配置常量
const CLIENT_STATE = process.env.CLIENT_STATE || 'your-secret-client-state';
const SUBSCRIPTION_EXPIRATION_HOURS = 24;

// 验证令牌验证函数
function validateToken(token) {
    // 在实际应用中，这应该是更复杂的验证逻辑
    return token && token.length > 0;
}

// 处理WebHook请求的主端点
app.post('/webhook', async (req, res) => {
    const startTime = Date.now();
    
    try {
        const body = req.body;
        
        // 检查是否包含验证令牌
        if (body.validationToken) {
            console.log('收到验证令牌:', body.validationToken);
            return res.status(200).send(body.validationToken);
        }
        
        // 处理实际的通知
        if (body.value && Array.isArray(body.value)) {
            console.log(`收到 ${body.value.length} 个通知`);
            
            // 验证每个通知
            for (const notification of body.value) {
                if (!validateNotification(notification)) {
                    console.error('通知验证失败:', notification);
                    continue;
                }
                
                // 异步处理通知（不阻塞响应）
                processNotificationAsync(notification).catch(err => {
                    console.error('处理通知时出错:', err);
                });
            }
        }
        
        // 快速响应以避免超时
        const processingTime = Date.now() - startTime;
        console.log(`处理时间: ${processingTime}ms`);
        
        if (processingTime > 10000) {
            // 超过10秒，返回202 Accepted
            return res.status(202).json({ 
                message: '通知已接收，正在处理',
                timestamp: new Date().toISOString()
            });
        } else if (processingTime > 3000) {
            // 超过3秒但少于10秒，返回202 Accepted
            return res.status(202).json({ 
                message: '通知已接收，异步处理中',
                timestamp: new Date().toISOString()
            });
        } else {
            // 3秒内完成，返回200 OK
            return res.status(200).json({ 
                message: '通知处理完成',
                timestamp: new Date().toISOString()
            });
        }
        
    } catch (error) {
        console.error('Webhook处理错误:', error);
        return res.status(500).json({ error: '内部服务器错误' });
    }
});

// 通知验证函数
function validateNotification(notification) {
    // 验证clientState
    if (notification.clientState !== CLIENT_STATE) {
        console.error('clientState验证失败');
        return false;
    }
    
    // 验证必需字段
    const requiredFields = ['subscriptionId', 'resource', 'changeType'];
    for (const field of requiredFields) {
        if (!notification[field]) {
            console.error(`缺少必需字段: ${field}`);
            return false;
        }
    }
    
    return true;
}

// 异步处理通知
async function processNotificationAsync(notification) {
    console.log(`处理通知: ${notification.changeType} - ${notification.resource}`);
    
    // 根据资源类型进行不同处理
    if (notification.resource.includes('/events')) {
        await processCalendarEvent(notification);
    } else if (notification.resource.includes('/me/messages')) {
        await processEmailMessage(notification);
    } else {
        console.log(`未知资源类型: ${notification.resource}`);
    }
}

// 处理日历事件
async function processCalendarEvent(notification) {
    try {
        // 根据changeType执行不同操作
        switch (notification.changeType) {
            case 'created':
                console.log('新日历事件已创建');
                // 处理新事件创建逻辑
                break;
            case 'updated':
                console.log('日历事件已更新');
                // 处理事件更新逻辑
                break;
            case 'deleted':
                console.log('日历事件已删除');
                // 处理事件删除逻辑
                break;
        }
        
        // 这里可以添加同步到其他系统的逻辑
        await syncToExternalSystem(notification);
        
    } catch (error) {
        console.error('处理日历事件时出错:', error);
        throw error;
    }
}

// 处理邮件消息
async function processEmailMessage(notification) {
    console.log('邮件消息变更:', notification.changeType);
    // 实现邮件处理逻辑
}

// 同步到外部系统
async function syncToExternalSystem(notification) {
    // 实现与外部系统的同步逻辑
    console.log('同步到外部系统:', notification.resource);
}

// 健康检查端点
app.get('/health', (req, res) => {
    res.status(200).json({
        status: 'healthy',
        timestamp: new Date().toISOString(),
        uptime: process.uptime()
    });
});

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
    console.log(`Webhook服务器运行在端口 ${PORT}`);
});

// 优雅关闭
process.on('SIGTERM', () => {
    console.log('收到SIGTERM信号，正在优雅关闭...');
    process.exit(0);
});

process.on('SIGINT', () => {
    console.log('收到SIGINT信号，正在优雅关闭...');
    process.exit(0);
});
```

### 1.2 Python/Flask实现

```python
from flask import Flask, request, jsonify
import hashlib
import hmac
import time
import json
import logging
from datetime import datetime, timedelta
import asyncio

app = Flask(__name__)

# 配置
CLIENT_STATE = "your-secret-client-state"
SUBSCRIPTION_EXPIRATION_HOURS = 24

# 设置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@app.route('/webhook', methods=['POST'])
def webhook_handler():
    start_time = time.time()
    
    try:
        data = request.get_json() or {}
        
        # 处理验证令牌
        if 'validationToken' in data:
            logger.info(f"收到验证令牌: {data['validationToken']}")
            return data['validationToken'], 200, {'Content-Type': 'text/plain'}
        
        # 处理通知
        if 'value' in data and isinstance(data['value'], list):
            notifications_count = len(data['value'])
            logger.info(f"收到 {notifications_count} 个通知")
            
            # 验证和处理通知
            for notification in data['value']:
                if validate_notification(notification):
                    # 异步处理通知
                    process_notification_async(notification)
                else:
                    logger.error(f"通知验证失败: {notification}")
        
        # 根据处理时间返回响应
        processing_time = time.time() - start_time
        
        if processing_time > 10:
            return jsonify({
                'message': '通知已接收，正在处理',
                'timestamp': datetime.utcnow().isoformat()
            }), 202
        elif processing_time > 3:
            return jsonify({
                'message': '通知已接收，异步处理中',
                'timestamp': datetime.utcnow().isoformat()
            }), 202
        else:
            return jsonify({
                'message': '通知处理完成',
                'timestamp': datetime.utcnow().isoformat()
            }), 200
            
    except Exception as e:
        logger.error(f"Webhook处理错误: {str(e)}")
        return jsonify({'error': '内部服务器错误'}), 500

def validate_notification(notification):
    """验证通知的合法性"""
    try:
        # 验证clientState
        if notification.get('clientState') != CLIENT_STATE:
            logger.error("clientState验证失败")
            return False
        
        # 验证必需字段
        required_fields = ['subscriptionId', 'resource', 'changeType']
        for field in required_fields:
            if field not in notification:
                logger.error(f"缺少必需字段: {field}")
                return False
        
        return True
        
    except Exception as e:
        logger.error(f"验证通知时出错: {str(e)}")
        return False

def process_notification_async(notification):
    """异步处理通知"""
    try:
        logger.info(f"处理通知: {notification['changeType']} - {notification['resource']}")
        
        # 根据资源类型处理
        if '/events' in notification['resource']:
            process_calendar_event(notification)
        elif '/me/messages' in notification['resource']:
            process_email_message(notification)
        else:
            logger.info(f"未知资源类型: {notification['resource']}")
            
    except Exception as e:
        logger.error(f"处理通知时出错: {str(e)}")

def process_calendar_event(notification):
    """处理日历事件"""
    try:
        change_type = notification['changeType']
        resource = notification['resource']
        
        logger.info(f"日历事件变更: {change_type}")
        
        # 根据变更类型执行不同逻辑
        if change_type == 'created':
            logger.info("新日历事件已创建")
            # 处理新事件创建
        elif change_type == 'updated':
            logger.info("日历事件已更新")
            # 处理事件更新
        elif change_type == 'deleted':
            logger.info("日历事件已删除")
            # 处理事件删除
            
        # 同步到外部系统
        sync_to_external_system(notification)
        
    except Exception as e:
        logger.error(f"处理日历事件时出错: {str(e)}")

def process_email_message(notification):
    """处理邮件消息"""
    logger.info(f"邮件消息变更: {notification['changeType']}")
    # 实现邮件处理逻辑

def sync_to_external_system(notification):
    """同步到外部系统"""
    logger.info(f"同步到外部系统: {notification['resource']}")
    # 实现与外部系统的同步逻辑

@app.route('/health', methods=['GET'])
def health_check():
    """健康检查端点"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.utcnow().isoformat(),
        'uptime': time.time()
    }), 200

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
```

---

## 2. 订阅管理示例

### 2.1 创建订阅

```javascript
// 创建日历事件订阅
async function createCalendarSubscription(accessToken, notificationUrl) {
    const subscription = {
        changeType: 'created,updated,deleted',
        notificationUrl: notificationUrl,
        resource: '/me/events',
        expirationDateTime: new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString(), // 24小时后过期
        clientState: CLIENT_STATE,
        lifecycleNotificationUrl: `${notificationUrl}/lifecycle`
    };

    try {
        const response = await fetch('https://graph.microsoft.com/v1.0/subscriptions', {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${accessToken}`,
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(subscription)
        });

        if (!response.ok) {
            throw new Error(`创建订阅失败: ${response.status} ${response.statusText}`);
        }

        const result = await response.json();
        console.log('订阅创建成功:', result);
        return result;
        
    } catch (error) {
        console.error('创建订阅时出错:', error);
        throw error;
    }
}
```

### 2.2 刷新订阅

```javascript
// 刷新订阅
async function renewSubscription(accessToken, subscriptionId) {
    const expirationDateTime = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString();
    
    try {
        const response = await fetch(`https://graph.microsoft.com/v1.0/subscriptions/${subscriptionId}`, {
            method: 'PATCH',
            headers: {
                'Authorization': `Bearer ${accessToken}`,
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ expirationDateTime })
        });

        if (!response.ok) {
            throw new Error(`刷新订阅失败: ${response.status} ${response.statusText}`);
        }

        const result = await response.json();
        console.log('订阅刷新成功:', result);
        return result;
        
    } catch (error) {
        console.error('刷新订阅时出错:', error);
        throw error;
    }
}
```

### 2.3 删除订阅

```javascript
// 删除订阅
async function deleteSubscription(accessToken, subscriptionId) {
    try {
        const response = await fetch(`https://graph.microsoft.com/v1.0/subscriptions/${subscriptionId}`, {
            method: 'DELETE',
            headers: {
                'Authorization': `Bearer ${accessToken}`
            }
        });

        if (!response.ok) {
            throw new Error(`删除订阅失败: ${response.status} ${response.statusText}`);
        }

        console.log('订阅删除成功:', subscriptionId);
        
    } catch (error) {
        console.error('删除订阅时出错:', error);
        throw error;
    }
}
```

---

## 3. 生命周期管理

### 3.1 生命周期通知处理

```javascript
// 处理生命周期通知
app.post('/webhook/lifecycle', (req, res) => {
    try {
        const lifecycleNotification = req.body;
        
        switch (lifecycleNotification.lifecycleEvent) {
            case 'subscriptionRemoved':
                handleSubscriptionRemoved(lifecycleNotification);
                break;
            case 'subscriptionUnsubscribed':
                handleSubscriptionUnsubscribed(lifecycleNotification);
                break;
            case 'missedNotifications':
                handleMissedNotifications(lifecycleNotification);
                break;
            case 'tokenExpired':
                handleTokenExpired(lifecycleNotification);
                break;
            default:
                console.log('未知的生命周期事件:', lifecycleNotification.lifecycleEvent);
        }
        
        res.status(200).json({ message: '生命周期通知处理完成' });
        
    } catch (error) {
        console.error('处理生命周期通知时出错:', error);
        res.status(500).json({ error: '处理失败' });
    }
});

function handleTokenExpired(notification) {
    console.log('访问令牌已过期，订阅ID:', notification.subscriptionId);
    // 重新获取访问令牌并刷新订阅
    refreshAccessTokenAndSubscription(notification.subscriptionId);
}

function handleSubscriptionRemoved(notification) {
    console.log('订阅已被移除，订阅ID:', notification.subscriptionId);
    // 清理相关数据
    cleanupSubscriptionData(notification.subscriptionId);
}

function handleMissedNotifications(notification) {
    console.log('存在错过的通知，数量:', notification.missedNotificationCount);
    // 实现错过通知的恢复逻辑
    recoverMissedNotifications(notification.subscriptionId);
}
```

### 3.2 订阅刷新调度器

```javascript
const schedule = require('node-schedule');

// 订阅刷新调度器
class SubscriptionScheduler {
    constructor() {
        this.refreshJobs = new Map();
    }

    // 安排订阅刷新
    scheduleRefresh(subscriptionId, expirationTime) {
        // 在过期前1小时刷新
        const refreshTime = new Date(new Date(expirationTime).getTime() - 60 * 60 * 1000);
        
        const job = schedule.scheduleJob(refreshTime, async () => {
            try {
                console.log(`开始刷新订阅: ${subscriptionId}`);
                await renewSubscription(accessToken, subscriptionId);
                console.log(`订阅刷新成功: ${subscriptionId}`);
            } catch (error) {
                console.error(`订阅刷新失败: ${subscriptionId}`, error);
                // 如果刷新失败，1小时后重试
                setTimeout(() => {
                    this.scheduleRefresh(subscriptionId, expirationTime);
                }, 60 * 60 * 1000);
            }
        });

        this.refreshJobs.set(subscriptionId, job);
    }

    // 取消刷新任务
    cancelRefresh(subscriptionId) {
        const job = this.refreshJobs.get(subscriptionId);
        if (job) {
            job.cancel();
            this.refreshJobs.delete(subscriptionId);
            console.log(`已取消订阅刷新任务: ${subscriptionId}`);
        }
    }

    // 获取所有订阅状态
    getAllSchedules() {
        const schedules = [];
        for (const [subscriptionId, job] of this.refreshJobs.entries()) {
            schedules.push({
                subscriptionId,
                nextRun: job.nextInvocation(),
                scheduled: job != null
            });
        }
        return schedules;
    }
}

// 使用示例
const scheduler = new SubscriptionScheduler();

// 创建订阅后安排刷新
async function createAndScheduleSubscription(accessToken, notificationUrl) {
    const subscription = await createCalendarSubscription(accessToken, notificationUrl);
    
    // 安排刷新任务
    scheduler.scheduleRefresh(
        subscription.id, 
        subscription.expirationDateTime
    );
    
    return subscription;
}
```

---

## 4. 监控和日志

### 4.1 性能监控中间件

```javascript
// 性能监控中间件
function performanceMonitor(req, res, next) {
    const startTime = Date.now();
    
    res.on('finish', () => {
        const endTime = Date.now();
        const duration = endTime - startTime;
        const statusCode = res.statusCode;
        
        // 记录性能指标
        performanceLogger.info({
            method: req.method,
            url: req.url,
            statusCode,
            duration,
            timestamp: new Date().toISOString(),
            userAgent: req.get('User-Agent'),
            ip: req.ip
        });
        
        // 检查是否触发限流
        if (duration > 10000) {
            performanceLogger.warn({
                message: '响应时间超过10秒，可能触发限流',
                subscriptionId: req.body?.value?.[0]?.subscriptionId,
                duration
            });
        }
    });
    
    next();
}

// 使用中间件
app.use(performanceMonitor);

// 性能日志记录器
const performanceLogger = {
    info: (data) => {
        console.log(`[性能-INFO] ${JSON.stringify(data)}`);
        // 发送到监控系统
        sendToMonitoringSystem('performance_info', data);
    },
    
    warn: (data) => {
        console.warn(`[性能-WARN] ${JSON.stringify(data)}`);
        sendToMonitoringSystem('performance_warn', data);
        // 发送警报
        sendAlert('性能警告', data);
    }
};

// 监控系统集成
function sendToMonitoringSystem(metricType, data) {
    // 这里可以集成到各种监控系统
    // 例如: DataDog, New Relic, Application Insights等
    console.log(`发送到监控系统: ${metricType}`, data);
}

// 警报发送
function sendAlert(title, data) {
    // 发送邮件、Slack通知等
    console.log(`发送警报: ${title}`, data);
}
```

### 4.2 业务监控

```javascript
// 业务指标监控
class BusinessMonitor {
    constructor() {
        this.metrics = {
            notificationsReceived: 0,
            notificationsProcessed: 0,
            notificationsFailed: 0,
            subscriptionCreations: 0,
            subscriptionRenewals: 0,
            subscriptionDeletions: 0
        };
    }

    // 记录通知接收
    recordNotificationReceived() {
        this.metrics.notificationsReceived++;
        this.updateMetrics();
    }

    // 记录通知处理成功
    recordNotificationProcessed() {
        this.metrics.notificationsProcessed++;
        this.updateMetrics();
    }

    // 记录通知处理失败
    recordNotificationFailed() {
        this.metrics.notificationsFailed++;
        this.updateMetrics();
    }

    // 记录订阅操作
    recordSubscriptionAction(action) {
        switch (action) {
            case 'created':
                this.metrics.subscriptionCreations++;
                break;
            case 'renewed':
                this.metrics.subscriptionRenewals++;
                break;
            case 'deleted':
                this.metrics.subscriptionDeletions++;
                break;
        }
        this.updateMetrics();
    }

    // 更新指标
    updateMetrics() {
        const timestamp = new Date().toISOString();
        const metricsData = {
            timestamp,
            ...this.metrics,
            successRate: this.metrics.notificationsReceived > 0 
                ? (this.metrics.notificationsProcessed / this.metrics.notificationsReceived * 100).toFixed(2)
                : 0
        };
        
        console.log(`[业务指标] ${JSON.stringify(metricsData, null, 2)}`);
        
        // 定期发送指标到监控系统
        this.sendMetrics(metricsData);
    }

    // 获取当前指标
    getMetrics() {
        return {
            ...this.metrics,
            successRate: this.metrics.notificationsReceived > 0 
                ? (this.metrics.notificationsProcessed / this.metrics.notificationsReceived * 100).toFixed(2)
                : 0
        };
    }

    // 重置指标
    resetMetrics() {
        this.metrics = {
            notificationsReceived: 0,
            notificationsProcessed: 0,
            notificationsFailed: 0,
            subscriptionCreations: 0,
            subscriptionRenewals: 0,
            subscriptionDeletions: 0
        };
        this.updateMetrics();
    }
}

// 使用示例
const businessMonitor = new BusinessMonitor();

// 在通知处理中使用
app.post('/webhook', async (req, res) => {
    businessMonitor.recordNotificationReceived();
    
    try {
        // 处理通知...
        businessMonitor.recordNotificationProcessed();
        res.status(200).json({ message: 'OK' });
    } catch (error) {
        businessMonitor.recordNotificationFailed();
        res.status(500).json({ error: '处理失败' });
    }
});
```

---

## 5. 安全配置

### 5.1 IP白名单中间件

```javascript
// IP白名单中间件
const allowedIPs = [
    '13.107.4.50',    // Microsoft Graph 节点IP
    '52.114.14.19',   // Microsoft Graph 节点IP
    // 添加更多Microsoft Graph IP地址
];

function ipWhitelistMiddleware(req, res, next) {
    const clientIP = req.ip || req.connection.remoteAddress;
    const cleanIP = clientIP.replace('::ffff:', ''); // 清理IPv6前缀
    
    if (!allowedIPs.includes(cleanIP)) {
        console.warn(`拒绝来自非白名单IP的请求: ${cleanIP}`);
        return res.status(403).json({ error: '访问被拒绝' });
    }
    
    next();
}

// 使用中间件
app.use('/webhook', ipWhitelistMiddleware);
```

### 5.2 请求签名验证

```javascript
// 请求签名验证
const crypto = require('crypto');

function verifySignature(req, res, next) {
    const signature = req.get('X-MicrosoftGraph-Signature');
    
    if (!signature) {
        console.warn('缺少签名');
        return res.status(400).json({ error: '缺少签名' });
    }
    
    const body = req.body;
    const expectedSignature = crypto
        .createHmac('sha256', CLIENT_STATE)
        .update(body)
        .digest('hex');
    
    if (signature !== expectedSignature) {
        console.warn('签名验证失败');
        return res.status(401).json({ error: '签名验证失败' });
    }
    
    next();
}

// 使用签名验证中间件
app.use('/webhook', verifySignature);
```

---

## 6. 部署配置

### 6.1 Docker配置

```dockerfile
# Dockerfile
FROM node:18-alpine

WORKDIR /app

# 复制package文件
COPY package*.json ./

# 安装依赖
RUN npm ci --only=production

# 复制应用代码
COPY . .

# 创建非root用户
RUN addgroup -g 1001 -S nodejs
RUN adduser -S nodejs -u 1001

# 更改文件所有权
RUN chown -R nodejs:nodejs /app
USER nodejs

EXPOSE 3000

# 健康检查
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:3000/health || exit 1

CMD ["node", "server.js"]
```

### 6.2 Kubernetes部署

```yaml
# webhook-deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: graph-webhook
spec:
  replicas: 3
  selector:
    matchLabels:
      app: graph-webhook
  template:
    metadata:
      labels:
        app: graph-webhook
    spec:
      containers:
      - name: webhook
        image: your-registry/graph-webhook:latest
        ports:
        - containerPort: 3000
        env:
        - name: NODE_ENV
          value: "production"
        - name: CLIENT_STATE
          valueFrom:
            secretKeyRef:
              name: webhook-secrets
              key: client-state
        - name: PORT
          value: "3000"
        resources:
          requests:
            memory: "128Mi"
            cpu: "100m"
          limits:
            memory: "256Mi"
            cpu: "200m"
        livenessProbe:
          httpGet:
            path: /health
            port: 3000
          initialDelaySeconds: 30
          periodSeconds: 10
        readinessProbe:
          httpGet:
            path: /health
            port: 3000
          initialDelaySeconds: 5
          periodSeconds: 5

---
apiVersion: v1
kind: Service
metadata:
  name: graph-webhook-service
spec:
  selector:
    app: graph-webhook
  ports:
    - protocol: TCP
      port: 80
      targetPort: 3000
  type: LoadBalancer

---
apiVersion: v1
kind: Secret
metadata:
  name: webhook-secrets
type: Opaque
stringData:
  client-state: "your-secret-client-state"
  database-url: "your-database-url"
```

---

## 7. 测试示例

### 7.1 单元测试

```javascript
// webhook.test.js
const request = require('supertest');
const app = require('../server');

describe('Webhook端点测试', () => {
    
    test('验证令牌验证', async () => {
        const response = await request(app)
            .post('/webhook')
            .send({ validationToken: 'test-token-123' })
            .expect(200);
        
        expect(response.text).toBe('test-token-123');
    });

    test('无效clientState应该被拒绝', async () => {
        const invalidNotification = {
            value: [{
                subscriptionId: 'test-sub-id',
                resource: '/me/events',
                changeType: 'created',
                clientState: 'invalid-client-state'
            }]
        };

        const response = await request(app)
            .post('/webhook')
            .send(invalidNotification)
            .expect(200);

        // 验证错误日志
        expect(console.error).toHaveBeenCalledWith(
            'clientState验证失败'
        );
    });

    test('有效通知应该被处理', async () => {
        const validNotification = {
            value: [{
                subscriptionId: 'test-sub-id',
                resource: '/me/events',
                changeType: 'created',
                clientState: CLIENT_STATE
            }]
        };

        const response = await request(app)
            .post('/webhook')
            .send(validNotification)
            .expect(200);

        expect(response.body.message).toBe('通知处理完成');
    });

    test('健康检查端点应该返回200', async () => {
        const response = await request(app)
            .get('/health')
            .expect(200);

        expect(response.body.status).toBe('healthy');
    });
});

// 模拟processNotificationAsync函数
jest.mock('../server', () => {
    const actualModule = jest.requireActual('../server');
    return {
        ...actualModule,
        processNotificationAsync: jest.fn()
    };
});
```

---

这份代码示例文档提供了Microsoft Graph Webhook的完整实现，涵盖了从基础端点、订阅管理到监控部署的各个方面。开发者可以根据具体需求选择相应的代码片段进行集成和定制。

记住在实际部署时要：
1. 保护好所有敏感信息（如CLIENT_STATE）
2. 定期监控和调整性能参数
3. 实施适当的错误处理和恢复机制
4. 建立完善的测试流程

*代码示例版本: v1.0 - 2025-11-13*