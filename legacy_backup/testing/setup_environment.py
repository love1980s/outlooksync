#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日历同步系统集成测试环境配置脚本
自动安装和配置测试所需的环境
"""

import os
import sys
import subprocess
import platform
from pathlib import Path


def check_python_version():
    """检查Python版本"""
    version = sys.version_info
    if version.major < 3 or (version.major == 3 and version.minor < 8):
        print(f"❌ 错误: 需要Python 3.8+，当前版本: {version.major}.{version.minor}.{version.micro}")
        return False
    else:
        print(f"✅ Python版本检查通过: {version.major}.{version.minor}.{version.micro}")
        return True


def install_python_packages():
    """安装Python依赖包"""
    print("\n📦 安装Python依赖包...")
    
    required_packages = [
        'psutil',
        'requests', 
        'requests-mock',
        'python-dateutil',
        'unittest-xml-reporting'
    ]
    
    # Windows特定包
    if platform.system() == 'Windows':
        required_packages.append('pywin32')
    
    # 开发工具包
    dev_packages = [
        'pytest',
        'pytest-cov',
        'pytest-benchmark',
        'pytest-html'
    ]
    
    all_packages = required_packages + dev_packages
    
    for package in all_packages:
        try:
            print(f"安装 {package}...")
            subprocess.check_call([
                sys.executable, '-m', 'pip', 'install', package
            ], stdout=subprocess.DEVNULL)
            print(f"✅ {package} 安装成功")
        except subprocess.CalledProcessError:
            print(f"⚠️  {package} 安装失败，将跳过")


def setup_test_directory():
    """设置测试目录"""
    print("\n📁 设置测试目录...")
    
    test_dir = Path("testing")
    test_dir.mkdir(exist_ok=True)
    print(f"✅ 测试目录已创建: {test_dir.absolute()}")
    
    # 创建子目录
    (test_dir / "logs").mkdir(exist_ok=True)
    (test_dir / "reports").mkdir(exist_ok=True)
    (test_dir / "data").mkdir(exist_ok=True)


def create_environment_file():
    """创建环境配置文件"""
    print("\n⚙️  创建环境配置文件...")
    
    env_content = f"""# 日历同步系统测试环境配置
# 自动生成于 {platform.system()} {platform.release()}

[environment]
python_version = {sys.version}
platform = {platform.system()} {platform.release()}
processor = {platform.processor()}

[test_config]
default_timeout = 30
max_retries = 3
concurrent_tests = 4
memory_threshold = 512  # MB

[paths]
test_data_dir = ./testing/data
log_dir = ./testing/logs
report_dir = ./testing/reports

[outlook_config]
timeout = 10
retry_interval = 2
max_retries = 3

[caldav_config]
server_port = 8080
api_timeout = 5
response_timeout = 30

[performance_config]
benchmark_iterations = 5
memory_check_interval = 10
gc_threshold = 100  # MB

[logging]
level = INFO
max_file_size = 10MB
backup_count = 5
format = %(asctime)s - %(name)s - %(levelname)s - %(message)s
"""
    
    env_file = Path("testing/test_config.ini")
    with open(env_file, 'w', encoding='utf-8') as f:
        f.write(env_content)
    
    print(f"✅ 环境配置文件已创建: {env_file}")


def create_requirements_file():
    """创建requirements.txt文件"""
    print("\n📋 创建requirements.txt文件...")
    
    requirements_content = """# 日历同步系统集成测试依赖

# 核心依赖
psutil>=5.9.0
requests>=2.28.0
requests-mock>=1.10.0
python-dateutil>=2.8.0

# Windows特定依赖 (可选)
pywin32>=306; sys_platform == "win32"

# 测试框架和工具
pytest>=7.0.0
pytest-cov>=4.0.0
pytest-benchmark>=4.0.0
pytest-html>=3.0.0
unittest-xml-reporting>=3.2.0

