# OutlookSync v0.3.0 试用反馈跟踪

- 记录日期：2026-07-28
- 状态：已纳入便携版改造

## 已完成

- 使用 ZIP 便携包，不依赖安装程序。
- 配置、数据库、日志、附件、备份和本地 API 运行文件改到程序旁 `data`。
- 设置页拆分为 Outlook、Google Calendar、软件三个标签页。
- 增加 Outlook 连接测试、Google 连接测试和日历列表刷新。
- 增加必填校验、密码状态提示、中文保存/取消按钮和数据目录入口。
- Google 应用专用密码按个人使用要求明文保存在 `data/config.yaml`。
- 修复 CalDAV 3.x 延迟导入的 PyInstaller 打包问题。
- 修复 MCP stdio 在中文 Windows 上的 UTF-8 编码问题。
- 接入原创应用图标及 Windows 多尺寸 `.ico`。
- 构建脚本生成版本化便携 ZIP、文件大小和 SHA-256。
- 清理原先描述 Windows Service、`main.py` 和 `config.json` 的过时部署文档。

## 明确保留到后续

- 首次设置完成前禁止自动同步。
- 中文日历名、事件标题、地点和正文的打包版端到端验收。

## 个人便携版注意事项

`data/config.yaml` 和 `data/credentials.json` 包含明文凭据，只适合当前约定的
个人使用场景。不要分享整个 `data` 目录或带有真实数据的二次打包文件。
