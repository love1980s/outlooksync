# 豆包工作安装目标

安装器把统一包复制到指定工作目录：

```text
.user_skills/outlook-office/
├─ SKILL.md
├─ client/outlook_client.py
└─ references/
```

豆包通过 Python CLI 调用当前唯一活动的 OutlookSync 服务，不需要保存端口或 token。
