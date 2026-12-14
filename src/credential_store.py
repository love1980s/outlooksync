from __future__ import annotations

import json
import secrets
from pathlib import Path

from .app_paths import AppPaths


class CredentialStore:
    def __init__(self, paths: AppPaths | None = None) -> None:
        self.paths = paths or AppPaths.discover()
        self.path = self.paths.credentials_file

    def get(self, name: str) -> str | None:
        if not self.path.exists():
            return None
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        value = payload.get(name)
        return str(value) if value else None

    def set(self, name: str, value: str) -> None:
        payload = {}
        if self.path.exists():
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                payload = {}
        payload[name] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def get_or_create_api_token(self) -> str:
        token = self.get("local-api-token")
        if token:
            return token
        token = secrets.token_urlsafe(48)
        self.set("local-api-token", token)
        return token

    def rotate_api_token(self) -> str:
        token = secrets.token_urlsafe(48)
        self.set("local-api-token", token)
        return token

    def get_or_create_admin_passcode(self) -> str:
        passcode = self.get("admin-passcode")
        if passcode:
            return passcode
        passcode = secrets.token_urlsafe(18)
        self.set("admin-passcode", passcode)
        return passcode

    def get_or_create_session_secret(self) -> str:
        secret = self.get("admin-session-secret")
        if secret:
            return secret
        secret = secrets.token_urlsafe(32)
        self.set("admin-session-secret", secret)
        return secret
