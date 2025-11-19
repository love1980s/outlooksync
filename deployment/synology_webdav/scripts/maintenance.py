#!/usr/bin/env python3
"""
WebDAV代理服务维护脚本
提供系统维护、监控、备份等功能
"""

import asyncio
import aiohttp
import json
import os
import sys
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any

class WebDAVMaintenance:
    """WebDAV代理维护工具"""
    
    def __init__(self):
        self.service_name = "webdav-proxy"
        self.config_file = "config/webdav_proxy.yaml"
        self.data_dir = "data"
        self.log_dir = "logs"
        self.backup_dir = "backups"
    
    async def health_check(self) -> Dict[str, Any]:
        """执行健康检查"""
        print("🔍 执行系统健康检查...")
        
        health_status = {
            'timestamp': datetime.now().isoformat(),
            'service': 'unknown',
            'cache': 'unknown',
            'database': 'unknown',
            'disk': 'unknown',
            'memory': 'unknown'
        }
        
        try:
            # 检查服务状态
            result = subprocess.run(
                ['systemctl', 'is-active', self.service_name],
                capture_output=True, text=True
            )
            if result.returncode == 0:
                health_status['service'] = 'healthy'
                print("✅ 服务状态: 正常")
            else:
                health_status['service'] = 'unhealthy'
                print("❌ 服务状态: 异常")
            
            # 检查健康端点
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get('http://localhost:8000/health', timeout=5) as response:
                        if response.status == 200:
                            health_status['service'] = 'healthy'
                            print("✅ HTTP健康检查: 通过")
            except:
                health_status['service'] = 'unhealthy'
                print("❌ HTTP健康检查: 失败")
            
            # 检查缓存目录
            cache_path = Path(self.data_dir) / "cache"
            if cache_path.exists():
                health_status['cache'] = 'healthy'
                print("✅ 缓存目录: 存在")
            else:
                health_status['cache'] = 'unhealthy'
                print("❌ 缓存目录: 不存在")
            
            # 检查磁盘空间
            disk_usage = shutil.disk_usage('.')
            used_percent = (disk_usage.used / disk_usage.total) * 100
            if used_percent < 90:
                health_status['disk'] = 'healthy'
                print(f"✅ 磁盘使用率: {used_percent:.1f}%")
            else:
                health_status['disk'] = 'warning'
                print(f"⚠️  磁盘使用率: {used_percent:.1f}%")
            
        except Exception as e:
            print(f"❌ 健康检查异常: {e}")
        
        return health_status
    
    def backup_data(self) -> str:
        """备份数据和配置"""
        print("💾 开始数据备份...")
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_name = f"backup_{timestamp}"
        backup_path = Path(self.backup_dir) / backup_name
        
        try:
            # 创建备份目录
            backup_path.mkdir(parents=True, exist_ok=True)
            
            # 备份配置文件
            if os.path.exists(self.config_file):
                shutil.copy2(self.config_file, backup_path / "config.yaml")
                print(f"✅ 配置文件已备份")
            
            # 备份数据库
            db_file = Path(self.data_dir) / "webdav.db"
            if db_file.exists():
                shutil.copy2(db_file, backup_path / "webdav.db")
                print(f"✅ 数据库已备份")
            
            # 备份日志文件
            log_path = Path(self.log_dir)
            if log_path.exists():
                log_backup = backup_path / "logs"
                log_backup.mkdir(exist_ok=True)
                for log_file in log_path.glob("*.log*"):
                    shutil.copy2(log_file, log_backup / log_file.name)
                print(f"✅ 日志文件已备份")
            
            # 创建备份清单
            manifest = {
                'backup_name': backup_name,
                'timestamp': timestamp,
                'files': []
            }
            
            for file_path in backup_path.rglob('*'):
                if file_path.is_file():
                    manifest['files'].append(str(file_path.relative_to(backup_path)))
            
            with open(backup_path / 'manifest.json', 'w') as f:
                json.dump(manifest, f, indent=2)
            
            print(f"✅ 备份完成: {backup_path}")
            return str(backup_path)
            
        except Exception as e:
            print(f"❌ 备份失败: {e}")
            return ""
    
    def cleanup_old_files(self, days: int = 30):
        """清理旧文件"""
        print(f"🧹 清理 {days} 天前的旧文件...")
        
        cutoff_date = datetime.now() - timedelta(days=days)
        cleaned_count = 0
        
        # 清理旧备份
        backup_path = Path(self.backup_dir)
        if backup_path.exists():
            for backup_dir in backup_path.iterdir():
                if backup_dir.is_dir():
                    # 从目录名提取日期
                    try:
                        dir_date = datetime.strptime(backup_dir.name, "backup_%Y%m%d_%H%M%S")
                        if dir_date < cutoff_date:
                            shutil.rmtree(backup_dir)
                            cleaned_count += 1
                            print(f"🗑️  删除旧备份: {backup_dir.name}")
                    except ValueError:
                        continue
        
        # 清理旧日志
        log_path = Path(self.log_dir)
        if log_path.exists():
            for log_file in log_path.glob("*.log.*"):
                try:
                    file_time = datetime.fromtimestamp(log_file.stat().st_mtime)
                    if file_time < cutoff_date:
                        log_file.unlink()
                        cleaned_count += 1
                        print(f"🗑️  删除旧日志: {log_file.name}")
                except (ValueError, OSError):
                    continue
        
        print(f"✅ 清理完成，删除了 {cleaned_count} 个文件")
    
    def restart_service(self):
        """重启服务"""
        print("🔄 重启WebDAV代理服务...")
        
        try:
            # 停止服务
            subprocess.run(['sudo', 'systemctl', 'stop', self.service_name], check=True)
            print("⏹️  服务已停止")
            
            # 等待一下
            time.sleep(2)
            
            # 启动服务
            subprocess.run(['sudo', 'systemctl', 'start', self.service_name], check=True)
            print("▶️  服务已启动")
            
            # 等待服务启动
            time.sleep(5)
            
            # 检查状态
            result = subprocess.run(
                ['systemctl', 'is-active', self.service_name],
                capture_output=True, text=True
            )
            
            if result.returncode == 0:
                print("✅ 服务重启成功")
                return True
            else:
                print("❌ 服务重启失败")
                return False
                
        except subprocess.CalledProcessError as e:
            print(f"❌ 服务操作失败: {e}")
            return False
    
    def update_configuration(self, new_config: Dict[str, Any]):
        """更新配置"""
        print("⚙️  更新配置文件...")
        
        if not os.path.exists(self.config_file):
            print(f"❌ 配置文件不存在: {self.config_file}")
            return False
        
        try:
            # 备份当前配置
            backup_name = f"config_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            shutil.copy2(self.config_file, f"{self.config_file}.{backup_name}")
            print(f"✅ 当前配置已备份为: {backup_name}")
            
            # 读取当前配置（简化处理）
            print("⚠️  请手动编辑配置文件进行更新")
            print(f"配置文件路径: {self.config_file}")
            print("更新后请运行重启服务")
            
            return True
            
        except Exception as e:
            print(f"❌ 配置更新失败: {e}")
            return False
    
    def generate_report(self) -> str:
        """生成维护报告"""
        print("📊 生成系统维护报告...")
        
        report = {
            'timestamp': datetime.now().isoformat(),
            'system_info': {},
            'service_status': {},
            'performance': {},
            'recommendations': []
        }
        
        try:
            # 系统信息
            report['system_info'] = {
                'hostname': os.uname().nodename,
                'os': os.uname().sysname,
                'python_version': sys.version,
                'disk_usage': dict(zip(['total', 'used', 'free'], shutil.disk_usage('.')))
            }
            
            # 服务状态
            result = subprocess.run(
                ['systemctl', 'status', self.service_name],
                capture_output=True, text=True
            )
            report['service_status'] = {
                'active': result.returncode == 0,
                'status_output': result.stdout[:500]  # 限制长度
            }
            
            # 生成建议
            if not report['service_status']['active']:
                report['recommendations'].append("服务未运行，请检查服务状态")
            
            # 检查磁盘使用
            disk_usage = shutil.disk_usage('.')
            used_percent = (disk_usage.used / disk_usage.total) * 100
            if used_percent > 80:
                report['recommendations'].append(f"磁盘使用率较高 ({used_percent:.1f}%)，建议清理缓存和日志")
            
            # 保存报告
            report_file = f"maintenance_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            with open(report_file, 'w', encoding='utf-8') as f:
                json.dump(report, f, indent=2, ensure_ascii=False)
            
            print(f"✅ 报告已生成: {report_file}")
            return report_file
            
        except Exception as e:
            print(f"❌ 报告生成失败: {e}")
            return ""

async def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description='WebDAV代理维护工具')
    parser.add_argument('action', choices=[
        'health', 'backup', 'cleanup', 'restart', 'update-config', 'report'
    ], help='维护操作')
    parser.add_argument('--days', type=int, default=30, help='清理天数（默认30天）')
    parser.add_argument('--config', type=str, help='配置文件路径')
    
    args = parser.parse_args()
    
    maintenance = WebDAVMaintenance()
    
    if args.config:
        maintenance.config_file = args.config
    
    print("🔧 WebDAV代理维护工具")
    print("=" * 50)
    
    if args.action == 'health':
        await maintenance.health_check()
    
    elif args.action == 'backup':
        maintenance.backup_data()
    
    elif args.action == 'cleanup':
        maintenance.cleanup_old_files(args.days)
    
    elif args.action == 'restart':
        maintenance.restart_service()
    
    elif args.action == 'update-config':
        print("请手动编辑配置文件进行更新")
        print(f"配置文件: {maintenance.config_file}")
    
    elif args.action == 'report':
        maintenance.generate_report()

if __name__ == "__main__":
    asyncio.run(main())