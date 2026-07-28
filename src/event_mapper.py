import json
import logging
import shutil
from pathlib import Path
from typing import Dict, Optional

from .storage import Storage

logger = logging.getLogger(__name__)

class EventMapper:
    def __init__(
        self,
        state_file: str | None = None,
        storage: Storage | None = None,
        backup_dir: str | Path | None = None,
    ):
        self.state_file = Path(state_file) if state_file else None
        self.storage = storage
        self.backup_dir = Path(backup_dir) if backup_dir else None
        self.mapping: Dict[str, Dict] = {}
        self.load()

    def load(self):
        if self.storage is not None:
            self.mapping = self.storage.get_mappings()
            if not self.mapping:
                self._migrate_legacy_json()
            return
        if self.state_file and self.state_file.exists():
            try:
                with self.state_file.open('r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.mapping = data.get('events', {})
            except Exception as e:
                logger.error(f"Failed to load state file: {e}")
                self.mapping = {}
        else:
            self.mapping = {}

    def save(self):
        if self.storage is not None:
            return
        if self.state_file is None:
            return
        try:
            data = {
                'events': self.mapping,
                'last_sync': str(logging.Formatter.converter())
            }
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            with self.state_file.open('w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save state file: {e}")

    def get_google_id(self, outlook_id: str) -> Optional[str]:
        return self.mapping.get(outlook_id, {}).get('google_uid')

    def get_mapping(self, outlook_id: str) -> Optional[Dict]:
        return self.mapping.get(outlook_id)

    def add_mapping(self, outlook_id: str, google_uid: str, subject_hash: str):
        self.mapping[outlook_id] = {
            'google_uid': google_uid,
            'subject_hash': subject_hash
        }
        if self.storage is not None:
            self.storage.put_mapping(outlook_id, google_uid, subject_hash)
        else:
            self.save()

    def update_mapping(self, outlook_id: str, subject_hash: str):
        if outlook_id in self.mapping:
            self.mapping[outlook_id]['subject_hash'] = subject_hash
            if self.storage is not None:
                self.storage.put_mapping(
                    outlook_id,
                    self.mapping[outlook_id]['google_uid'],
                    subject_hash,
                )
            else:
                self.save()

    def remove_mapping(self, outlook_id: str):
        if outlook_id in self.mapping:
            del self.mapping[outlook_id]
            if self.storage is not None:
                self.storage.remove_mapping(outlook_id)
            else:
                self.save()

    def get_all_outlook_ids(self):
        return list(self.mapping.keys())

    def _migrate_legacy_json(self) -> None:
        if not self.state_file or not self.state_file.exists() or self.storage is None:
            return
        try:
            with self.state_file.open("r", encoding="utf-8") as handle:
                legacy = json.load(handle).get("events", {})
            for outlook_id, value in legacy.items():
                uid = value.get("google_uid")
                content_hash = value.get("subject_hash", "")
                if uid:
                    self.storage.put_mapping(outlook_id, uid, content_hash)
            self.mapping = self.storage.get_mappings()
            if self.backup_dir:
                self.backup_dir.mkdir(parents=True, exist_ok=True)
                destination = self.backup_dir / f"{self.state_file.name}.legacy"
                if not destination.exists():
                    shutil.copy2(self.state_file, destination)
        except Exception as exc:
            logger.error("Failed to migrate legacy state file: %s", exc)
