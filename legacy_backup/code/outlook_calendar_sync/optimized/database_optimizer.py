"""
数据库性能优化模块
提供SQLite查询优化、索引优化、连接池、事务管理等功能
"""

import os
import sys
import time
import sqlite3
import threading
import logging
import json
import pickle
import hashlib
from typing import Dict, List, Any, Optional, Callable, Union, Tuple, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from contextlib import contextmanager, closing
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import queue
import psutil

from .logger import get_logger
from .performance_monitor import profile_function


@dataclass
class QueryMetrics:
    """查询指标"""
    query: str
    execution_time: float
    rows_affected: int
    rows_returned: int
    timestamp: datetime
    cache_hit: bool = False
    connection_id: str = ""
    query_hash: str = ""


@dataclass
class DatabaseConfig:
    """数据库配置"""
    db_path: str
    connection_pool_size: int = 10
    max_connections: int = 50
    query_cache_size: int = 1000
    cache_ttl_seconds: int = 300
    enable_wal_mode: bool = True
    enable_foreign_keys: bool = True
    enable_synchronous: str = "NORMAL"  # OFF, NORMAL, FULL, EXTRA
    enable_journal_mode: bool = True
    timeout: float = 30.0
    enable_performance_monitoring: bool = True
    enable_query_optimization: bool = True
    batch_size: int = 1000
    connection_retry_attempts: int = 3


class QueryCache:
    """查询缓存"""
    
    def __init__(self, max_size: int = 1000, ttl_seconds: int = 300):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self.cache: Dict[str, Dict[str, Any]] = {}
        self.access_times: Dict[str, datetime] = {}
        self.lock = threading.RLock()
        self.logger = get_logger('query_cache')
    
    def _generate_key(self, query: str, params: tuple) -> str:
        """生成缓存键"""
        key_data = f"{query}:{json.dumps(params, sort_keys=True)}"
        return hashlib.md5(key_data.encode()).hexdigest()
    
    def get(self, query: str, params: tuple) -> Optional[Any]:
        """获取缓存项"""
        key = self._generate_key(query, params)
        
        with self.lock:
            if key in self.cache:
                cache_entry = self.cache[key]
                
                # 检查TTL
                if (datetime.now() - cache_entry['timestamp']).total_seconds() > self.ttl_seconds:
                    # 缓存过期
                    del self.cache[key]
                    del self.access_times[key]
                    self.logger.debug(f"缓存项已过期: {query[:50]}...")
                    return None
                
                # 更新访问时间
                self.access_times[key] = datetime.now()
                self.logger.debug(f"缓存命中: {query[:50]}...")
                return cache_entry['result']
        
        return None
    
    def set(self, query: str, params: tuple, result: Any) -> None:
        """设置缓存项"""
        key = self._generate_key(query, params)
        
        with self.lock:
            # 检查缓存大小限制
            if len(self.cache) >= self.max_size:
                self._evict_oldest()
            
            cache_entry = {
                'result': result,
                'timestamp': datetime.now(),
                'query': query,
                'params': params
            }
            
            self.cache[key] = cache_entry
            self.access_times[key] = datetime.now()
            
            self.logger.debug(f"缓存项已设置: {query[:50]}...")
    
    def _evict_oldest(self) -> None:
        """清理最久未访问的缓存项"""
        if not self.access_times:
            return
        
        # 找出最久未访问的键
        oldest_key = min(self.access_times.keys(), key=lambda k: self.access_times[k])
        
        # 删除该键
        del self.cache[oldest_key]
        del self.access_times[oldest_key]
        
        self.logger.debug(f"已清理最久未访问的缓存项")
    
    def clear(self) -> None:
        """清空缓存"""
        with self.lock:
            self.cache.clear()
            self.access_times.clear()
        
        self.logger.info("查询缓存已清空")
    
    def get_stats(self) -> Dict[str, Any]:
        """获取缓存统计"""
        with self.lock:
            total_entries = len(self.cache)
            if total_entries == 0:
                return {
                    'total_entries': 0,
                    'hit_rate': 0.0,
                    'cache_size': 0,
                    'max_size': self.max_size,
                    'ttl_seconds': self.ttl_seconds
                }
            
            # 计算访问频率（简化计算）
            now = datetime.now()
            recent_accesses = sum(
                1 for access_time in self.access_times.values()
                if (now - access_time).total_seconds() < 300  # 最近5分钟
            )
            
            return {
                'total_entries': total_entries,
                'cache_size': sys.getsizeof(self.cache),
                'max_size': self.max_size,
                'utilization': total_entries / self.max_size,
                'ttl_seconds': self.ttl_seconds,
                'recent_accesses': recent_accesses
            }


