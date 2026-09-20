# 本地邮件与日历 MCP 接入

先启动 OutlookSync 托盘程序。MCP Bridge 会读取
程序旁 `data/runtime.json` 中的本地端口，并从 `data/credentials.json`
读取本地 API 令牌。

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

刷新 MCP 列表后应看到七个 `mail_*` 工具和两个 `calendar_*` 工具。邮件写操作只会创建待审批
批次，必须在 OutlookSync 的“邮件审批”页面确认。

移动整个便携目录后，需要同步修改 Agent 配置中的 `OutlookSyncMCP.exe`
绝对路径。

## 默认日历读取（0.5.0）

日历工具只读当前配置 Profile 的默认 Outlook 日历，直接读取 Outlook，
不依赖 Google 同步结果，不需要新增配置或数据库迁移。

`calendar_list_events` 示例参数：

```json
{"start":"2026-09-14T00:00:00+08:00","end":"2026-09-15T00:00:00+08:00","limit":50}
```

start/end 必须带时区，区间大于零且不超过 366 天；limit 默认 50、范围 1–200。
结果包含 events、next_cursor、incomplete、warnings。使用原查询区间和
next_cursor 获取下一页；游标绑定默认日历和查询区间。分页是实时读取，
期间新增、删除或改期可能造成重复或遗漏，需要一致的最新结果时重新查询。

列表按开始时间和实例键排序，只返回与区间相交的日程，不包含正文。
start/end 统一为 UTC ISO 8601；显示时应转换到用户时区。
all_day 为全天事件，结束日期是排他边界（需先转换为本地日期）。
重复会议会展开为实例，meeting_status 保留 Outlook 原始状态值。

`calendar_get_event` 参数为 `{"event_key":"列表返回的键"}`，返回同一实例的
正文、组织者、参会人、响应状态和最后修改时间。参会人 address 保留 Outlook
提供的地址，Exchange 地址不保证是 SMTP。可选字段不可读时为 null，并在
warnings 列出字段；旧键对应的日程已删除或改期时应重新查询。
event_key 是带版本的定位数据，不是授权凭证；其他日历或非日程条目会被拒绝。

每次最多扫描 10,000 个实例；incomplete=true 表示达到扫描上限或部分日程
不可读，不能据此断言没有其他安排。达到扫描上限时缩小查询时间区间。
连接、查询或核心详情读取失败直接报错，不返回空日历。

升级时同时更新托盘程序和 MCP Bridge，保留原 data 目录与旧发布包。
重启托盘程序及客户端 MCP 连接后重新执行 tools/list，应列出 9 个工具。

## 多 Agent 统一接入（0.5.0）

OutlookSync 在 `%LOCALAPPDATA%\OutlookSync\service.json` 发布当前唯一活动实例的
版本、端口、程序目录和数据目录。该文件不含 token；认证信息仍只在活动实例的
`data/credentials.json`。`GET /health` 返回版本与工具数，`GET /capabilities`
返回与 MCP `tools/list` 相同的 9 个工具契约。

支持 MCP 的 Agent 使用 `OutlookSyncMCP.exe --mcp`。豆包工作等客户端使用发布包
`integrations/outlooksync-agent` 中的统一 Skill 与 Python CLI。先运行安装器的
`-WhatIf`，确认目标后再执行；详细参数见脚本帮助和模板。

## Outlook COM 自动恢复（0.5.1）

邮件与日历 RPC 共用一个独立的单线程 COM 工作进程，HTTP 请求线程不直接访问 Outlook COM 对象。Outlook 长时间运行、系统休眠恢复、Outlook 更新或 MAPI 重连后，缓存的 COM 代理可能返回 `0x800706BA`、`0x800706BE`、`RPC_E_DISCONNECTED` 或 `CO_E_OBJNOTCONNECTED`。

从 0.5.1 开始，安全的只读 RPC 遇到这些错误时会终止旧工作进程，在新的 COM apartment 中重新连接 Outlook，并自动重试一次。邮箱写操作和附件导出不自动重试，避免部分成功后产生重复修改或重复文件。同步进程仍保持原有独立执行路径。
