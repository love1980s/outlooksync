# OutlookSync 0.6.0 远程 MCP 与统一管理台发布说明

OutlookSync 0.6.0 在保持宿主机仅绑定回环地址（`127.0.0.1`）和既有 9 工具契约不变的前提下，支持通过 Tailscale Serve 向个人名下的其他设备提供加密 HTTPS 远程 MCP、统一管理台、访问审计与跨设备附件下载。

## 核心更新

1. **可配置固定本地端口与原生 Streamable HTTP MCP（`POST /mcp`）**
   - 默认监听 `127.0.0.1:18765`（可在 `config.yaml` 的 `api.port` 或设置界面修改；端口被占用时自动降级为随机端口）。
   - `/mcp` 端点直接实现 MCP JSON-RPC `initialize`、`ping`、`tools/list` 和 `tools/call`，暴露与本地 stdio 完全一致的 9 个工具。
2. **多设备 Agent 授权与读写访问审计**
   - `authorized_agents` 表支持按设备/Agent 创建独立 Bearer Token（数据库仅存储 SHA-256 哈希与前缀）并随时吊销。
   - `agent_access_log` 记录每次调用的时间、Agent、传输协议、读写分类、方法、非敏感参数摘要、耗时、客户端 IP 与状态，并将 `mail_plan_actions` 的 `caller` 强制归因为真实认证 Agent。
3. **Web 管理台（`/admin`）与认证隔离**
   - 提供响应式中文管理页：授权 Agent 管理与配置生成、读写访问日志筛选、邮件审批/拒绝/撤销。
   - Agent Bearer Token 严格禁止访问 `/admin` 和 `/admin/api/*`；管理台仅接受由宿主机托盘一次性引导码或 `admin-passcode` 登录签发的 `HttpOnly; SameSite=Strict` HMAC 会话 Cookie，所有写操作校验 `X-Requested-With: OutlookSyncAdmin`。
4. **跨设备附件下载（`GET /attachments/<download_id>`）**
   - `mail_export_attachment` 在导出到临时目录后注册短时效 `download_id` 与 `download_path`。
   - 远程 CLI 新增 `--save-to` 与 `download-attachment` 命令，可通过授权 HTTPS 连接拉取附件文件。
5. **统一高效 `outlook-office` Skill 与跨平台安装器**
   - 将通用邮件/日历查询与 3 天增量中文摘要、AI 标签分类规则合并为单一 `outlook-office` Skill（将大段摘要规范按需拆入 `references/triage-digest.md`，降低日常查询的 Token 开销）。
   - 新增跨平台 `install_remote.py` 与宿主机 `setup-tailscale-serve.ps1`。
