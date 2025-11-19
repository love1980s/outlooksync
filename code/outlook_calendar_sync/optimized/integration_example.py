"""
Outlook日历同步系统优化模块集成示例
展示如何在现有系统中应用性能优化模块
"""

import os
import sys
import asyncio
import logging
from pathlib import Path
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor

# 添加项目路径
sys.path.append(str(Path(__file__).parent.parent))

# 导入优化模块
from optimized.performance_monitor import PerformanceMonitor, MetricsCollector
from optimized.network_optimization import ConnectionPoolManager, RetryHandler, TimeoutManager
from optimized.database_optimizer import DatabaseOptimizer, QueryOptimizer
from optimized.concurrent_processor import ThreadPoolManager, AsyncTaskManager
from optimized.error_recovery import ErrorRecovery, CircuitBreaker

# 导入原有模块
from outlook_connector import OutlookConnector, OutlookEvent
from config_manager import get_config_manager
from logger import get_logger, configure_logging


class OptimizedOutlookConnector:
    """优化的Outlook连接器 - 集成所有优化功能"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.logger = get_logger('optimized_outlook')
        
        # 初始化配置管理器
        self.config_manager = get_config_manager()
        
        # 初始化性能监控
        self.performance_monitor = PerformanceMonitor(
            metrics_interval=self.config.get('metrics_interval', 10),
            memory_threshold_mb=self.config.get('memory_threshold', 512)
        )
        
        # 初始化网络优化
        self.connection_pool = ConnectionPoolManager(
            max_connections=self.config.get('max_connections', 20),
            connection_timeout=self.config.get('connection_timeout', 30),
            retry_max_attempts=self.config.get('max_retries', 3)
        )
        
        # 初始化数据库优化
        db_path = self.config.get('database_path', 'calendar_sync.db')
        self.db_optimizer = DatabaseOptimizer(
            db_path=db_path,
            connection_pool_size=self.config.get('db_pool_size', 10),
            enable_query_cache=True,
            cache_size=self.config.get('query_cache_size', 100)
        )
        
        # 初始化并发处理
        self.thread_pool = ThreadPoolManager(
            max_workers=self.config.get('max_workers', 10),
            thread_pool_size=self.config.get('thread_pool_size', 20),
            task_queue_size=self.config.get('task_queue_size', 1000)
        )
        
        # 初始化错误恢复
        self.error_recovery = ErrorRecovery(
            max_retries=self.config.get('max_retries', 3),
            circuit_breaker_threshold=self.config.get('circuit_breaker_threshold', 5),
            backoff_factor=self.config.get('backoff_factor', 2.0)
        )
        
        # 初始化超时管理
        self.timeout_manager = TimeoutManager(
            default_timeout=self.config.get('default_timeout', 30),
            max_timeout=self.config.get('max_timeout', 300)
        )
        
        self.logger.info("优化版Outlook连接器初始化完成",
                        config=self.config)
    
    def start_monitoring(self):
        """启动性能监控"""
        self.performance_monitor.start_monitoring()
        self.logger.info("性能监控已启动")
    
    def stop_monitoring(self):
        """停止性能监控"""
        self.performance_monitor.stop_monitoring()
        self.logger.info("性能监控已停止")
    
    def read_calendar_events(self, 
                           start_date: Optional[datetime] = None,
                           end_date: Optional[datetime] = None) -> List[OutlookEvent]:
        """
        优化的日历事件读取
        集成性能监控、错误恢复和并发处理
        """
        operation_name = "outlook_read_calendar"
        
        with self.performance_monitor.measure_time(operation_name):
            try:
                # 使用错误恢复机制读取事件
                events = self.error_recovery.with_retry(
                    self._read_events_impl,
                    start_date=start_date,
                    end_date=end_date,
                    operation_name=operation_name
                )
                
                # 记录读取统计
                self.performance_monitor.record_metric(
                    'events_read_count', 
                    len(events),
                    tags={'operation': operation_name}
                )
                
                self.logger.info("成功读取日历事件",
                                count=len(events),
                                operation=operation_name)
                
                return events
                
            except Exception as e:
                self.logger.error("读取日历事件失败",
                                error=str(e),
                                operation=operation_name,
                                exc_info=True)
                raise
    
    def _read_events_impl(self, 
                         start_date: Optional[datetime] = None,
                         end_date: Optional[datetime] = None,
                         operation_name: str = "read_events") -> List[OutlookEvent]:
        """实际的事件读取实现"""
        # 使用连接池管理Outlook连接
        with self.connection_pool.get_connection('outlook') as connection:
            # 设置操作超时
            with self.timeout_manager.timeout_context(operation_name):
                # 使用线程池异步处理
                return self.thread_pool.submit_task(
                    self._sync_read_events,
                    connection,
                    start_date,
                    end_date
                )
    
    def _sync_read_events(self, connection, start_date, end_date) -> List[OutlookEvent]:
        """同步读取Outlook事件的实现"""
        try:
            # 模拟Outlook COM对象操作
            # 在实际实现中，这里会使用win32com.client
            
            events = []
            # 模拟事件数据
            for i in range(10):
                event = OutlookEvent(
                    subject=f"测试事件 {i}",
                    start_time=datetime.now() + timedelta(hours=i),
                    end_time=datetime.now() + timedelta(hours=i+1),
                    location=f"会议室 {i}",
                    description=f"事件 {i} 的描述"
                )
                events.append(event)
            
            # 模拟处理时间
            time.sleep(0.1)
            
            return events
            
        except Exception as e:
            self.logger.error("同步读取事件时发生错误", error=str(e))
            raise
    
    def sync_events_to_database(self, events: List[OutlookEvent]) -> Dict[str, Any]:
        """
        将事件同步到数据库
        使用数据库优化功能
        """
        operation_name = "sync_events_to_db"
        
        with self.performance_monitor.measure_time(operation_name):
            try:
                # 批量插入事件到数据库
                result = self.db_optimizer.optimized_batch_insert(
                    events,
                    table_name='calendar_events',
                    batch_size=self.config.get('batch_size', 50)
                )
                
                # 记录同步统计
                self.performance_monitor.record_metric(
                    'events_sync_count',
                    len(events),
                    tags={'operation': operation_name}
                )
                
                self.logger.info("事件同步到数据库完成",
                                count=len(events),
                                operation=operation_name)
                
                return result
                
            except Exception as e:
                self.logger.error("事件同步到数据库失败",
                                error=str(e),
                                operation=operation_name,
                                exc_info=True)
                raise
    
    def sync_events_to_caldav(self, events: List[OutlookEvent]) -> Dict[str, Any]:
        """
        将事件同步到CalDAV服务器
        使用网络优化功能
        """
        operation_name = "sync_events_to_caldav"
        
        with self.performance_monitor.measure_time(operation_name):
            try:
                # 准备同步数据
                sync_data = self._prepare_sync_data(events)
                
                # 使用网络优化和错误恢复进行同步
                result = self.error_recovery.with_retry(
                    self._execute_caldav_sync,
                    sync_data,
                    operation_name=operation_name
                )
                
                # 记录同步统计
                self.performance_monitor.record_metric(
                    'caldav_sync_count',
                    len(events),
                    tags={'operation': operation_name}
                )
                
                self.logger.info("事件同步到CalDAV完成",
                                count=len(events),
                                operation=operation_name)
                
                return result
                
            except Exception as e:
                self.logger.error("事件同步到CalDAV失败",
                                error=str(e),
                                operation=operation_name,
                                exc_info=True)
                raise
    
    def _prepare_sync_data(self, events: List[OutlookEvent]) -> Dict[str, Any]:
        """准备同步数据"""
        return {
            'events': [self._event_to_dict(event) for event in events],
            'timestamp': datetime.now().isoformat(),
            'sync_type': 'full_sync'
        }
    
    def _event_to_dict(self, event: OutlookEvent) -> Dict[str, Any]:
        """将事件对象转换为字典"""
        return {
            'subject': event.subject,
            'start_time': event.start_time.isoformat(),
            'end_time': event.end_time.isoformat(),
            'location': event.location,
            'description': event.description
        }
    
    def _execute_caldav_sync(self, sync_data: Dict[str, Any]) -> Dict[str, Any]:
        """执行CalDAV同步"""
        # 使用连接池管理HTTP连接
        with self.connection_pool.get_connection('caldav') as conn:
            # 模拟HTTP请求
            headers = {'Content-Type': 'application/json'}
            
            # 使用重试机制处理网络请求
            response = self._make_http_request(
                conn,
                'POST',
                'https://caldav.example.com/sync',
                data=json.dumps(sync_data),
                headers=headers,
                timeout=self.config.get('caldav_timeout', 60)
            )
            
            return {
                'status': 'success',
                'response_code': response.get('status_code', 200),
                'message': '同步完成'
            }
    
    def _make_http_request(self, connection, method: str, url: str, **kwargs) -> Dict[str, Any]:
        """使用网络优化功能执行HTTP请求"""
        retry_handler = RetryHandler(
            max_attempts=self.config.get('max_retries', 3),
            backoff_factor=self.config.get('backoff_factor', 2.0)
        )
        
        return retry_handler.execute_with_retry(
            lambda: self._execute_http_request(connection, method, url, **kwargs)
        )
    
    def _execute_http_request(self, connection, method: str, url: str, **kwargs) -> Dict[str, Any]:
        """执行HTTP请求的内部实现"""
        # 模拟HTTP请求
        # 在实际实现中，这里会使用requests或aiohttp
        
        time.sleep(0.1)  # 模拟网络延迟
        
        return {
            'status_code': 200,
            'json': {'message': 'success'},
            'headers': {'Content-Type': 'application/json'}
        }
    
    def get_performance_metrics(self) -> Dict[str, Any]:
        """获取性能指标"""
        return self.performance_monitor.get_current_metrics()
    
    def generate_performance_report(self) -> Dict[str, Any]:
        """生成性能报告"""
        return self.performance_monitor.generate_performance_report()
    
    def cleanup(self):
        """清理资源"""
        try:
            self.stop_monitoring()
            self.connection_pool.cleanup()
            self.thread_pool.shutdown()
            self.db_optimizer.cleanup()
            self.logger.info("资源清理完成")
        except Exception as e:
            self.logger.error("资源清理时发生错误", error=str(e))


class OptimizedSystemIntegrator:
    """优化的系统集成器"""
    
    def __init__(self):
        # 初始化配置
        self.config_manager = get_config_manager()
        
        # 读取优化配置
        self.optimization_config = self.config_manager.get_section('optimization')
        
        # 初始化日志
        logging_config = self.config_manager.get_section('logging')
        configure_logging(logging_config)
        self.logger = get_logger('optimized_integrator')
        
        # 初始化优化的连接器
        self.outlook_connector = OptimizedOutlookConnector(self.optimization_config)
        
        # 启动监控
        self.outlook_connector.start_monitoring()
        
        self.logger.info("优化的系统集成器初始化完成")
    
    def demonstrate_full_optimized_sync(self):
        """演示完整的优化同步流程"""
        operation_name = "full_calendar_sync"
        
        self.logger.info("开始演示完整的优化日历同步流程")
        
        try:
            with self.outlook_connector.performance_monitor.measure_time(operation_name):
                # 步骤1: 从Outlook读取事件
                self.logger.info("步骤1: 从Outlook读取事件")
                start_date = datetime.now() - timedelta(days=7)
                end_date = datetime.now() + timedelta(days=30)
                
                events = self.outlook_connector.read_calendar_events(
                    start_date=start_date,
                    end_date=end_date
                )
                
                if not events:
                    self.logger.info("没有找到需要同步的事件")
                    return
                
                # 步骤2: 同步到数据库
                self.logger.info("步骤2: 同步事件到数据库")
                db_result = self.outlook_connector.sync_events_to_database(events)
                
                # 步骤3: 同步到CalDAV服务器
                self.logger.info("步骤3: 同步事件到CalDAV服务器")
                caldav_result = self.outlook_connector.sync_events_to_caldav(events)
                
                # 生成性能报告
                self.logger.info("步骤4: 生成性能报告")
                performance_report = self.outlook_connector.generate_performance_report()
                
                # 输出结果
                self._print_sync_results(len(events), db_result, caldav_result, performance_report)
                
                self.logger.info("完整的优化日历同步流程演示完成")
                
        except Exception as e:
            self.logger.error("同步流程失败",
                            error=str(e),
                            operation=operation_name,
                            exc_info=True)
            raise
    
    def _print_sync_results(self, 
                          event_count: int, 
                          db_result: Dict[str, Any], 
                          caldav_result: Dict[str, Any],
                          performance_report: Dict[str, Any]):
        """打印同步结果"""
        print("\n" + "="*60)
        print("优化日历同步结果报告")
        print("="*60)
        print(f"处理事件数量: {event_count}")
        print(f"数据库同步结果: {db_result}")
        print(f"CalDAV同步结果: {caldav_result}")
        print("\n性能指标:")
        print(f"- 内存使用: {performance_report.get('memory_usage', {}).get('current_mb', 'N/A')} MB")
        print(f"- CPU使用率: {performance_report.get('cpu_usage', {}).get('current_percent', 'N/A')}%")
        print(f"- 执行时间: {performance_report.get('execution_times', {}).get('total_seconds', 'N/A')} 秒")
        print("="*60)
    
    def demonstrate_concurrent_processing(self):
        """演示并发处理优化"""
        self.logger.info("开始演示并发处理优化")
        
        def process_single_event(event_index: int) -> Dict[str, Any]:
            """处理单个事件的模拟函数"""
            with self.outlook_connector.performance_monitor.measure_time(f'event_process_{event_index}'):
                # 模拟事件处理
                time.sleep(0.1)
                
                return {
                    'event_index': event_index,
                    'status': 'processed',
                    'timestamp': datetime.now().isoformat()
                }
        
        # 使用线程池并发处理多个事件
        event_count = 20
        event_indices = list(range(event_count))
        
        start_time = time.time()
        
        # 提交任务到线程池
        future_results = []
        for index in event_indices:
            future = self.outlook_connector.thread_pool.submit_task(
                process_single_event, 
                index
            )
            future_results.append(future)
        
        # 收集结果
        results = []
        for future in future_results:
            result = self.outlook_connector.thread_pool.get_result(future)
            results.append(result)
        
        end_time = time.time()
        processing_time = end_time - start_time
        
        self.logger.info("并发处理演示完成",
                        total_events=event_count,
                        processing_time_seconds=processing_time,
                        events_per_second=event_count / processing_time)
    
    def demonstrate_error_recovery(self):
        """演示错误恢复机制"""
        self.logger.info("开始演示错误恢复机制")
        
        def unreliable_operation(attempt: int) -> str:
            """模拟不可靠的操作"""
            if attempt < 3:
                raise ConnectionError(f"模拟网络错误，尝试次数: {attempt}")
            return f"操作成功，尝试次数: {attempt}"
        
        # 测试重试机制
        try:
            result = self.outlook_connector.error_recovery.with_retry(
                unreliable_operation,
                attempt=1,
                max_retries=5
            )
            
            self.logger.info("错误恢复测试成功", result=result)
            
        except Exception as e:
            self.logger.error("错误恢复测试失败", error=str(e))
        
        # 测试熔断器
        def trigger_circuit_breaker():
            """触发熔断器的测试函数"""
            for i in range(10):
                self.outlook_connector.error_recovery.circuit_breaker.record_failure()
            
        try:
            trigger_circuit_breaker()
            
            # 熔断器应该现在处于开启状态
            self.logger.info("熔断器状态检查",
                           is_closed=self.outlook_connector.error_recovery.circuit_breaker.is_closed())
            
        except Exception as e:
            self.logger.error("熔断器测试失败", error=str(e))
    
    def run_all_demonstrations(self):
        """运行所有演示"""
        demonstrations = [
            ("完整优化同步流程", self.demonstrate_full_optimized_sync),
            ("并发处理优化", self.demonstrate_concurrent_processing),
            ("错误恢复机制", self.demonstrate_error_recovery)
        ]
        
        for demo_name, demo_func in demonstrations:
            self.logger.info(f"开始演示: {demo_name}")
            try:
                demo_func()
                self.logger.info(f"演示完成: {demo_name}")
            except Exception as e:
                self.logger.error(f"演示失败: {demo_name}", error=str(e), exc_info=True)
            
            print("\n" + "-"*50 + "\n")
    
    def shutdown(self):
        """优雅关闭系统"""
        self.logger.info("开始关闭优化系统")
        
        # 停止监控
        self.outlook_connector.stop_monitoring()
        
        # 清理资源
        self.outlook_connector.cleanup()
        
        # 生成最终性能报告
        final_report = self.outlook_connector.generate_performance_report()
        
        self.logger.info("优化系统已关闭", final_report=final_report)


def main():
    """主函数 - 运行优化示例"""
    print("Outlook日历同步系统优化模块集成示例")
    print("="*50)
    
    # 创建优化的系统集成器
    integrator = OptimizedSystemIntegrator()
    
    try:
        # 运行所有演示
        integrator.run_all_demonstrations()
        
    except KeyboardInterrupt:
        print("\n接收到中断信号，正在优雅关闭...")
        
    except Exception as e:
        print(f"运行过程中发生错误: {e}")
        
    finally:
        # 优雅关闭
        integrator.shutdown()
    
    print("示例运行完成")


if __name__ == "__main__":
    main()