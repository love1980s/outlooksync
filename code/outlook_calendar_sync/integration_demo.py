# Outlook日历同步系统的配置管理和日志系统集成示例

import os
import sys
from pathlib import Path
from typing import Dict, Any

# 添加项目路径
sys.path.append(str(Path(__file__).parent))

from config_manager import ConfigManager, get_config_manager
from logger import StructuredLogger, LogManager, get_logger, configure_logging, log_execution_time, LogContext


class SystemIntegrator:
    """系统集成器 - 演示配置管理和日志系统的集成使用"""
    
    def __init__(self):
        # 初始化配置管理器
        self.config_manager = get_config_manager()
        
        # 获取日志配置
        logging_config = self.config_manager.get_section('logging')
        
        # 配置日志系统
        configure_logging(logging_config)
        
        # 获取系统日志记录器
        self.logger = get_logger('system', logging_config)
        
        self.logger.info("系统初始化完成", 
                        environment=self.config_manager.get('app.environment'),
                        debug_mode=self.config_manager.get('app.debug'))
    
    def demonstrate_config_usage(self):
        """演示配置管理器的使用"""
        self.logger.info("=== 配置管理器使用演示 ===")
        
        # 获取基本配置
        app_name = self.config_manager.get('app.name')
        app_version = self.config_manager.get('app.version')
        debug_mode = self.config_manager.get('app.debug')
        
        self.logger.info("应用配置",
                        app_name=app_name,
                        version=app_version,
                        debug=debug_mode)
        
        # 获取嵌套配置
        web_ui_config = self.config_manager.get_section('web_ui')
        self.logger.info("Web UI配置", **web_ui_config)
        
        # 获取环境变量配置
        ms_graph_config = self.config_manager.get_section('microsoft_graph')
        self.logger.info("Microsoft Graph配置", 
                        client_id=ms_graph_config.get('client_id', '未设置'),
                        has_secret=bool(ms_graph_config.get('client_secret')))
        
        # 演示配置设置
        self.config_manager.set('app.last_demo_time', '2025-11-13T10:38:28')
        self.logger.info("演示时间已记录", 
                        last_demo=self.config_manager.get('app.last_demo_time'))
    
    def demonstrate_logging_features(self):
        """演示日志系统功能"""
        self.logger.info("=== 日志系统功能演示 ===")
        
        # 基本日志记录
        self.logger.info("这是基本信息日志", user_id="demo_user", operation="demo")
        self.logger.warning("这是警告日志", warning_code=1001, component="demo_module")
        self.logger.error("这是错误日志", error_code=5001, recoverable=True)
        
        # 异常日志
        try:
            raise ValueError("演示异常")
        except Exception as e:
            self.logger.exception("捕获到演示异常", 
                                exception_type=type(e).__name__,
                                demo_context=True)
        
        # API调用日志
        self.logger.log_api_call(
            api_name="Microsoft Graph",
            method="GET",
            url="https://graph.microsoft.com/v1.0/me",
            status_code=200,
            duration=0.25,
            request_id="demo-12345"
        )
        
        # 数据库操作日志
        self.logger.log_database_operation(
            operation="SELECT",
            table="calendar_events",
            duration=0.05,
            rows_affected=25,
            query_id="demo-query-001"
        )
        
        # 用户操作日志
        self.logger.log_user_action(
            action="配置查看",
            user_id="demo_user",
            ip_address="192.168.1.100",
            browser="Chrome/91.0"
        )
        
        # 同步事件日志
        self.logger.log_sync_event(
            event_type="同步开始",
            details={
                "sync_type": "full",
                "calendar_count": 2,
                "estimated_events": 150,
                "sync_id": "demo-sync-001"
            }
        )
    
    @log_execution_time()
    def demonstrate_performance_logging(self):
        """演示性能日志记录"""
        # 模拟一些处理工作
        import time
        time.sleep(0.1)  # 模拟API调用
        time.sleep(0.05)  # 模拟数据库操作
        
        self.logger.info("性能演示操作完成", 
                        operations_count=2,
                        total_duration=0.15)
    
    def demonstrate_context_logging(self):
        """演示上下文日志记录"""
        # 创建上下文日志记录器
        with LogContext(self.logger, 
                       session_id="demo-session-001", 
                       user_id="demo_user") as ctx:
            ctx.log("info", "用户开始配置同步")
            
            # 在上下文中执行一些操作
            self._simulate_config_sync()
            
            ctx.log("info", "配置同步完成")
    
    def _simulate_config_sync(self):
        """模拟配置同步操作"""
        self.logger.info("开始同步配置", sync_type="config")
        
        # 模拟同步步骤
        import time
        steps = [
            ("连接Microsoft Graph", 0.1),
            ("获取用户配置", 0.05),
            ("更新本地配置", 0.02),
            ("保存配置文件", 0.01)
        ]
        
        for step_name, duration in steps:
            self.logger.debug(f"执行步骤: {step_name}")
            time.sleep(duration)
            
            self.logger.info(f"步骤完成: {step_name}",
                           step_name=step_name,
                           duration=duration)
    
    def demonstrate_different_log_levels(self):
        """演示不同日志级别"""
        self.logger.debug("调试信息 - 详细的技术信息", 
                         debug_info={"memory_usage": "50MB", "cpu_usage": "5%"})
        
        self.logger.info("信息日志 - 一般性信息", 
                        info_count=1,
                        last_activity="2025-11-13T10:38:28")
        
        self.logger.warning("警告日志 - 需要注意的情况", 
                           warning_type="config_deprecated",
                           recommendation="请使用新的配置格式")
        
        self.logger.error("错误日志 - 发生了错误", 
                         error_type="connection_failed",
                         retry_count=3)
        
        self.logger.critical("严重错误日志 - 系统可能无法继续运行", 
                           critical_error="database_corruption",
                           immediate_action_required=True)
    
    def run_comprehensive_demo(self):
        """运行综合演示"""
        self.logger.info("开始综合演示", demo_start_time="2025-11-13T10:38:28")
        
        try:
            # 演示各种功能
            self.demonstrate_config_usage()
            self.demonstrate_logging_features()
            self.demonstrate_performance_logging()
            self.demonstrate_context_logging()
            self.demonstrate_different_log_levels()
            
            # 输出配置信息（过滤敏感数据）
            filtered_config = self.config_manager.to_dict()
            self.logger.info("配置信息", filtered_config=filtered_config)
            
            self.logger.info("综合演示完成", 
                           demo_end_time="2025-11-13T10:38:28",
                           status="success")
            
        except Exception as e:
            self.logger.error("演示过程中发生错误", 
                            error=str(e),
                            error_type=type(e).__name__,
                            exc_info=True)
            raise


def main():
    """主函数"""
    print("=== Outlook日历同步系统 - 配置管理和日志系统演示 ===")
    print()
    
    try:
        # 创建系统集成器
        integrator = SystemIntegrator()
        
        # 运行综合演示
        integrator.run_comprehensive_demo()
        
        print("\n=== 演示完成 ===")
        print("请查看以下文件获取详细信息:")
        print("- logs/calendar_sync.log - 结构化日志输出")
        print("- config.yaml - 配置文件")
        
        # 显示配置文件路径
        config_path = integrator.config_manager.config_path
        print(f"- 配置文件路径: {config_path}")
        
        # 显示日志文件路径
        log_config = integrator.config_manager.get_section('logging')
        log_path = Path(log_config.get('file', {}).get('path', 'logs'))
        log_file = log_path / log_config.get('file', {}).get('filename', 'calendar_sync.log')
        print(f"- 日志文件路径: {log_file}")
        
    except Exception as e:
        print(f"演示过程中发生错误: {e}")
        return 1
    
    return 0


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)