class DatabaseOptimizer:
    """数据库优化器"""
    
    def __init__(self, config: DatabaseConfig):
        self.config = config
        self.logger = get_logger('database_optimizer')
        
        # 确保数据库目录存在
        os.makedirs(os.path.dirname(config.db_path), exist_ok=True)
        
        # 初始化组件
        self.query_cache = QueryCache(
            max_size=config.query_cache_size,
            ttl_seconds=config.cache_ttl_seconds
        )
        
        # 连接池
        self._connection_pool: queue.Queue = queue.Queue(maxsize=config.connection_pool_size)
        self._active_connections: Dict[str, sqlite3.Connection] = {}
        self._connection_lock = threading.Lock()
        self._connection_counter = 0
        
        # 性能监控
        self._query_metrics: List[QueryMetrics] = []
        self._metrics_lock = threading.Lock()
        self._slow_query_threshold = 1.0  # 秒
        
        # 初始化数据库
        self._initialize_database()
        
        # 初始化连接池
        self._initialize_connection_pool()
        
        self.logger.info(f"数据库优化器初始化完成: {config.db_path}")
    
    def _initialize_database(self):
        """初始化数据库设置"""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # 启用WAL模式（提高并发性能）
                if self.config.enable_wal_mode:
                    cursor.execute("PRAGMA journal_mode=WAL")
                    self.logger.debug("已启用WAL模式")
                
                # 启用外键约束
                if self.config.enable_foreign_keys:
                    cursor.execute("PRAGMA foreign_keys=ON")
                    self.logger.debug("已启用外键约束")
                
                # 设置同步模式
                if self.config.enable_synchronous:
                    cursor.execute(f"PRAGMA synchronous={self.config.enable_synchronous}")
                    self.logger.debug(f"已设置同步模式: {self.config.enable_synchronous}")
                
                # 设置超时
                cursor.execute(f"PRAGMA busy_timeout={int(self.config.timeout * 1000)}")
                
                # 设置缓存大小（32MB）
                cursor.execute("PRAGMA cache_size=32768")
                
                # 设置临时存储使用内存
                cursor.execute("PRAGMA temp_store=MEMORY")
                
                conn.commit()
                
        except Exception as e:
            self.logger.error(f"数据库初始化失败: {e}")
            raise
    
    def _initialize_connection_pool(self):
        """初始化连接池"""
        for i in range(self.config.connection_pool_size):
            try:
                conn = self._create_connection()
                self._connection_pool.put(conn)
            except Exception as e:
                self.logger.error(f"连接池初始化失败: {e}")
        
        self.logger.info(f"连接池初始化完成，大小: {self.config.connection_pool_size}")
    
    def _create_connection(self) -> sqlite3.Connection:
        """创建新的数据库连接"""
        conn = sqlite3.connect(
            self.config.db_path,
            timeout=self.config.timeout,
            check_same_thread=False
        )
        
        # 配置连接
        conn.execute("PRAGMA foreign_keys=ON")
        if self.config.enable_wal_mode:
            conn.execute("PRAGMA journal_mode=WAL")
        
        # 设置行工厂
        conn.row_factory = sqlite3.Row
        
        return conn
    
    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        """获取数据库连接"""
        conn = None
        try:
            # 尝试从连接池获取连接
            try:
                conn = self._connection_pool.get(timeout=5.0)
            except queue.Empty:
                # 连接池为空，创建新连接
                conn = self._create_connection()
                self.logger.debug("连接池为空，创建新连接")
            
            yield conn
            
        finally:
            if conn:
                try:
                    # 检查连接是否仍然有效
                    conn.execute("SELECT 1")
                    self._connection_pool.put(conn, timeout=1.0)
                except Exception:
                    # 连接无效，关闭并替换
                    try:
                        conn.close()
                    except:
                        pass
                    
                    # 创建新连接替换
                    try:
                        new_conn = self._create_connection()
                        self._connection_pool.put(new_conn, timeout=1.0)
                    except Exception as e:
                        self.logger.error(f"替换无效连接失败: {e}")
    
    @profile_function
    def execute_query(self, query: str, params: tuple = (), 
                     use_cache: bool = True, 
                     fetch_all: bool = True) -> List[sqlite3.Row]:
        """执行查询（带缓存和性能监控）"""
        start_time = time.perf_counter()
        
        # 检查缓存
        if use_cache:
            cached_result = self.query_cache.get(query, params)
            if cached_result is not None:
                execution_time = time.perf_counter() - start_time
                self._record_query_metrics(
                    query, execution_time, 0, len(cached_result), cache_hit=True
                )
                return cached_result
        
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # 执行查询
                cursor.execute(query, params)
                
                # 获取结果
                if fetch_all:
                    result = cursor.fetchall()
                else:
                    result = cursor.fetchone()
                    if result:
                        result = [result]
                
                execution_time = time.perf_counter() - start_time
                rows_affected = cursor.rowcount if cursor.rowcount > 0 else 0
                
                # 记录指标
                self._record_query_metrics(
                    query, execution_time, rows_affected, len(result), cache_hit=False
                )
                
                # 设置缓存
                if use_cache and result and self.config.query_cache_size > 0:
                    self.query_cache.set(query, params, result)
                
                return result
                
        except Exception as e:
            execution_time = time.perf_counter() - start_time
            self.logger.error(
                f"查询执行失败: {query[:50]}...",
                query=query[:100],
                params=params,
                execution_time=execution_time,
                error=str(e)
            )
            raise
    
    def execute_transaction(self, queries: List[Tuple[str, tuple]]) -> bool:
        """执行事务"""
        start_time = time.perf_counter()
        
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # 开始事务
                cursor.execute("BEGIN TRANSACTION")
                
                try:
                    total_rows_affected = 0
                    
                    for query, params in queries:
                        cursor.execute(query, params)
                        total_rows_affected += cursor.rowcount
                    
                    # 提交事务
                    conn.commit()
                    
                    execution_time = time.perf_counter() - start_time
                    self.logger.debug(
                        f"事务执行成功",
                        execution_time=execution_time,
                        total_rows_affected=total_rows_affected,
                        queries_count=len(queries)
                    )
                    
                    return True
                    
                except Exception:
                    # 回滚事务
                    conn.rollback()
                    self.logger.warning("事务已回滚")
                    raise
                    
        except Exception as e:
            execution_time = time.perf_counter() - start_time
            self.logger.error(
                f"事务执行失败",
                execution_time=execution_time,
                error=str(e)
            )
            return False
    
    @profile_function
    def batch_execute(self, query: str, params_list: List[tuple], 
                     batch_size: Optional[int] = None) -> int:
        """批量执行"""
        if not params_list:
            return 0
        
        batch_size = batch_size or self.config.batch_size
        total_affected = 0
        
        # 分批处理
        for i in range(0, len(params_list), batch_size):
            batch = params_list[i:i + batch_size]
            
            try:
                with self._get_connection() as conn:
                    cursor = conn.cursor()
                    cursor.executemany(query, batch)
                    total_affected += cursor.rowcount
                    conn.commit()
                    
            except Exception as e:
                self.logger.error(
                    f"批量执行失败，批次 {i//batch_size + 1}",
                    batch_size=len(batch),
                    error=str(e)
                )
                raise
        
        return total_affected
    
    def create_index(self, table_name: str, columns: List[str], 
                    unique: bool = False) -> bool:
        """创建索引"""
        try:
            index_name = f"idx_{table_name}_{'_'.join(columns)}"
            columns_str = ', '.join(columns)
            
            if unique:
                sql = f"CREATE UNIQUE INDEX IF NOT EXISTS {index_name} ON {table_name} ({columns_str})"
            else:
                sql = f"CREATE INDEX IF NOT EXISTS {index_name} ON {table_name} ({columns_str})"
            
            self.execute_query(sql)
            
            self.logger.info(f"索引创建成功: {index_name}")
            return True
            
        except Exception as e:
            self.logger.error(f"索引创建失败: {e}")
            return False
    
    def optimize_queries(self) -> Dict[str, Any]:
        """查询优化建议"""
        slow_queries = []
        query_stats = defaultdict(list)
        
        with self._metrics_lock:
            for metric in self._query_metrics:
                if metric.execution_time > self._slow_query_threshold:
                    slow_queries.append({
                        'query': metric.query[:100],
                        'execution_time': metric.execution_time,
                        'timestamp': metric.timestamp.isoformat()
                    })
                
                query_stats[metric.query_hash].append(metric)
        
        recommendations = []
        
        # 分析慢查询
        for slow_query in slow_queries:
            recommendations.append({
                'type': 'slow_query',
                'query': slow_query['query'],
                'execution_time': slow_query['execution_time'],
                'recommendation': '考虑添加索引或重写查询'
            })
        
        # 分析频繁查询
        for query_hash, metrics in query_stats.items():
            if len(metrics) > 10:  # 频繁执行的查询
                avg_time = sum(m.execution_time for m in metrics) / len(metrics)
                recommendations.append({
                    'type': 'frequent_query',
                    'query': metrics[0].query[:100],
                    'execution_count': len(metrics),
                    'avg_execution_time': avg_time,
                    'recommendation': '考虑添加缓存或索引优化'
                })
        
        return {
            'timestamp': datetime.now().isoformat(),
            'slow_queries_count': len(slow_queries),
            'recommendations': recommendations
        }
    
    def _record_query_metrics(self, query: str, execution_time: float, 
                             rows_affected: int, rows_returned: int, cache_hit: bool):
        """记录查询指标"""
        if not self.config.enable_performance_monitoring:
            return
        
        query_hash = hashlib.md5(query.encode()).hexdigest()
        
        metric = QueryMetrics(
            query=query,
            execution_time=execution_time,
            rows_affected=rows_affected,
            rows_returned=rows_returned,
            timestamp=datetime.now(),
            cache_hit=cache_hit,
            query_hash=query_hash
        )
        
        with self._metrics_lock:
            self._query_metrics.append(metric)
            
            # 保持最近1000条记录
            if len(self._query_metrics) > 1000:
                self._query_metrics = self._query_metrics[-1000:]
        
        # 记录慢查询
        if execution_time > self._slow_query_threshold:
            self.logger.warning(
                f"慢查询检测到",
                query=query[:100],
                execution_time=execution_time,
                threshold=self._slow_query_threshold
            )
    
    def get_performance_stats(self) -> Dict[str, Any]:
        """获取性能统计"""
        with self._metrics_lock:
            if not self._query_metrics:
                return {
                    'total_queries': 0,
                    'cache_hit_rate': 0.0,
                    'avg_execution_time': 0.0,
                    'slow_queries': 0
                }
            
            total_queries = len(self._query_metrics)
            cache_hits = sum(1 for m in self._query_metrics if m.cache_hit)
            execution_times = [m.execution_time for m in self._query_metrics]
            slow_queries = [m for m in self._query_metrics if m.execution_time > self._slow_query_threshold]
            
            return {
                'total_queries': total_queries,
                'cache_hit_rate': cache_hits / total_queries if total_queries > 0 else 0,
                'avg_execution_time': sum(execution_times) / len(execution_times),
                'max_execution_time': max(execution_times),
                'slow_queries': len(slow_queries),
                'slow_query_threshold': self._slow_query_threshold,
                'cache_stats': self.query_cache.get_stats()
            }
    
    def get_database_info(self) -> Dict[str, Any]:
        """获取数据库信息"""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # 数据库文件信息
                file_size = os.path.getsize(self.config.db_path) if os.path.exists(self.config.db_path) else 0
                
                # 表信息
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
                tables = [row[0] for row in cursor.fetchall()]
                
                table_info = {}
                for table in tables:
                    cursor.execute(f"SELECT COUNT(*) FROM {table}")
                    count = cursor.fetchone()[0]
                    table_info[table] = count
                
                # 索引信息
                cursor.execute("SELECT name, tbl_name, sql FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")
                indexes = [{'name': row[0], 'table': row[1], 'sql': row[2]} for row in cursor.fetchall()]
                
                return {
                    'database_path': self.config.db_path,
                    'file_size_mb': file_size / 1024 / 1024,
                    'tables': table_info,
                    'indexes': indexes,
                    'configuration': {
                        'wal_mode': self.config.enable_wal_mode,
                        'foreign_keys': self.config.enable_foreign_keys,
                        'synchronous': self.config.enable_synchronous,
                        'connection_pool_size': self.config.connection_pool_size,
                        'query_cache_size': self.config.query_cache_size
                    }
                }
                
        except Exception as e:
            self.logger.error(f"获取数据库信息失败: {e}")
            return {}
    
    def cleanup(self):
        """清理资源"""
        # 清空连接池
        while not self._connection_pool.empty():
            try:
                conn = self._connection_pool.get_nowait()
                conn.close()
            except queue.Empty:
                break
            except Exception as e:
                self.logger.error(f"关闭连接失败: {e}")
        
        # 关闭活跃连接
        with self._connection_lock:
            for conn in self._active_connections.values():
                try:
                    conn.close()
                except Exception as e:
                    self.logger.error(f"关闭活跃连接失败: {e}")
            self._active_connections.clear()
        
        # 清空查询缓存
        self.query_cache.clear()
        
        self.logger.info("数据库优化器资源已清理")


