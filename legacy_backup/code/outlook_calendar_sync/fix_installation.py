#!/usr/bin/env python3
"""
修复安装脚本 - 清理并重新安装Outlook日历同步服务
"""
import subprocess
import sys
import os

def cleanup_existing_service():
    """清理现有的服务"""
    service_name = "OutlookCalendarSync"
    
    print(f"检查现有服务: {service_name}")
    
    # 检查服务是否存在
    result = subprocess.run(['sc', 'query', service_name], capture_output=True, text=True)
    
    if result.returncode == 0:
        print(f"发现现有服务 {service_name}，正在清理...")
        
        # 尝试停止服务
        stop_result = subprocess.run(['sc', 'stop', service_name], capture_output=True, text=True)
        if stop_result.returncode == 0:
            print("服务已停止")
        else:
            print(f"停止服务失败（可能已经停止）: {stop_result.stderr}")
        
        # 删除服务
        delete_result = subprocess.run(['sc', 'delete', service_name], capture_output=True, text=True)
        if delete_result.returncode == 0:
            print("服务已删除")
        else:
            print(f"删除服务失败: {delete_result.stderr}")
            
        # 等待清理完成
        import time
        time.sleep(3)
    else:
        print(f"没有发现现有服务 {service_name}")

def main():
    """主函数"""
    print("Outlook Calendar Sync Service - 修复安装脚本")
    print("=" * 50)
    
    # 检查Python版本
    print(f"Python版本: {sys.version}")
    print(f"Python路径: {sys.executable}")
    
    # 清理现有服务
    cleanup_existing_service()
    
    # 重新安装服务
    print("\n重新安装服务...")
    
    # 切换到项目目录
    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)
    
    # 运行安装脚本
    cmd = [sys.executable, 'install_service.py', 'install', '--python-path', sys.executable]
    print(f"执行命令: {' '.join(cmd)}")
    
    result = subprocess.run(cmd)
    
    if result.returncode == 0:
        print("\n✅ 安装成功完成!")
        
        # 验证服务状态
        print("\n验证服务状态...")
        verify_result = subprocess.run(['sc', 'query', 'OutlookCalendarSync'], capture_output=True, text=True)
        print(verify_result.stdout)
        
    else:
        print(f"\n❌ 安装失败，返回码: {result.returncode}")
        sys.exit(1)

if __name__ == "__main__":
    main()
