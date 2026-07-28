# 本地邮件 MCP 接入

先启动 OutlookSync 托盘程序。MCP Bridge 会读取
`%LOCALAPPDATA%\OutlookSync\runtime.json`，并从 Windows Credential
Manager 获取本地 API 令牌。

## Codex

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

## Antigravity

在 MCP 配置的 `mcpServers` 中加入：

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

刷新 MCP 列表后应看到七个 `mail_*` 工具。邮件写操作只会创建待审批
批次，必须在 OutlookSync 的“邮件审批”页面确认。
