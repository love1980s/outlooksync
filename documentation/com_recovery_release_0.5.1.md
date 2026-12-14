# OutlookSync 0.5.1 COM recovery release

OutlookSync 0.5.1 fixes mail and calendar RPC failures after Outlook or the tray application has remained running for several days.

## Root cause

The local HTTP server did not call Outlook COM objects from its request threads. It dispatched every mail and calendar request through a single, dedicated `OutlookSyncMailWorker` process initialized with `pythoncom.CoInitialize()`.

The worker cached its Outlook `Application`, `Namespace`, and default-calendar proxies for its entire lifetime. Outlook restart, sleep/resume, update, or MAPI reconnection could invalidate those proxies. The API then returned errors such as `0x800706BA` (`RPC_S_SERVER_UNAVAILABLE`) even while the independent calendar-sync process continued to work with a fresh connection.

## Recovery behavior

- Detects `RPC_S_SERVER_UNAVAILABLE`, `RPC_S_CALL_FAILED`, `RPC_E_DISCONNECTED`, and `CO_E_OBJNOTCONNECTED`.
- Restarts the complete COM worker process and creates a fresh COM apartment.
- Retries one safe mail or calendar read exactly once.
- Promotes appointment-level RPC failures to worker recovery instead of reporting a misleading partial result.
- Does not automatically retry mailbox writes or attachment export, preventing duplicate side effects.
- Restarts a worker that exited unexpectedly and retries safe reads once after a worker timeout.

## Validation

The release passed 83 automated tests, including recovery classification, worker restart and retry, no-retry mutation guarantees, calendar error propagation, and all existing mail, calendar, API, CLI, installer, packaging, and deployment tests.
