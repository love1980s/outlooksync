# 豆包工作 / 跨设备 CLI 安装目标

安装器把统一的 `outlook-office` Skill 复制到目标目录：

```text
outlook-office/
├─ SKILL.md
├─ client/outlook_client.py
└─ references/
   ├─ tools.md
   ├─ triage-digest.md
   └─ security.md
```

- **Windows 本机**：自动发现 `%LOCALAPPDATA%\OutlookSync\service.json`，无需额外配置。
- **其他设备（Tailscale 跨设备）**：运行一次即可保存远端 HTTPS 地址与授权 Token：

```bash
python client/outlook_client.py configure --url "https://your-host.tailnet.ts.net" --token "REPLACE_WITH_AGENT_TOKEN"
```
