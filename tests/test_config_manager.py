import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import yaml

from src.app_paths import AppPaths
from src.config_manager import ConfigManager
from src.credential_store import CredentialStore


class ConfigManagerTests(unittest.TestCase):
    def test_user_service_paths_are_shared_across_portable_copies(self):
        with tempfile.TemporaryDirectory() as temp:
            local = Path(temp) / "local"
            with patch.dict("os.environ", {"LOCALAPPDATA": str(local)}):
                first = AppPaths(Path(temp) / "one" / "data", Path(temp) / "one")
                second = AppPaths(Path(temp) / "two" / "data", Path(temp) / "two")
                self.assertEqual(first.service_file, second.service_file)
                self.assertEqual(first.service_lock_file, second.service_lock_file)

    def test_old_config_gets_default_history_retention(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            paths = AppPaths(root=root / "data", source_root=root)
            paths.ensure()
            paths.config_file.write_text(
                "sync:\n  interval_minutes: 15\n",
                encoding="utf-8",
            )

            config = ConfigManager(paths).load()

            self.assertEqual(config["sync"]["history_retention_days"], 90)

    def test_legacy_password_is_migrated_into_portable_yaml(self):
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
            paths = AppPaths(root=root / "runtime", source_root=source)
            manager = ConfigManager(paths)
            config = manager.load()

            self.assertEqual(config["target"]["password"], "legacy-secret")
            self.assertIn(
                "legacy-secret", paths.config_file.read_text(encoding="utf-8")
            )
            backups = list(paths.backup_dir.glob("*"))
            self.assertEqual(len(backups), 1)
            self.assertIn(
                "legacy-secret", backups[0].read_text(encoding="utf-8")
            )

    def test_local_api_token_is_kept_in_portable_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            paths = AppPaths(root=root / "data", source_root=root)
            store = CredentialStore(paths)

            token = store.get_or_create_api_token()

            self.assertEqual(store.get("local-api-token"), token)
            self.assertTrue(paths.credentials_file.is_file())

    def test_secret_free_reads_do_not_erase_saved_password(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            paths = AppPaths(root=root / "data", source_root=root)
            manager = ConfigManager(paths)
            manager.update({"target": {"password": "personal-secret"}})

            public = manager.load(include_secrets=False)
            manager.update({"sync": {"interval_minutes": 45}})

            self.assertEqual(public["target"]["password"], "")
            self.assertEqual(
                manager.load()["target"]["password"], "personal-secret"
            )


if __name__ == "__main__":
    unittest.main()
