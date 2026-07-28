from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    root: Path
    source_root: Path

    @classmethod
    def discover(cls) -> "AppPaths":
        source_root = Path(__file__).resolve().parent.parent
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            root = Path(local_app_data) / "OutlookSync"
        else:
            root = Path.home() / ".outlooksync"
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

    def ensure(self) -> None:
        for path in (
            self.root,
            self.log_dir,
            self.attachment_dir,
            self.backup_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)

    def legacy_config_candidates(self) -> list[Path]:
        return [
            self.source_root / "config" / "config.local.yaml",
            self.source_root / "config" / "config.yaml",
        ]

    def legacy_state_candidates(self) -> list[Path]:
        return [
            self.source_root / "sync_state.json",
            self.root / "sync_state.json",
        ]
