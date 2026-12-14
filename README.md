# OutlookSync

OutlookSync 是面向 **经典 Outlook 桌面版（Classic Outlook）** 的 Windows 本地任务栏网关与同步工具，用于在个人可控边界内：

- 向本机及 Tailscale 私有网络内的其他设备（Windows / macOS / Linux）AI Agent 提供受控的 Outlook 邮件与日历 MCP（支持本地 `stdio` 与远程 `Streamable HTTP`）。
- 提供统一 Web 管理台（`/admin`）：管理本机与远端授权 Agent、查看实时读写审计日志，并在本地或远端浏览器审批/撤销邮件操作。
- 将经典 Outlook 日历单向同步到 Google Calendar 或其他 CalDAV 日历。

应用不包含 AI 模型，也不提供邮件发送或永久删除工具；所有邮箱写操作（已读/未读、分类标签、移动、草稿）必须经用户在托盘或 `/admin` 审批后才会执行。

---

## 快速开始（新手 5 分钟初始化指南）

### 运行前提

- **操作系统**：Windows 10 / Windows 11（宿主机）
- **邮件客户端**：已安装并登录的 **经典版 Outlook Desktop**（暂不支持新版 Web/Store 版 *New Outlook*）

### 第 1 步：解压并首次启动（自动初始化）

1. 从 GitHub Releases 下载并解压 `OutlookSync-vX.Y.Z-windows-x64-portable.zip` 到任意可写目录（无需管理员权限，也无需安装 Python）。
2. 双击运行目录中的 `OutlookSync.exe`，系统托盘会出现 OutlookSync 图标。
3. 首次启动会自动完成以下初始化（全部保存在程序旁的 `data/` 目录）：
   - 创建默认配置文件 `data/config.yaml`（默认本地 API 端口 `18765`）；
   - 创建本地数据库 `data/app.db`；
   - 自动生成随机 `local-api-token`、`admin-passcode`（管理台口令）和 `admin-session-secret`，写入 `data/credentials.json`；
   - 仅监听 `127.0.0.1:18765`，并将活动端口与路径写入 `%LOCALAPPDATA%\OutlookSync\service.json`。

> **提示**：如果你只打算让 AI Agent 读写邮件和日程，**到这一步就已经可以使用 MCP 了，不需要配置 Google Calendar**（首次未配 Google 时定时日历同步报“缺少凭据”属于正常提示，可忽略或在托盘右键暂停同步）。

---

### 第 2 步：按需接入你的 AI Agent（三选一或组合）

#### 方式 A：接入本机 Agent（Codex / Antigravity / Cursor 等）

- **自动安装（仓库源码中提供）**：运行便携包内的 `integrations\outlooksync-agent\install-agent-integrations.ps1`（先加 `-WhatIf` 预览）。
- **手动配置 MCP**：在 Agent 的 MCP 配置中加入：

```json
{
  "mcpServers": {
    "outlooksync": {
      "command": "C:\\你的解压路径\\OutlookSync\\OutlookSyncMCP.exe",
      "args": ["--mcp"]
    }
  }
}
```

#### 方式 B：接入其他设备上的 Agent（Tailscale 跨设备，零安装 EXE）

1. 在宿主机安装并登录 Tailscale（且在 Tailnet 后台开启 HTTPS Certificates / Serve）。
2. 在便携包目录执行一键映射脚本（先 `-WhatIf` 预览）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\integrations\outlooksync-agent\setup-tailscale-serve.ps1 -Port 18765
```

3. 右键系统托盘 **“打开管理页 (Agent 与审计)”**，在页面顶部保存脚本输出的 `https://<你的主机>.ts.net` 地址。
4. 点击 **“新增授权 Agent”** 生成该设备专属 Token，弹窗会直接生成可复制的 **Remote MCP JSON / TOML** 与命令行安装指令。
5. 如需在 Mac/Linux/另一台 Windows 上安装统一的 `outlook-office` Skill 与 CLI 兜底脚本，在目标设备运行：

```bash
python install_remote.py --target codex --url "https://<你的主机>.ts.net" --token "<AgentToken>"
```

#### 方式 C：开启 Outlook → Google Calendar 单向日历同步（可选）

