#!/usr/bin/env python3
"""
用户数据模型
定义用户、用户会话等数据模型
"""

from datetime import datetime
from typing import List, Optional
from uuid import uuid4

from sqlalchemy import (
    Column, String, Boolean, DateTime, Text, 
    Integer, JSON, ForeignKey, Index
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

Base = declarative_base()


class User(Base):
    """用户模型"""
    __tablename__ = "users"
    
    # 主键
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # 基本信息
    username = Column(String(100), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=True, index=True)
    password_hash = Column(Text, nullable=False)
    
    # 认证信息
    api_key = Column(String(255), unique=True, nullable=True, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    email_verified = Column(Boolean, default=False)
    
    # 权限
    permissions = Column(JSON, default=list, nullable=False)
    role = Column(String(50), default="user", nullable=False)
    
    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    last_login = Column(DateTime(timezone=True), nullable=True)
    password_changed_at = Column(DateTime(timezone=True), nullable=True)
    
    # 安全信息
    failed_login_attempts = Column(Integer, default=0)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    
    # 关系
    sessions = relationship("UserSession", back_populates="user", cascade="all, delete-orphan")
    
    def __repr__(self):
        return f"<User(id='{self.id}', username='{self.username}')>"
    
    def has_permission(self, permission: str) -> bool:
        """检查用户是否有指定权限"""
        if "admin" in self.permissions:
            return True
        return permission in self.permissions
    
    def can_access_resource(self, resource: str, action: str) -> bool:
        """检查用户是否可以访问指定资源的指定操作"""
        if "admin" in self.permissions:
            return True
        
        # 权限格式：resource:action
        required_permission = f"{resource}:{action}"
        return required_permission in self.permissions
    
    @property
    def is_locked(self) -> bool:
        """检查账户是否被锁定"""
        return self.locked_until is not None and self.locked_until > datetime.utcnow()
    
    @property
    def is_admin(self) -> bool:
        """检查是否为管理员"""
        return "admin" in self.permissions or self.role == "admin"


class UserSession(Base):
    """用户会话模型"""
    __tablename__ = "user_sessions"
    
    # 主键
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # 外键
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False, index=True)
    
    # 会话信息
    session_token = Column(String(255), unique=True, nullable=False, index=True)
    refresh_token = Column(String(255), unique=True, nullable=False, index=True)
    
    # 客户端信息
    user_agent = Column(Text, nullable=True)
    ip_address = Column(String(45), nullable=True)  # 支持IPv6
    
    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    last_accessed = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # 状态
    is_active = Column(Boolean, default=True, nullable=False)
    
    # 关系
    user = relationship("User", back_populates="sessions")
    
    def __repr__(self):
        return f"<UserSession(id='{self.id}', user_id='{self.user_id}')>"
    
    @property
    def is_expired(self) -> bool:
        """检查会话是否过期"""
        return datetime.utcnow() > self.expires_at
    
    @property
    def is_valid(self) -> bool:
        """检查会话是否有效"""
        return self.is_active and not self.is_expired
    
    def extend_session(self, extension_seconds: int):
        """延长会话时间"""
        from datetime import timedelta
        self.expires_at += timedelta(seconds=extension_seconds)


class LoginAttempt(Base):
    """登录尝试记录模型"""
    __tablename__ = "login_attempts"
    
    # 主键
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # 用户信息
    username = Column(String(100), nullable=True, index=True)
    user_id = Column(String(36), nullable=True, index=True)
    
    # 尝试信息
    ip_address = Column(String(45), nullable=False, index=True)
    user_agent = Column(Text, nullable=True)
    success = Column(Boolean, default=False, nullable=False)
    failure_reason = Column(String(255), nullable=True)
    
    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    
    def __repr__(self):
        return f"<LoginAttempt(id='{self.id}', username='{self.username}', success={self.success})>"


class AuditLog(Base):
    """审计日志模型"""
    __tablename__ = "audit_logs"
    
    # 主键
    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    
    # 操作信息
    user_id = Column(String(36), nullable=True, index=True)
    action = Column(String(100), nullable=False, index=True)
    resource = Column(String(255), nullable=True)
    resource_id = Column(String(255), nullable=True)
    
    # 详细信息
    details = Column(JSON, nullable=True)
    old_values = Column(JSON, nullable=True)
    new_values = Column(JSON, nullable=True)
    
    # 客户端信息
    ip_address = Column(String(45), nullable=True, index=True)
    user_agent = Column(Text, nullable=True)
    
    # 结果
    success = Column(Boolean, default=True, nullable=False)
    error_message = Column(Text, nullable=True)
    
    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    
    def __repr__(self):
        return f"<AuditLog(id='{self.id}', action='{self.action}', user_id='{self.user_id}')>"


# 创建索引
Index('idx_users_username_active', User.username, User.is_active)
Index('idx_users_api_key', User.api_key, User.is_active)
Index('idx_sessions_user_expires', UserSession.user_id, UserSession.expires_at)
Index('idx_sessions_token', UserSession.session_token)
Index('idx_login_attempts_ip_time', LoginAttempt.ip_address, LoginAttempt.created_at)
Index('idx_login_attempts_username_time', LoginAttempt.username, LoginAttempt.created_at)
Index('idx_audit_logs_user_action_time', AuditLog.user_id, AuditLog.action, AuditLog.created_at)
Index('idx_audit_logs_resource_time', AuditLog.resource, AuditLog.created_at)


# 创建表
def create_tables(engine):
    """创建所有数据表"""
    Base.metadata.create_all(bind=engine)
