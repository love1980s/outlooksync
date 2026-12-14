from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class SyncResult:
    run_id: str = field(default_factory=lambda: str(uuid4()))
    started_at: str = field(default_factory=utc_now_iso)
    finished_at: str | None = None
    status: str = "running"
    created: int = 0
    updated: int = 0
    deleted: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)

    def finish(self, status: str | None = None) -> "SyncResult":
        self.finished_at = utc_now_iso()
        if status:
            self.status = status
        elif self.failed:
            self.status = "warning" if self.created or self.updated or self.deleted else "failed"
        else:
            self.status = "success"
        return self

    def add_error(self, message: str) -> None:
        self.failed += 1
        self.errors.append(message)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
