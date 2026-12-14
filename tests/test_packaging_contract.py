import unittest
from pathlib import Path


class PackagingContractTests(unittest.TestCase):
    def test_build_checks_packaged_runtime_and_excludes_foreign_icu(self):
        build = Path("build.ps1").read_text(encoding="utf-8")
        spec = Path("outlooksync.spec").read_text(encoding="utf-8")
        self.assertIn('--self-test', build)
        self.assertIn('entry[0].lower() == "icuuc.dll"', spec)
        self.assertIn('"poppler" in entry[1].lower()', spec)

    def test_caldav_lazy_modules_are_declared_for_pyinstaller(self):
        spec = Path("outlooksync.spec").read_text(encoding="utf-8")
        for module in (
            "caldav.davclient",
            "caldav.base_client",
            "caldav.collection",
            "caldav.davobject",
            "caldav.calendarobjectresource",
            "caldav.search",
            "caldav.lib.error",
        ):
            self.assertIn(f'"{module}"', spec)

    def test_packaged_self_test_forces_davclient_resolution(self):
        entrypoint = Path("outlooksync.py").read_text(encoding="utf-8")
        self.assertIn("caldav.DAVClient", entrypoint)

    def test_portable_build_contract(self):
        paths = Path("src/app_paths.py").read_text(encoding="utf-8")
        build = Path("build.ps1").read_text(encoding="utf-8")
        spec = Path("outlooksync.spec").read_text(encoding="utf-8")

        self.assertIn('source_root / "data"', paths)
        self.assertIn("Compress-Archive", build)
        self.assertIn("ZIP_SHA256", build)
        self.assertIn('Join-Path $dataRoot "README.txt"', build)
        self.assertIn('"integrations\\outlooksync-agent"', build)
        self.assertIn('"catalog\\tools.yaml"', build)
        self.assertTrue(Path("deploy-portable.ps1").is_file())
        self.assertIn('"deploy-portable.ps1"', build)
        self.assertNotIn('Join-Path $dataRoot "config.yaml"', build)
        self.assertIn("assets/outlooksync.ico", spec)


if __name__ == "__main__":
    unittest.main()
