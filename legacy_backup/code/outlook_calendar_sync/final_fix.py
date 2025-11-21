#!/usr/bin/env python3
"""
最终修复脚本 - 强制使用正确的Python路径
"""
import subprocess
import sys
import os

def main():
    """主函数"""
    print("Outlook Calendar Sync Service - 最终修复")
    print("=" * 50)
    
    # 获取正确的Python路径
    python_path = sys.executable
    print(f"使用Python路径: {python_path}")
    
    # 检查现有服务
    service_name = "OutlookCalendarSync"
    print(f"\n检查现有服务: {service_name}")
    
    result = subprocess.run(['sc', 'query', service_name], capture_output=True, text=True)
    if result.returncode == 0:
        print(f"发现现有服务 {service_name}，正在清理...")
        
        # 停止并删除服务
        subprocess.run(['sc', 'stop', service_name], capture_output=True)
        subprocess.run(['sc', 'delete', service_name], capture_output=True)
        
        # 等待清理
        import time
        time.sleep(3)
    
    # 重新安装服务，使用明确的Python路径
    print(f"\n重新安装服务...")
    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)
    
    cmd = [python_path, 'install_service.py', 'install', '--python-path', python_path]
    print(f"执行命令: {' '.join(cmd)}")
    
    result = subprocess.run(cmd)
    
    if result.returncode == 0:
        print("\n✅ 安装成功!")
        
        # 验证服务状态
        print("\n验证服务状态...")
        verify_result = subprocess.run(['sc', 'query', service_name], capture_output=True, text=True)
        print(verify_result.stdout)
        
        # 尝试启动服务
        print("\n尝试启动服务...")
        start_result = subprocess.run(['sc', 'start', service_name], capture_output=True, text=True)
        print(f"启动结果: {start_result.stdout}")
        if start_result.stderr:
            print(f"启动错误: {start_result.stderr}")
        
        # 最终状态检查
        print("\n最终状态:")
        final_result = subprocess.run(['sc', 'query', service_name], capture_output=True, text=True)
        print(final_result.stdout)
        
    else:
        print(f"\n❌ 安装失败，返回码: {result.returncode}")
        sys.exit(1)

if __name__ == "__main__":
    main()
