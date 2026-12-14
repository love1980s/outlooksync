from __future__ import annotations

import argparse
import json
import logging
import multiprocessing
import sys

from src.app_paths import AppPaths
from src.config_manager import ConfigManager
from src.logger_config import setup_logging
from src.models import SyncResult
from src.storage import Storage
from src.version import APP_VERSION


RESULT_PREFIX = "OUTLOOKSYNC_RESULT="


def calendar_worker() -> int:
    paths = AppPaths.discover()
    paths.ensure()
    config = None
    pythoncom = None
    try:
        config = ConfigManager(paths).load()
        sync_config = config.get("sync", {}) or {}
        setup_logging(
            paths.log_dir,
            log_file="calendar_sync.log",
            level=sync_config.get("log_level", "INFO"),
            max_bytes=5 * 1024 * 1024,
            backup_count=3,
        )
        import pythoncom as pythoncom_module

        pythoncom = pythoncom_module
        pythoncom.CoInitialize()
        from src.sync_engine import SyncEngine

        result = SyncEngine(config, paths=paths).run_sync()
    except Exception as exc:
        if config is None:
            setup_logging(
                paths.log_dir,
                log_file="calendar_sync.log",
                level="INFO",
                max_bytes=5 * 1024 * 1024,
                backup_count=3,
            )
        logging.getLogger(__name__).exception("Calendar worker failed")
        result = SyncResult()
        result.add_error(str(exc))
        result.finish("failed")
        try:
            sync_config = (config or {}).get("sync", {}) or {}
            Storage(
                paths.database_file,
                sync_history_days=sync_config.get("history_retention_days", 90),
            ).record_sync_result(result)
        except Exception:
            pass
    finally:
        if pythoncom is not None:
            pythoncom.CoUninitialize()
    if sys.stdout is not None:
        print(RESULT_PREFIX + json.dumps(result.to_dict(), ensure_ascii=False))
    return 0 if result.status in {"success", "warning"} else 1


def main() -> int:
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(description="OutlookSync desktop task center")
    parser.add_argument("--version", action="version", version=f"OutlookSync {APP_VERSION}")
    parser.add_argument("--desktop", action="store_true", help="run tray application")
    parser.add_argument(
        "--calendar-worker", action="store_true", help="run one calendar cycle"
    )
    parser.add_argument("--mcp", action="store_true", help="run stdio mail and calendar MCP bridge")
    parser.add_argument(
        "--self-test", action="store_true", help="verify packaged runtime imports"
    )
    args = parser.parse_args()
    if args.calendar_worker:
        return calendar_worker()
    if args.mcp:
        from mcp_bridge import main as mcp_main

        return mcp_main()
    if args.self_test:
        import caldav
        import pythoncom
        import win32com.client
        from PySide6 import QtCore

        # Access the lazy attribute without making a network request. This is
        # intentionally part of the packaged smoke test because caldav 3.x
        # imports caldav.davclient only when DAVClient is first accessed.
        caldav_client_type = caldav.DAVClient
        if sys.stdout is not None:
            print(
                json.dumps(
                    {
                        "status": "ok",
                        "version": APP_VERSION,
                        "python": sys.version.split()[0],
                        "qt": QtCore.qVersion(),
                        "credential_store": "portable-json",
                        "caldav_client": (
                            f"{caldav_client_type.__module__}."
                            f"{caldav_client_type.__name__}"
                        ),
                    }
                )
            )
        return 0
    from src.desktop_app import run_desktop

    return run_desktop()


if __name__ == "__main__":
    raise SystemExit(main())
