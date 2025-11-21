"""
配置管理器
支持YAML配置文件、环境变量、配置验证和默认值处理
"""

import os
import yaml
import logging
from pathlib import Path
from typing import Dict, Any, Optional, List, Union
from dataclasses import dataclass, field
import json
import re
from cryptography.fernet import Fernet
import base64


@dataclass
class ConfigValidationError(Exception):
    """配置验证错误"""
    message: str
    field_path: str = ""
    
    def __str__(self):
        if self.field_path:
            return f"配置验证错误在字段 '{self.field_path}': {self.message}"
        return f"配置验证错误: {self.message}"


class ConfigValidator:
    """配置验证器"""
    
    @staticmethod
    def validate_required_fields(config: Dict[str, Any], required_fields: List[str], prefix: str = "") -> None:
        """验证必需字段"""
        for field_path in required_fields:
            if not ConfigValidator._check_field_exists(config, field_path):
                raise ConfigValidationError(f"必需字段不存在", field_path=field_path)
    
    @staticmethod
    def _check_field_exists(config: Dict[str, Any], field_path: str) -> bool:
        """检查字段是否存在"""
        parts = field_path.split('.')
        current = config
        
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return False
        
        return current is not None
    
    @staticmethod
    def validate_type(value: Any, expected_type: type, field_path: str) -> None:
        """验证字段类型"""
        if not isinstance(value, expected_type):
            raise ConfigValidationError(
                f"字段类型错误，期望 {expected_type.__name__}，实际 {type(value).__name__}",
                field_path
            )
    
    @staticmethod
    def validate_range(value: Union[int, float], min_val: Optional[Union[int, float]] = None, 
                      max_val: Optional[Union[int, float]] = None, field_path: str = "") -> None:
        """验证数值范围"""
        if min_val is not None and value < min_val:
            raise ConfigValidationError(f"值 {value} 小于最小值 {min_val}", field_path)
        if max_val is not None and value > max_val:
            raise ConfigValidationError(f"值 {value} 大于最大值 {max_val}", field_path)


class EnvironmentSubstitutor:
    """环境变量替换器"""
    
    @staticmethod
    def substitute_env_vars(config: Dict[str, Any]) -> Dict[str, Any]:
        """递归替换配置中的环境变量"""
        if isinstance(config, dict):
            return {k: EnvironmentSubstitutor.substitute_env_vars(v) for k, v in config.items()}
        elif isinstance(config, list):
            return [EnvironmentSubstitutor.substitute_env_vars(item) for item in config]
        elif isinstance(config, str):
            return EnvironmentSubstitutor._replace_env_vars(config)
        else:
            return config
    
    @staticmethod
    def _replace_env_vars(text: str) -> str:
        """替换字符串中的环境变量 ${VAR_NAME}"""
        def replacer(match):
            var_name = match.group(1)
            return os.getenv(var_name, match.group(0))
        
        return re.sub(r'\$\{([^}]+)\}', replacer, text)


class ConfigEncryption:
    """配置加密器"""
    
    def __init__(self, key: Optional[bytes] = None):
        if key is None:
            key = os.getenv('CONFIG_ENCRYPTION_KEY')
            if not key:
                # 生成新的加密密钥
                key = Fernet.generate_key()
                logging.warning("生成了新的配置加密密钥，请设置环境变量 CONFIG_ENCRYPTION_KEY 来持久化")
            else:
                key = key.encode()
        
        self.cipher = Fernet(key)
    
    def encrypt(self, text: str) -> str:
        """加密文本"""
        encrypted = self.cipher.encrypt(text.encode())
        return base64.b64encode(encrypted).decode()
    
    def decrypt(self, encrypted_text: str) -> str:
        """解密文本"""
        encrypted_bytes = base64.b64decode(encrypted_text.encode())
        decrypted = self.cipher.decrypt(encrypted_bytes)
        return decrypted.decode()


