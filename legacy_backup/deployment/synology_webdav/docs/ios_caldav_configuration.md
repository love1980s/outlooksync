# iOS CalDAV客户端配置指南

本指南详细说明如何配置iOS设备（iPhone/iPad）与群晖NAS WebDAV中转服务的连接，确保完整的CalDAV兼容性和日历同步功能。

## 目录

1. [前置条件](#前置条件)
2. [iOS系统要求](#ios系统要求)
3. [网络配置](#网络配置)
4. [配置步骤](#配置步骤)
5. [验证连接](#验证连接)
6. [常见问题解决](#常见问题解决)
7. [高级配置](#高级配置)
8. [故障排除](#故障排除)

## 前置条件

### 服务器端要求
- [ ] 群晖NAS WebDAV服务正常运行
- [ ] WebDAV中转服务部署完成
- [ ] SSL证书配置正确（HTTPS必需）
- [ ] 防火墙开放相关端口
- [ ] 群晖NAS WebDAV服务启用并配置用户权限

### 网络要求
- [ ] 稳定的网络连接
- [ ] 端口443（HTTPS）可访问
- [ ] DNS解析正常
- [ ] 无企业代理阻止（可选）

### 账户要求
- [ ] 有效的用户账户
- [ ] 群晖NAS WebDAV访问权限
- [ ] 至少一个可访问的共享文件夹

## iOS系统要求

### 支持的iOS版本
- iOS 12.0及以上（推荐iOS 14.0+）
- iPadOS 13.0及以上

### CalDAV支持
- 原生支持CalDAV协议
- 支持日历邀请处理
- 支持重复事件
- 支持时区处理

### 设备要求
- iPhone/iPad支持HTTPS连接
- 设备时间设置正确
- 足够的存储空间

## 网络配置

### 端口配置
```
出站端口:
- 443 (HTTPS) - CalDAV通信必需
- 80 (HTTP) - 仅用于重定向到HTTPS

可选端口:
- 8080 - HTTP管理接口
- 9090 - Prometheus监控
```

### SSL证书要求
- 有效的SSL证书（推荐Let's Encrypt）
- 证书链完整
- 主机名匹配
- iOS信任的CA颁发

### 防火墙规则
```bash
# iptables示例
iptables -A INPUT -p tcp --dport 443 -j ACCEPT
iptables -A INPUT -p tcp --dport 80 -j ACCEPT  # 重定向到HTTPS

# ufw示例 (Ubuntu)
ufw allow 443/tcp
ufw allow 80/tcp
```

## 配置步骤

### 1. 准备工作

#### 获取连接信息
记录以下信息（从服务器管理员处获得）：
- 服务器地址：`your-domain.com`
- 端口：`443`
- 用户名：`your-username`
- 密码：`your-password`
- 描述：`群晖NAS日历`（可选）

#### 网络连接测试
在配置前，验证网络连接：
```bash
# 测试HTTPS连接
curl -k https://your-domain.com/health

# 检查SSL证书
openssl s_client -connect your-domain.com:443 -servername your-domain.com
```

### 2. iOS设备配置

#### 方法一：通过设置应用手动配置

1. **打开设置应用**
   - 在iPhone/iPad上打开"设置"应用

2. **进入邮件账户设置**
   - 点击"邮件"
   - 点击"账户"
   - 点击"添加账户"

3. **选择CalDAV账户类型**
   - 滚动到底部
   - 点击"其他"
   - 点击"添加CalDAV账户"

4. **填写服务器信息**
   ```
   服务器: your-domain.com
   端口: 443
   用户名: your-username
   密码: your-password
   描述: 群晖NAS日历（可选）
   ```

5. **高级设置（如果需要）**
   ```
   点击"下一步"后，选择"高级设置"
   
   Principal URL: https://your-domain.com/webdav/principals/users/your-username/
   （如果自动发现失败，需要手动填写）
   ```

6. **保存并启用同步**
   - 点击"完成"
   - 确保启用"邮件"和"日历"同步

#### 方法二：通过配置文件自动配置

对于企业环境，可以使用Apple配置描述文件：

1. **下载配置文件**
   - 从服务器下载 `.mobileconfig` 文件
   - 例如：`ios-caldav-config.mobileconfig`

2. **安装配置文件**
   - 在Safari中打开配置文件链接
   - 点击"允许"安装
   - 输入设备密码
   - 点击"安装"

3. **验证安装**
   - 进入"设置" > "常规" > "VPN与设备管理"
   - 确认配置文件已安装

### 3. 服务器端配置验证

#### 验证CalDAV能力
```bash
# 检查服务器支持的DAV功能
curl -X OPTIONS https://your-domain.com/webdav/ \
  -u username:password \
  -H "Depth: 1"

# 预期响应应包含:
# DAV: 1, 2, 3, calendar, calendarserver
```

#### 验证日历集合
```bash
# 列出可用的日历集合
curl -X PROPFIND https://your-domain.com/webdav/calendars/ \
  -u username:password \
  -H "Depth: 1" \
  -H "Content-Type: application/xml"

# 请求体:
# <?xml version="1.0" encoding="utf-8"?>
# <A:propfind xmlns:A="DAV:">
#   <A:prop>
#     <A:resourcetype/>
#     <A:displayname/>
#     <C:calendar-description xmlns:C="urn:ietf:params:xml:ns:caldav"/>
#     <C:supported-calendar-component-set xmlns:C="urn:ietf:params:xml:ns:caldav"/>
#   </A:prop>
# </A:propfind>
```

## 验证连接

### 1. 基本连接验证

#### 检查账户状态
1. 进入"设置" > "邮件" > "账户"
2. 确认CalDAV账户显示"邮件"和"日历"同步已开启
3. 检查最后同步时间

#### 手动同步
1. 打开"日历"应用
2. 点击"日历"标签
3. 向下滑动刷新
4. 查看是否有错误提示

### 2. 功能测试

#### 测试基本功能
- [ ] 创建新事件
- [ ] 修改现有事件
- [ ] 删除事件
- [ ] 查看邀请
- [ ] 响应邀请

#### 测试高级功能
- [ ] 重复事件
- [ ] 多个日历
- [ ] 附件（如果支持）
- [ ] 时区转换
- [ ] 跨设备同步

### 3. 性能验证

#### 响应时间测试
```bash
# 测试服务器响应时间
curl -w "@curl-format.txt" -s -o /dev/null https://your-domain.com/webdav/

# curl-format.txt 内容:
# time_namelookup:  %{time_namelookup}\n
# time_connect:     %{time_connect}\n
# time_appconnect:  %{time_appconnect}\n
# time_pretransfer: %{time_pretransfer}\n
# time_redirect:    %{time_redirect}\n
# time_starttransfer: %{time_starttransfer}\n
# time_total:       %{time_total}\n
```

#### 缓存验证
1. 首次访问较慢
2. 后续访问较快（缓存生效）
3. 长时间不活跃后需要重新认证

## 常见问题解决

### 1. 认证问题

#### 问题：无法添加账户
**症状：**
- 提示"无法验证账户"
- 连接超时
- 认证失败

**解决方案：**
1. 检查服务器地址和端口
2. 验证用户名和密码
3. 确认网络连接
4. 检查防火墙设置
5. 验证SSL证书有效性

#### 问题：定期认证失败
**症状：**
- 首次连接成功
- 一段时间后同步失败
- 需要重新输入密码

**解决方案：**
1. 检查会话超时设置
2. 验证JWT token配置
3. 确认时钟同步

### 2. 同步问题

#### 问题：事件不同步
**症状：**
- 新建事件不显示
- 修改事件无效果
- 跨设备不同步

**解决方案：**
1. 手动触发同步
2. 检查网络连接
3. 验证WebDAV服务状态
4. 查看服务器日志

#### 问题：邀请处理异常
**症状：**
- 邀请未收到
- 回复状态未更新
- 重复邀请

**解决方案：**
1. 检查调度功能启用
2. 验证iTIP消息支持
3. 确认邮箱配置
4. 检查垃圾邮件文件夹

### 3. 性能问题

#### 问题：同步速度慢
**症状：**
- 首次同步耗时过长
- 响应时间超过5秒
- 电池消耗增加

**解决方案：**
1. 优化缓存设置
2. 减少同步频率
3. 检查网络带宽
4. 优化服务器配置

#### 问题：频繁重新认证
**症状：**
- 每次打开日历都需要认证
- 会话保持时间短
- 用户体验差

**解决方案：**
1. 延长会话超时时间
2. 配置持久认证token
3. 优化cookie设置

### 4. 兼容性问题

#### 问题：不支持重复事件
**症状：**
- 重复事件显示不正确
- 异常事件处理异常

**解决方案：**
1. 更新iOS到最新版本
2. 检查服务器RRULE支持
3. 验证事件格式

#### 问题：时区处理异常
**症状：**
- 事件时间显示错误
- 跨时区旅行时问题
- DST变更时异常

**解决方案：**
1. 统一时区设置
2. 启用夏令时支持
3. 验证服务器时区配置

## 高级配置

### 1. 多账户管理

#### 添加多个CalDAV账户
1. 按照基本步骤添加第二个账户
2. 使用不同的服务器地址或端口
3. 确保用户权限正确分离

#### 账户优先级
- 在"设置" > "日历" > "默认日历"中设置
- 可指定新建事件的默认日历

### 2. 高级日历设置

#### 日历颜色和组织
1. 在"日历"应用中管理日历
2. 设置日历颜色和排序
3. 隐藏/显示特定日历

#### 共享日历支持
如果服务器支持共享日历：
1. 请求日历共享权限
2. 接受共享邀请
3. 配置访问权限

### 3. 通知和提醒

#### 推送通知设置
1. "设置" > "通知" > "日历"
2. 配置通知样式和声音
3. 设置"显示预览"选项

#### 位置提醒
- 利用iOS的位置服务
- 设置基于位置的提醒
- 注意隐私和电池影响

### 4. 企业环境配置

#### MDM部署
1. 创建Apple配置描述文件
2. 包含CalDAV账户设置
3. 通过MDM系统分发
4. 配置凭据托管

#### 单点登录（SSO）
如果支持OAuth2：
1. 配置OAuth2客户端
2. 设置回调URL
3. 配置令牌刷新
4. 测试SSO流程

## 故障排除

### 1. 系统诊断工具

#### iOS诊断信息
1. "设置" > "隐私与安全性" > "分析与改进"
2. 查看崩溃日志和诊断数据
3. 关注与日历相关的错误

#### 服务器端诊断
```bash
# 检查服务状态
curl -f https://your-domain.com/health

# 检查日志
sudo tail -f /var/log/webdav-proxy/webdav-proxy.log

# 检查数据库连接
redis-cli ping
```

### 2. 网络诊断

#### DNS解析测试
```bash
# 检查DNS解析
nslookup your-domain.com
dig your-domain.com

# 检查端口连通性
telnet your-domain.com 443
nc -zv your-domain.com 443
```

#### SSL证书验证
```bash
# 检查证书信息
openssl s_client -connect your-domain.com:443 -servername your-domain.com

# 验证证书链
openssl verify -CAfile ca-bundle.crt your-domain.com.crt

# 检查证书过期时间
openssl x509 -in your-domain.com.crt -text -noout | grep "Not After"
```

### 3. 日志分析

#### iOS设备日志
通过Mac的Console应用查看：
1. 连接iOS设备到Mac
2. 打开"应用程序" > "实用工具" > "控制台"
3. 筛选"CalDAV"相关日志

#### 服务器端日志分析
```bash
# 查看访问日志
sudo tail -f /var/log/nginx/webdav-proxy.access.log

# 查看错误日志
sudo tail -f /var/log/nginx/webdav-proxy.error.log

# 查看应用日志
sudo journalctl -u webdav-proxy -f
```

### 4. 性能监控

#### 关键指标
- 同步成功率
- 平均响应时间
- 缓存命中率
- 错误率统计

#### 监控工具
1. Prometheus + Grafana
2. Nagios/Icinga
3. Zabbix
4. 自定义脚本

### 5. 常见错误码

#### HTTP状态码
- 401 Unauthorized: 认证失败
- 403 Forbidden: 权限不足
- 404 Not Found: 资源不存在
- 409 Conflict: 版本冲突
- 500 Internal Server Error: 服务器错误
- 503 Service Unavailable: 服务不可用

#### CalDAV特定错误
- 412 Precondition Failed: 条件不满足
- 507 Insufficient Storage: 存储不足
- 422 Unprocessable Entity: 数据格式错误

### 6. 恢复和重置

#### 完全重置
1. 删除CalDAV账户
2. 清除相关缓存数据
3. 重新配置账户
4. 恢复数据（如有备份）

#### 部分恢复
1. 清除特定日历数据
2. 重新同步特定时间段
3. 手动导入事件（如必要）

## 最佳实践

### 1. 安全最佳实践
- 始终使用HTTPS
- 使用强密码和双因素认证
- 定期更新iOS系统
- 监控异常活动
- 启用自动锁定

### 2. 性能最佳实践
- 定期清理不需要的事件
- 避免过度的同步频率
- 使用压缩减少网络传输
- 合理设置缓存策略

### 3. 维护最佳实践
- 定期备份重要数据
- 监控存储空间使用
- 更新服务器软件
- 测试恢复流程

### 4. 用户体验最佳实践
- 教育用户正确的操作方法
- 提供快速故障排除指南
- 收集用户反馈
- 持续改进用户体验

---

**注意：** 本指南基于当前iOS版本和CalDAV标准编写。如遇到特定版本的问题，请参考相应版本的官方文档或联系技术支持。