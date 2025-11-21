import unittest
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta
import sys
import os

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from src.sync_engine import SyncEngine
from src.outlook_reader import OutlookEvent

class TestSyncEngine(unittest.TestCase):
    def setUp(self):
        self.config = {
            'outlook': {
                'profile_name': 'Test',
                'sync_days_past': 30,
                'sync_days_future': 90
            },
            'target': {
                'provider': 'google',
                'username': 'test@example.com',
                'password': 'password',
                'caldav_url': 'http://example.com'
            },
            'sync': {
                'interval_minutes': 15
            }
        }
        
        # Mock dependencies
        self.outlook_patcher = patch('src.sync_engine.OutlookReader')
        self.caldav_patcher = patch('src.sync_engine.CalDAVClient')
        self.mapper_patcher = patch('src.sync_engine.EventMapper')
        
        self.MockOutlook = self.outlook_patcher.start()
        self.MockCalDAV = self.caldav_patcher.start()
        self.MockMapper = self.mapper_patcher.start()
        
        self.engine = SyncEngine(self.config)
        
        # Setup common mocks
        self.engine.caldav.connect.return_value = True
        self.engine.mapper.mapping = {}
        self.engine.mapper.get_mapping.side_effect = lambda k: self.engine.mapper.mapping.get(k)

    def tearDown(self):
        self.outlook_patcher.stop()
        self.caldav_patcher.stop()
        self.mapper_patcher.stop()

    def test_create_event(self):
        # Setup Outlook event
        now = datetime.now()
        event = OutlookEvent(
            subject="Test Event",
            start=now,
            end=now + timedelta(hours=1),
            location="Test Loc",
            body="Test Body",
            entry_id="OID123",
            last_modified=now
        )
        self.engine.outlook.get_events.return_value = [event]
        self.engine.caldav.add_event.return_value = "GUID123"
        
        # Run sync
        self.engine.run_sync()
        
        # Verify
        self.engine.caldav.add_event.assert_called_once()
        self.engine.mapper.add_mapping.assert_called_with("OID123", "GUID123", self.engine._calculate_event_hash(event))

    def test_update_event(self):
        # Setup Outlook event
        now = datetime.now()
        event = OutlookEvent(
            subject="Updated Event",
            start=now,
            end=now + timedelta(hours=1),
            location="Test Loc",
            body="Test Body",
            entry_id="OID123",
            last_modified=now
        )
        self.engine.outlook.get_events.return_value = [event]
        
        # Setup existing mapping with DIFFERENT hash
        self.engine.mapper.mapping = {
            "OID123": {
                "google_uid": "GUID123",
                "subject_hash": "OLD_HASH"
            }
        }
        self.engine.caldav.update_event.return_value = True
        
        # Run sync
        self.engine.run_sync()
        
        # Verify
        self.engine.caldav.update_event.assert_called_once()
        self.engine.mapper.update_mapping.assert_called()

    def test_no_update_if_same_hash(self):
        # Setup Outlook event
        now = datetime.now()
        event = OutlookEvent(
            subject="Same Event",
            start=now,
            end=now + timedelta(hours=1),
            location="Test Loc",
            body="Test Body",
            entry_id="OID123",
            last_modified=now
        )
        self.engine.outlook.get_events.return_value = [event]
        
        # Calculate hash
        current_hash = self.engine._calculate_event_hash(event)
        
        # Setup existing mapping with SAME hash
        self.engine.mapper.mapping = {
            "OID123": {
                "google_uid": "GUID123",
                "subject_hash": current_hash
            }
        }
        
        # Run sync
        self.engine.run_sync()
        
        # Verify
        self.engine.caldav.update_event.assert_not_called()

    def test_delete_event(self):
        # Setup Outlook returning NO events
        self.engine.outlook.get_events.return_value = []
        
        # Setup existing mapping
        self.engine.mapper.mapping = {
            "OID123": {
                "google_uid": "GUID123",
                "subject_hash": "HASH"
            }
        }
        
        # Mock Google returning the event (so it's in window)
        mock_g_event = MagicMock()
        mock_g_event.instance.components = [MagicMock()]
        mock_g_event.instance.components[0].get.return_value.value = "GUID123"
        self.engine.caldav.get_events.return_value = [mock_g_event]
        
        self.engine.caldav.delete_event.return_value = True
        
        # Run sync
        self.engine.run_sync()
        
        # Verify
        self.engine.caldav.delete_event.assert_called_with("GUID123")
        self.engine.mapper.remove_mapping.assert_called_with("OID123")

if __name__ == '__main__':
    unittest.main()
