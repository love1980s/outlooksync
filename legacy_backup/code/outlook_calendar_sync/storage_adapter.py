"""
数据存储适配器模块
提供统一的接口来存储和检索Outlook日历数据
"""

import os
import json
import sqlite3
import threading
from typing import Dict, List, Optional, Any, Union
from pathlib import Path
from datetime import datetime, timedelta
import uuid
import hashlib
import logging


class StorageAdapter:
    """数据存储适配器基类"""
    
    def __init__(self):
        """初始化存储适配器"""
        self.logger = self._setup_logger()
    
    def _setup_logger(self) -> logging.Logger:
        """设置日志记录器"""
        logger = logging.getLogger('StorageAdapter')
        logger.setLevel(logging.INFO)
        
        if not logger.handlers:
            handler = logging.StreamHandler()
            formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
            )
            handler.setFormatter(formatter)
            logger.addHandler(handler)
        
        return logger
    
    def store_event(self, username: str, event_data: Dict[str, Any]) -> bool:
        """存储事件数据"""
        raise NotImplementedError
    
    def get_events(self, username: str, start_date: str = None, end_date: str = None) -> List[Dict[str, Any]]:
        """获取用户事件列表"""
        raise NotImplementedError
    
    def update_event(self, username: str, event_id: str, event_data: Dict[str, Any]) -> bool:
        """更新事件数据"""
        raise NotImplementedError
    
    def delete_event(self, username: str, event_id: str) -> bool:
        """删除事件数据"""
        raise NotImplementedError
    
    def get_sync_users(self) -> List[str]:
        """获取需要同步的用户列表"""
        raise NotImplementedError
    
    def get_user_config(self, username: str) -> Dict[str, Any]:
        """获取用户配置"""
        raise NotImplementedError
    
    def update_user_config(self, username: str, config: Dict[str, Any]) -> bool:
        """更新用户配置"""
        raise NotImplementedError