class ConfigManager:
    """配置管理器"""
    
    # 默认配置
    DEFAULT_CONFIG = {
        'app': {
            'name': 'OutlookCalendarSync',
            'version': '1.0.0',
            'debug': False,
            'environment': 'production'
        },
        'logging': {
            'level': 'INFO',
            'format': '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            'file': {
                'enabled': True,
                'path': 'logs',
                'filename': 'calendar_sync.log',
                'max_bytes': 10485760,
                'backup_count': 5
            },
            'console': {
                'enabled': True,
                'colored': True
            },
            'structured': True
        },
        'microsoft_graph': {
            'client_id': '',
            'client_secret': '',
            'tenant_id': '',
            'redirect_uri': 'http://localhost:8080/callback',
            'scope': [
                'https://graph.microsoft.com/Calendars.Read',
                'https://graph.microsoft.com/Calendars.ReadWrite',
                'https://graph.microsoft.com/User.Read'
            ],
            'rate_limit': {
                'requests_per_second': 5,
                'retry_attempts': 3,
                'retry_delay': 1
            }
        },
        'local_calendar': {
            'server': {
                'url': '',
                'username': '',
                'password': ''
            },
            'sync': {
                'interval': 300,
                'batch_size': 100,
                'conflict_resolution': 'latest_modified'
            },
            'filters': {
                'include_categories': [],
                'exclude_categories': [],
                'date_range_days': 365
            }
        },
        'sync_strategy': {
            'direction': 'bi_directional',
            'conflict_handling': {
                'enabled': True,
                'strategy': 'ask_user',
                'timeout_seconds': 30
            },
            'incremental_sync': {
                'enabled': True,
                'max_changes': 1000,
                'checkpoint_file': 'sync_checkpoint.json'
            }
        },
        'database': {
            'type': 'sqlite',
            'path': 'data/calendar_sync.db',
            'pool': {
                'min_connections': 1,
                'max_connections': 10,
                'connection_timeout': 30
            }
        },
        'web_ui': {
            'enabled': True,
            'host': '0.0.0.0',
            'port': 8080,
            'secret_key': '',
            'cors_enabled': True,
            'authentication': {
                'enabled': True,
                'method': 'session',
                'session_timeout': 3600
            }
        },
        'notifications': {
            'email': {
                'enabled': False,
                'smtp_server': '',
                'smtp_port': 587,
                'username': '',
                'password': '',
                'from_address': '',
                'to_addresses': []
            },
            'system': {
                'enabled': True,
                'level': 'INFO'
            }
        },
        'advanced': {
            'cache': {
                'enabled': True,
                'ttl': 3600,
                'type': 'memory'
            },
            'monitoring': {
                'enabled': True,
                'metrics_interval': 60,
                'log_slow_queries': True,
                'slow_query_threshold': 1.0
            },
            'security': {
                'encrypt_secrets': True,
                'certificate_verify': True,
                'max_login_attempts': 5,
                'lockout_duration': 300
            }
        },
        'environment_overrides': {
            'development': {
                'app': {'debug': True},
                'logging': {'level': 'DEBUG'},
                'web_ui': {'host': '127.0.0.1', 'cors_enabled': False}
            },
            'testing': {
                'app': {'debug': True},
                'database': {'path': 'data/test_calendar_sync.db'},
                'web_ui': {'enabled': False}
            },
            'production': {
                'logging': {'level': 'WARNING'},
                'notifications': {'system': {'enabled': True, 'level': 'ERROR'}}
            }
        }
    }
    
    def __init__(self, config_path: Optional[str] = None, auto_reload: bool = True):
        """
        初始化配置管理器
        
        Args:
            config_path: 配置文件路径
            auto_reload: 是否自动重载配置
        """
        self.config_path = config_path or os.getenv('CONFIG_PATH', 'config.yaml')
        self.auto_reload = auto_reload
        self._config = {}
        self._file_watchers = {}
        self._encryption = ConfigEncryption()
        
        self.load_config()
        
        if auto_reload:
            self._setup_file_watcher()
    
    def load_config(self) -> None:
        """加载配置文件"""
        try:
            # 首先加载默认配置
            self._config = self._deep_copy(self.DEFAULT_CONFIG)
            
            # 加载并合并配置文件
            if os.path.exists(self.config_path):
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    file_config = yaml.safe_load(f)
                
                if file_config:
                    self._deep_merge(self._config, file_config)
            
            # 环境变量替换
            self._config = EnvironmentSubstitutor.substitute_env_vars(self._config)
            
            # 应用环境覆盖
            self._apply_environment_overrides()
            
            # 解密敏感配置
            self._decrypt_sensitive_config()
            
            # 验证配置
            self.validate_config()
            
            logging.info(f"配置加载成功: {self.config_path}")
            
        except Exception as e:
            logging.error(f"配置加载失败: {e}")
            raise ConfigValidationError(f"配置加载失败: {e}")
    
    def _deep_copy(self, obj: Any) -> Any:
        """深度复制对象"""
        if isinstance(obj, dict):
            return {k: self._deep_copy(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._deep_copy(item) for item in obj]
        else:
            return obj
    
    def _deep_merge(self, base: Dict[str, Any], override: Dict[str, Any]) -> None:
        """深度合并字典"""
        for key, value in override.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                self._deep_merge(base[key], value)
            else:
                base[key] = self._deep_copy(value)
    
    def _apply_environment_overrides(self) -> None:
        """应用环境特定配置覆盖"""
        env = os.getenv('APP_ENVIRONMENT', 'production')
        overrides = self._config.get('environment_overrides', {}).get(env, {})
        
        if overrides:
            self._deep_merge(self._config, overrides)
    
    def _decrypt_sensitive_config(self) -> None:
        """解密敏感配置信息"""
        if not self._config.get('advanced', {}).get('security', {}).get('encrypt_secrets', False):
            return
        
        sensitive_fields = [
            'microsoft_graph.client_secret',
            'local_calendar.server.password',
            'web_ui.secret_key',
            'notifications.email.password'
        ]
        
        for field_path in sensitive_fields:
            try:
                value = self.get(field_path)
                if isinstance(value, str) and value.startswith('encrypted:'):
                    encrypted_value = value[10:]  # 移除 'encrypted:' 前缀
                    decrypted = self._encryption.decrypt(encrypted_value)
                    self.set(field_path, decrypted)
            except Exception as e:
                logging.warning(f"无法解密字段 {field_path}: {e}")
    
    def _setup_file_watcher(self) -> None:
        """设置文件监控器"""
        if os.path.exists(self.config_path):
            self._file_watchers[self.config_path] = os.path.getmtime(self.config_path)
    
    def _check_config_reload(self) -> bool:
        """检查配置是否需要重载"""
        if not self.auto_reload:
            return False
        
        if self.config_path not in self._file_watchers:
            return False
        
        try:
            current_mtime = os.path.getmtime(self.config_path)
            return current_mtime != self._file_watchers[self.config_path]
        except OSError:
            return False
    
    def reload_if_changed(self) -> bool:
        """如果配置文件已更改则重载"""
        if self._check_config_reload():
            logging.info("检测到配置文件更改，正在重载...")
            self.load_config()
            return True
        return False
    
    def get(self, key_path: str, default: Any = None) -> Any:
        """
        获取配置值
        
        Args:
            key_path: 配置键路径，如 'app.name' 或 'logging.level'
            default: 默认值
        
        Returns:
            配置值或默认值
        """
        # 检查是否需要重载配置
        self.reload_if_changed()
        
        parts = key_path.split('.')
        current = self._config
        
        for part in parts:
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return default
        
        return current
    
    def set(self, key_path: str, value: Any) -> None:
        """
        设置配置值
        
        Args:
            key_path: 配置键路径
            value: 配置值
        """
        parts = key_path.split('.')
        current = self._config
        
        # 导航到父级字典
        for part in parts[:-1]:
            if part not in current:
                current[part] = {}
            current = current[part]
        
        # 设置值
        current[parts[-1]] = value
    
    def get_section(self, section: str) -> Dict[str, Any]:
        """获取整个配置段"""
        return self.get(section, {})
    
    def validate_config(self) -> None:
        """验证配置"""
        validator = ConfigValidator()
        
        # 验证必需字段
        required_fields = [
            'app.name',
            'app.version',
            'logging.level',
            'database.type'
        ]
        validator.validate_required_fields(self._config, required_fields)
        
        # 验证类型
        validator.validate_type(self.get('app.debug'), bool, 'app.debug')
        validator.validate_type(self.get('logging.level'), str, 'logging.level')
        validator.validate_type(self.get('web_ui.port'), int, 'web_ui.port')
        
        # 验证范围
        validator.validate_range(
            self.get('web_ui.port', 8080), 
            min_val=1, 
            max_val=65535, 
            field_path='web_ui.port'
        )
        validator.validate_range(
            self.get('local_calendar.sync.interval', 300),
            min_val=1,
            field_path='local_calendar.sync.interval'
        )
        
        # 验证日志级别
        valid_levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL']
        level = self.get('logging.level', 'INFO')
        if level not in valid_levels:
            raise ConfigValidationError(f"无效的日志级别: {level}", 'logging.level')
        
        # 验证环境
        valid_environments = ['development', 'production', 'testing']
        environment = self.get('app.environment', 'production')
        if environment not in valid_environments:
            raise ConfigValidationError(f"无效的环境: {environment}", 'app.environment')
        
        logging.info("配置验证通过")
    
    def to_dict(self) -> Dict[str, Any]:
        """返回配置字典的副本（敏感字段已过滤）"""
        return self._deep_copy(self._filter_sensitive_data(self._config))
    
    def to_json(self, indent: int = 2) -> str:
        """返回配置JSON字符串"""
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)
    
    def _filter_sensitive_data(self, config: Dict[str, Any]) -> Dict[str, Any]:
        """过滤敏感数据"""
        sensitive_keys = ['password', 'secret', 'key', 'token']
        filtered = {}
        
        for key, value in config.items():
            if isinstance(value, dict):
                filtered[key] = self._filter_sensitive_data(value)
            elif isinstance(key, str) and any(sensitive in key.lower() for sensitive in sensitive_keys):
                filtered[key] = "***FILTERED***"
            else:
                filtered[key] = value
        
        return filtered
    
    def export_config_template(self, output_path: str) -> None:
        """导出配置模板文件"""
        template_config = {
            'app': {
                'name': 'OutlookCalendarSync',
                'version': '1.0.0',
                'debug': False,
                'environment': 'production'
            },
            'logging': {
                'level': 'INFO',
                'format': '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                'file': {
                    'enabled': True,
                    'path': 'logs',
                    'filename': 'calendar_sync.log',
                    'max_bytes': 10485760,
                    'backup_count': 5
                },
                'console': {
                    'enabled': True,
                    'colored': True
                },
                'structured': True
            },
            'microsoft_graph': {
                'client_id': '${MS_GRAPH_CLIENT_ID}',
                'client_secret': '${MS_GRAPH_CLIENT_SECRET}',
                'tenant_id': '${MS_GRAPH_TENANT_ID}',
                'redirect_uri': 'http://localhost:8080/callback',
                'scope': [
                    'https://graph.microsoft.com/Calendars.Read',
                    'https://graph.microsoft.com/Calendars.ReadWrite',
                    'https://graph.microsoft.com/User.Read'
                ]
            },
            'local_calendar': {
                'server': {
                    'url': '${CALDAV_SERVER_URL}',
                    'username': '${CALDAV_USERNAME}',
                    'password': '${CALDAV_PASSWORD}'
                },
                'sync': {
                    'interval': 300,
                    'batch_size': 100,
                    'conflict_resolution': 'latest_modified'
                }
            }
        }
        
        with open(output_path, 'w', encoding='utf-8') as f:
            yaml.dump(template_config, f, default_flow_style=False, allow_unicode=True)
        
        logging.info(f"配置模板已导出到: {output_path}")


# 全局配置管理器实例
_config_manager: Optional[ConfigManager] = None


def get_config_manager() -> ConfigManager:
    """获取全局配置管理器实例"""
    global _config_manager
    if _config_manager is None:
        _config_manager = ConfigManager()
    return _config_manager


def get_config(key_path: str, default: Any = None) -> Any:
    """便捷函数：获取配置值"""
    return get_config_manager().get(key_path, default)


if __name__ == "__main__":
    # 测试配置管理器
    config_manager = ConfigManager()
    
    print("=== 配置管理测试 ===")
    print(f"应用名称: {config_manager.get('app.name')}")
    print(f"调试模式: {config_manager.get('app.debug')}")
    print(f"日志级别: {config_manager.get('logging.level')}")
    print(f"Web UI端口: {config_manager.get('web_ui.port')}")
    
    # 导出配置模板
    config_manager.export_config_template('config_template.yaml')
    
    print("\n=== 配置验证完成 ===")