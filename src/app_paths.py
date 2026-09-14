from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    root: Path
    source_root: Path

    @classmethod
    def discover(cls) -> "AppPaths":
        if getattr(sys, "frozen", False):
            source_root = Path(sys.executable).resolve().parent
        else:
            source_root = Path(__file__).resolve().parent.parent
        configured_root = os.environ.get("OUTLOOKSYNC_DATA_DIR")
        root = (
            Path(configured_root).expanduser().resolve()
            if configured_root
            else source_root / "data"
        )
        return cls(root=root, source_root=source_root)

    @property
    def config_file(self) -> Path:
        return self.root / "config.yaml"

    @property
    def database_file(self) -> Path:
        return self.root / "app.db"

    @property
    def log_dir(self) -> Path:
        return self.root / "logs"

    @property
    def attachment_dir(self) -> Path:
        return self.root / "attachments"

    @property
    def backup_dir(self) -> Path:
        return self.root / "backups"

    @property
    def runtime_file(self) -> Path:
        return self.root / "runtime.json"

    @property
    def lock_file(self) -> Path:
        return self.root / "desktop.lock"

    @property
    def user_state_dir(self) -> Path:
        local_app_data = os.environ.get("LOCALAPPDATA")
        return (Path(local_app_data) / "OutlookSync") if local_app_data else (self.root / ".user-state")

    @property
    def service_file(self) -> Path:
        return self.user_state_dir / "service.json"

    @property
    def service_lock_file(self) -> Path:
        return self.user_state_dir / "service.lock"

    @property
    def credentials_file(self) -> Path:
        return self.root / "credentials.json"

    @property
    def is_portable(self) -> bool:
        return self.root.parent == self.source_root and self.root.name == "data"

    def ensure(self) -> None:
        for path in (
            self.root,
            self.log_dir,
            self.attachment_dir,
            self.backup_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def legacy_config_candidates(self) -> list[Path]:
        candidates = [
            self.source_root / "config" / "config.local.yaml",
            self.source_root / "config" / "config.yaml",
        ]
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data and self.is_portable:
            candidates.insert(
                0, Path(local_app_data) / "OutlookSync" / "config.yaml"
            )
        return [path for path in candidates if path != self.config_file]

    def legacy_state_candidates(self) -> list[Path]:
        candidates = [
            self.source_root / "sync_state.json",
            self.root / "sync_state.json",
        ]
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data and self.is_portable:
            candidates.append(
                Path(local_app_data) / "OutlookSync" / "sync_state.json"
            )
        return candidates
