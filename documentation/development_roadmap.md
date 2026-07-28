# OutlookSync 研发路线

## v0.1.0-cli：稳定基线

- 保护当前 CLI 行为和 CalDAV 2.x 兼容修复。
- 私有化配置，建立应用目录、SQLite、结构化结果和可重复测试。
- 修复过期测试与失效虚拟环境说明。

## v0.2.0-desktop-calendar：桌面日历

- PySide6 托盘、状态面板、设置和日志。
- 独立同步进程、可暂停调度、防重入和开机启动。
- PyInstaller `onedir` 无控制台构建。

## v0.3.0-mail-mcp：本地邮件 MCP

- 单一 Outlook COM 邮件工作进程。
- 回环 API、便携令牌文件和 stdio MCP Bridge。
- 搜索、读取、附件导出、批次审批、审计及安全整理动作。
- Codex 与 Antigravity 配置示例。

## v1.0.0：稳定发布

- ZIP 便携发布、保留 `data` 的升级流程、诊断包和迁移验证。
- 干净 Windows + 经典 Outlook 实机验收。
- 远程 MCP、Graph 和应用内 AI 留待后续版本。
