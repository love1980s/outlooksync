"""Read-only end-to-end smoke check for a running packaged deployment."""
from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    process = subprocess.Popen(
        [str(args.executable.resolve()), "--mcp"], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    def request(number, method, params):
        process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params}) + "\n")
        process.stdin.flush()
        response = json.loads(process.stdout.readline())
        if "error" in response:
            raise RuntimeError(response["error"])
        return response["result"]
    try:
        initialized = request(1, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "calendar-smoke", "version": "1"}})
        listed = request(2, "tools/list", {})
        names = [tool["name"] for tool in listed["tools"]]
        assert len(names) == 9 and "calendar_get_event" in names
        start = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
        response = request(3, "tools/call", {"name": "calendar_list_events", "arguments": {"start": start.isoformat(), "end": (start + timedelta(days=7)).isoformat()}})
        events = json.loads(response["content"][0]["text"])
        detail_count = 0
        for event in events["events"]:
            detail = request(4 + detail_count, "tools/call", {"name": "calendar_get_event", "arguments": {"event_key": event["event_key"]}})
            assert json.loads(detail["content"][0]["text"])["event_key"] == event["event_key"]
            detail_count += 1
        print(json.dumps({"version": initialized["serverInfo"]["version"], "tools": len(names), "events": len(events["events"]), "incomplete": events["incomplete"], "details": detail_count}))
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


if __name__ == "__main__":
    main()
