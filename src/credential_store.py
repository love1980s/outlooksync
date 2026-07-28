from __future__ import annotations

import secrets


class CredentialStore:
    SERVICE = "OutlookSync"

    def __init__(self) -> None:
        try:
            import keyring
        except ImportError as exc:
            raise RuntimeError(
                "keyring is required for Windows Credential Manager access"
            ) from exc
        self._keyring = keyring

    def get(self, name: str) -> str | None:
        return self._keyring.get_password(self.SERVICE, name)

    def set(self, name: str, value: str) -> None:
        self._keyring.set_password(self.SERVICE, name, value)

    def get_or_create_api_token(self) -> str:
        token = self.get("local-api-token")
        if token:
            return token
        token = secrets.token_urlsafe(48)
        self.set("local-api-token", token)
        return token
