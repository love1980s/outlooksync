from __future__ import annotations

import multiprocessing
import queue
import threading
import logging
from typing import Any
from uuid import uuid4

from .com_resilience import com_hresult, is_recoverable_com_error


logger = logging.getLogger(__name__)


RETRY_SAFE_METHODS = {
    "list_folders",
    "search",
    "get_message",
    "list_attachments",
    "calendar_list_events",
    "calendar_get_event",
}


def mail_worker_main(
    request_queue: multiprocessing.Queue,
    response_queue: multiprocessing.Queue,
    profile_name: str,
) -> None:
    import pythoncom

    from .mail_adapter import OutlookMailAdapter
    from .calendar_adapter import CalendarAdapter

    pythoncom.CoInitialize()
    adapter = OutlookMailAdapter(profile_name)
    calendar = CalendarAdapter(profile_name)
    methods = {name: getattr(adapter, name) for name in (
        "list_folders", "search", "get_message", "list_attachments",
        "export_attachment", "execute_actions",
    )}
    methods.update(calendar_list_events=calendar.list_events, calendar_get_event=calendar.get_event)
    try:
        while True:
            request = request_queue.get()
            if request is None or request.get("method") == "shutdown":
                break
            request_id = request["request_id"]
            try:
                method = methods[request["method"]]
                result = method(**request.get("params", {}))
                response_queue.put(
                    {"request_id": request_id, "ok": True, "result": result}
                )
            except Exception as exc:
                response_queue.put(
                    {
                        "request_id": request_id,
                        "ok": False,
                        "error": str(exc),
                        "hresult": com_hresult(exc),
                        "recoverable_com_error": is_recoverable_com_error(exc),
                    }
                )
    finally:
        pythoncom.CoUninitialize()


class MailWorkerClient:
    def __init__(self, profile_name: str = "") -> None:
        self._context = multiprocessing.get_context("spawn")
        self._profile_name = profile_name
        self._lock = threading.Lock()
        self._create_process()

    def _create_process(self) -> None:
        self._requests = self._context.Queue()
        self._responses = self._context.Queue()
        self._process = self._context.Process(
            target=mail_worker_main,
            args=(self._requests, self._responses, self._profile_name),
            name="OutlookSyncMailWorker",
            daemon=True,
        )

    def start(self) -> None:
        with self._lock:
            self._start_locked()

    def _start_locked(self) -> None:
        if not self._process.is_alive():
            if self._process.exitcode is not None:
                self._create_process()
            self._process.start()

    def _request_locked(
        self, method: str, params: dict[str, Any], timeout: int
    ) -> dict[str, Any]:
        request_id = str(uuid4())
        self._requests.put(
            {"request_id": request_id, "method": method, "params": params}
        )
        while True:
            try:
                response = self._responses.get(timeout=timeout)
            except queue.Empty as exc:
                raise TimeoutError(
                    f"mail worker timed out during {method}"
                ) from exc
            if response.get("request_id") == request_id:
                return response

    def _restart_locked(self) -> None:
        if self._process.is_alive():
            self._process.terminate()
            self._process.join(5)
            if self._process.is_alive():
                self._process.kill()
                self._process.join(2)
        for channel in (self._requests, self._responses):
            try:
                channel.close()
            except (AttributeError, OSError, ValueError):
                pass
        self._create_process()
        self._start_locked()

    def call(
        self, method: str, params: dict[str, Any] | None = None, timeout: int = 60
    ) -> Any:
        with self._lock:
            self._start_locked()
            try:
                response = self._request_locked(method, params or {}, timeout)
            except TimeoutError:
                if method not in RETRY_SAFE_METHODS:
                    raise
                logger.warning(
                    "Restarting Outlook COM worker after timeout: method=%s",
                    method,
                )
                self._restart_locked()
                response = self._request_locked(method, params or {}, timeout)
            if (
                not response.get("ok")
                and response.get("recoverable_com_error")
                and method in RETRY_SAFE_METHODS
            ):
                logger.warning(
                    "Restarting Outlook COM worker after RPC failure: method=%s hresult=%s",
                    method,
                    response.get("hresult"),
                )
                self._restart_locked()
                response = self._request_locked(method, params or {}, timeout)
            if not response.get("ok"):
                raise RuntimeError(response.get("error", "mail worker failed"))
            return response.get("result")

    def stop(self, timeout: int = 10) -> None:
        with self._lock:
            if not self._process.is_alive():
                return
            self._requests.put({"method": "shutdown"})
            self._process.join(timeout)
            if self._process.is_alive():
                self._process.terminate()
                self._process.join(2)
