# OutlookSync 便携版使用指南

## 系统要求

- Windows 10 或 11。
- 已安装并登录经典 Outlook；不支持“新 Outlook”。
- Google Calendar 使用已开启两步验证的账号和应用专用密码。

## 安装与启动

1. 解压 `OutlookSync-vX.Y.Z-windows-x64-portable.zip` 到具有写权限的目录。
2. 运行 `OutlookSync.exe`。
3. 从托盘打开设置，依次测试 Outlook 和 Google Calendar 连接。
4. 选择目标日历并保存。

不要把程序解压到 `Program Files` 等普通用户不可写目录。

## 便携数据

所有运行数据都在程序旁的 `data`：

- `config.yaml`：同步设置和明文 Google 应用专用密码。
- `credentials.json`：本地 API 令牌。
- `app.db`：映射、运行记录、邮件审批和审计。
- `logs/`：轮转日志。
- `attachments/`：临时导出的邮件附件。
- `backups/`：迁移和映射备份。

ZIP 中的 `data/README.txt` 只是占位说明。首次启动时程序会创建真实配置，
或从旧 `%LOCALAPPDATA%\OutlookSync` 导入已有设置。

停止 OutlookSync 后，可以复制整个目录进行备份或迁移。此个人版本未加密
密码，不要把 ZIP、`data/config.yaml` 或 `data/credentials.json` 分享给
其他人。

## 升级

解压新版本后，复制旧版本的整个 `data` 目录到新目录，再启动新版本。
不要在 OutlookSync 运行时覆盖 EXE、DLL 或 `data`。

## MCP

先启动 `OutlookSync.exe`，再由 Agent 启动同目录下的
`OutlookSyncMCP.exe --mcp`。详细配置见 `mcp_setup.md`。

## 故障排查

- 没有托盘图标：确认系统托盘可用，并检查 `data/logs`。
- Outlook 测试失败：确认使用经典 Outlook、已登录且没有阻塞的弹窗。
- Google 测试失败：确认填写的是应用专用密码，而非普通登录密码。
- MCP 超时：确认托盘程序正在运行，Agent 对便携目录具有读取权限。
