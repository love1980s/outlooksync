import unittest
from pathlib import Path


class PackagingContractTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
