#!/usr/bin/env python3
"""
数据库连接管理模块
处理数据库连接、会话管理和连接池
"""

import asyncio
import logging
from typing import AsyncGenerator, Optional
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncSession, async_sessionmaker, 
    create_async_engine, AsyncEngine
)
from sqlalchemy.pool import StaticPool, QueuePool
from sqlalchemy import event, text
from sqlalchemy.exc import DisconnectionError, TimeoutError

from .models.user import User, UserSession, LoginAttempt, AuditLog, create_tables
from .config import DatabaseConfig


class DatabaseManager:
    """数据库管理器"""
    
    def __init__(self, config: DatabaseConfig):
        self.config = config
        self.engine: Optional[AsyncEngine] = None
        self.session_factory: Optional[async_sessionmaker] = None
        self.logger = logging.getLogger(__name__)
        
    async def initialize(self):
        """初始化数据库连接"""
        # 创建异步引擎
        self.engine = create_async_engine(
            self.config.url,
            echo=False,  # 生产环境关闭SQL日志
            pool_pre_ping=True,  # 连接预检
            pool_recycle=self.config.pool_recycle,  # 连接回收
            poolclass=QueuePool if "sqlite" not in self.config.url else StaticPool,
            pool_size=self.config.pool_size,
            max_overflow=self.config.max_overflow,
            pool_timeout=self.config.pool_timeout,
            future=True
        )
        
        # 创建会话工厂
        self.session_factory = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=True,
            autocommit=False
        )
        
        # 设置数据库事件监听器
        self._setup_event_listeners()
        
        # 创建表结构
        await self._create_tables()
        
        self.logger.info("数据库初始化完成")
    
    def _setup_event_listeners(self):
        """设置数据库事件监听器"""
        if not self.engine:
            return
        
        @event.listens_for(self.engine.sync_engine, "connect")
        def set_sqlite_pragma(dbapi_connection, connection_record):
            """设置SQLite特殊参数"""
            if "sqlite" in self.config.url:
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.close()
        
        @event.listens_for(self.engine.sync_engine, "checkout")
        def ping_connection(dbapi_connection, connection_record, connection_proxy):
            """连接检出时的处理"""
            pass
        
        @event.listens_for(self.engine.sync_engine, "checkin")
        def return_connection(dbapi_connection, connection_record):
            """连接归还时的处理"""
            pass
    
    async def _create_tables(self):
        """创建数据表"""
        try:
            async with self.engine.begin() as conn:
                # 如果表不存在则创建
                await conn.run_sync(Base.metadata.create_all)
            self.logger.info("数据表创建完成")
        except Exception as e:
            self.logger.error(f"数据表创建失败: {e}")
            raise
    
    async def get_session(self) -> AsyncGenerator[AsyncSession, None]:
        """获取数据库会话"""
        if not self.session_factory:
            raise RuntimeError("数据库会话工厂未初始化")
        
        async with self.session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception as e:
                await session.rollback()
                self.logger.error(f"数据库会话错误: {e}")
                raise
            finally:
                await session.close()
    
    @asynccontextmanager
    async def session_scope(self):
        """会话上下文管理器"""
        session = self.session_factory()
        try:
            yield session
            await session.commit()
        except Exception as e:
            await session.rollback()
            self.logger.error(f"数据库会话错误: {e}")
            raise
        finally:
            await session.close()
    
    async def execute_raw_sql(self, sql: str, params: dict = None):
        """执行原生SQL"""
        async with self.session_scope() as session:
            result = await session.execute(text(sql), params or {})
            return result
    
    async def health_check(self) -> bool:
        """数据库健康检查"""
        try:
            async with self.session_scope() as session:
                await session.execute(text("SELECT 1"))
            return True
        except Exception as e:
            self.logger.error(f"数据库健康检查失败: {e}")
            return False
    
    async def get_connection_stats(self) -> dict:
        """获取连接统计信息"""
        if not self.engine:
            return {}
        
        try:
            # 获取连接池统计
            pool = self.engine.pool
            
            stats = {
                "pool_size": pool.size(),
                "checked_in": pool.checkedin(),
                "checked_out": pool.checkedout(),
                "overflow": pool.overflow(),
                "invalid": pool.invalid()
            }
            
            return stats
        except Exception as e:
            self.logger.error(f"获取连接统计失败: {e}")
            return {}
    
    async def close(self):
        """关闭数据库连接"""
        if self.engine:
            await self.engine.dispose()
            self.logger.info("数据库连接已关闭")