# 开发工具
black>=22.0.0
flake8>=5.0.0
mypy>=0.991
"""
    
    req_file = Path("requirements.txt")
    with open(req_file, 'w', encoding='utf-8') as f:
        f.write(requirements_content)
    
    print(f"✅ Requirements文件已创建: {req_file}")


def check_system_resources():
    """检查系统资源"""
    print("\n🔍 检查系统资源...")
    
    try:
        import psutil
        
        # 检查内存
        memory = psutil.virtual_memory()
        available_gb = memory.available / (1024**3)
        
        if available_gb < 2:
            print(f"⚠️  警告: 可用内存较少 ({available_gb:.1f}GB)，建议至少4GB")
        else:
            print(f"✅ 内存检查通过: {available_gb:.1f}GB可用")
        
        # 检查磁盘空间
        disk = psutil.disk_usage('.')
        free_gb = disk.free / (1024**3)
        
        if free_gb < 1:
            print(f"⚠️  警告: 可用磁盘空间较少 ({free_gb:.1f}GB)")
        else:
            print(f"✅ 磁盘空间检查通过: {free_gb:.1f}GB可用")
            
    except ImportError:
        print("⚠️  无法检查系统资源，psutil未安装")


def check_outlook_availability():
    """检查Outlook可用性（仅Windows）"""
    if platform.system() != 'Windows':
        print(f"\n💻 非Windows系统，跳过Outlook检查")
        return
    
    print("\n📧 检查Outlook可用性...")
    
    try:
        # 检查Outlook是否安装
        import winreg
        
        # 尝试查找Outlook注册表项
        outlook_keys = [
            r"SOFTWARE\Microsoft\Office",
            r"SOFTWARE\WOW6432Node\Microsoft\Office"
        ]
        
        outlook_found = False
        for key_path in outlook_keys:
            try:
                key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path)
                winreg.CloseKey(key)
                outlook_found = True
                break
            except FileNotFoundError:
                continue
        
        if outlook_found:
            print("✅ 检测到Microsoft Office/Outlook已安装")
        else:
            print("⚠️  未检测到Microsoft Office，Outlook连接测试可能失败")
            
    except Exception as e:
        print(f"⚠️  检查Outlook时出错: {e}")


def create_run_script():
    """创建便捷运行脚本"""
    print("\n📜 创建运行脚本...")
    
    # Windows批处理脚本
    if platform.system() == 'Windows':
        bat_content = """@echo off
echo 启动日历同步系统集成测试...
cd /d "%~dp0"
python code/outlook_calendar_sync/integration_test.py
pause
"""
        bat_file = Path("run_tests.bat")
        with open(bat_file, 'w', encoding='gbk') as f:
            f.write(bat_content)
        print(f"✅ Windows运行脚本已创建: {bat_file}")
    
    # Shell脚本 (Unix-like系统)
    else:
        sh_content = """#!/bin/bash
echo "启动日历同步系统集成测试..."
cd "$(dirname "$0")"
python3 code/outlook_calendar_sync/integration_test.py
"""
        sh_file = Path("run_tests.sh")
        with open(sh_file, 'w', encoding='utf-8') as f:
            f.write(sh_content)
        # 设置执行权限
        os.chmod(sh_file, 0o755)
        print(f"✅ Unix运行脚本已创建: {sh_file}")


def validate_installation():
    """验证安装"""
    print("\n🔬 验证安装...")
    
    try:
        # 尝试导入关键模块
        import requests
        import psutil
        print("✅ 核心模块导入成功")
        
        if platform.system() == 'Windows':
            try:
                import win32com.client
                print("✅ Outlook模块可用")
            except ImportError:
                print("⚠️  Outlook模块不可用，部分测试将被跳过")
        
        # 运行简单的连接测试
        print("进行快速连接测试...")
        result = subprocess.run([
            sys.executable, '-c', 
            'import requests; requests.get("http://httpbin.org/status/200", timeout=5)'
        ], capture_output=True, timeout=10)
        
        if result.returncode == 0:
            print("✅ 网络连接测试通过")
        else:
            print("⚠️  网络连接测试失败")
            
    except Exception as e:
        print(f"❌ 验证过程中出错: {e}")


def print_next_steps():
    """打印后续步骤"""
    print("\n" + "="*60)
    print("🎉 环境配置完成！")
    print("="*60)
    print("\n📌 后续步骤:")
    print("1. 运行测试:")
    print("   python code/outlook_calendar_sync/integration_test.py")
    print("\n2. 或者使用便捷脚本:")
    if platform.system() == 'Windows':
        print("   run_tests.bat")
    else:
        print("   ./run_tests.sh")
    print("\n3. 查看测试结果:")
    print("   testing/integration_test_report.html")
    print("   testing/integration_test_results.json")
    print("\n4. 详细说明:")
    print("   testing/README.md")
    print("\n5. 如需帮助，请查看README.md文件")


def main():
    """主函数"""
    print("🚀 日历同步系统集成测试环境配置")
    print("="*50)
    
    # 检查系统要求
    if not check_python_version():
        sys.exit(1)
    
    # 安装依赖
    install_python_packages()
    
    # 设置目录
    setup_test_directory()
    
    # 创建配置文件
    create_environment_file()
    create_requirements_file()
    
    # 系统检查
    check_system_resources()
    check_outlook_availability()
    
    # 创建运行脚本
    create_run_script()
    
    # 验证安装
    validate_installation()
    
    # 打印后续步骤
    print_next_steps()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n❌ 配置被用户中断")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ 配置过程中发生错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)