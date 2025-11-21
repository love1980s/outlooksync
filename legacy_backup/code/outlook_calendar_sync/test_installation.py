#!/usr/bin/env python3
"""
安装测试脚本 - 快速诊断问题
"""
import sys
import os

def test_imports():
    """测试所有必要的导入"""
    print("=== 测试模块导入 ===")
    
    modules = [
        'pydantic',
        'psutil', 
        'aiohttp',
        'structlog',
        'win32service'
    ]
    
    for module in modules:
        try:
            __import__(module)
            print(f"✅ {module} - OK")
        except ImportError as e:
            print(f"❌ {module} - 失败: {e}")
            return False
    return True

def test_service_installer():
    """测试ServiceInstaller类"""
    print("\n=== 测试ServiceInstaller类 ===")
    
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from install_service import ServiceInstaller
        installer = ServiceInstaller()
        print("✅ ServiceInstaller类 - OK")
        return True
    except Exception as e:
        print(f"❌ ServiceInstaller类 - 失败: {e}")
        return False

def test_basic_functionality():
    """测试基本功能"""
    print("\n=== 测试基本功能 ===")
    
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        from install_service import ServiceInstaller
        installer = ServiceInstaller()
        
        # 测试权限检查
        if hasattr(installer, '_check_admin_rights'):
            admin_result = installer._check_admin_rights()
            print(f"✅ 权限检查: {'通过' if admin_result else '失败'}")
        else:
            print("❌ 权限检查方法不存在")
            return False
            
        return True
    except Exception as e:
        print(f"❌ 基本功能测试 - 失败: {e}")
        return False

def main():
    """主函数"""
    print("Windows服务安装测试脚本")
    print("=" * 50)
    
    # 检查Python版本
    print(f"Python版本: {sys.version}")
    print(f"Python路径: {sys.executable}")
    
    # 测试模块导入
    if not test_imports():
        print("\n❌ 模块导入失败，请先安装依赖")
        return
    
    # 测试ServiceInstaller
    if not test_service_installer():
        print("\n❌ ServiceInstaller类测试失败")
        return
    
    # 测试基本功能
    if not test_basic_functionality():
        print("\n❌ 基本功能测试失败")
        return
    
    print("\n🎉 所有测试通过！可以尝试运行安装命令:")
    print("python install_service.py install")

if __name__ == "__main__":
    main()