# 全局数据库管理器实例
db_manager: Optional[DatabaseManager] = None


async def get_db_manager() -> DatabaseManager:
    """获取全局数据库管理器实例"""
    global db_manager
    if db_manager is None:
        raise RuntimeError("数据库管理器未初始化")
    return db_manager


async def initialize_database(config: DatabaseConfig) -> DatabaseManager:
    """初始化数据库"""
    global db_manager
    
    db_manager = DatabaseManager(config)
    await db_manager.initialize()
    
    return db_manager


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """获取数据库会话（便捷函数）"""
    manager = await get_db_manager()
    async for session in manager.get_session():
        yield session


async def close_database():
    """关闭数据库连接"""
    global db_manager
    
    if db_manager:
        await db_manager.close()
        db_manager = None


# 数据库操作辅助函数
async def create_default_admin():
    """创建默认管理员账户"""
    from .models.user import User
    from sqlalchemy import select
    
    async for session in get_session():
        # 检查是否已存在管理员
        result = await session.execute(
            select(User).where(User.username == "admin")
        )
        admin = result.scalar_one_or_none()
        
        if not admin:
            # 创建默认管理员
            admin = User(
                username="admin",
                password_hash="$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewdBPj8xLX2GZ6qW",  # admin123
                email="admin@localhost",
                permissions=["admin", "read", "write"],
                is_active=True,
                email_verified=True
            )
            session.add(admin)
            await session.commit()
            logging.getLogger(__name__).info("默认管理员账户已创建")


async def get_session_factory(db_url: str):
    """获取会话工厂（独立函数）"""
    engine = create_async_engine(
        db_url,
        echo=False,
        pool_pre_ping=True,
        future=True
    )
    
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False
    )


# 数据库迁移支持
async def create_migration_alembic():
    """创建Alembic迁移配置"""
    from alembic.config import Config
    from alembic import command
    
    # 这里可以创建Alembic配置
    # 实际使用时需要安装alembic包
    pass


async def run_migrations():
    """运行数据库迁移"""
    try:
        from alembic.config import Config
        from alembic import command
        
        # 创建Alembic配置
        alembic_cfg = Config("alembic.ini")
        
        # 升级到最新版本
        command.upgrade(alembic_cfg, "head")
        
        logging.getLogger(__name__).info("数据库迁移完成")
        
    except ImportError:
        logging.getLogger(__name__).warning("Alembic未安装，跳过迁移")


# 数据库备份和恢复
async def backup_database(backup_path: str):
    """备份数据库"""
    import subprocess
    import os
    
    if "sqlite" in db_manager.config.url:
        # SQLite备份
        db_path = db_manager.config.url.replace("sqlite+aiosqlite:///", "")
        
        # 复制数据库文件
        import shutil
        shutil.copy2(db_path, backup_path)
        
        logging.getLogger(__name__).info(f"SQLite数据库已备份到: {backup_path}")
    
    elif "postgresql" in db_manager.config.url:
        # PostgreSQL备份
        # 这里需要使用pg_dump命令
        pass
    
    elif "mysql" in db_manager.config.url:
        # MySQL备份
        # 这里需要使用mysqldump命令
        pass


async def restore_database(backup_path: str):
    """恢复数据库"""
    import subprocess
    import os
    
    if "sqlite" in db_manager.config.url:
        # SQLite恢复
        db_path = db_manager.config.url.replace("sqlite+aiosqlite:///", "")
        
        # 关闭现有连接
        await db_manager.close()
        
        # 恢复数据库文件
        import shutil
        shutil.copy2(backup_path, db_path)
        
        # 重新初始化连接
        await db_manager.initialize()
        
        logging.getLogger(__name__).info(f"SQLite数据库已从备份恢复: {backup_path}")
    
    elif "postgresql" in db_manager.config.url:
        # PostgreSQL恢复
        # 这里需要使用psql命令
        pass
    
    elif "mysql" in db_manager.config.url:
        # MySQL恢复
        # 这里需要使用mysql命令
        pass


if __name__ == "__main__":
    # 测试数据库连接
    import asyncio
    
    async def test_database():
        config = DatabaseConfig(url="sqlite:///./test.db")
        db = DatabaseManager(config)
        await db.initialize()
        
        # 测试健康检查
        healthy = await db.health_check()
        print(f"数据库健康检查: {'成功' if healthy else '失败'}")
        
        # 测试连接统计
        stats = await db.get_connection_stats()
        print(f"连接统计: {stats}")
        
        await db.close()
    
    asyncio.run(test_database())
