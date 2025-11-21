import json
import os
import logging
from typing import Dict, Optional

logger = logging.getLogger(__name__)

class EventMapper:
    def __init__(self, state_file: str):
        self.state_file = state_file
        self.mapping: Dict[str, Dict] = {}
        self.load()

    def load(self):
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, 'r') as f:
                    data = json.load(f)
                    self.mapping = data.get('events', {})
            except Exception as e:
                logger.error(f"Failed to load state file: {e}")
                self.mapping = {}
        else:
            self.mapping = {}

    def save(self):
        try:
            data = {
                'events': self.mapping,
                'last_sync': str(logging.Formatter.converter()) # Just a placeholder timestamp
            }
            # Ensure directory exists
            os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
            
            with open(self.state_file, 'w') as f:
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
        self.save()

    def update_mapping(self, outlook_id: str, subject_hash: str):
        if outlook_id in self.mapping:
            self.mapping[outlook_id]['subject_hash'] = subject_hash
            self.save()

    def remove_mapping(self, outlook_id: str):
        if outlook_id in self.mapping:
            del self.mapping[outlook_id]
            self.save()

    def get_all_outlook_ids(self):
        return list(self.mapping.keys())