class DatabaseManager:
    """数据库管理器（高级接口）"""
    
    def __init__(self, config: DatabaseConfig):
        self.config = config
        self.optimizer = DatabaseOptimizer(config)
        self.logger = get_logger('database_manager')
    
    @contextmanager
    def transaction(self):
        """事务上下文管理器"""
        conn = None
        try:
            with self.optimizer._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("BEGIN TRANSACTION")
                yield cursor
                conn.commit()
        except Exception:
            if conn:
                conn.rollback()
            raise
    
    def insert_many(self, table_name: str, data: List[Dict[str, Any]], 
                   batch_size: Optional[int] = None) -> int:
        """批量插入数据"""
        if not data:
            return 0
        
        # 获取列名
        columns = list(data[0].keys())
        placeholders = ', '.join(['?' for _ in columns])
        columns_str = ', '.join(columns)
        
        # 构建查询
        query = f"INSERT INTO {table_name} ({columns_str}) VALUES ({placeholders})"
        
        # 准备参数
        params_list = [tuple(item[col] for col in columns) for item in data]
        
        return self.optimizer.batch_execute(query, params_list, batch_size)
    
    def select_paginated(self, query: str, params: tuple, 
                        page: int = 1, page_size: int = 100) -> Tuple[List[sqlite3.Row], int]:
        """分页查询"""
        # 获取总记录数
        count_query = f"SELECT COUNT(*) FROM ({query})"
        count_result = self.optimizer.execute_query(count_query, params, fetch_all=False)
        total_count = count_result[0][0] if count_result else 0
        
        # 分页查询
        offset = (page - 1) * page_size
        paginated_query = f"{query} LIMIT {page_size} OFFSET {offset}"
        
        results = self.optimizer.execute_query(paginated_query, params)
        
        return results, total_count
    
    def upsert(self, table_name: str, data: Dict[str, Any], 
              conflict_columns: List[str]) -> bool:
        """插入或更新（UPSERT）"""
        columns = list(data.keys())
        placeholders = ', '.join(['?' for _ in columns])
        columns_str = ', '.join(columns)
        values = list(data.values())
        
        # 构建冲突处理
        conflict_str = ', '.join(conflict_columns)
        update_str = ', '.join([f"{col}=excluded.{col}" for col in columns if col not in conflict_columns])
        
        query = f"""
        INSERT INTO {table_name} ({columns_str}) 
        VALUES ({placeholders})
        ON CONFLICT ({conflict_str}) 
        DO UPDATE SET {update_str}
        """
        
        try:
            self.optimizer.execute_query(query, tuple(values))
            return True
        except Exception as e:
            self.logger.error(f"UPSERT操作失败: {e}")
            return False
    
    def close(self):
        """关闭数据库管理器"""
        self.optimizer.cleanup()
        self.logger.info("数据库管理器已关闭")


