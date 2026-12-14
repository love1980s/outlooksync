import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


def _load_remote_installer():
    path = Path("integrations/outlooksync-agent/install_remote.py").resolve()
    spec = importlib.util.spec_from_file_location("install_remote", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RemoteInstallerTests(unittest.TestCase):
    def test_dry_run_has_no_side_effects(self):
        installer = _load_remote_installer()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            skill_dest = root / "skills" / "outlook-office"
            cfg_dest = root / "cfg" / "client.json"
            result = installer.install_remote(
                target="custom",
                skill_dir=skill_dest,
                url="https://desktop.tailnet.ts.net/",
                token="osync_test_token",
                config_path=cfg_dest,
                dry_run=True,
            )
            self.assertTrue(result["ok"])
            self.assertTrue(result["dry_run"])
            self.assertEqual(result["configured_url"], "https://desktop.tailnet.ts.net")
            self.assertFalse(skill_dest.exists())
            self.assertFalse(cfg_dest.exists())

    def test_install_copies_unified_skill_and_client_config(self):
        installer = _load_remote_installer()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            skill_dest = root / "skills" / "outlook-office"
            cfg_dest = root / "cfg" / "client.json"
            result = installer.install_remote(
                target="custom",
                skill_dir=skill_dest,
                url="https://desktop.tailnet.ts.net",
                token="osync_test_token",
                config_path=cfg_dest,
                dry_run=False,
            )
            self.assertTrue(result["ok"])
            self.assertTrue((skill_dest / "SKILL.md").is_file())
            self.assertTrue((skill_dest / "references" / "triage-digest.md").is_file())
            self.assertTrue((skill_dest / "references" / "tools.md").is_file())
            self.assertTrue((skill_dest / "references" / "security.md").is_file())
            self.assertTrue((skill_dest / "client" / "outlook_client.py").is_file())
            saved = json.loads(cfg_dest.read_text(encoding="utf-8"))
            self.assertEqual(saved["url"], "https://desktop.tailnet.ts.net")
            self.assertEqual(saved["token"], "osync_test_token")

    def test_rejects_plain_http_for_remote_url(self):
        installer = _load_remote_installer()
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):
                installer.install_remote(
                    target="custom",
                    skill_dir=Path(temp) / "skill",
                    url="http://desktop.tailnet.ts.net",
                    token="osync_test_token",
                    dry_run=True,
                )


if __name__ == "__main__":
    unittest.main()
