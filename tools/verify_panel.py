"""Exercise this application's panel in a hidden-start Windows process."""
import ctypes
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtWidgets import QApplication
from src.desktop_app import MainWindow
from src.app_paths import AppPaths
from src.config_manager import ConfigManager
from src.storage import Storage


def main():
    app = QApplication([])
    with TemporaryDirectory() as tmp:
        paths = AppPaths(Path(tmp), Path.cwd())
        paths.ensure()
        window = MainWindow(paths, ConfigManager(paths), Storage(paths.database_file), MagicMock())
        window.timer.stop()
        window.pending_timer.stop()
        window.hide()
        report = {}
        for scenario in ("hidden_start", "minimized", "closed", "offscreen"):
            if scenario == "minimized":
                window.showMinimized()
            if scenario == "closed":
                window.close()
            if scenario == "offscreen":
                window.move(-30000, -30000)
            app.processEvents()
            window.show_window()
            app.processEvents()
            app.processEvents()
            hwnd = ctypes.c_void_p(int(window.winId()))
            visible = bool(ctypes.windll.user32.IsWindowVisible(hwnd))
            minimized = bool(ctypes.windll.user32.IsIconic(hwnd))
            on_screen = any(s.availableGeometry().intersects(window.frameGeometry()) for s in app.screens())
            report[scenario] = {"visible": visible, "minimized": minimized, "on_screen": on_screen}
        window.hide()
        window.tray.hide()
        print(json.dumps(report))
        return 0 if all(v["visible"] and not v["minimized"] and v["on_screen"] for v in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
