from unittest.mock import patch

from src.caldav_client import CalDAVClient


def test_missing_password_fails_locally_with_actionable_error():
    client = CalDAVClient("https://example.com/calendar", "user", "")
    with patch("src.caldav_client.caldav.DAVClient") as dav:
        assert client.connect() is False
        dav.assert_not_called()
    assert "应用专用密码" in client.last_error
    assert "data" in client.last_error


def test_failed_connection_retains_safe_user_facing_error():
    client = CalDAVClient("https://example.com/calendar", "user", "secret", connect_attempts=1)
    with patch("src.caldav_client.caldav.DAVClient", side_effect=RuntimeError("offline")):
        assert client.connect() is False
    assert "设置" in client.last_error
    assert "secret" not in client.last_error
