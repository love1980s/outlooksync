import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from src.app_paths import AppPaths
from src.outlook_reader import OutlookEvent
from src.storage import Storage
from src.sync_engine import SyncEngine


class SyncEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.paths = AppPaths(root=root / "runtime", source_root=root)
        self.storage = Storage(self.paths.database_file)
        self.config = {
            "outlook": {
                "profile_name": "",
                "sync_days_past": 30,
                "sync_days_future": 90,
            },
            "target": {
                "provider": "generic",
                "caldav_url": "https://example.invalid",
                "username": "user",
                "password": "secret",
                "calendar_name": "",
            },
            "sync": {"interval_minutes": 30},
        }
        self.outlook_patch = patch("src.sync_engine.OutlookReader")
        self.caldav_patch = patch("src.sync_engine.CalDAVClient")
        self.outlook_class = self.outlook_patch.start()
        self.caldav_class = self.caldav_patch.start()
        self.outlook = self.outlook_class.return_value
        self.caldav = self.caldav_class.return_value
        self.caldav.connect.return_value = True
        self.caldav.get_events.return_value = []

    def tearDown(self):
        self.outlook_patch.stop()
        self.caldav_patch.stop()
        self.temp.cleanup()

    def _event(self):
        now = datetime.now()
        return OutlookEvent(
            subject="Test",
            start=now,
            end=now + timedelta(hours=1),
            location="Room",
            body="Body",
            entry_id="outlook-1",
            last_modified=now,
        )

    def test_create_returns_structured_result(self):
        self.outlook.get_events.return_value = [self._event()]
        self.caldav.add_event.return_value = "target-1"
        result = SyncEngine(
            self.config, paths=self.paths, storage=self.storage
        ).run_sync()
        self.assertEqual(result.status, "success")
        self.assertEqual(result.created, 1)
        self.assertEqual(self.storage.latest_sync_result()["created"], 1)

    def test_outlook_failure_never_attempts_delete(self):
        self.outlook.get_events.return_value = None
        result = SyncEngine(
            self.config, paths=self.paths, storage=self.storage
        ).run_sync()
        self.assertEqual(result.status, "failed")
        self.caldav.delete_event.assert_not_called()

    def test_unchanged_mapping_is_skipped(self):
        event = self._event()
        engine = SyncEngine(self.config, paths=self.paths, storage=self.storage)
        content_hash = engine._calculate_event_hash(event)
        self.storage.put_mapping(event.entry_id, "target-1", content_hash)
        engine.mapper.load()
        self.outlook.get_events.return_value = [event]
        result = engine.run_sync()
        self.assertEqual(result.skipped, 1)
        self.caldav.update_event.assert_not_called()


if __name__ == "__main__":
    unittest.main()