1. 右键系统托盘点击 **“设置”**。
2. 在 **Outlook** 页点击 **“测试 Outlook 连接”** 确认可读。
3. 在 **Google Calendar** 页填写你的 Google 账号和 **Google 应用专用密码（App Password）**，点击 **“测试连接并刷新日历”** 后选择目标日历并保存。
4. 如需长期后台运行，可在 **软件** 页勾选 **“开机启动”**。

---

### 升级与卸载

- **保留配置无缝升级**：下载新版本压缩包解压到临时目录后，运行旧版或新版里的 `deploy-portable.ps1`（先 `-WhatIf` 预览），会自动备份旧程序并完整保留 `data/` 目录内的配置、Token 与数据库：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\deploy-portable.ps1 -PackageRoot C:\path\to\new\OutlookSync -InstallRoot C:\path\to\current\OutlookSync
```

- **彻底卸载**：在托盘右键点击 **“退出”**，直接删除整个 `OutlookSync` 文件夹即可（如之前勾选过“开机启动”，卸载前先在设置中取消勾选）。

---

## 版本更新亮点

### v0.6.0 跨设备远程 MCP 与统一管理台

- **固定本地端口 + 原生 Streamable HTTP MCP（`POST /mcp`）**：默认监听 `127.0.0.1:18765`，配合 `tailscale serve` 一键暴露为 Tailnet 内加密 HTTPS 端点，其他设备零安装 EXE 即可接入。
- **独立 Agent 授权与读写审计**：支持为每台设备/Agent 发放独立 Token、随时吊销，并在 `/admin` 查看每条读写记录（时间、Agent、方法、摘要、耗时、IP、状态）。
- **跨设备附件下载**：`mail_export_attachment` 返回短时效 `download_id` 与 `/attachments/{id}` 流式下载端点，远程 CLI 支持 `--save-to` 直接拉回本地。
- **远端 Web 审批**：在手机或另一台电脑浏览器登录 `/admin` 即可审批、拒绝或撤销 `mail_plan_actions` 批次。
- **统一高效 Skill**：将日常邮件/日历查询与 3 天增量中文摘要、AI 分类规则合并为单一跨平台 `outlook-office` Skill，并提供跨平台安装器 `integrations/outlooksync-agent/install_remote.py`。

### v0.5.1 便携版

- 在 Outlook 长时间运行、休眠恢复或 MAPI/RPC 重连导致常驻 COM 代理失效时，自动重启只读邮件/日历工作进程并重试一次。邮箱写操作和附件导出不会自动重试。

### v0.5.0 多 Agent 接入

- 解压 ZIP 后直接运行，无需安装；每个 Windows 用户只运行一个 OutlookSync 服务，所有本机 Agent 自动连接同一实例。
- 内置统一 MCP 契约、CLI 和 Outlook Skill，支持 Codex、豆包工作和 Antigravity；邮件 MCP 使用 UTF-8。

---

## 从源码开发与打包

需要 Windows、经典 Outlook 和 Python 3.10 以上版本。

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item config\config.example.yaml config\config.local.yaml
.\.venv\Scripts\python.exe outlooksync.py --desktop
```

运行测试与打包构建：

```powershell
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider
powershell.exe -ExecutionPolicy Bypass -File .\build.ps1
```

构建结果位于 `release\OutlookSync`，并自动生成 `OutlookSync-vX.Y.Z-windows-x64-portable.zip` 与 SHA-256。详细 Agent 与 Tailscale 远程接入配置见 [documentation/mcp_setup.md](documentation/mcp_setup.md)，更多设计文档见 `documentation/` 目录。

## 运行数据说明

程序旁的 `data` 目录包含：

- `config.yaml`：设置和（若启用日历同步）明文 Google 应用专用密码
- `credentials.json`：本地 API 令牌、管理台口令与会话签名密钥
- `app.db`：日历映射、运行记录、授权 Agent、访问审计、附件下载索引、审批与操作审计
- `logs`：轮转日志
- `attachments`：24 小时后自动清理的临时附件
- `runtime.json`：当前本地 API 端口

> **安全提醒**：`data/` 为个人单机便携目录，内含明文配置与访问令牌，切勿分享给他人或上传到公共网盘/仓库。
