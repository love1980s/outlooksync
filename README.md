# OutlookSync

OutlookSync 是 Windows 本地任务栏应用，用于：

- 将经典 Outlook 日历单向同步到 Google 或其他 CalDAV 日历。
- 向 Codex、Antigravity 等本机 Agent 提供受控的 Outlook 邮件 MCP。
- 在托盘面板中查看状态、修改设置、批准邮件整理批次和查看日志。

应用不包含 AI 模型，也不提供邮件发送或永久删除工具。

## 开发运行

需要 Windows、经典 Outlook 和 Python 3.10 以上版本。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item config\config.example.yaml config\config.local.yaml
.\.venv\Scripts\python.exe outlooksync.py --desktop
```

首次运行会把非敏感配置迁移到
`%LOCALAPPDATA%\OutlookSync\config.yaml`，将 CalDAV 密码迁移到 Windows
Credential Manager。仓库中的 `config.local.yaml` 不会被 Git 跟踪。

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
.\build.ps1
```

构建结果位于 `dist\OutlookSync`，采用 PyInstaller `onedir` 且不显示控制台。
其中 `OutlookSync.exe` 是无控制台托盘程序，`OutlookSyncMCP.exe --mcp`
是供 Agent 启动的 stdio Bridge。

## 运行数据

`%LOCALAPPDATA%\OutlookSync` 包含：

- `config.yaml`：非敏感设置
- `app.db`：同步映射、运行记录、审批和审计
- `logs`：轮转日志
- `attachments`：24 小时后清理的临时附件
- `runtime.json`：当前本地 API 端口

产品需求、架构和路线分别位于 `documentation` 目录。
