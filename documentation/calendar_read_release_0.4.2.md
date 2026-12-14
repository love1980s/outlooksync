# 默认日历读取交付记录：0.4.2

验证日期：2026-09-14。

## 已实现

- `calendar_list_events`：默认日历、时区明确的区间相交查询、重复实例、分页及不完整结果提示。
- `calendar_get_event`：同一实例的正文、组织者、参会人及状态；默认日历归属校验。
- 复用鉴权 API 和 COM 工作进程；原同步读取路径未修改，无配置或数据库迁移。
- 修复 Bridge 对 HTTP API 错误的转发，保留实际错误原因。
- 构建排除来自 Poppler 的不兼容 ICU DLL，并在发布脚本中加入 EXE 自检。

## 验证结果

- 全量自动化测试：55 passed。
- 真实 Outlook 当天：6 条日程，其中 2 条重复实例；6 条详情读取成功。
- 真实 Outlook 一周：24 条日程，其中 15 条重复实例；24 条详情读取成功。
- 两个真实查询均 `incomplete=false`。
- 部署后的完整链路（EXE Bridge → 鉴权 RPC → 打包 COM 工作进程 → Outlook）：
  MCP 版本 0.4.2、9 个工具、一周 24 条日程和 24 条详情全部通过。
- 打包自检：Python 3.12.14、Qt 6.11.1、CalDAV 导入通过。

真实样本没有全天事件；全天边界、删除/改期和错误路径由自动化测试覆盖。
未进行 Outlook 界面的人工逐项对照，也没有创建或修改测试会议。
重复实例处理参考 [Microsoft IncludeRecurrences 文档](https://learn.microsoft.com/en-us/office/vba/api/outlook.items.includerecurrences)，
按开始时间排序后开启实例展开，再限定查询区间，不使用集合 Count。

## 发布与回退

- 当前部署：`dist/OutlookSync`，已重启托盘程序，MCP 使用原 EXE 路径。
- 发布包：`release/OutlookSync-v0.4.2-windows-x64-portable.zip`。
- SHA-256：`D9B20DD4097937CAA71DF2AD4102B8DF65AE7BC422DCEFCA9B7E43A7582BB027`。
- 旧程序与数据：`deployment-backups/before-calendar-0.4.2/OutlookSync`。
- 新部署继承原 data；配置与凭据文件内容保持一致。
- 客户端若仍显示旧工具列表，应重新连接 MCP 后刷新工具发现。

回退时先退出 OutlookSync 和相关 MCP 进程，保留当前 data，再用备份的程序文件
替换当前程序，继续使用当前 data，避免恢复旧数据库而丢失升级后的操作记录。
备份含本机运行数据，仅用于本机回退，不属于可分发发布包。
