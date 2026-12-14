from pathlib import Path
import json

import yaml

from src.tool_contract import TOOL_NAMES


def test_catalog_is_non_sensitive_and_matches_release_contract():
    text = Path("catalog/tools.yaml").read_text(encoding="utf-8")
    catalog = yaml.safe_load(text)
    outlook = next(tool for tool in catalog["tools"] if tool["id"] == "outlooksync")
    assert outlook["version"] == "0.6.0"
    assert outlook["tool_count"] == len(TOOL_NAMES) == 9
    assert {"Codex", "Doubao Work", "Antigravity"} == set(outlook["agents"])
    for forbidden in ("local-api-token", "credentials.json", "password:", "mail_input"):
        assert forbidden not in text


def test_notion_export_contains_only_catalog_fields():
    import importlib.util

    path = Path("integrations/outlooksync-agent/export-notion-catalog.py")
    spec = importlib.util.spec_from_file_location("catalog_export", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    exported = module.export_catalog(Path("catalog/tools.yaml"))
    assert exported["rows"][0]["Tool"] == "OutlookSync"
    assert exported["rows"][0]["Tested at"] == "2026-09-20"
    json.dumps(exported)
    assert "token" not in str(exported).lower()
