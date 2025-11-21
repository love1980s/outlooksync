import unittest
from unittest.mock import MagicMock, patch
from datetime import datetime, timedelta
from src.sync_engine import SyncEngine
from src.outlook_reader import OutlookEvent

class TestSyncEngine(unittest.TestCase):
    def setUp(self):
        self.config = {
            'outlook': {
                'profile_name': 'TestProfile',
                'sync_days_past': 30,
                'sync_days_future': 90
            },
            'synology': {
                'caldav_url': 'http://mock',
                'username': 'user',
                'password': 'pass'
            },
            'sync': {
                'interval_minutes': 15
            }
        }

    @patch('src.sync_engine.OutlookReader')
    @patch('src.sync_engine.CalDAVClient')
    def test_sync_add_new_event(self, MockCalDAV, MockOutlook):
        # Setup Mocks
        mock_outlook = MockOutlook.return_value
        mock_caldav = MockCalDAV.return_value
        
        # Mock Outlook Events
        now = datetime.now()
        event1 = OutlookEvent(
            subject="Meeting A",
            start=now,
            end=now + timedelta(hours=1),
            location="Room 1",
            body="Description",
            entry_id="123",
            last_modified=now
        )
        mock_outlook.get_events.return_value = [event1]
        
        # Mock CalDAV Events (Empty initially)
        mock_caldav.connect.return_value = True
        mock_caldav.get_events.return_value = []
        
        # Run Sync
        engine = SyncEngine(self.config)
        engine.run_sync()
        
        # Verify add_event was called
        mock_caldav.add_event.assert_called_once_with(event1)

    @patch('src.sync_engine.OutlookReader')
    @patch('src.sync_engine.CalDAVClient')
    def test_sync_skip_existing_event(self, MockCalDAV, MockOutlook):
        # Setup Mocks
        mock_outlook = MockOutlook.return_value
        mock_caldav = MockCalDAV.return_value
        
        now = datetime.now()
        event1 = OutlookEvent(
            subject="Meeting A",
            start=now,
            end=now + timedelta(hours=1),
            location="Room 1",
            body="Description",
            entry_id="123",
            last_modified=now
        )
        mock_outlook.get_events.return_value = [event1]
        
        # Mock CalDAV Event (Already exists)
        mock_caldav_event = MagicMock()
        mock_caldav_event.instance.components[0].get.side_effect = lambda k: {
            'summary': "Meeting A",
            'dtstart': MagicMock(dt=now)
        }.get(k)
        
        mock_caldav.connect.return_value = True
        mock_caldav.get_events.return_value = [mock_caldav_event]
        
        # Run Sync
        engine = SyncEngine(self.config)
        engine.run_sync()
        
        # Verify add_event was NOT called
        mock_caldav.add_event.assert_not_called()

if __name__ == '__main__':
    unittest.main()
