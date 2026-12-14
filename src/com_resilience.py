"""Helpers for recognizing stale Outlook COM/RPC connections."""
from __future__ import annotations

from typing import Any


RECOVERABLE_COM_HRESULTS = {
    -2147023174,  # 0x800706BA RPC_S_SERVER_UNAVAILABLE
    -2147023170,  # 0x800706BE RPC_S_CALL_FAILED
    -2147417848,  # 0x80010108 RPC_E_DISCONNECTED
    -2147220995,  # 0x800401FD CO_E_OBJNOTCONNECTED
}


def com_hresult(exc: BaseException) -> int | None:
    value: Any = getattr(exc, "hresult", None)
    if isinstance(value, int):
        return value
    if exc.args and isinstance(exc.args[0], int):
        return exc.args[0]
    return None


def is_recoverable_com_error(exc: BaseException) -> bool:
    if com_hresult(exc) in RECOVERABLE_COM_HRESULTS:
        return True
    message = str(exc).casefold()
    return any(
        marker in message
        for marker in (
            "rpc server is unavailable",
            "rpc 服务器不可用",
            "rpc_s_call_failed",
            "rpc_e_disconnected",
            "object invoked has disconnected",
            "对象已与其客户端断开连接",
        )
    )
