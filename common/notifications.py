import json
import os
from typing import Any, Dict


def notify(channel: str, payload: Dict[str, Any]) -> None:
    """Pluggable notification backend: console, file, or smtp (local stub)."""
    if channel == "console":
        print("NOTIFICATION:", json.dumps(payload, ensure_ascii=False))
        return

    if channel == "file":
        path = os.getenv("NOTIFICATIONS_FILE", "/tmp/notifications.log")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return

    # SMTP or other channels could be implemented here.
    # For local dev, default to file.
    path = os.getenv("NOTIFICATIONS_FILE", "/tmp/notifications.log")
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"channel": channel, "payload": payload}, ensure_ascii=False) + "\n")