class SQLiteAdapter(StorageAdapter):
    """SQLite数据库存储适配器"""
    
    def __init__(self, db_path: str = None):
        """
        初始化SQLite适配器
        
        Args:
            db_path: 数据库文件路径
        """
        super().__init__()
        
        if db_path:
            self.db_path = Path(db_path)
        else:
            # 默认使用项目目录下的数据库
            self.db_path = Path(__file__).parent / "data" / "outlook_calendar.db"
        
        # 确保数据库目录存在
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 线程锁
        self.lock = threading.RLock()
        
        # 初始化数据库
        self._init_database()
    
    def _init_database(self):
        """初始化数据库表结构"""
        with sqlite3.connect(str(self.db_path)) as conn:
            cursor = conn.cursor()
            
            # 创建用户表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    email TEXT,
                    sync_enabled BOOLEAN DEFAULT FALSE,
                    last_sync_time TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # 创建事件表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT,
                    start_time TEXT,
                    end_time TEXT,
                    location TEXT,
                    attendees TEXT,  -- JSON格式存储
                    recurrence_rule TEXT,
                    all_day BOOLEAN DEFAULT FALSE,
                    reminder_minutes INTEGER DEFAULT 0,
                    organizer TEXT,
                    status TEXT DEFAULT 'confirmed',
                    version INTEGER DEFAULT 1,
                    last_modified TEXT DEFAULT CURRENT_TIMESTAMP,
                    sync_hash TEXT,
                    FOREIGN KEY (username) REFERENCES users (username) ON DELETE CASCADE
                )
            """)
            
            # 创建索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_username ON events (username)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_time ON events (start_time, end_time)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_events_modified ON events (last_modified)")
            
            # 创建用户配置表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS user_configs (
                    username TEXT PRIMARY KEY,
                    config_json TEXT NOT NULL,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (username) REFERENCES users (username) ON DELETE CASCADE
                )
            """)
            
            # 创建同步日志表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sync_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL,
                    operation TEXT NOT NULL,
                    event_id TEXT,
                    status TEXT NOT NULL,
                    message TEXT,
                    duration_ms INTEGER DEFAULT 0,
                    timestamp TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (username) REFERENCES users (username) ON DELETE CASCADE
                )
            """)
            
            # 创建同步统计表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sync_stats (
                    username TEXT PRIMARY KEY,
                    total_syncs INTEGER DEFAULT 0,
                    successful_syncs INTEGER DEFAULT 0,
                    failed_syncs INTEGER DEFAULT 0,
                    events_processed INTEGER DEFAULT 0,
                    last_sync_stats TEXT,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (username) REFERENCES users (username) ON DELETE CASCADE
                )
            """)
            
            conn.commit()
    
    def store_event(self, username: str, event_data: Dict[str, Any]) -> bool:
        """存储事件数据"""
        try:
            with self.lock:
                # 计算事件哈希
                event_hash = self._calculate_event_hash(event_data)
                
                # 设置默认值
                event_id = event_data.get('id') or str(uuid.uuid4())
                title = event_data.get('title', '')
                start_time = event_data.get('start_time', '')
                end_time = event_data.get('end_time', '')
                
                # 准备数据
                db_data = {
                    'id': event_id,
                    'username': username,
                    'title': title,
                    'description': event_data.get('description', ''),
                    'start_time': start_time,
                    'end_time': end_time,
                    'location': event_data.get('location', ''),
                    'attendees': json.dumps(event_data.get('attendees', [])),
                    'recurrence_rule': event_data.get('recurrence_rule', ''),
                    'all_day': bool(event_data.get('all_day', False)),
                    'reminder_minutes': int(event_data.get('reminder_minutes', 0)),
                    'organizer': event_data.get('organizer', ''),
                    'status': event_data.get('status', 'confirmed'),
                    'sync_hash': event_hash
                }
                
                with sqlite3.connect(str(self.db_path)) as conn:
                    cursor = conn.cursor()
                    
                    # 检查事件是否存在
                    cursor.execute(
                        "SELECT version, last_modified FROM events WHERE id = ? AND username = ?",
                        (event_id, username)
                    )
                    existing = cursor.fetchone()
                    
                    if existing:
                        # 更新现有事件
                        new_version = existing[0] + 1
                        db_data['version'] = new_version
                        
                        cursor.execute("""
                            UPDATE events SET
                                title = ?, description = ?, start_time = ?, end_time = ?,
                                location = ?, attendees = ?, recurrence_rule = ?,
                                all_day = ?, reminder_minutes = ?, organizer = ?,
                                status = ?, version = ?, last_modified = CURRENT_TIMESTAMP,
                                sync_hash = ?
                            WHERE id = ? AND username = ?
                        """, (
                            db_data['title'], db_data['description'], db_data['start_time'],
                            db_data['end_time'], db_data['location'], db_data['attendees'],
                            db_data['recurrence_rule'], db_data['all_day'],
                            db_data['reminder_minutes'], db_data['organizer'],
                            db_data['status'], db_data['version'], db_data['sync_hash'],
                            event_id, username
                        ))
                    else:
                        # 创建新事件
                        cursor.execute("""
                            INSERT INTO events (
                                id, username, title, description, start_time, end_time,
                                location, attendees, recurrence_rule, all_day,
                                reminder_minutes, organizer, status, sync_hash
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            db_data['id'], db_data['username'], db_data['title'],
                            db_data['description'], db_data['start_time'], db_data['end_time'],
                            db_data['location'], db_data['attendees'],
                            db_data['recurrence_rule'], db_data['all_day'],
                            db_data['reminder_minutes'], db_data['organizer'],
                            db_data['status'], db_data['sync_hash']
                        ))
                    
                    conn.commit()
                    return True
                    
        except Exception as e:
            self.logger.error(f"存储事件失败: {e}")
            return False
    
    def get_events(self, username: str, start_date: str = None, end_date: str = None) -> List[Dict[str, Any]]:
        """获取用户事件列表"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                
                # 构建查询条件
                conditions = ["username = ?"]
                params = [username]
                
                if start_date:
                    conditions.append("start_time >= ?")
                    params.append(start_date)
                
                if end_date:
                    conditions.append("start_time <= ?")
                    params.append(end_date)
                
                where_clause = " AND ".join(conditions)
                
                cursor.execute(f"""
                    SELECT * FROM events
                    WHERE {where_clause}
                    ORDER BY start_time ASC, title ASC
                """, params)
                
                events = []
                for row in cursor.fetchall():
                    event = dict(row)
                    
                    # 解析attendees JSON
                    if event['attendees']:
                        try:
                            event['attendees'] = json.loads(event['attendees'])
                        except:
                            event['attendees'] = []
                    else:
                        event['attendees'] = []
                    
                    # 转换布尔值
                    event['all_day'] = bool(event['all_day'])
                    
                    events.append(event)
                
                return events
                
        except Exception as e:
            self.logger.error(f"获取事件失败: {e}")
            return []
    
    def update_event(self, username: str, event_id: str, event_data: Dict[str, Any]) -> bool:
        """更新事件数据"""
        event_data['id'] = event_id
        return self.store_event(username, event_data)
    
    def delete_event(self, username: str, event_id: str) -> bool:
        """删除事件数据"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "DELETE FROM events WHERE id = ? AND username = ?",
                    (event_id, username)
                )
                conn.commit()
                return cursor.rowcount > 0
                
        except Exception as e:
            self.logger.error(f"删除事件失败: {e}")
            return False
    
    def get_sync_users(self) -> List[str]:
        """获取需要同步的用户列表"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT username FROM users
                    WHERE sync_enabled = TRUE
                    ORDER BY last_sync_time ASC
                """)
                
                return [row[0] for row in cursor.fetchall()]
                
        except Exception as e:
            self.logger.error(f"获取同步用户失败: {e}")
            return []
    
    def add_user(self, username: str, email: str = None, sync_enabled: bool = False) -> bool:
        """添加用户"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR IGNORE INTO users (username, email, sync_enabled)
                    VALUES (?, ?, ?)
                """, (username, email, sync_enabled))
                conn.commit()
                return True
                
        except Exception as e:
            self.logger.error(f"添加用户失败: {e}")
            return False
    
    def get_user_config(self, username: str) -> Dict[str, Any]:
        """获取用户配置"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT config_json FROM user_configs
                    WHERE username = ?
                """, (username,))
                
                row = cursor.fetchone()
                if row:
                    return json.loads(row[0])
                else:
                    # 返回默认配置
                    return {
                        'calendar_name': 'Outlook Calendar',
                        'sync_interval': 300,
                        'auto_sync': False,
                        'conflict_resolution': 'server_wins',
                        'notification_enabled': True
                    }
                
        except Exception as e:
            self.logger.error(f"获取用户配置失败: {e}")
            return {}
    
    def update_user_config(self, username: str, config: Dict[str, Any]) -> bool:
        """更新用户配置"""
        try:
            config_json = json.dumps(config, ensure_ascii=False)
            
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT OR REPLACE INTO user_configs (username, config_json, updated_at)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                """, (username, config_json))
                conn.commit()
                return True
                
        except Exception as e:
            self.logger.error(f"更新用户配置失败: {e}")
            return False
    
    def update_user_sync_time(self, username: str) -> bool:
        """更新用户最后同步时间"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE users
                    SET last_sync_time = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
                    WHERE username = ?
                """, (username,))
                conn.commit()
                return True
                
        except Exception as e:
            self.logger.error(f"更新用户同步时间失败: {e}")
            return False
    
    def log_sync_operation(self, username: str, operation: str, status: str, 
                          message: str = '', event_id: str = None, duration_ms: int = 0) -> bool:
        """记录同步操作日志"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO sync_logs (username, operation, event_id, status, message, duration_ms)
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (username, operation, event_id, status, message, duration_ms))
                conn.commit()
                return True
                
        except Exception as e:
            self.logger.error(f"记录同步日志失败: {e}")
            return False
    
    def get_user_stats(self, username: str) -> Dict[str, Any]:
        """获取用户同步统计"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                
                # 获取统计信息
                cursor.execute("""
                    SELECT * FROM sync_stats
                    WHERE username = ?
                """, (username,))
                
                stats_row = cursor.fetchone()
                if stats_row:
                    return {
                        'total_syncs': stats_row[1],
                        'successful_syncs': stats_row[2],
                        'failed_syncs': stats_row[3],
                        'events_processed': stats_row[4],
                        'last_sync_stats': json.loads(stats_row[5]) if stats_row[5] else {}
                    }
                else:
                    return {
                        'total_syncs': 0,
                        'successful_syncs': 0,
                        'failed_syncs': 0,
                        'events_processed': 0,
                        'last_sync_stats': {}
                    }
                
        except Exception as e:
            self.logger.error(f"获取用户统计失败: {e}")
            return {}
    
    def update_user_stats(self, username: str, stats: Dict[str, Any]) -> bool:
        """更新用户统计信息"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                
                last_sync_stats = json.dumps(stats.get('last_sync_stats', {}))
                
                cursor.execute("""
                    INSERT OR REPLACE INTO sync_stats (
                        username, total_syncs, successful_syncs, failed_syncs,
                        events_processed, last_sync_stats, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """, (
                    username,
                    stats.get('total_syncs', 0),
                    stats.get('successful_syncs', 0),
                    stats.get('failed_syncs', 0),
                    stats.get('events_processed', 0),
                    last_sync_stats
                ))
                
                conn.commit()
                return True
                
        except Exception as e:
            self.logger.error(f"更新用户统计失败: {e}")
            return False
    
    def get_db_info(self) -> Dict[str, Any]:
        """获取数据库信息"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                
                # 获取表统计
                tables_info = {}
                table_names = ['users', 'events', 'user_configs', 'sync_logs', 'sync_stats']
                
                for table_name in table_names:
                    cursor.execute(f"SELECT COUNT(*) FROM {table_name}")
                    count = cursor.fetchone()[0]
                    tables_info[table_name] = count
                
                return {
                    'database_path': str(self.db_path),
                    'database_size': os.path.getsize(self.db_path),
                    'tables': tables_info,
                    'last_updated': datetime.now().isoformat()
                }
                
        except Exception as e:
            self.logger.error(f"获取数据库信息失败: {e}")
            return {}
    
    def _calculate_event_hash(self, event_data: Dict[str, Any]) -> str:
        """计算事件数据哈希值"""
        # 选择用于比较的关键字段
        hash_fields = [
            'title', 'description', 'start_time', 'end_time',
            'location', 'attendees', 'recurrence_rule', 'all_day'
        ]
        
        hash_data = {}
        for field in hash_fields:
            hash_data[field] = event_data.get(field, '')
        
        # 生成JSON字符串并计算MD5
        hash_string = json.dumps(hash_data, sort_keys=True, ensure_ascii=False)
        return hashlib.md5(hash_string.encode('utf-8')).hexdigest()
    
    def cleanup_old_logs(self, days: int = 30) -> int:
        """清理旧的日志记录"""
        try:
            cutoff_date = datetime.now() - timedelta(days=days)
            cutoff_str = cutoff_date.isoformat()
            
            with sqlite3.connect(str(self.db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    DELETE FROM sync_logs
                    WHERE timestamp < ?
                """, (cutoff_str,))
                
                deleted_count = cursor.rowcount
                conn.commit()
                
                self.logger.info(f"清理了 {deleted_count} 条旧日志记录")
                return deleted_count
                
        except Exception as e:
            self.logger.error(f"清理日志失败: {e}")
            return 0
    
    def export_user_data(self, username: str) -> str:
        """导出用户数据为JSON"""
        try:
            with sqlite3.connect(str(self.db_path)) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                
                # 获取用户信息
                cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
                user_data = dict(cursor.fetchone()) if cursor.fetchone() else {}
                
                # 获取事件
                cursor.execute("SELECT * FROM events WHERE username = ?", (username,))
                events_data = [dict(row) for row in cursor.fetchall()]
                
                # 获取配置
                cursor.execute("SELECT config_json FROM user_configs WHERE username = ?", (username,))
                config_row = cursor.fetchone()
                user_config = json.loads(config_row[0]) if config_row else {}
                
                # 获取统计
                stats = self.get_user_stats(username)
                
                # 获取同步日志
                cursor.execute("""
                    SELECT * FROM sync_logs
                    WHERE username = ?
                    ORDER BY timestamp DESC
                    LIMIT 100
                """, (username,))
                sync_logs = [dict(row) for row in cursor.fetchall()]
                
                export_data = {
                    'user': user_data,
                    'events': events_data,
                    'config': user_config,
                    'stats': stats,
                    'sync_logs': sync_logs,
                    'export_time': datetime.now().isoformat()
                }
                
                return json.dumps(export_data, indent=2, ensure_ascii=False)
                
        except Exception as e:
            self.logger.error(f"导出用户数据失败: {e}")
            return ""


class FileAdapter(StorageAdapter):
    """文件存储适配器（简单的JSON文件存储）"""
    
    def __init__(self, data_dir: str = None):
        """
        初始化文件适配器
        
        Args:
            data_dir: 数据存储目录
        """
        super().__init__()
        
        if data_dir:
            self.data_dir = Path(data_dir)
        else:
            self.data_dir = Path(__file__).parent / "data" / "file_storage"
        
        self.data_dir.mkdir(parents=True, exist_ok=True)
        
        # 存储文件路径
        self.events_file = self.data_dir / "events.json"
        self.users_file = self.data_dir / "users.json"
        self.configs_file = self.data_dir / "configs.json"
        
        # 线程锁
        self.lock = threading.RLock()
    
    def _load_json_file(self, file_path: Path, default: Any = None) -> Any:
        """加载JSON文件"""
        if not file_path.exists():
            return default
        
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            self.logger.error(f"加载文件失败 {file_path}: {e}")
            return default
    
    def _save_json_file(self, file_path: Path, data: Any) -> bool:
        """保存JSON文件"""
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            self.logger.error(f"保存文件失败 {file_path}: {e}")
            return False
    
    def store_event(self, username: str, event_data: Dict[str, Any]) -> bool:
        """存储事件数据"""
        try:
            with self.lock:
                events_data = self._load_json_file(self.events_file, {})
                
                username_events = events_data.get(username, {})
                event_id = event_data.get('id', str(uuid.uuid4()))
                event_data['id'] = event_id
                
                username_events[event_id] = event_data
                events_data[username] = username_events
                
                return self._save_json_file(self.events_file, events_data)
                
        except Exception as e:
            self.logger.error(f"存储事件失败: {e}")
            return False
    
    def get_events(self, username: str, start_date: str = None, end_date: str = None) -> List[Dict[str, Any]]:
        """获取用户事件列表"""
        try:
            events_data = self._load_json_file(self.events_file, {})
            username_events = events_data.get(username, {})
            
            events = list(username_events.values())
            
            # 简单的时间过滤
            if start_date or end_date:
                filtered_events = []
                for event in events:
                    event_start = event.get('start_time', '')
                    if start_date and event_start < start_date:
                        continue
                    if end_date and event_start > end_date:
                        continue
                    filtered_events.append(event)
                events = filtered_events
            
            return events
            
        except Exception as e:
            self.logger.error(f"获取事件失败: {e}")
            return []
    
    def update_event(self, username: str, event_id: str, event_data: Dict[str, Any]) -> bool:
        """更新事件数据"""
        event_data['id'] = event_id
        return self.store_event(username, event_data)
    
    def delete_event(self, username: str, event_id: str) -> bool:
        """删除事件数据"""
        try:
            with self.lock:
                events_data = self._load_json_file(self.events_file, {})
                
                if username in events_data and event_id in events_data[username]:
                    del events_data[username][event_id]
                    return self._save_json_file(self.events_file, events_data)
                
                return False
                
        except Exception as e:
            self.logger.error(f"删除事件失败: {e}")
            return False
    
    def get_sync_users(self) -> List[str]:
        """获取需要同步的用户列表"""
        try:
            users_data = self._load_json_file(self.users_file, {})
            return [
                username for username, data in users_data.items()
                if data.get('sync_enabled', False)
            ]
        except Exception as e:
            self.logger.error(f"获取同步用户失败: {e}")
            return []
    
    def get_user_config(self, username: str) -> Dict[str, Any]:
        """获取用户配置"""
        try:
            configs_data = self._load_json_file(self.configs_file, {})
            return configs_data.get(username, {})
        except Exception as e:
            self.logger.error(f"获取用户配置失败: {e}")
            return {}
    
    def update_user_config(self, username: str, config: Dict[str, Any]) -> bool:
        """更新用户配置"""
        try:
            with self.lock:
                configs_data = self._load_json_file(self.configs_file, {})
                configs_data[username] = config
                return self._save_json_file(self.configs_file, configs_data)
        except Exception as e:
            self.logger.error(f"更新用户配置失败: {e}")
            return False


# 工厂函数
def create_storage_adapter(adapter_type: str = 'sqlite', **kwargs) -> StorageAdapter:
    """
    创建存储适配器
    
    Args:
        adapter_type: 适配器类型 ('sqlite' 或 'file')
        **kwargs: 适配器参数
        
    Returns:
        StorageAdapter实例
    """
    if adapter_type.lower() == 'sqlite':
        return SQLiteAdapter(**kwargs)
    elif adapter_type.lower() == 'file':
        return FileAdapter(**kwargs)
    else:
        raise ValueError(f"不支持的适配器类型: {adapter_type}")