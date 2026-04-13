"""
Shared scheduler status + activity log.
Written by scheduler.py and bridge.py, read by app.py.
"""

import os
import json
import datetime
from collections import deque

ROOT = os.path.dirname(os.path.abspath(__file__))
STATUS_FILE = os.path.join(ROOT, "scheduler_state.json")
LOG_FILE = os.path.join(ROOT, "scheduler_log.json")
MAX_LOG_ENTRIES = 60


def update_status(data: dict):
    """Called by scheduler to update its status."""
    data["last_update"] = datetime.datetime.now().isoformat()
    try:
        with open(STATUS_FILE, "w") as f:
            json.dump(data, f, indent=2, default=str)
    except Exception:
        pass


def read_status() -> dict:
    """Called by webapp to read scheduler status."""
    try:
        if not os.path.exists(STATUS_FILE):
            return {"running": False, "logs": []}
        with open(STATUS_FILE, "r") as f:
            data = json.load(f)
        last = datetime.datetime.fromisoformat(data.get("last_update", "2000-01-01"))
        age = (datetime.datetime.now() - last).total_seconds()
        data["running"] = age < 600
        data["age_seconds"] = int(age)
        data["logs"] = read_logs(50)
        return data
    except Exception:
        return {"running": False, "logs": []}


import threading
_log_lock = threading.Lock()


def log(message: str, level: str = "info", channel: str = "", video_id: int = None):
    """Append an entry to the activity log (thread-safe)."""
    entry = {
        "time": datetime.datetime.now().strftime("%H:%M:%S"),
        "level": level,
        "message": message,
        "channel": channel,
        "video_id": video_id,
    }
    with _log_lock:
        try:
            logs = []
            if os.path.exists(LOG_FILE):
                with open(LOG_FILE, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if content:
                        logs = json.loads(content)
            logs.append(entry)
            logs = logs[-MAX_LOG_ENTRIES:]
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                json.dump(logs, f, default=str, ensure_ascii=False)
        except Exception:
            # If corrupted, start fresh
            try:
                with open(LOG_FILE, "w", encoding="utf-8") as f:
                    json.dump([entry], f, default=str, ensure_ascii=False)
            except Exception:
                pass
    # Also print to console
    icon = {"info": "·", "success": "✓", "error": "✗", "step": "→"}.get(level, "·")
    prefix = f"[{channel}] " if channel else ""
    print(f"  {icon} {prefix}{message}", flush=True)


def read_logs(limit: int = 50) -> list:
    """Read the last N log entries."""
    try:
        if not os.path.exists(LOG_FILE):
            return []
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                return []
            logs = json.loads(content)
        return logs[-limit:]
    except Exception:
        return []


def update_video_progress(video_id: int, step: str, step_number: int, total_steps: int, detail: str = ""):
    """Update generation progress for a specific video."""
    progress_file = os.path.join(ROOT, f"video_progress_{video_id}.json")
    data = {
        "video_id": video_id,
        "step": step,
        "step_number": step_number,
        "total_steps": total_steps,
        "detail": detail,
        "percent": int((step_number / total_steps) * 100) if total_steps > 0 else 0,
        "updated": datetime.datetime.now().isoformat(),
    }
    try:
        with open(progress_file, "w") as f:
            json.dump(data, f)
    except Exception:
        pass


def read_video_progress(video_id: int) -> dict | None:
    """Read generation progress for a specific video."""
    progress_file = os.path.join(ROOT, f"video_progress_{video_id}.json")
    try:
        if not os.path.exists(progress_file):
            return None
        with open(progress_file, "r") as f:
            return json.load(f)
    except Exception:
        return None


def clear_video_progress(video_id: int):
    """Remove progress file when done."""
    progress_file = os.path.join(ROOT, f"video_progress_{video_id}.json")
    try:
        if os.path.exists(progress_file):
            os.remove(progress_file)
    except Exception:
        pass
