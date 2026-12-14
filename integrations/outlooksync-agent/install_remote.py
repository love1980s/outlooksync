#!/usr/bin/env python3
"""Cross-platform installer for the unified OutlookSync Skill and remote CLI."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def default_skill_dir(target: str) -> Path:
    home = Path.home()
    if target == "codex":
        return home / ".codex" / "skills" / "outlook-office"
    if target == "antigravity":
        return home / ".gemini" / "config" / "skills" / "outlook-office"
    if target == "claude":
        return home / ".claude" / "skills" / "outlook-office"
    raise ValueError("--skill-dir is required when --target custom")


def validate_url(raw_url: str, allow_insecure_http: bool = False) -> str:
    url = raw_url.strip().rstrip("/")
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("Invalid --url value")
    host = (parsed.hostname or "").lower()
    if host not in LOOPBACK_HOSTS and parsed.scheme != "https" and not allow_insecure_http:
        raise ValueError("Remote --url must use https://")
    return url


def install_remote(
    target: str,
    skill_dir: Path | None = None,
    url: str | None = None,
    token: str | None = None,
    config_path: Path | None = None,
    allow_insecure_http: bool = False,
    dry_run: bool = False,
    source_root: Path | None = None,
) -> dict:
    package_root = (source_root or Path(__file__).resolve().parent).resolve()
    skill_source = package_root / "skill" / "outlook-office"
    client_source = package_root / "client"
    if not (skill_source / "SKILL.md").is_file():
        raise FileNotFoundError(f"Missing skill source: {skill_source}")
    if not (client_source / "outlook_client.py").is_file():
        raise FileNotFoundError(f"Missing client source: {client_source}")

    destination = (skill_dir or default_skill_dir(target)).expanduser().resolve()
    configured_url = None
    configured_path = None

    resolved_token = token or os.environ.get("OUTLOOKSYNC_TOKEN")
    if url:
        configured_url = validate_url(url, allow_insecure_http)
        if not resolved_token:
            raise ValueError("Pass --token or set OUTLOOKSYNC_TOKEN when specifying --url")
        configured_path = (
            config_path.expanduser().resolve()
            if config_path
            else (Path.home() / ".config" / "outlooksync" / "client.json")
        )

    if not dry_run:
        if destination.exists():
            shutil.rmtree(destination)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(skill_source, destination)
        shutil.copytree(
            client_source,
            destination / "client",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        if configured_url and configured_path:
            configured_path.parent.mkdir(parents=True, exist_ok=True)
            configured_path.write_text(
                json.dumps({"url": configured_url, "token": resolved_token}, indent=2) + "\n",
                encoding="utf-8",
            )
            if os.name == "posix":
                os.chmod(configured_path, 0o600)

    return {
        "ok": True,
        "dry_run": dry_run,
        "target": target,
        "skill_dir": str(destination),
        "client_script": str(destination / "client" / "outlook_client.py"),
        "configured_url": configured_url,
        "client_config": str(configured_path) if configured_path else None,
        "mcp_endpoint": f"{configured_url}/mcp" if configured_url else None,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Install the unified OutlookSync outlook-office Skill and optional remote client config."
    )
    parser.add_argument(
        "--target",
        choices=("codex", "antigravity", "claude", "custom"),
        default="codex",
    )
    parser.add_argument("--skill-dir", type=Path, help="Custom destination directory for outlook-office skill.")
    parser.add_argument("--url", help="Remote OutlookSync HTTPS base URL.")
    parser.add_argument("--token", help="Authorized Agent Bearer token (or set OUTLOOKSYNC_TOKEN).")
    parser.add_argument("--config-path", type=Path, help="Override ~/.config/outlooksync/client.json.")
    parser.add_argument("--allow-insecure-http", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        result = install_remote(
            target=args.target,
            skill_dir=args.skill_dir,
            url=args.url,
            token=args.token,
            config_path=args.config_path,
            allow_insecure_http=args.allow_insecure_http,
            dry_run=args.dry_run,
        )
        sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        return 0
    except Exception as exc:
        sys.stderr.write(str(exc) + "\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
