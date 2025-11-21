# Outlook to Synology Calendar Sync

This project synchronizes your Windows Outlook Calendar events to a Synology NAS Calendar using CalDAV. It is designed to run as a background Windows Service.

## Prerequisites

1.  **Windows OS** with Outlook installed (Classic Outlook).
2.  **Synology NAS** with "Synology Calendar" package installed.
3.  **Python 3.10+** installed.

## Installation

1.  **Install Dependencies**:
    ```bash
    pip install -r requirements.txt
    ```

2.  **Configure**:
    Edit `config/config.yaml`:
    - Set your Synology CalDAV URL, Username, and Password.
    - Adjust sync interval if needed.

3.  **Test Manually**:
    Run the sync once to verify it works:
    ```bash
    python main.py --once
    ```
    Check `sync.log` for details.

## Service Installation

To run this as a background service that starts automatically with Windows:

1.  **Install Service**:
    Open PowerShell as Administrator and run:
    ```bash
    python src/service.py install
    ```

2.  **Start Service**:
    ```bash
    python src/service.py start
    ```
    Or start it from the Windows Services management console (`services.msc`).

3.  **Stop/Remove Service**:
    ```bash
    python src/service.py stop
    python src/service.py remove
    ```

## Troubleshooting

-   **Logs**: Check `sync.log` in the project root or `service.log` for service-specific errors.
-   **Permission Denied**: Ensure you run the service installation commands as Administrator.
-   **Outlook Error**: Make sure Outlook is set up and can be opened manually.

## Project Structure

-   `src/`: Core source code.
    -   `outlook_reader.py`: Reads events from Outlook.
    -   `caldav_client.py`: Connects to Synology CalDAV.
    -   `sync_engine.py`: Main sync logic.
    -   `service.py`: Windows Service wrapper.
-   `config/`: Configuration files.
-   `tests/`: Unit tests.
-   `legacy_backup/`: Old project files (safe to delete if not needed).
