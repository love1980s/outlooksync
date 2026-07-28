# OutlookSync 技术架构

## 进程边界

```text
PySide6 托盘进程
  ├─ 日历调度器 → 独立日历同步进程 → Outlook COM + CalDAV
  ├─ 本地 HTTP API (127.0.0.1 + Bearer token)
  └─ 邮件工作进程（单 STA 主线程）→ Outlook COM

Agent → stdio MCP Bridge → 本地 HTTP API
```

Outlook Object Model 不适合 Windows Service，并且 COM 操作需要串行执行。
GUI 不直接调用 Outlook。日历同步按轮次启动独立进程；邮件工作进程长期
存活并通过请求/响应队列一次处理一个调用。

## 数据与安全

运行数据位于程序目录旁的 `data`：

- `config.yaml`：设置和 Google 应用专用密码。
- `credentials.json`：本地 API 令牌。
- `app.db`：日历映射、运行历史、邮件元数据、审批和审计。
- `logs/`：轮转日志。
- `attachments/`：按保留时间清理的临时附件。
- `runtime.json`：本地 API 端口和进程信息，不包含令牌。

这是面向单一用户的便携模式：密码和令牌均为明文文件，不适合共享电脑或
多人可读目录。应用首次运行会尝试读取旧 AppData 配置，但不会继续向
AppData 写入运行数据。

## 内部接口

日历同步返回 `SyncResult`：运行 ID、起止时间、状态、创建、更新、删除、
跳过、失败数量和错误摘要。

邮件对象以 `EntryID + StoreID` 标识。MCP 只交换 JSON 数据，不暴露 COM
对象。写入由 `mail_plan_actions` 生成批次；托盘批准后，邮件工作进程执行
并将逐项结果写入审计表。

## 故障原则

- Outlook 读取失败时不执行删除同步。
- SQLite 缓存可重建，损坏不得影响 Outlook 原始数据。
- 批次部分失败保留逐项结果，不重放成功项目。
- 退出时停止接收新调用，等待当前调用完成后关闭工作进程。
