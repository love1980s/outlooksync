# Outlook to Google/CalDAV Calendar Sync

This project synchronizes your Windows Outlook Calendar events to Google Calendar (or any CalDAV server). It runs as a background process to keep your calendars in sync.

## Features

- **One-way Sync**: Outlook -> Google Calendar.
- **Smart Updates**: Only syncs changed events to save bandwidth.
- **Recurring Events**: Correctly handles recurring meetings and exceptions.
- **Cancellations**: Syncs meeting cancellations status.
- **Auto-Recovery**: Automatically launches Outlook if it's not running.
- **Robust Logging**: Detailed logs with rotation to save space.

## Prerequisites

1.  **Windows OS** with Outlook installed (Classic Outlook).
2.  **Python 3.10+** installed.
3.  **Google Account** (or other CalDAV provider).

## Installation

1.  **Install Dependencies**:
    ```bash
    pip install -r requirements.txt
    ```

2.  **Configure**:
    Edit `config/config.yaml`:
    - Set your CalDAV URL, Username, and Password.
    - For Google Calendar, use an **App Password** (not your login password).
    - Adjust `interval_minutes` (default: 30 mins).

## Usage

### 1. Manual Run (Once)
To run a single synchronization cycle immediately:
```bash
python run_sync_once.py
```

### 2. Background Service (Recommended)
To start the synchronization daemon that runs periodically:
```bash
start_sync.bat
```
This will open a window showing the sync status. You can minimize it.

## Logs

Logs are stored in the `logs/` directory:
- `logs/outlook_sync.log`: Main log file (rotating, max 5MB).

## Troubleshooting

-   **Outlook Closed**: The script will attempt to open Outlook automatically. If it fails, check if Outlook is installed correctly.
-   **Timezone Issues**: The script forces `Asia/Shanghai` timezone for Outlook events to fix a known COM API bug.
-   **Sync Errors**: Check `logs/outlook_sync.log` for detailed error messages.

## Project Structure

-   `src/`: Core source code.
    -   `outlook_reader.py`: Reads events from Outlook.
    -   `caldav_client.py`: Connects to CalDAV server.
    -   `sync_engine.py`: Main sync logic.
    -   `logger_config.py`: Logging configuration.
-   `config/`: Configuration files.
-   `logs/`: Log files.
-   `run_daemon.py`: Main entry point for background service.
-   `run_sync_once.py`: Script for single manual sync.

