"""Back up the desktop database and clear calendar ID mappings only."""

from datetime import datetime
from pathlib import Path
import sqlite3
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.app_paths import AppPaths


def main() -> int:
    paths = AppPaths.discover()
    paths.ensure()
    if not paths.database_file.exists():
        print("MAPPING_RESET_OK=false")
        print("ERROR=Desktop database does not exist")
        return 1

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = paths.backup_dir / f"app-before-mapping-reset-{timestamp}.db"

    source = sqlite3.connect(paths.database_file)
    destination = sqlite3.connect(backup)
    try:
        source.backup(destination)
        before = source.execute(
            "SELECT COUNT(*) FROM calendar_mapping"
        ).fetchone()[0]
        source.execute("DELETE FROM calendar_mapping")
        source.commit()
        after = source.execute(
            "SELECT COUNT(*) FROM calendar_mapping"
        ).fetchone()[0]
    finally:
        destination.close()
        source.close()

    print("MAPPING_RESET_OK=true")
    print(f"BACKUP={backup}")
    print(f"REMOVED={before}")
    print(f"REMAINING={after}")
    return 0 if after == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
