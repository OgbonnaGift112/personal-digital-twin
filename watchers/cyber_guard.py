import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from core.memory import init_db, get_connection

RISKY_EXTS = {".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".scr", ".js"}


def _log_alert(alert_type: str, severity: str, detail: str):
    """Logs an alert only if an identical open alert doesn't already exist."""
    now = datetime.now().isoformat()
    with get_connection() as conn:
        exists = conn.execute(
            "SELECT id FROM security_alerts WHERE alert_type = ? AND detail = ? AND status = 'open'",
            (alert_type, detail),
        ).fetchone()
        if not exists:
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(security_alerts)").fetchall()]
            if "timestamp" in cols:
                conn.execute(
                    """INSERT INTO security_alerts (timestamp, alert_type, severity, detail, status, detected_at)
                       VALUES (?, ?, ?, ?, 'open', ?)""",
                    (now, alert_type, severity, detail, now),
                )
            else:
                conn.execute(
                    """INSERT INTO security_alerts (alert_type, severity, detail, status, detected_at)
                       VALUES (?, ?, ?, 'open', ?)""",
                    (alert_type, severity, detail, now),
                )

def scan_downloads_folder(days: int = 7) -> int:
    downloads = Path.home() / "Downloads"
    if not downloads.exists():
        return 0
    cutoff = time.time() - (days * 86400)
    flagged = 0
    for item in downloads.iterdir():
        if item.is_file() and item.suffix.lower() in RISKY_EXTS:
            if item.stat().st_mtime >= cutoff:
                size_mb = item.stat().st_size / (1024 * 1024)
                detail = f"{item.name} ({size_mb:.2f} MB) in Downloads"
                _log_alert("Risky Download", "medium", detail)
                flagged += 1
    return flagged


def scan_startup_folder() -> int:
    startup = Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    if not startup.exists():
        return 0
    flagged = 0
    for item in startup.iterdir():
        if item.is_file() and item.suffix.lower() in RISKY_EXTS:
            _log_alert("Startup Script", "high", f"{item.name} in Windows Startup folder")
            flagged += 1
    return flagged


def scan_listening_ports() -> list[str]:
    """Quick local check for LISTENING TCP ports using Windows netstat."""
    ports = set()
    try:
        out = subprocess.check_output(["netstat", "-ano", "-p", "TCP"], text=True, stderr=subprocess.DEVNULL)
        for line in out.splitlines():
            if "LISTENING" in line:
                parts = line.split()
                if len(parts) >= 2 and ":" in parts[1]:
                    port = parts[1].rsplit(":", 1)[-1]
                    if port.isdigit():
                        ports.add(port)
    except Exception:
        pass
    return sorted(ports, key=lambda p: int(p))


def run_full_scan() -> dict:
    init_db()
    dl_hits = scan_downloads_folder(days=7)
    st_hits = scan_startup_folder()
    ports = scan_listening_ports()
    return {"downloads_flagged": dl_hits, "startup_flagged": st_hits, "listening_ports": ports}


if __name__ == "__main__":
    result = run_full_scan()
    print("[Cyber Guard Scan Complete]")
    print(f"  Risky Downloads (7d): {result['downloads_flagged']}")
    print(f"  Startup Items Flagged: {result['startup_flagged']}")
    print(f"  Listening TCP Ports: {', '.join(result['listening_ports']) or 'None'}")