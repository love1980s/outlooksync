#!/usr/bin/env python3
"""
认证管理模块
处理用户认证、授权和会话管理
"""

import asyncio
import hashlib
import secrets
import time
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from contextlib import asynccontextmanager

import bcrypt
import jwt
from aiohttp import web, ClientSession
from pydantic import BaseModel
from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .config import Settings
from .models.user import User, UserSession
from .utils.exceptions import AuthenticationError, AuthorizationError


class TokenData(BaseModel):
    """令牌数据"""
    user_id: str
    username: str
    permissions: List[str]
    expires_at: datetime
    token_type: str = "access"


class LoginAttempt(BaseModel):
    """登录尝试记录"""
    user_id: str
    username: str
    ip_address: str
    user_agent: str
    success: bool
    timestamp: datetime
    failure_reason: Optional[str] = None


class AuthManager:
    """认证管理器"""
    
    def __init__(self, config: Settings):
        self.config = config
        self.session_factory: Optional[async_sessionmaker] = None
        self.active_sessions: Dict[str, UserSession] = {}
        self.login_attempts: Dict[str, List[LoginAttempt]] = {}
        self.rate_limit_cache: Dict[str, List[float]] = {}
        
    async def initialize(self):
        """初始化认证管理器"""
        # 初始化数据库连接
        from .database import get_session_factory
        self.session_factory = await get_session_factory(self.config.database.url)
        
        # 创建默认管理员账户
        await self.create_default_admin()
        
        # 启动清理任务
        asyncio.create_task(self.cleanup_expired_sessions())
    
    async def create_default_admin(self):
        """创建默认管理员账户"""
        async with self.session_factory() as session:
            result = await session.execute(
                select(User).where(User.username == "admin")
            )
            admin_user = result.scalar_one_or_none()
            
            if not admin_user:
                admin_user = User(
                    username="admin",
                    password_hash=self._hash_password("admin123"),
                    email="admin@localhost",
                    permissions=["admin", "read", "write"],
                    is_active=True
                )
                session.add(admin_user)
                await session.commit()
                print("已创建默认管理员账户 (admin/admin123)")
    
    def _hash_password(self, password: str) -> str:
        """密码哈希"""
        salt = bcrypt.gensalt(rounds=12)
        return bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')
    
    def _verify_password(self, password: str, password_hash: str) -> bool:
        """验证密码"""
        return bcrypt.checkpw(password.encode('utf-8'), password_hash.encode('utf-8'))
    
    def _generate_token(self, user: User, token_type: str = "access") -> str:
        """生成JWT令牌"""
        now = datetime.utcnow()
        
        if token_type == "access":
            expires_delta = timedelta(minutes=self.config.auth.jwt_access_token_expire_minutes)
        else:  # refresh
            expires_delta = timedelta(days=self.config.auth.jwt_refresh_token_expire_days)
        
        expires_at = now + expires_delta
        
        payload = {
            "sub": user.id,
            "username": user.username,
            "permissions": user.permissions,
            "exp": expires_at,
            "iat": now,
            "type": token_type
        }
        
        return jwt.encode(
            payload,
            self.config.auth.jwt_secret_key,
            algorithm=self.config.auth.jwt_algorithm
        )
    
    def _verify_token(self, token: str) -> Optional[TokenData]:
        """验证JWT令牌"""
        try:
            payload = jwt.decode(
                token,
                self.config.auth.jwt_secret_key,
                algorithms=[self.config.auth.jwt_algorithm]
            )
            
            return TokenData(
                user_id=payload["sub"],
                username=payload["username"],
                permissions=payload.get("permissions", []),
                expires_at=datetime.fromtimestamp(payload["exp"]),
                token_type=payload.get("type", "access")
            )
            
        except jwt.ExpiredSignatureError:
            raise AuthenticationError("令牌已过期")
        except jwt.JWTError:
            raise AuthenticationError("无效令牌")
    
    async def authenticate_request(self, request: web.Request) -> Optional[User]:
        """认证HTTP请求"""
        # 1. API Key认证
        api_key = request.headers.get('X-API-Key')
        if api_key and self.config.auth.api_key_enabled:
            user = await self.authenticate_api_key(api_key)
            if user:
                return user
        
        # 2. JWT Token认证
        auth_header = request.headers.get('Authorization')
        if auth_header and auth_header.startswith('Bearer '):
            token = auth_header[7:]
            try:
                token_data = self._verify_token(token)
                if token_data and token_data.expires_at > datetime.utcnow():
                    user = await self.get_user_by_id(token_data.user_id)
                    if user and user.is_active:
                        return user
            except AuthenticationError:
                pass
        
        # 3. Basic认证
        if self.config.auth.basic_auth_enabled and request.headers.get('Authorization'):
            user = await self.authenticate_basic(request)
            if user:
                return user
        
        return None
    
    async def authenticate_basic(self, request: web.Request) -> Optional[User]:
        """Basic认证"""
        import base64
        
        auth_header = request.headers['Authorization']
        if not auth_header.startswith('Basic '):
            return None
        
        try:
            credentials = base64.b64decode(auth_header[6:]).decode('ascii')
            username, password = credentials.split(':', 1)
            
            return await self.authenticate_user(username, password)
            
        except (ValueError, UnicodeDecodeError):
            raise AuthenticationError("无效的Basic认证格式")
    
    async def authenticate_user(self, username: str, password: str) -> Optional[User]:
        """用户认证"""
        # 检查账户锁定
        if await self._is_account_locked(username):
            raise AuthenticationError("账户已被锁定")
        
        async with self.session_factory() as session:
            result = await session.execute(
                select(User).where(User.username == username)
            )
            user = result.scalar_one_or_none()
            
            if not user or not user.is_active:
                await self._record_login_attempt(username, None, request, False, "用户不存在或已禁用")
                raise AuthenticationError("用户名或密码错误")
            
            if not self._verify_password(password, user.password_hash):
                await self._record_login_attempt(user.id, username, request, False, "密码错误")
                await self._check_failed_attempts(username)
                raise AuthenticationError("用户名或密码错误")
            
            # 认证成功
            await self._record_login_attempt(user.id, username, request, True)
            
            # 更新最后登录时间
            await session.execute(
                update(User)
                .where(User.id == user.id)
                .values(last_login=datetime.utcnow())
            )
            await session.commit()
            
            return user
    
    async def authenticate_api_key(self, api_key: str) -> Optional[User]:
        """API Key认证"""
        async with self.session_factory() as session:
            result = await session.execute(
                select(User).where(
                    User.api_key == api_key,
                    User.is_active == True
                )
            )
            user = result.scalar_one_or_none()
            return user
    
    async def authorize(self, user: User, resource: str, action: str) -> bool:
        """授权检查"""
        # 检查用户权限
        if "admin" in user.permissions:
            return True
        
        # 检查具体权限
        required_permission = f"{resource}:{action}"
        return required_permission in user.permissions
    
    def _is_account_locked(self, username: str) -> bool:
        """检查账户是否被锁定"""
        attempts = self.login_attempts.get(username, [])
        now = datetime.utcnow()
        
        # 检查最近锁定时间
        for attempt in reversed(attempts):
            if attempt.success:
                return False
            elif attempt.timestamp > now - timedelta(seconds=self.config.auth.lockout_duration):
                # 统计失败次数
                recent_failures = [
                    a for a in attempts 
                    if not a.success and a.timestamp > now - timedelta(minutes=15)
                ]
                
                if len(recent_failures) >= self.config.auth.max_login_attempts:
                    return True
        
        return False
    
    async def _check_failed_attempts(self, username: str):
        """检查失败尝试次数"""
        attempts = self.login_attempts.get(username, [])
        now = datetime.utcnow()
        
        recent_failures = [
            a for a in attempts 
            if not a.success and a.timestamp > now - timedelta(minutes=15)
        ]
        
        if len(recent_failures) >= self.config.auth.max_login_attempts:
            print(f"账户 {username} 因失败次数过多已被锁定")
    
    async def _record_login_attempt(self, user_id: str, username: str, request: web.Request, 
                                   success: bool, failure_reason: Optional[str] = None):
        """记录登录尝试"""
        attempt = LoginAttempt(
            user_id=user_id,
            username=username,
            ip_address=request.remote,
            user_agent=request.headers.get('User-Agent', ''),
            success=success,
            timestamp=datetime.utcnow(),
            failure_reason=failure_reason
        )
        
        if username not in self.login_attempts:
            self.login_attempts[username] = []
        
        self.login_attempts[username].append(attempt)
        
        # 只保留最近100次尝试记录
        if len(self.login_attempts[username]) > 100:
            self.login_attempts[username] = self.login_attempts[username][-100:]
    
    async def create_user(self, username: str, password: str, email: str, 
                         permissions: List[str] = None) -> User:
        """创建用户"""
        # 验证密码强度
        if not self._validate_password_strength(password):
            raise ValueError("密码不符合安全要求")
        
        # 检查用户名是否已存在
        async with self.session_factory() as session:
            result = await session.execute(
                select(User).where(User.username == username)
            )
            if result.scalar_one_or_none():
                raise ValueError("用户名已存在")
            
            # 创建用户
            user = User(
                username=username,
                password_hash=self._hash_password(password),
                email=email,
                permissions=permissions or ["read"],
                is_active=True,
                created_at=datetime.utcnow()
            )
            
            session.add(user)
            await session.commit()
            await session.refresh(user)
            
            return user
    
    def _validate_password_strength(self, password: str) -> bool:
        """验证密码强度"""
        if len(password) < self.config.auth.min_password_length:
            return False
        
        if self.config.auth.require_uppercase and not any(c.isupper() for c in password):
            return False
        
        if self.config.auth.require_lowercase and not any(c.islower() for c in password):
            return False
        
        if self.config.auth.require_numbers and not any(c.isdigit() for c in password):
            return False
        
        if self.config.auth.require_special_chars and not any(c in "!@#$%^&*()_+-=[]{}|;:,.<>?" for c in password):
            return False
        
        return True
    
    async def generate_api_key(self, user_id: str) -> str:
        """为用户生成API Key"""
        api_key = secrets.token_urlsafe(32)
        
        async with self.session_factory() as session:
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(api_key=api_key)
            )
            await session.commit()
        
        return api_key
    
    async def get_user_by_id(self, user_id: str) -> Optional[User]:
        """根据ID获取用户"""
        async with self.session_factory() as session:
            result = await session.execute(
                select(User).where(User.id == user_id)
            )
            return result.scalar_one_or_none()
    
    async def get_user_by_username(self, username: str) -> Optional[User]:
        """根据用户名获取用户"""
        async with self.session_factory() as session:
            result = await session.execute(
                select(User).where(User.username == username)
            )
            return result.scalar_one_or_none()
    
    async def list_users(self) -> List[User]:
        """列出所有用户"""
        async with self.session_factory() as session:
            result = await session.execute(select(User))
            return result.scalars().all()
    
    async def update_user_permissions(self, user_id: str, permissions: List[str]):
        """更新用户权限"""
        async with self.session_factory() as session:
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(permissions=permissions)
            )
            await session.commit()
    
    async def deactivate_user(self, user_id: str):
        """停用用户"""
        async with self.session_factory() as session:
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(is_active=False)
            )
            await session.commit()
    
    async def activate_user(self, user_id: str):
        """激活用户"""
        async with self.session_factory() as session:
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(is_active=True)
            )
            await session.commit()
    
    async def change_password(self, user_id: str, old_password: str, new_password: str):
        """修改密码"""
        async with self.session_factory() as session:
            result = await session.execute(
                select(User).where(User.id == user_id)
            )
            user = result.scalar_one_or_none()
            
            if not user or not self._verify_password(old_password, user.password_hash):
                raise AuthenticationError("原密码错误")
            
            # 验证新密码强度
            if not self._validate_password_strength(new_password):
                raise ValueError("新密码不符合安全要求")
            
            # 更新密码
            await session.execute(
                update(User)
                .where(User.id == user_id)
                .values(
                    password_hash=self._hash_password(new_password),
                    password_changed_at=datetime.utcnow()
                )
            )
            await session.commit()
    
    async def get_backend_auth(self, user: User) -> str:
        """获取后端认证信息"""
        import base64
        
        # 这里应该根据用户配置返回相应的认证信息
        # 可以从用户配置或系统配置中获取
        credentials = f"{user.username}:password"
        return base64.b64encode(credentials.encode()).decode()
    
    def _check_rate_limit(self, client_ip: str) -> bool:
        """检查请求频率限制"""
        if not self.config.security.rate_limit_enabled:
            return True
        
        now = time.time()
        window_start = now - self.config.security.rate_limit_window
        
        if client_ip not in self.rate_limit_cache:
            self.rate_limit_cache[client_ip] = []
        
        # 清理过期的请求记录
        self.rate_limit_cache[client_ip] = [
            req_time for req_time in self.rate_limit_cache[client_ip]
            if req_time > window_start
        ]
        
        # 检查是否超过限制
        if len(self.rate_limit_cache[client_ip]) >= self.config.security.rate_limit_requests:
            return False
        
        # 记录当前请求
        self.rate_limit_cache[client_ip].append(now)
        return True
    
    async def check_rate_limit(self, client_ip: str) -> bool:
        """检查速率限制（异步版本）"""
        return self._check_rate_limit(client_ip)
    
    async def get_user_sessions(self, user_id: str) -> List[UserSession]:
        """获取用户会话"""
        async with self.session_factory() as session:
            result = await session.execute(
                select(UserSession).where(UserSession.user_id == user_id)
            )
            return result.scalars().all()
    
    async def revoke_user_session(self, session_id: str):
        """撤销用户会话"""
        async with self.session_factory() as session:
            await session.execute(
                delete(UserSession).where(UserSession.id == session_id)
            )
            await session.commit()
        
        # 从内存中移除
        self.active_sessions.pop(session_id, None)
    
    async def revoke_all_user_sessions(self, user_id: str):
        """撤销用户所有会话"""
        async with self.session_factory() as session:
            await session.execute(
                delete(UserSession).where(UserSession.user_id == user_id)
            )
            await session.commit()
        
        # 从内存中移除
        sessions_to_remove = [
            sid for sid, session in self.active_sessions.items()
            if session.user_id == user_id
        ]
        for sid in sessions_to_remove:
            self.active_sessions.pop(sid, None)
    
    async def cleanup_expired_sessions(self):
        """清理过期会话"""
        while True:
            try:
                now = datetime.utcnow()
                
                async with self.session_factory() as session:
                    # 删除数据库中的过期会话
                    await session.execute(
                        delete(UserSession).where(UserSession.expires_at < now)
                    )
                    await session.commit()
                
                # 清理内存中的过期会话
                expired_sessions = [
                    sid for sid, session in self.active_sessions.items()
                    if session.expires_at < now
                ]
                for sid in expired_sessions:
                    self.active_sessions.pop(sid, None)
                
                # 清理过期的登录尝试记录
                cutoff_time = now - timedelta(hours=24)
                for username in list(self.login_attempts.keys()):
                    self.login_attempts[username] = [
                        attempt for attempt in self.login_attempts[username]
                        if attempt.timestamp > cutoff_time
                    ]
                    
                    # 如果没有记录了，删除该用户
                    if not self.login_attempts[username]:
                        del self.login_attempts[username]
                
                await asyncio.sleep(300)  # 5分钟执行一次
                
            except Exception as e:
                print(f"清理过期会话时出错: {e}")
                await asyncio.sleep(60)
    
    async def health_check(self) -> bool:
        """健康检查"""
        try:
            async with self.session_factory() as session:
                result = await session.execute(select(User).limit(1))
                return True
        except Exception:
            return False
    
    async def check_database(self) -> bool:
        """检查数据库连接"""
        try:
            async with self.session_factory() as session:
                await session.execute("SELECT 1")
                return True
        except Exception:
            return False
    
    async def shutdown(self):
        """关闭认证管理器"""
        # 清理资源
        self.active_sessions.clear()
        self.login_attempts.clear()
        self.rate_limit_cache.clear()
