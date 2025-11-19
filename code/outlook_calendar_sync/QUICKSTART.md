# Outlook日历同步工具 - 快速启动指南

## 🚀 一键启动

### 方法1: 双击批处理文件
```
双击 run_sync.bat        # 运行主程序
双击 run_examples.bat    # 运行示例演示
```

### 方法2: 命令行启动
```bash
python outlook_connector.py    # 运行主程序
python examples.py             # 运行示例
python install.py              # 安装配置
python test_connector.py       # 运行测试
```

## ⚡ 快速使用

### 1. 基本同步
```python
from outlook_connector import OutlookConnector

connector = OutlookConnector()
connector.connect()
events = connector.get_events()
connector.export_caldav_calendar("my_calendar.ics")
connector.disconnect()
```

### 2. 监听变化
```python
def on_change(changes):
    print(f"新事件: {len(changes['new'])}")

connector.monitor_calendar_changes(on_change)
```

## 📋 系统检查

运行前请确保:
- ✅ Windows 10/11 系统
- ✅ Python 3.7+
- ✅ Microsoft Outlook 安装并运行
- ✅ 依赖安装: `pip install -r requirements.txt`

## 🆘 常见问题

**Q: 导入错误？**
A: 运行 `pip install -r requirements.txt`

**Q: 连接失败？**
A: 确保Outlook正在运行且有配置文件

**Q: 权限错误？**
A: 以管理员权限运行程序

## 📞 获取帮助

- 查看 README.md 详细文档
- 运行 python examples.py 查看示例
- 查看 data/outlook_sync.log 日志文件