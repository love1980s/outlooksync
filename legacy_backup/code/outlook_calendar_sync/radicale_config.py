"""
Radicale配置管理模块
负责管理Radicale CalDAV服务器的配置文件
"""

import os
import json
import tempfile
from pathlib import Path
from typing import Dict, Any, Optional
from configparser import ConfigParser


class RadicaleConfig:
    """Radicale CalDAV服务器配置管理类"""
    
    def __init__(self, config_dir: str = None):
        """
        初始化Radicale配置管理器
        
        Args:
            config_dir: 配置文件目录，默认为临时目录
        """
        self.config_dir = Path(config_dir) if config_dir else Path(tempfile.gettempdir()) / "radicale_config"
        self.config_file = self.config_dir / "config"
        self.htpasswd_file = self.config_dir / "users"
        
        # 确保配置目录存在
        self.config_dir.mkdir(parents=True, exist_ok=True)
        
        # 默认配置
        self.default_config = self._get_default_config()
        
    def _get_default_config(self) -> Dict[str, Any]:
        """获取默认配置"""
        return {
            'server': {
                'hosts': ['127.0.0.1:5232'],
                'max_connections': 50,
                'timeout': 30,
                'root': '/',
                'ssl': 'False'
            },
            'auth': {
                'type': 'htpasswd',
                'htpasswd_filename': '',
                'htpasswd_encryption': 'bcrypt',
                'delay': 1
            },
            'storage': {
                'type': 'filesystem',
                'filesystem_folder': '',
                'hook': '',
                'max_items': 'None',
                'default_user': 'user',
                'custom_headers': ''
            },
            'logging': {
                'level': 'INFO',
                'mask_passwords': 'True',
                'file': str(self.config_dir / 'radicale.log')
            },
            'rights': {
                'type': 'owner_only',
                'file': ''
            }
        }
    
    def create_config(self, custom_config: Dict[str, Any] = None) -> ConfigParser:
        """
        创建Radicale配置文件
        
        Args:
            custom_config: 自定义配置，覆盖默认配置
            
        Returns:
            ConfigParser对象
        """
        config = ConfigParser()
        
        # 合并默认配置和自定义配置
        merged_config = self._merge_configs(self.default_config, custom_config or {})
        
        # 设置动态路径
        if 'storage' in merged_config:
            storage_folder = self.config_dir / "storage"
            storage_folder.mkdir(exist_ok=True)
            merged_config['storage']['filesystem_folder'] = str(storage_folder)
            
        if 'auth' in merged_config:
            merged_config['auth']['htpasswd_filename'] = str(self.htpasswd_file)
        
        # 转换配置为ConfigParser格式
        for section_name, section_data in merged_config.items():
            config.add_section(section_name)
            for key, value in section_data.items():
                config.set(section_name, key, str(value))
        
        return config
    
    def _merge_configs(self, default: Dict[str, Any], custom: Dict[str, Any]) -> Dict[str, Any]:
        """深度合并配置字典"""
        result = default.copy()
        for key, value in custom.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._merge_configs(result[key], value)
            else:
                result[key] = value
        return result
    
    def save_config(self, config: ConfigParser) -> None:
        """
        保存配置文件到磁盘
        
        Args:
            config: ConfigParser对象
        """
        with open(self.config_file, 'w', encoding='utf-8') as f:
            config.write(f)
    
    def add_user(self, username: str, password: str) -> bool:
        """
        添加用户到htpasswd文件
        
        Args:
            username: 用户名
            password: 密码（明文，函数会进行加密）
            
        Returns:
            是否添加成功
        """
        try:
            from passlib.apps import custom_app_context as pwd_context
            import pwd
            
            # 读取现有用户
            users = {}
            if self.htpasswd_file.exists():
                with open(self.htpasswd_file, 'r') as f:
                    for line in f:
                        line = line.strip()
                        if ':' in line:
                            user, hash_val = line.split(':', 1)
                            users[user] = hash_val
            
            # 添加新用户
            users[username] = pwd_context.hash(password)
            
            # 写入文件
            with open(self.htpasswd_file, 'w') as f:
                for user, hash_val in users.items():
                    f.write(f"{user}:{hash_val}\n")
            
            return True
        except Exception as e:
            print(f"添加用户失败: {e}")
            return False
    
    def remove_user(self, username: str) -> bool:
        """
        从htpasswd文件删除用户
        
        Args:
            username: 用户名
            
        Returns:
            是否删除成功
        """
        try:
            if not self.htpasswd_file.exists():
                return True
                
            users = {}
            with open(self.htpasswd_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if ':' in line:
                        user, hash_val = line.split(':', 1)
                        if user != username:
                            users[user] = hash_val
            
            # 写入文件
            with open(self.htpasswd_file, 'w') as f:
                for user, hash_val in users.items():
                    f.write(f"{user}:{hash_val}\n")
            
            return True
        except Exception as e:
            print(f"删除用户失败: {e}")
            return False
    
    def get_server_url(self, username: str) -> str:
        """
        获取用户的CalDAV服务器URL
        
        Args:
            username: 用户名
            
        Returns:
            CalDAV服务器URL
        """
        return f"http://127.0.0.1:5232/{username}/"
    
    def get_principal_url(self, username: str) -> str:
        """
        获取用户的principal URL
        
        Args:
            username: 用户名
            
        Returns:
            Principal URL
        """
        return f"http://127.0.0.1:5232/{username}/principals/users/{username}/"
    
    def load_config(self) -> Optional[ConfigParser]:
        """
        从磁盘加载现有配置
        
        Returns:
            ConfigParser对象或None（如果文件不存在）
        """
        if not self.config_file.exists():
            return None
            
        config = ConfigParser()
        config.read(self.config_file, encoding='utf-8')
        return config
    
    def validate_config(self, config: ConfigParser) -> bool:
        """
        验证配置文件的有效性
        
        Args:
            config: ConfigParser对象
            
        Returns:
            配置是否有效
        """
        required_sections = ['server', 'auth', 'storage']
        
        for section in required_sections:
            if section not in config.sections():
                return False
        
        # 检查必要的配置项
        if 'hosts' not in config['server']:
            return False
            
        if 'htpasswd_filename' not in config['auth']:
            return False
            
        if 'filesystem_folder' not in config['storage']:
            return False
        
        return True
    
    def get_calendar_path(self, username: str, calendar_name: str) -> str:
        """
        获取日历的完整路径
        
        Args:
            username: 用户名
            calendar_name: 日历名称
            
        Returns:
            日历的完整路径
        """
        safe_name = "".join(c for c in calendar_name if c.isalnum() or c in (' ', '-', '_')).rstrip()
        safe_name = safe_name.replace(' ', '_')
        return f"{username}/calendars/{safe_name}/"
    
    def configure_ios_compatibility(self) -> Dict[str, Any]:
        """
        配置iOS兼容性设置
        
        Returns:
            iOS兼容的配置字典
        """
        return {
            'server': {
                'max_connections': 100,
                'timeout': 60,
                'enable_cors': 'True'
            },
            'auth': {
                'delay': 0.5,  # iOS连接时延迟较短
                'realm': 'CalDAV Server'
            },
            'storage': {
                'memory_size': '10 MB'
            },
            'custom_headers': {
                'Access-Control-Allow-Origin': '*',
                'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
                'Access-Control-Allow-Headers': 'Content-Type, Authorization, Depth'
            }
        }
    
    def export_config_to_json(self) -> str:
        """
        将当前配置导出为JSON格式
        
        Returns:
            JSON格式的配置字符串
        """
        config = self.load_config() or self.create_config()
        
        config_dict = {}
        for section_name in config.sections():
            config_dict[section_name] = dict(config[section_name])
        
        return json.dumps(config_dict, indent=2, ensure_ascii=False)
    
    def get_config_info(self) -> Dict[str, Any]:
        """
        获取配置信息摘要
        
        Returns:
            配置信息字典
        """
        return {
            'config_file': str(self.config_file),
            'htpasswd_file': str(self.htpasswd_file),
            'config_dir': str(self.config_dir),
            'users_count': len(self._get_users()),
            'config_exists': self.config_file.exists()
        }
    
    def _get_users(self) -> list:
        """获取用户列表"""
        if not self.htpasswd_file.exists():
            return []
            
        users = []
        try:
            with open(self.htpasswd_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if ':' in line:
                        username = line.split(':', 1)[0]
                        users.append(username)
        except Exception:
            pass
        
        return users