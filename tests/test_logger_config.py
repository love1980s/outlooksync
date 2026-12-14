import logging
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.logger_config import resolve_log_level, setup_logging


class LoggerConfigTests(unittest.TestCase):
    def setUp(self):
        self.root = logging.getLogger()
        self.original_handlers = list(self.root.handlers)
        self.original_level = self.root.level

    def tearDown(self):
        self._close_owned_handlers()
        self.root.setLevel(self.original_level)

    def _close_owned_handlers(self):
        for handler in list(self.root.handlers):
            if getattr(handler, "_outlooksync_handler", False):
                self.root.removeHandler(handler)
                handler.close()

    def test_rotates_at_small_threshold_and_keeps_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            setup_logging(temp, "rotate.log", max_bytes=220, backup_count=1)
            logger = logging.getLogger("rotation-test")
            for index in range(30):
                logger.info("record-%02d-%s", index, "x" * 60)
            for handler in self.root.handlers:
                handler.flush()

            current = Path(temp) / "rotate.log"
            backup = Path(temp) / "rotate.log.1"
            self.assertTrue(current.is_file())
            self.assertTrue(backup.is_file())
            self.assertIn("record-29", current.read_text(encoding="utf-8"))
            self._close_owned_handlers()

    def test_repeated_setup_does_not_duplicate_owned_handlers_or_output(self):
        with tempfile.TemporaryDirectory() as temp:
            setup_logging(temp, "repeat.log")
            setup_logging(temp, "repeat.log")
            owned = [
                handler
                for handler in self.root.handlers
                if getattr(handler, "_outlooksync_handler", False)
            ]
            self.assertEqual(len(owned), 2)

            logging.getLogger("repeat-test").info("write-once")
            for handler in owned:
                handler.flush()
            content = (Path(temp) / "repeat.log").read_text(encoding="utf-8")
            self.assertEqual(content.count("write-once"), 1)
            self._close_owned_handlers()

    def test_level_resolution_supports_debug_and_invalid_falls_back(self):
        self.assertEqual(resolve_log_level("debug"), logging.DEBUG)
        self.assertEqual(resolve_log_level("INFO"), logging.INFO)
        self.assertEqual(resolve_log_level("not-a-level"), logging.INFO)
        with tempfile.TemporaryDirectory() as temp:
            logger = logging.getLogger("level-test")
            setup_logging(temp, "info.log", level="INFO")
            logger.debug("hidden-debug")
            logger.info("visible-info")
            setup_logging(temp, "debug.log", level="DEBUG")
            logger.debug("visible-debug")
            setup_logging(temp, "invalid.log", level="invalid")
            logger.debug("invalid-hidden-debug")
            logger.info("invalid-visible-info")
            self._close_owned_handlers()

            self.assertNotIn(
                "hidden-debug", (Path(temp) / "info.log").read_text(encoding="utf-8")
            )
            self.assertIn(
                "visible-info", (Path(temp) / "info.log").read_text(encoding="utf-8")
            )
            self.assertIn(
                "visible-debug", (Path(temp) / "debug.log").read_text(encoding="utf-8")
            )
            invalid = (Path(temp) / "invalid.log").read_text(encoding="utf-8")
            self.assertNotIn("invalid-hidden-debug", invalid)
            self.assertIn("invalid-visible-info", invalid)
            self.assertGreater(logging.getLogger("caldav").level, logging.CRITICAL)

    def test_independent_processes_write_separate_log_files(self):
        with tempfile.TemporaryDirectory() as temp:
            code = (
                "import logging,sys; "
                "from src.logger_config import setup_logging; "
                "setup_logging(sys.argv[1],sys.argv[2],max_bytes=512,backup_count=1); "
                "[logging.getLogger('child').info('%s-%d',sys.argv[2],i) "
                "for i in range(20)]"
            )
            processes = [
                subprocess.Popen(
                    [sys.executable, "-c", code, temp, name],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                for name in ("desktop.log", "calendar_sync.log")
            ]
            self.assertEqual([process.wait() for process in processes], [0, 0])
            for name in ("desktop.log", "calendar_sync.log"):
                self.assertTrue((Path(temp) / name).is_file())
                self.assertIn(name, (Path(temp) / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
