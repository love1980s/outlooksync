#!/usr/bin/env python3
"""
备份管理模块 - 提供完整的数据备份和恢复功能
支持增量备份、跨平台备份、加密备份等功能
"""

import asyncio
import hashlib
import json
import logging
import shutil
import tarfile
import tempfile
import time
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Set, Any, Tuple
import aiofiles
import aiohttp
from cryptography.fernet import Fernet
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn

from .cache_manager import CacheManager
from .sync_engine import SyncEngine
from .utils.logger import get_logger
from .utils.exceptions import BackupError


class BackupType(Enum):
    """备份类型"""
    FULL = "full"
    INCREMENTAL = "incremental"
    DIFFERENTIAL = "differential"


class BackupStatus(Enum):
    """备份状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BackupDestination(Enum):
    """备份目标"""
    LOCAL = "local"
    REMOTE = "remote"
    S3 = "s3"
    FTP = "ftp"
    WEBDAV = "webdav"


@dataclass
class BackupRecord:
    """备份记录"""
    id: str
    name: str
    backup_type: BackupType
    status: BackupStatus
    created_at: datetime
    completed_at: Optional[datetime]
    source_path: str
    destination_path: str
    size_bytes: int
    file_count: int
    duration_seconds: float
    checksum: str
    compression_ratio: float
    encrypted: bool
    metadata: Dict[str, Any]
    error_message: Optional[str] = None


@dataclass
class BackupConfig:
    """备份配置"""
    name: str
    backup_type: BackupType
    source_paths: List[str]
    destination: str
    schedule: str  # cron表达式
    retention_days: int
    compression: bool
    encryption: bool
    encryption_key: Optional[str]
    exclude_patterns: List[str]
    include_metadata: bool
    verify_checksum: bool


class BackupScheduler:
    """备份调度器"""
    
    def __init__(self, backup_manager: 'BackupManager'):
        self.backup_manager = backup_manager
        self.logger = get_logger(__name__)
        self.active_schedules = {}
    
    async def add_schedule(self, config: BackupConfig):
        """添加备份计划"""
        # 解析cron表达式并创建调度任务
        schedule_id = config.name
        self.active_schedules[schedule_id] = config
        
        # 启动定时任务
        asyncio.create_task(self._schedule_backup(config))
        
        self.logger.info(f"添加备份计划: {config.name}")
    
    async def remove_schedule(self, schedule_id: str):
        """移除备份计划"""
        if schedule_id in self.active_schedules:
            del self.active_schedules[schedule_id]
            self.logger.info(f"移除备份计划: {schedule_id}")
    
    async def _schedule_backup(self, config: BackupConfig):
        """调度备份任务"""
        while True:
            try:
                # 这里应该实现cron表达式解析
                # 简化实现，每小时执行一次
                await asyncio.sleep(3600)
                
                # 检查是否应该执行备份
                if await self._should_run_backup(config):
                    await self.backup_manager.create_backup(config)
                
            except Exception as e:
                self.logger.error(f"备份调度错误 {config.name}: {e}")
                await asyncio.sleep(300)  # 错误后等待5分钟
    
    async def _should_run_backup(self, config: BackupConfig) -> bool:
        """判断是否应该执行备份"""
        # 检查是否已经超过保留期
        cutoff_date = datetime.now() - timedelta(days=config.retention_days)
        
        # 获取最近的备份记录
        recent_backups = await self.backup_manager.get_recent_backups(config.name, hours=1)
        
        return len(recent_backups) == 0  # 如果最近1小时内没有备份，则执行
    
    async def list_schedules(self) -> List[Dict[str, Any]]:
        """列出所有计划"""
        return [
            {
                'id': name,
                'name': config.name,
                'backup_type': config.backup_type.value,
                'schedule': config.schedule,
                'retention_days': config.retention_days
            }
            for name, config in self.active_schedules.items()
        ]


class BackupValidator:
    """备份验证器"""
    
    def __init__(self):
        self.logger = get_logger(__name__)
    
    async def validate_backup(self, backup_record: BackupRecord) -> bool:
        """验证备份完整性"""
        try:
            # 检查文件是否存在
            backup_path = Path(backup_record.destination_path)
            if not backup_path.exists():
                self.logger.error(f"备份文件不存在: {backup_path}")
                return False
            
            # 验证文件大小
            actual_size = backup_path.stat().st_size
            if actual_size != backup_record.size_bytes:
                self.logger.error(f"备份文件大小不匹配: 期望 {backup_record.size_bytes}, 实际 {actual_size}")
                return False
            
            # 验证校验和
            if backup_record.checksum:
                actual_checksum = await self._calculate_checksum(backup_path)
                if actual_checksum != backup_record.checksum:
                    self.logger.error(f"备份校验和不匹配: 期望 {backup_record.checksum}, 实际 {actual_checksum}")
                    return False
            
            # 如果是压缩文件，验证压缩完整性
            if backup_path.suffix in ['.tar.gz', '.zip', '.7z']:
                is_valid = await self._validate_compressed_backup(backup_path)
                if not is_valid:
                    self.logger.error(f"压缩备份验证失败: {backup_path}")
                    return False
            
            self.logger.info(f"备份验证成功: {backup_record.id}")
            return True
            
        except Exception as e:
            self.logger.error(f"备份验证失败 {backup_record.id}: {e}")
            return False
    
    async def _calculate_checksum(self, file_path: Path) -> str:
        """计算文件校验和"""
        hash_sha256 = hashlib.sha256()
        async with aiofiles.open(file_path, 'rb') as f:
            async for chunk in f:
                hash_sha256.update(chunk)
        return hash_sha256.hexdigest()
    
    async def _validate_compressed_backup(self, file_path: Path) -> bool:
        """验证压缩备份"""
        try:
            if file_path.suffix == '.tar.gz':
                with tarfile.open(file_path, 'r:gz') as tar:
                    members = tar.getmembers()
                    return len(members) > 0
            # 可以添加其他压缩格式的验证
            return True
        except Exception as e:
            self.logger.error(f"压缩文件验证失败: {e}")
            return False
    
    async def validate_restore(self, backup_path: str, target_path: str) -> bool:
        """验证恢复操作"""
        try:
            # 检查备份文件完整性
            backup_file = Path(backup_path)
            if not await self.validate_backup_file(backup_file):
                return False
            
            # 检查目标路径权限
            target_dir = Path(target_path).parent
            if not target_dir.exists():
                target_dir.mkdir(parents=True, exist_ok=True)
            
            if not os.access(target_dir, os.W_OK):
                self.logger.error(f"目标路径无写入权限: {target_path}")
                return False
            
            self.logger.info(f"恢复验证成功: {backup_path} -> {target_path}")
            return True
            
        except Exception as e:
            self.logger.error(f"恢复验证失败: {e}")
            return False
    
    async def validate_backup_file(self, backup_file: Path) -> bool:
        """验证备份文件"""
        return await self._validate_compressed_backup(backup_file)


class BackupManager:
    """备份管理器主类"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.logger = get_logger(__name__)
        self.cache_manager = CacheManager(config)
        self.validator = BackupValidator()
        self.scheduler = BackupScheduler(self)
        
        # 备份存储路径
        self.backup_root = Path(config.get('backup_root', '/backup/webdav'))
        self.backup_root.mkdir(parents=True, exist_ok=True)
        
        # 当前活动的备份任务
        self.active_backups: Dict[str, BackupRecord] = {}
        
        # 统计信息
        self.stats = {
            'total_backups': 0,
            'successful_backups': 0,
            'failed_backups': 0,
            'total_size_bytes': 0,
            'total_duration_seconds': 0.0
        }
    
    async def initialize(self):
        """初始化备份管理器"""
        self.logger.info("初始化备份管理器...")
        await self.cache_manager.initialize()
        
        # 创建备份目录结构
        await self._setup_backup_directories()
        
        # 启动清理任务
        asyncio.create_task(self._cleanup_old_backups())
        
        self.logger.info("备份管理器初始化完成")
    
    async def _setup_backup_directories(self):
        """设置备份目录结构"""
        directories = [
            self.backup_root / 'full',
            self.backup_root / 'incremental',
            self.backup_root / 'differential',
            self.backup_root / 'temp',
            self.backup_root / 'logs'
        ]
        
        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)
    
    async def create_backup(self, config: BackupConfig) -> str:
        """创建备份"""
        backup_id = f"{config.name}_{int(time.time())}"
        
        try:
            # 创建备份记录
            backup_record = BackupRecord(
                id=backup_id,
                name=config.name,
                backup_type=config.backup_type,
                status=BackupStatus.PENDING,
                created_at=datetime.now(),
                completed_at=None,
                source_path=','.join(config.source_paths),
                destination_path=str(self._get_backup_path(config, backup_id)),
                size_bytes=0,
                file_count=0,
                duration_seconds=0.0,
                checksum='',
                compression_ratio=0.0,
                encrypted=config.encryption,
                metadata={}
            )
            
            # 添加到活动备份列表
            self.active_backups[backup_id] = backup_record
            
            # 执行备份
            await self._perform_backup(backup_record, config)
            
            # 验证备份
            if config.verify_checksum:
                await self.validator.validate_backup(backup_record)
            
            # 更新统计信息
            self.stats['total_backups'] += 1
            self.stats['total_size_bytes'] += backup_record.size_bytes
            self.stats['total_duration_seconds'] += backup_record.duration_seconds
            
            if backup_record.status == BackupStatus.COMPLETED:
                self.stats['successful_backups'] += 1
            else:
                self.stats['failed_backups'] += 1
            
            # 保存备份记录
            await self._save_backup_record(backup_record)
            
            self.logger.info(f"备份完成: {backup_id}")
            return backup_id
            
        except Exception as e:
            self.logger.error(f"备份失败: {e}")
            if backup_id in self.active_backups:
                self.active_backups[backup_id].status = BackupStatus.FAILED
                self.active_backups[backup_id].error_message = str(e)
            raise BackupError(f"备份失败: {e}")
        
        finally:
            # 从活动备份列表中移除
            if backup_id in self.active_backups:
                del self.active_backups[backup_id]
    
    async def _perform_backup(self, backup_record: BackupRecord, config: BackupConfig):
        """执行备份操作"""
        backup_record.status = BackupStatus.RUNNING
        start_time = time.time()
        
        try:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TimeElapsedColumn(),
                console=Console()
            ) as progress:
                
                # 创建备份任务
                task = progress.add_task(f"备份中: {backup_record.id}", total=100)
                
                # 获取源文件列表
                source_files = await self._get_source_files(config.source_paths, config.exclude_patterns)
                progress.update(task, advance=10, description="扫描源文件...")
                
                # 创建临时备份文件
                temp_backup = self.backup_root / 'temp' / f"{backup_record.id}.tar.gz"
                progress.update(task, advance=10, description="准备备份文件...")
                
                # 执行备份
                backup_info = await self._create_backup_archive(
                    source_files, temp_backup, config.compression, config.encryption, config.encryption_key
                )
                progress.update(task, advance=70, description="创建备份档案...")
                
                # 计算校验和
                checksum = await self.validator._calculate_checksum(temp_backup)
                progress.update(task, advance=5, description="验证校验和...")
                
                # 移动到最终位置
                final_backup = Path(backup_record.destination_path)
                final_backup.parent.mkdir(parents=True, exist_ok=True)
                temp_backup.rename(final_backup)
                progress.update(task, advance=5, description="移动备份文件...")
                
                # 更新备份记录
                backup_record.completed_at = datetime.now()
                backup_record.status = BackupStatus.COMPLETED
                backup_record.size_bytes = backup_info['size']
                backup_record.file_count = backup_info['file_count']
                backup_record.duration_seconds = time.time() - start_time
                backup_record.checksum = checksum
                backup_record.compression_ratio = backup_info['compression_ratio']
                backup_record.metadata = backup_info['metadata']
                
                progress.update(task, completed=100, description="备份完成")
                
        except Exception as e:
            backup_record.status = BackupStatus.FAILED
            backup_record.error_message = str(e)
            raise
    
    async def _get_source_files(self, source_paths: List[str], exclude_patterns: List[str]) -> List[Path]:
        """获取源文件列表"""
        source_files = []
        
        for source_path in source_paths:
            path = Path(source_path)
            if path.is_file():
                source_files.append(path)
            elif path.is_dir():
                for file_path in path.rglob('*'):
                    if file_path.is_file():
                        # 检查是否应该排除
                        if not self._should_exclude(file_path, exclude_patterns):
                            source_files.append(file_path)
        
        return source_files
    
    def _should_exclude(self, file_path: Path, exclude_patterns: List[str]) -> bool:
        """判断文件是否应该被排除"""
        file_str = str(file_path)
        
        for pattern in exclude_patterns:
            if pattern in file_str:
                return True
        
        return False
    
    async def _create_backup_archive(
        self, 
        source_files: List[Path], 
        backup_path: Path, 
        compress: bool, 
        encrypt: bool, 
        encryption_key: Optional[str]
    ) -> Dict[str, Any]:
        """创建备份档案"""
        start_size = sum(f.stat().st_size for f in source_files)
        
        # 创建临时文件用于处理
        temp_path = backup_path.with_suffix('.tmp')
        
        try:
            with tarfile.open(temp_path, 'w:gz' if compress else 'w') as tar:
                for file_path in source_files:
                    # 计算相对路径
                    arcname = file_path.name
                    tar.add(file_path, arcname=arcname)
            
            # 加密备份
            if encrypt:
                if not encryption_key:
                    encryption_key = Fernet.generate_key()
                
                fernet = Fernet(encryption_key)
                
                # 读取备份文件并加密
                async with aiofiles.open(temp_path, 'rb') as f:
                    backup_data = await f.read()
                
                encrypted_data = fernet.encrypt(backup_data)
                
                # 写入加密后的文件
                async with aiofiles.open(backup_path, 'wb') as f:
                    await f.write(encrypted_data)
                
                # 保存加密密钥到元数据
                metadata = {'encryption_key': encryption_key.decode()}
            else:
                # 移动未加密的临时文件
                temp_path.rename(backup_path)
                metadata = {}
            
            # 计算统计信息
            final_size = backup_path.stat().st_size
            compression_ratio = (final_size / start_size) if start_size > 0 else 1.0
            
            return {
                'size': final_size,
                'file_count': len(source_files),
                'compression_ratio': compression_ratio,
                'metadata': metadata
            }
            
        finally:
            # 清理临时文件
            if temp_path.exists():
                temp_path.unlink()
    
    async def restore_backup(self, backup_id: str, target_path: str) -> bool:
        """恢复备份"""
        try:
            # 获取备份记录
            backup_record = await self._load_backup_record(backup_id)
            if not backup_record:
                raise BackupError(f"备份记录不存在: {backup_id}")
            
            # 验证恢复操作
            if not await self.validator.validate_restore(backup_record.destination_path, target_path):
                return False
            
            backup_path = Path(backup_record.destination_path)
            extract_path = Path(target_path)
            
            # 解压和恢复
            if backup_record.encrypted:
                await self._restore_encrypted_backup(backup_path, extract_path, backup_record.metadata)
            else:
                await self._restore_plain_backup(backup_path, extract_path)
            
            self.logger.info(f"备份恢复成功: {backup_id} -> {target_path}")
            return True
            
        except Exception as e:
            self.logger.error(f"备份恢复失败 {backup_id}: {e}")
            raise BackupError(f"备份恢复失败: {e}")
    
    async def _restore_encrypted_backup(self, backup_path: Path, extract_path: Path, metadata: Dict[str, Any]):
        """恢复加密备份"""
        encryption_key = metadata.get('encryption_key')
        if not encryption_key:
            raise BackupError("加密密钥不存在")
        
        fernet = Fernet(encryption_key.encode())
        
        # 读取并解密备份文件
        async with aiofiles.open(backup_path, 'rb') as f:
            encrypted_data = await f.read()
        
        decrypted_data = fernet.decrypt(encrypted_data)
        
        # 写入临时文件
        temp_path = extract_path.with_suffix('.decrypted')
        async with aiofiles.open(temp_path, 'wb') as f:
            await f.write(decrypted_data)
        
        # 解压临时文件
        await self._extract_tar_archive(temp_path, extract_path)
        
        # 清理临时文件
        temp_path.unlink()
    
    async def _restore_plain_backup(self, backup_path: Path, extract_path: Path):
        """恢复普通备份"""
        await self._extract_tar_archive(backup_path, extract_path)
    
    async def _extract_tar_archive(self, archive_path: Path, extract_path: Path):
        """解压tar档案"""
        extract_path.mkdir(parents=True, exist_ok=True)
        
        with tarfile.open(archive_path, 'r:gz') as tar:
            tar.extractall(extract_path)
    
    def _get_backup_path(self, config: BackupConfig, backup_id: str) -> Path:
        """获取备份文件路径"""
        backup_dir = self.backup_root / config.backup_type.value
        return backup_dir / f"{backup_id}.tar.gz"
    
    async def _save_backup_record(self, backup_record: BackupRecord):
        """保存备份记录"""
        record_key = f"backup_record:{backup_record.id}"
        await self.cache_manager.set(record_key, asdict(backup_record))
        
        # 更新备份索引
        index_key = f"backup_index:{backup_record.name}"
        index_data = await self.cache_manager.get(index_key) or []
        index_data.append(backup_record.id)
        await self.cache_manager.set(index_key, index_data)
    
    async def _load_backup_record(self, backup_id: str) -> Optional[BackupRecord]:
        """加载备份记录"""
        record_key = f"backup_record:{backup_id}"
        record_data = await self.cache_manager.get(record_key)
        
        if record_data:
            return BackupRecord(**record_data)
        return None
    
    async def get_backup_list(self, name: Optional[str] = None) -> List[BackupRecord]:
        """获取备份列表"""
        if name:
            index_key = f"backup_index:{name}"
            backup_ids = await self.cache_manager.get(index_key) or []
        else:
            # 获取所有备份ID
            backup_ids = []
            async for key in self.cache_manager.iter_keys("backup_record:*"):
                backup_id = key.split(':')[1]
                backup_ids.append(backup_id)
        
        # 加载备份记录
        records = []
        for backup_id in backup_ids:
            record = await self._load_backup_record(backup_id)
            if record:
                records.append(record)
        
        # 按创建时间排序
        records.sort(key=lambda r: r.created_at, reverse=True)
        
        return records
    
    async def get_recent_backups(self, name: str, hours: int = 24) -> List[BackupRecord]:
        """获取最近的备份"""
        cutoff_time = datetime.now() - timedelta(hours=hours)
        all_backups = await self.get_backup_list(name)
        
        return [backup for backup in all_backups if backup.created_at > cutoff_time]
    
    async def delete_backup(self, backup_id: str) -> bool:
        """删除备份"""
        try:
            # 获取备份记录
            backup_record = await self._load_backup_record(backup_id)
            if not backup_record:
                return False
            
            # 删除备份文件
            backup_path = Path(backup_record.destination_path)
            if backup_path.exists():
                backup_path.unlink()
            
            # 删除备份记录
            record_key = f"backup_record:{backup_id}"
            await self.cache_manager.delete(record_key)
            
            # 从索引中移除
            index_key = f"backup_index:{backup_record.name}"
            index_data = await self.cache_manager.get(index_key) or []
            if backup_id in index_data:
                index_data.remove(backup_id)
                await self.cache_manager.set(index_key, index_data)
            
            self.logger.info(f"备份已删除: {backup_id}")
            return True
            
        except Exception as e:
            self.logger.error(f"删除备份失败 {backup_id}: {e}")
            return False
    
    async def cleanup_old_backups(self, name: str, retention_days: int):
        """清理旧备份"""
        cutoff_date = datetime.now() - timedelta(days=retention_days)
        all_backups = await self.get_backup_list(name)
        
        for backup in all_backups:
            if backup.created_at < cutoff_date:
                await self.delete_backup(backup.id)
        
        self.logger.info(f"清理旧备份完成: {name}, 保留 {retention_days} 天")
    
    async def _cleanup_old_backups(self):
        """后台清理任务"""
        while True:
            try:
                await asyncio.sleep(86400)  # 每天执行一次
                
                # 获取所有备份配置
                # 这里应该从配置文件或数据库中获取
                
                # 清理过期备份
                # 示例逻辑，需要根据实际需求调整
                
            except Exception as e:
                self.logger.error(f"清理任务错误: {e}")
                await asyncio.sleep(3600)  # 错误后等待1小时
    
    async def get_backup_stats(self) -> Dict[str, Any]:
        """获取备份统计信息"""
        all_backups = await self.get_backup_list()
        
        stats = {
            'total_backups': len(all_backups),
            'successful_backups': len([b for b in all_backups if b.status == BackupStatus.COMPLETED]),
            'failed_backups': len([b for b in all_backups if b.status == BackupStatus.FAILED]),
            'total_size_bytes': sum(b.size_bytes for b in all_backups),
            'avg_backup_duration': sum(b.duration_seconds for b in all_backups) / max(len(all_backups), 1),
            'recent_backups': len([b for b in all_backups if b.created_at > datetime.now() - timedelta(days=7)])
        }
        
        return stats
    
    async def health_check(self) -> bool:
        """健康检查"""
        try:
            # 检查备份目录权限
            if not self.backup_root.exists() or not os.access(self.backup_root, os.W_OK):
                return False
            
            # 检查缓存管理器
            cache_healthy = await self.cache_manager.health_check()
            
            # 检查磁盘空间 (至少需要1GB可用空间)
            import shutil
            free_space = shutil.disk_usage(self.backup_root).free
            if free_space < 1024 * 1024 * 1024:  # 1GB
                self.logger.warning("磁盘空间不足")
                return False
            
            return cache_healthy
            
        except Exception as e:
            self.logger.error(f"备份管理器健康检查失败: {e}")
            return False
    
    async def shutdown(self):
        """关闭备份管理器"""
        self.logger.info("关闭备份管理器...")
        
        # 等待当前备份任务完成
        if self.active_backups:
            self.logger.info(f"等待 {len(self.active_backups)} 个备份任务完成...")
            for backup_id in list(self.active_backups.keys()):
                await asyncio.sleep(1)
        
        # 关闭缓存管理器
        await self.cache_manager.shutdown()
        
        self.logger.info("备份管理器已关闭")


import os