# OutlookSync

OutlookSync 是 Windows 本地任务栏应用，用于：

- 将经典 Outlook 日历单向同步到 Google 或其他 CalDAV 日历。
- 向 Codex、Antigravity 等本机 Agent 提供受控的 Outlook 邮件 MCP。
- 通过两个只读 MCP 工具查询默认 Outlook 日历及会议实例详情。
- 在托盘面板中查看状态、修改设置、批准邮件整理批次和查看日志。

应用不包含 AI 模型，也不提供邮件发送或永久删除工具。

## v0.5.1 便携版

v0.5.1 会在 Outlook 长时间运行、休眠恢复或 MAPI/RPC 重连导致常驻 COM 代理失效时，自动重启只读邮件/日历工作进程并重试一次。邮箱写操作和附件导出不会自动重试。

## v0.5.0 多 Agent 接入

- 解压 ZIP 后直接运行，无需安装。
- 窗口标题和托盘显示版本号；状态页显示程序目录、数据目录。
- 缺少 CalDAV 凭据时直接显示中文设置提示。
- 托盘“打开面板”恢复最小化窗口，并将屏幕外窗口移回可见区域。
- 每个 Windows 用户只运行一个 OutlookSync 服务，所有本机 Agent 自动连接同一实例。
- 内置统一 MCP 契约、CLI 和 Outlook Skill，支持 Codex、豆包工作和 Antigravity。
- 设置页分别提供 Outlook、Google Calendar 和软件配置。
- 保存前可测试 Outlook、刷新 Google 日历并校验必填项。
- 邮件 MCP 使用 UTF-8 stdio，支持中文文件夹和中文查询。
- EXE、窗口和托盘使用统一的原创应用图标。

首次启动 `OutlookSync.exe` 后，从托盘打开“设置”，依次完成 Outlook 和
Google Calendar 连接测试，再选择目标日历并保存。

## 开发运行

需要 Windows、经典 Outlook 和 Python 3.10 以上版本。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item config\config.example.yaml config\config.local.yaml
.\.venv\Scripts\python.exe outlooksync.py --desktop
```

源码和打包版本都使用程序目录旁的 `data` 目录。首次运行会尝试从旧的
`%LOCALAPPDATA%\OutlookSync` 或 `config/config.local.yaml` 导入配置。
个人便携模式会把 Google 应用专用密码明文写入 `data/config.yaml`。

单次日历同步：

```powershell
.\.venv\Scripts\python.exe outlooksync.py --calendar-worker
```

本地 MCP Bridge：

```powershell
.\.venv\Scripts\python.exe outlooksync.py --mcp
```

详细 Agent 配置见 [documentation/mcp_setup.md](documentation/mcp_setup.md)。

## 测试与打包

```powershell
.\.venv\Scripts\python.exe -m pytest
powershell.exe -ExecutionPolicy Bypass -File .\build.ps1
```

构建结果位于 `release\OutlookSync`，并自动生成
`OutlookSync-vX.Y.Z-windows-x64-portable.zip`、文件大小和 SHA-256。
程序采用 PyInstaller `onedir` 且不显示控制台。
其中 `OutlookSync.exe` 是无控制台托盘程序，`OutlookSyncMCP.exe --mcp`
是供 Agent 启动的 stdio Bridge。

## 运行数据

程序旁的 `data` 目录包含：

- `config.yaml`：设置和明文 Google 应用专用密码
- `credentials.json`：本地 API 令牌
- `app.db`：同步映射、运行记录、审批和审计
- `logs`：轮转日志
- `attachments`：24 小时后清理的临时附件
- `runtime.json`：当前本地 API 端口

停止程序后可整体移动或备份 OutlookSync 文件夹。删除整个文件夹即可清除
程序和数据。

产品需求、架构和路线分别位于 `documentation` 目录。
