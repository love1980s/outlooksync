import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


POWERSHELL = shutil.which("powershell.exe") or shutil.which("pwsh")
INSTALLER = Path("integrations/outlooksync-agent/install-agent-integrations.ps1").resolve()
UNINSTALLER = Path("integrations/outlooksync-agent/uninstall-agent-integrations.ps1").resolve()


@unittest.skipUnless(POWERSHELL, "PowerShell is required")
class AgentInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.codex = self.root / "codex"
        self.codex.mkdir()
        self.codex_config = self.codex / "config.toml"
        self.original_codex = '[mcp_servers.other]\ncommand = "other"\n'
        self.codex_config.write_text(self.original_codex, encoding="utf-8")
        self.doubao = self.root / "doubao"
        self.antigravity = self.root / "antigravity"
        self.antigravity.mkdir()
        self.antigravity_config = self.root / "gemini" / "mcp_config.json"
        self.antigravity_config.parent.mkdir()
        self.original_antigravity = {"mcpServers": {"other": {"command": "other"}}}
        self.antigravity_config.write_text(json.dumps(self.original_antigravity), encoding="utf-8")
        self.state = self.root / "state"
        self.mcp = self.root / "OutlookSyncMCP.exe"
        self.mcp.write_bytes(b"test executable")

    def tearDown(self):
        self.temp.cleanup()

    def install(self, what_if=False):
        arguments = [
            POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INSTALLER),
            "-Targets", "Codex,Doubao,Antigravity",
            "-DoubaoWorkspace", str(self.doubao),
            "-AntigravityWorkspace", str(self.antigravity),
            "-McpExecutable", str(self.mcp),
            "-CodexRoot", str(self.codex),
            "-AntigravityConfig", str(self.antigravity_config),
            "-StateRoot", str(self.state),
        ]
        if what_if:
            arguments.append("-WhatIf")
        return subprocess.run(arguments, capture_output=True, text=True, encoding="utf-8", timeout=30)

    def test_what_if_has_no_side_effects(self):
        result = self.install(what_if=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.codex / "skills" / "outlook-office").exists())
        self.assertFalse((self.doubao / ".user_skills" / "outlook-office").exists())
        self.assertFalse(self.state.exists())
        self.assertEqual(self.codex_config.read_text(encoding="utf-8"), self.original_codex)

    def test_install_is_idempotent_and_uninstall_restores_configs(self):
        first = self.install()
        self.assertEqual(first.returncode, 0, first.stderr)
        for skill in (
            self.codex / "skills" / "outlook-office",
            self.doubao / ".user_skills" / "outlook-office",
            self.antigravity / ".agents" / "skills" / "outlook-office",
        ):
            self.assertTrue((skill / "SKILL.md").exists())
            self.assertTrue((skill / "client" / "outlook_client.py").exists())
        self.assertIn("mcp_servers.outlooksync", self.codex_config.read_text(encoding="utf-8-sig"))
        antigravity = json.loads(self.antigravity_config.read_text(encoding="utf-8-sig"))
        self.assertEqual(antigravity["mcpServers"]["other"]["command"], "other")
        self.assertEqual(antigravity["mcpServers"]["outlooksync"]["args"], ["--mcp"])

        second = self.install()
        self.assertEqual(second.returncode, 0, second.stderr)
        manifest = json.loads((self.state / "install-manifest.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(len(manifest["targets"]), 3)
        self.assertTrue(all(target.get("unchanged") for target in manifest["targets"]))

        uninstall = subprocess.run(
            [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(UNINSTALLER), "-StateRoot", str(self.state)],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(uninstall.returncode, 0, uninstall.stderr)
        self.assertEqual(self.codex_config.read_text(encoding="utf-8-sig"), self.original_codex)
        self.assertEqual(json.loads(self.antigravity_config.read_text(encoding="utf-8-sig")), self.original_antigravity)
        self.assertFalse((self.doubao / ".user_skills" / "outlook-office").exists())

    def test_missing_doubao_path_does_not_block_other_targets(self):
        result = subprocess.run(
            [
                POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INSTALLER),
                "-Targets", "Codex,Doubao", "-McpExecutable", str(self.mcp),
                "-CodexRoot", str(self.codex), "-StateRoot", str(self.state),
            ],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        self.assertEqual(result.returncode, 1)
        self.assertTrue((self.codex / "skills" / "outlook-office" / "SKILL.md").exists())
        manifest = json.loads((self.state / "install-manifest.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(manifest["failures"][0]["agent"], "Doubao")


if __name__ == "__main__":
    unittest.main()
