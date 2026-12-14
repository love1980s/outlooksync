# 本地与远程（Tailscale）邮件与日历 MCP 接入

先启动 OutlookSync 托盘程序。本机默认监听 `127.0.0.1:18765`（可在“设置 → 远端与 API”修改），
同时将活动信息写入 `%LOCALAPPDATA%\OutlookSync\service.json` 与 `data/runtime.json`。

---

## 一、跨设备接入（Tailscale Serve，v0.6.0）

适用于你自己的其他设备（Windows / macOS / Linux / 移动设备）上的 Agent（Antigravity、Codex、Cursor、Claude Code 等）。

### 1. 在 Windows 宿主机开启 Tailscale Serve

确保宿主机已登录 Tailscale 且 Tailnet 已启用 HTTPS Certificates，然后预览并开启反向代理：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\integrations\outlooksync-agent\setup-tailscale-serve.ps1 -WhatIf
powershell -NoProfile -ExecutionPolicy Bypass -File .\integrations\outlooksync-agent\setup-tailscale-serve.ps1
```

该命令会把 `https://<你的主机>.ts.net` 安全映射到 `http://127.0.0.1:18765`（OutlookSync 始终只监听本机回环地址，不对外网或局域网裸露端口）。

### 2. 打开管理台生成 Agent 授权 Token

- 在托盘右键点击 **“打开管理页 (Agent 与审计)”**（或在本机/另一台 Tailnet 设备访问 `https://<你的主机>.ts.net/admin`，使用托盘面板“复制管理口令”获得的口令登录）。
- 在 **“授权 Agent 管理”** 标签页保存你的远端 HTTPS 地址，然后新增 Agent（例如 `my-laptop-codex` 或 `macbook-antigravity`）。
- 弹窗中会一次性给出该设备专属的 **Remote MCP JSON**、**Remote MCP TOML** 与 **Remote CLI 配置命令**。

### 3. 在其他设备配置远程 MCP（零安装 EXE）

**Antigravity / Cursor / Claude Code（`mcp_config.json`）：**

```json
{
  "mcpServers": {
    "outlooksync": {
      "url": "https://<你的主机>.ts.net/mcp",
      "headers": {
        "Authorization": "Bearer <你的Agent专属Token>"
      }
    }
  }
}
```

**Codex（`~/.codex/config.toml`）：**

```toml
[mcp_servers.outlooksync]
url = "https://<你的主机>.ts.net/mcp"
http_headers = { "Authorization" = "Bearer <你的Agent专属Token>" }
```

### 4. 在其他设备安装统一 Skill 与远程 CLI（跨平台）

将 `integrations/outlooksync-agent` 复制到目标设备后，使用 Python 3.10+ 运行：

```bash
python install_remote.py --target codex --url "https://<你的主机>.ts.net" --token "<AgentToken>"
# 或 --target antigravity / --target claude
```

后续在任意目录运行 `outlook_client.py` 都会自动读取 `~/.config/outlooksync/client.json`；下载附件到本地可使用：

```bash
python client/outlook_client.py export-attachment --message-key KEY --attachment-id 1 --save-to ./downloads
```

---

## 二、本机接入（Windows 宿主机）

### Codex（本机 stdio）

源码运行配置：

```toml
[mcp_servers.outlooksync]
command = "C:\\path\\to\\python.exe"
args = ["C:\\path\\to\\outlooksync\\outlooksync.py", "--mcp"]
```

EXE 配置：

```toml
[mcp_servers.outlooksync]
command = "C:\\path\\to\\OutlookSyncMCP.exe"
args = ["--mcp"]
```

### Antigravity（本机 stdio）

```json
{
  "mcpServers": {
    "outlooksync": {
      "command": "C:\\path\\to\\OutlookSyncMCP.exe",
      "args": ["--mcp"]
    }
  }
}
```

刷新 MCP 列表后应看到七个 `mail_*` 工具和两个 `calendar_*` 工具。邮件写操作只会创建待审批批次，必须在 OutlookSync 托盘或 `/admin` 管理台确认。

---

## 三、默认日历读取与工具契约

日历工具只读当前配置 Profile 的默认 Outlook 日历，直接读取 Outlook，不依赖 Google 同步结果。

`calendar_list_events` 示例参数：

```json
{"start":"2026-09-14T00:00:00+08:00","end":"2026-09-15T00:00:00+08:00","limit":50}
```

start/end 必须带时区，区间大于零且不超过 366 天；limit 默认 50、范围 1–200。结果包含 `events`、`next_cursor`、`incomplete`、`warnings`。每次最多扫描 10,000 个实例；`incomplete=true` 表示达到扫描上限或部分日程不可读，不能据此断言没有其他安排。

## 四、Outlook COM 自动恢复（0.5.1+）

邮件与日历 RPC 共用一个独立的单线程 COM 工作进程，安全的只读 RPC 遇到 `0x800706BA`、`0x800706BE`、`RPC_E_DISCONNECTED` 或 `CO_E_OBJNOTCONNECTED` 时会自动重启工作进程并重试一次；邮箱写操作与附件导出不自动重试。
