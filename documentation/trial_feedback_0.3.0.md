# OutlookSync v0.3.0 试用反馈

- 记录日期：2026-07-28
- 当前代码版本：`0.3.0-dev`
- 当前提交：`260c59c`
- 当前状态：开发构建，尚未创建正式 Release 或 Git Tag

## 用户反馈

正式发布版本应采用 ZIP 便携包，不要求 Windows 安装程序。用户拿到 ZIP
后，可以解压到任意具有写权限的目录或磁盘并直接运行。

不应默认将配置、数据库、日志和附件写入 `%LOCALAPPDATA%` 或其他 C 盘
目录。数据应尽量与程序放在同一个解压目录中，方便整体移动、备份和删除。

## 下一版便携包要求

正式产物命名：

```text
OutlookSync-vX.Y.Z-windows-x64-portable.zip
```

解压目录结构：

```text
OutlookSync/
  OutlookSync.exe
  OutlookSyncMCP.exe
  README.md
  data/
    config.yaml
    app.db
    runtime.json
    logs/
    attachments/
    backups/
```

实现约束：

- 打包运行时以 `OutlookSync.exe` 所在目录作为程序根目录。
- 所有可变数据默认写入相邻的 `data` 目录。
- 不依赖固定盘符、用户名、仓库路径或 Python 安装。
- 整个目录复制到其他有经典 Outlook 的 Windows 电脑后仍可启动。
- 删除整个目录即可移除程序数据，不留下 AppData 运行文件。
- 构建脚本自动生成 ZIP，并输出文件大小和 SHA-256。
- 升级时允许覆盖程序文件，但必须保留 `data` 目录。
- 如果解压到只读目录，应显示明确错误，不得静默回退到 C 盘。

## 凭据待定事项

当前版本将 CalDAV 密码和本地 API 令牌存入 Windows Credential Manager。
这比明文文件安全，但不属于完全可移动的数据。

便携版需要在以下方案中确定一个：

1. 保留 Credential Manager 作为唯一例外，移动目录后重新输入密码。
2. 在 `data` 内保存经用户主密码加密的凭据，实现真正的完整迁移。

在确定安全方案前，不应把密码以明文写入 ZIP 或 `data/config.yaml`。

## 验收标准

- 在 D 盘或移动盘解压后可以运行。
- 运行后 `%LOCALAPPDATA%\OutlookSync` 不产生新文件。
- 配置、同步状态、日志、审批和临时附件均出现在 `data`。
- 移动整个文件夹后，非敏感配置和历史记录保持可用。
- ZIP 中同时包含托盘程序和 MCP Bridge。
