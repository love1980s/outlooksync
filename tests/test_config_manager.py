import tempfile
import unittest
from pathlib import Path

import yaml

from src.app_paths import AppPaths
from src.config_manager import ConfigManager


class FakeCredentials:
    def __init__(self):
        self.values = {}

    def get(self, name):
        return self.values.get(name)

    def set(self, name, value):
        self.values[name] = value


class ConfigManagerTests(unittest.TestCase):
    def test_legacy_password_is_migrated_and_never_written_to_yaml_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            (source / "config").mkdir(parents=True)
            legacy = source / "config" / "config.local.yaml"
            legacy.write_text(
                """
outlook:
  profile_name: ""
target:
  provider: google
  username: user@example.com
  password: legacy-secret
sync:
  interval_minutes: 15
""",
                encoding="utf-8",
            )
            credentials = FakeCredentials()
            paths = AppPaths(root=root / "runtime", source_root=source)
            manager = ConfigManager(paths, credentials)
            config = manager.load()

            self.assertEqual(config["target"]["password"], "legacy-secret")
            self.assertEqual(credentials.get("caldav"), "legacy-secret")
            self.assertNotIn(
                "legacy-secret", paths.config_file.read_text(encoding="utf-8")
            )
            backups = list(paths.backup_dir.glob("*"))
            self.assertEqual(len(backups), 1)
            self.assertNotIn(
                "legacy-secret", backups[0].read_text(encoding="utf-8")
            )


if __name__ == "__main__":
    unittest.main()
