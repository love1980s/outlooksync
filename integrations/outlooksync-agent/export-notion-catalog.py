"""Export the non-sensitive repository catalog as Notion-ready JSON."""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path

import yaml


def _json_value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def export_catalog(path: Path) -> dict:
    source = yaml.safe_load(path.read_text(encoding="utf-8"))
    rows = []
    for tool in source["tools"]:
        rows.append(
            {
                "Tool": tool["name"],
                "Version": tool["version"],
                "Purpose": tool["purpose"],
                "Repository": tool["repository"],
                "Transports": tool["transports"],
                "Agents": tool["agents"],
                "Data classification": tool["data_classification"],
                "Permission boundary": tool["permission_boundary"],
                "Verification status": tool["verification"]["status"],
                "Tested at": _json_value(tool["verification"]["tested_at"]),
            }
        )
    return {"schema_version": source["schema_version"], "source": "catalog/tools.yaml", "rows": rows}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, default=Path("catalog/tools.yaml"))
    args = parser.parse_args()
    print(json.dumps(export_catalog(args.catalog), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
