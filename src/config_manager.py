from __future__ import annotations

import copy
from typing import Any

import yaml

from .app_paths import AppPaths
from .credential_store import CredentialStore


DEFAULT_CONFIG: dict[str, Any] = {
    "outlook": {
        "profile_name": "",
        "sync_days_past": 30,
        "sync_days_future": 90,
    },
    "target": {
        "provider": "google",
        "caldav_url": "",
        "username": "",
        "calendar_name": "",
    },
    "sync": {"interval_minutes": 30, "log_level": "INFO"},
    "desktop": {"notifications": True, "start_with_windows": False},
    "mail": {
        "default_days": 30,
        "default_limit": 50,
        "attachment_retention_hours": 24,
    },
}


def _merge(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


class ConfigManager:
    def __init__(
        self,
        paths: AppPaths | None = None,
        credentials: CredentialStore | None = None,
    ) -> None:
        self.paths = paths or AppPaths.discover()
        self.credentials = credentials
        self.paths.ensure()

    def _credential_store(self) -> CredentialStore:
        if self.credentials is None:
            self.credentials = CredentialStore()
        return self.credentials

    def migrate_legacy(self) -> None:
        if self.paths.config_file.exists():
            return
        source = next(
            (path for path in self.paths.legacy_config_candidates() if path.exists()),
            None,
        )
        if source is None:
            self.save(DEFAULT_CONFIG)
            return

        with source.open("r", encoding="utf-8") as handle:
            legacy = yaml.safe_load(handle) or {}
        target = legacy.setdefault("target", {})
        password = target.pop("password", "")
        if password:
            self._credential_store().set("caldav", str(password))
        self.save(_merge(DEFAULT_CONFIG, legacy))
        backup = self.paths.backup_dir / f"{source.name}.legacy.sanitized"
        if not backup.exists():
            with backup.open("w", encoding="utf-8") as handle:
                yaml.safe_dump(
                    _merge(DEFAULT_CONFIG, legacy),
                    handle,
                    allow_unicode=True,
                    sort_keys=False,
                )

    def load(self, include_secrets: bool = True) -> dict[str, Any]:
        self.migrate_legacy()
        with self.paths.config_file.open("r", encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle) or {}
        config = _merge(DEFAULT_CONFIG, loaded)
        if include_secrets:
            config["target"]["password"] = self._credential_store().get("caldav") or ""
        return config

    def save(self, config: dict[str, Any]) -> None:
        safe = _merge(DEFAULT_CONFIG, config)
        password = safe.get("target", {}).pop("password", "")
        if password:
            self._credential_store().set("caldav", str(password))
        self.paths.config_file.parent.mkdir(parents=True, exist_ok=True)
        with self.paths.config_file.open("w", encoding="utf-8") as handle:
            yaml.safe_dump(safe, handle, allow_unicode=True, sort_keys=False)

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        config = self.load(include_secrets=False)
        merged = _merge(config, patch)
        self.save(merged)
        return self.load()
