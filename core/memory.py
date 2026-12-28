import sqlite3
from pathlib import Path
from datetime import datetime

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "memory.db"


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Creates all core tables if they do not exist yet."""
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS activity_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                app_name TEXT,
                window_title TEXT,
                duration_sec INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT DEFAULT 'general',
                due_date TEXT,
                is_persistent INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS idea_inbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                idea_text TEXT NOT NULL,
                priority_score INTEGER,
                placement TEXT DEFAULT 'inbox',
                notes TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS study_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT,
                planned_mins INTEGER,
                batch_mins INTEGER,
                completed_batches INTEGER DEFAULT 0,
                started_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS security_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                alert_type TEXT,
                details TEXT,
                tip TEXT
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                meta TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS learned_interests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT UNIQUE NOT NULL,
                evidence TEXT,
                hits INTEGER DEFAULT 1,
                last_seen TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS comic_catalogue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                media_type TEXT DEFAULT 'manga',
                genres TEXT,
                synopsis TEXT,
                image_path TEXT,
                status TEXT DEFAULT 'unread',   -- unread | reading | liked | disliked | archived
                rating INTEGER DEFAULT 0,       -- 1 = like, -1 = dislike, 0 = neutral
                comment TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS comic_tag_scores (
                tag TEXT PRIMARY KEY,
                score INTEGER DEFAULT 0         -- positive = like, negative = dislike
            );

            CREATE TABLE IF NOT EXISTS study_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL,
                duration_mins INTEGER NOT NULL,
                status TEXT DEFAULT 'completed',
                notes TEXT,
                completed_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS org_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT NOT NULL,
                src_path TEXT NOT NULL,
                dst_path TEXT NOT NULL,
                moved_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS screen_time (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                app_name TEXT NOT NULL,
                window_title TEXT,
                seconds INTEGER DEFAULT 5,
                log_date TEXT NOT NULL,
                logged_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS security_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alert_type TEXT NOT NULL,
                severity TEXT DEFAULT 'medium',
                detail TEXT NOT NULL,
                status TEXT DEFAULT 'open',
                detected_at TEXT NOT NULL
            );

        """)

        # Migrate existing study_sessions table if new columns are missing
        study_cols = [r["name"] for r in conn.execute("PRAGMA table_info(study_sessions)").fetchall()]
        for col_name, col_def in [
            ("subject", "TEXT DEFAULT 'General Study'"),
            ("duration_mins", "INTEGER DEFAULT 30"),
            ("status", "TEXT DEFAULT 'completed'"),
            ("notes", "TEXT DEFAULT ''"),
            ("completed_at", "TEXT DEFAULT ''"),
        ]:
            if col_name not in study_cols:
                conn.execute(f"ALTER TABLE study_sessions ADD COLUMN {col_name} {col_def}")

        # Migrate existing security_alerts table if new columns are missing
        sec_cols = [r["name"] for r in conn.execute("PRAGMA table_info(security_alerts)").fetchall()]
        for col_name, col_def in [
            ("alert_type", "TEXT DEFAULT 'General'"),
            ("severity", "TEXT DEFAULT 'medium'"),
            ("detail", "TEXT DEFAULT ''"),
            ("status", "TEXT DEFAULT 'open'"),
            ("detected_at", "TEXT DEFAULT ''"),
        ]:
            if col_name not in sec_cols:
                conn.execute(f"ALTER TABLE security_alerts ADD COLUMN {col_name} {col_def}")

        # Migrate existing chat_messages table if session_id doesn't exist yet
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(chat_messages)").fetchall()]
        if "session_id" not in cols:
            conn.execute("ALTER TABLE chat_messages ADD COLUMN session_id INTEGER DEFAULT 1")
            conn.execute(
                "INSERT OR IGNORE INTO chat_sessions (id, title, created_at) VALUES (1, 'General Chat', ?)",
                (datetime.now().isoformat(),),
            )

    print(f"[OK] Memory database ready at: {DB_PATH}")


if __name__ == "__main__":
    init_db()

def create_chat_session(title: str = "New Chat") -> int:
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO chat_sessions (title, created_at) VALUES (?, ?)",
            (title.strip() or "New Chat", datetime.now().isoformat()),
        )
        return cur.lastrowid


def list_chat_sessions():
    with get_connection() as conn:
        return conn.execute(
            "SELECT id, title, created_at FROM chat_sessions ORDER BY id DESC"
        ).fetchall()


def rename_chat_session(session_id: int, new_title: str):
    with get_connection() as conn:
        conn.execute(
            "UPDATE chat_sessions SET title = ? WHERE id = ?",
            (new_title.strip()[:40], session_id),
        )

def delete_chat_session(session_id: int):
    with get_connection() as conn:
        conn.execute("DELETE FROM chat_messages WHERE session_id = ?", (session_id,))
        conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))


def get_session_message_count(session_id: int) -> int:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM chat_messages WHERE session_id = ?", (session_id,)
        ).fetchone()
        return row["cnt"] if row else 0


def save_chat_message(role: str, content: str, meta: str = "", session_id: int = 1):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO chat_messages (session_id, role, content, meta, created_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, role, content, meta, datetime.now().isoformat()),
        )


def load_chat_history(session_id: int = 1, limit: int = 100):
    with get_connection() as conn:
        return conn.execute(
            "SELECT role, content, meta, created_at FROM chat_messages WHERE session_id = ? ORDER BY id ASC LIMIT ?",
            (session_id, limit),
        ).fetchall()


def record_interest(topic: str, evidence: str = ""):
    """Stores or strengthens an interest learned from your chats."""
    clean = topic.strip().lower()
    if not clean:
        return
    now = datetime.now().isoformat()
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id, hits FROM learned_interests WHERE topic = ?", (clean,)
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE learned_interests SET hits = ?, evidence = ?, last_seen = ? WHERE id = ?",
                (existing["hits"] + 1, evidence, now, existing["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO learned_interests (topic, evidence, hits, last_seen) VALUES (?, ?, 1, ?)",
                (clean, evidence, now),
            )


def get_learned_interests():
    with get_connection() as conn:
        return conn.execute(
            "SELECT topic, hits, evidence, last_seen FROM learned_interests ORDER BY hits DESC, last_seen DESC"
        ).fetchall()