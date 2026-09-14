from __future__ import annotations

import multiprocessing
import queue
import threading
from typing import Any
from uuid import uuid4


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
                    {"request_id": request_id, "ok": False, "error": str(exc)}
                )
    finally:
        pythoncom.CoUninitialize()


class MailWorkerClient:
    def __init__(self, profile_name: str = "") -> None:
        context = multiprocessing.get_context("spawn")
        self._requests = context.Queue()
        self._responses = context.Queue()
        self._process = context.Process(
            target=mail_worker_main,
            args=(self._requests, self._responses, profile_name),
            name="OutlookSyncMailWorker",
            daemon=True,
        )
        self._lock = threading.Lock()

    def start(self) -> None:
        if not self._process.is_alive():
            self._process.start()

    def call(
        self, method: str, params: dict[str, Any] | None = None, timeout: int = 60
    ) -> Any:
        self.start()
        request_id = str(uuid4())
        with self._lock:
            self._requests.put(
                {
                    "request_id": request_id,
                    "method": method,
                    "params": params or {},
                }
            )
            while True:
                try:
                    response = self._responses.get(timeout=timeout)
                except queue.Empty as exc:
                    raise TimeoutError(f"mail worker timed out during {method}") from exc
                if response.get("request_id") != request_id:
                    continue
                if not response.get("ok"):
                    raise RuntimeError(response.get("error", "mail worker failed"))
                return response.get("result")

    def stop(self, timeout: int = 10) -> None:
        if not self._process.is_alive():
            return
        self._requests.put({"method": "shutdown"})
        self._process.join(timeout)
        if self._process.is_alive():
            self._process.terminate()
            self._process.join(2)
