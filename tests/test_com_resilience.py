from threading import Lock
from unittest.mock import MagicMock

import pytest

from src.com_resilience import com_hresult, is_recoverable_com_error
from src.mail_worker import MailWorkerClient


class ComFailure(Exception):
    def __init__(self, hresult: int, message: str = "COM failed"):
        super().__init__(hresult, message)
        self.hresult = hresult


@pytest.mark.parametrize(
    "hresult",
    [-2147023174, -2147023170, -2147417848, -2147220995],
)
def test_recognizes_recoverable_outlook_rpc_failures(hresult):
    error = ComFailure(hresult)
    assert com_hresult(error) == hresult
    assert is_recoverable_com_error(error)


def client_with_responses(*responses):
    client = MailWorkerClient.__new__(MailWorkerClient)
    client._lock = Lock()
    client._process = MagicMock()
    client._process.is_alive.return_value = True
    client._request_locked = MagicMock(side_effect=responses)
    client._restart_locked = MagicMock()
    return client


def test_read_restarts_worker_and_retries_once_after_rpc_failure():
    client = client_with_responses(
        {
            "ok": False,
            "error": "RPC server unavailable",
            "recoverable_com_error": True,
        },
        {"ok": True, "result": {"events": []}},
    )

    result = client.call("calendar_list_events", {"start": "x", "end": "y"})

    assert result == {"events": []}
    client._restart_locked.assert_called_once_with()
    assert client._request_locked.call_count == 2


def test_mailbox_write_is_never_retried_automatically():
    client = client_with_responses(
        {
            "ok": False,
            "error": "RPC server unavailable",
            "recoverable_com_error": True,
        }
    )

    with pytest.raises(RuntimeError, match="RPC server unavailable"):
        client.call("execute_actions", {"actions": []})

    client._restart_locked.assert_not_called()


def test_read_timeout_restarts_worker_and_retries_once():
    client = client_with_responses(
        TimeoutError("worker timed out"),
        {"ok": True, "result": []},
    )

    assert client.call("list_folders") == []
    client._restart_locked.assert_called_once_with()


def test_attachment_export_timeout_is_not_retried():
    client = client_with_responses(TimeoutError("worker timed out"))

    with pytest.raises(TimeoutError):
        client.call("export_attachment", {"message_key": "x"})

    client._restart_locked.assert_not_called()
