import ctypes
import sys
import time
from datetime import datetime, date
from pathlib import Path

# Allow running directly as: python watchers\tracker.py
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.memory import init_db, get_connection

POLL_SECONDS = 5


def _get_active_window() -> tuple[str, str]:
    """Returns (app_name, window_title) on Windows using stdlib ctypes only."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ("Idle", "No active window")

        length = user32.GetWindowTextLengthW(hwnd)
        buff = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buff, length + 1)
        title = buff.value.strip() or "Untitled Window"

        # Derive a clean app name from the end of the window title (e.g. "app.py - Visual Studio Code")
        parts = [p.strip() for p in title.split(" - ") if p.strip()]
        app_name = parts[-1] if parts else title[:30]
        return (app_name[:50], title[:120])
    except Exception:
        return ("Unknown", "Unable to read window")


def run_tracker():
    init_db()
    print(f"[Screen-Time Tracker] Running every {POLL_SECONDS}s... Press Ctrl+C to stop.")
    while True:
        app_name, window_title = _get_active_window()
        now = datetime.now()
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO screen_time (app_name, window_title, seconds, log_date, logged_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (app_name, window_title, POLL_SECONDS, date.today().isoformat(), now.isoformat()),
            )
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    try:
        run_tracker()
    except KeyboardInterrupt:
        print("\n[Screen-Time Tracker] Stopped cleanly.")