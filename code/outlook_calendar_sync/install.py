#!/usr/bin/env python3
"""
Outlook日历同步工具安装和设置脚本
"""

import os
import sys
import subprocess
import platform
from pathlib import Path


def check_python_version():
    """检查Python版本"""
    if sys.version_info < (3, 7):
        print("❌ 需要Python 3.7或更高版本")
        return False
    print(f"✅ Python版本检查通过: {platform.python_version()}")
    return True


def check_outlook_installation():
    """检查Outlook是否安装"""
    system = platform.system()
    if system != "Windows":
        print("⚠️  警告: 此工具专为Windows Outlook设计")
        print("当前系统:", system)
        return False
    
    # 检查注册表中的Outlook安装
    try:
        import winreg
        # 检查Outlook的常见安装路径
        outlook_paths = [
            r"SOFTWARE\Microsoft\Office\Outlook",
            r"SOFTWARE\WOW6432Node\Microsoft\Office\Outlook"
        ]
        
        for path in outlook_paths:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
                    print("✅ 检测到Microsoft Outlook安装")
                    return True
            except:
                continue
        
        print("⚠️  未在注册表中找到Outlook安装信息")
        print("请确保Microsoft Outlook已正确安装")
        return False
        
    except ImportError:
        print("⚠️  无法检查Outlook安装状态")
        return False


def install_dependencies():
    """安装项目依赖"""
    print("📦 安装项目依赖...")
    
    requirements_file = Path(__file__).parent / "requirements.txt"
    
    if not requirements_file.exists():
        print("❌ 找不到requirements.txt文件")
        return False
    
    try:
        # 安装依赖
        subprocess.check_call([
            sys.executable, "-m", "pip", "install", "-r", str(requirements_file)
        ])
        
        print("✅ 依赖安装完成")
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"❌ 依赖安装失败: {e}")
        return False


def setup_project():
    """设置项目目录和配置"""
    print("🛠️  设置项目目录...")
    
    project_root = Path(__file__).parent
    data_dir = project_root / "data"
    logs_dir = project_root / "logs"
    
    # 创建必要目录
    for directory in [data_dir, logs_dir]:
        directory.mkdir(exist_ok=True)
        print(f"  创建目录: {directory}")
    
    # 创建默认配置文件（如果不存在）
    config_file = project_root / "config.ini"
    if not config_file.exists():
        default_config = """# Outlook日历同步配置文件

[outlook]
# Outlook配置文件名（可选）
profile = 

[calendar]
# 默认同步时间范围（天）
default_sync_days = 30

[monitoring]
# 自动同步间隔（分钟）
sync_interval_minutes = 15
enable_auto_sync = true

[logging]
# 日志配置
log_level = INFO
log_file = data/outlook_sync.log

[storage]
# 数据存储配置
data_directory = data
cache_calendars = true
"""
        with open(config_file, 'w', encoding='utf-8') as f:
            f.write(default_config)
        print(f"  创建配置文件: {config_file}")
    
    print("✅ 项目设置完成")


def test_outlook_connection():
    """测试Outlook连接"""
    print("🧪 测试Outlook连接...")
    
    try:
        from outlook_connector import OutlookConnector
        
        connector = OutlookConnector()
        
        if connector.connect():
            print("✅ Outlook连接测试成功")
            
            # 获取基本信息
            info = connector.get_calendar_info()
            print(f"  日历数量: {info.get('calendars_count', 0)}")
            print(f"  事件数量: {info.get('events_count', 0)}")
            
            connector.disconnect()
            return True
        else:
            print("❌ Outlook连接测试失败")
            print("请确保:")
            print("  1. Microsoft Outlook已安装")
            print("  2. Outlook正在运行")
            print("  3. 有可访问的邮件配置文件")
            return False
            
    except Exception as e:
        print(f"❌ 连接测试出错: {e}")
        return False


def create_batch_script():
    """创建Windows批处理脚本便于运行"""
    print("📜 创建批处理脚本...")
    
    project_root = Path(__file__).parent
    
    # 主运行脚本
    batch_content = f'''@echo off
echo 启动Outlook日历同步工具...
cd /d "{project_root}"
python outlook_connector.py
pause
'''
    
    with open(project_root / "run_sync.bat", 'w', encoding='gbk') as f:
        f.write(batch_content)
    
    # 示例脚本
    examples_batch = f'''@echo off
echo 启动Outlook日历同步示例...
cd /d "{project_root}"
python examples.py
pause
'''
    
    with open(project_root / "run_examples.bat", 'w', encoding='gbk') as f:
        f.write(examples_batch)
    
    print("  创建了 run_sync.bat - 运行主程序")
    print("  创建了 run_examples.bat - 运行示例程序")


def main():
    """主安装流程"""
    print("🚀 Outlook日历同步工具安装向导")
    print("=" * 50)
    
    # 检查系统要求
    if not check_python_version():
        return False
    
    check_outlook_installation()
    
    # 安装依赖
    if not install_dependencies():
        return False
    
    # 设置项目
    setup_project()
    
    # 测试连接
    print("\n🔧 是否测试Outlook连接? (y/n)", end=" ")
    if input().strip().lower() == 'y':
        test_outlook_connection()
    
    # 创建批处理脚本
    create_batch_script()
    
    print("\n🎉 安装完成!")
    print("\n使用方法:")
    print("  1. 双击 run_sync.bat 运行主程序")
    print("  2. 双击 run_examples.bat 运行示例")
    print("  3. 或直接运行: python outlook_connector.py")
    
    print("\n📚 文档:")
    print("  - 配置文件: config.ini")
    print("  - 日志文件: data/outlook_sync.log")
    print("  - 同步状态: data/sync_status.json")
    
    return True


if __name__ == "__main__":
    main()