# 全局实例
_database_manager: Optional[DatabaseManager] = None
_db_lock = threading.Lock()


def get_database_manager(config: DatabaseConfig) -> DatabaseManager:
    """获取数据库管理器实例"""
    global _database_manager
    
    with _db_lock:
        if _database_manager is None:
            _database_manager = DatabaseManager(config)
        return _database_manager


if __name__ == "__main__":
    import tempfile
    import shutil
    
    # 创建临时数据库
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "test_optimized.db")
    
    try:
        # 创建配置
        config = DatabaseConfig(
            db_path=db_path,
            connection_pool_size=5,
            query_cache_size=100,
            cache_ttl_seconds=60,
            enable_wal_mode=True,
            batch_size=50
        )
        
        # 获取管理器
        db_manager = get_database_manager(config)
        
        # 测试表创建和索引
        print("1. 测试表创建和索引...")
        
        # 创建测试表
        create_table_sql = """
        CREATE TABLE IF NOT EXISTS test_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            start_time TEXT,
            end_time TEXT,
            user_id TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
        
        db_manager.optimizer.execute_query(create_table_sql)
        
        # 创建索引
        db_manager.optimizer.create_index("test_events", ["user_id"])
        db_manager.optimizer.create_index("test_events", ["start_time", "end_time"])
        
        # 测试数据插入
        print("2. 测试数据插入...")
        
        test_data = []
        for i in range(1000):
            test_data.append({
                'title': f'Event {i}',
                'start_time': f'2024-01-{(i % 30) + 1:02d} 10:00:00',
                'end_time': f'2024-01-{(i % 30) + 1:02d} 11:00:00',
                'user_id': f'user_{i % 10}'
            })
        
        # 批量插入
        start_time = time.time()
        inserted_count = db_manager.insert_many("test_events", test_data)
        insert_time = time.time() - start_time
        
        print(f"插入 {inserted_count} 条记录，耗时: {insert_time:.2f}秒")
        
        # 测试查询（带缓存）
        print("3. 测试查询性能...")
        
        # 第一次查询（缓存未命中）
        start_time = time.time()
        result1 = db_manager.optimizer.execute_query(
            "SELECT * FROM test_events WHERE user_id = ?", ("user_1",)
        )
        query_time1 = time.time() - start_time
        
        # 第二次查询（缓存命中）
        start_time = time.time()
        result2 = db_manager.optimizer.execute_query(
            "SELECT * FROM test_events WHERE user_id = ?", ("user_1",)
        )
        query_time2 = time.time() - start_time
        
        print(f"首次查询: {len(result1)} 条记录，耗时: {query_time1:.3f}秒")
        print(f"缓存查询: {len(result2)} 条记录，耗时: {query_time2:.3f}秒")
        print(f"缓存加速: {query_time1 / query_time2:.1f}倍")
        
        # 测试分页查询
        print("4. 测试分页查询...")
        
        page_results, total = db_manager.select_paginated(
            "SELECT * FROM test_events ORDER BY id", 
            (), 
            page=1, 
            page_size=10
        )
        
        print(f"分页查询: 第1页，共{total}条记录，返回{len(page_results)}条")
        
        # 测试性能统计
        print("5. 性能统计...")
        
        perf_stats = db_manager.optimizer.get_performance_stats()
        print(f"性能统计: {json.dumps(perf_stats, indent=2, default=str)}")
        
        # 测试查询优化建议
        print("6. 查询优化建议...")
        
        optimization = db_manager.optimizer.optimize_queries()
        print(f"优化建议: {json.dumps(optimization, indent=2, default=str)}")
        
        # 测试数据库信息
        print("7. 数据库信息...")
        
        db_info = db_manager.optimizer.get_database_info()
        print(f"数据库信息: {json.dumps(db_info, indent=2, default=str)}")
        
        # 关闭管理器
        db_manager.close()
        
        print("\n数据库优化测试完成")
        
    finally:
        # 清理临时目录
        shutil.rmtree(temp_dir, ignore_errors=True)