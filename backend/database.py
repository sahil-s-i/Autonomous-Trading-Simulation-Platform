"""SQLite persistence for simulator accounts and activity logs.

The database location is independent of the process working directory. Set
``TRADER_SIMULATOR_DATA_DIR`` to keep data outside the repository if desired.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DATA_DIR_SETTING = os.getenv("TRADER_SIMULATOR_DATA_DIR", "").strip()
DATA_DIR = Path(_DATA_DIR_SETTING).expanduser().resolve() if _DATA_DIR_SETTING else PROJECT_ROOT / "data"
DB = DATA_DIR / "accounts.sqlite3"
BUSY_TIMEOUT_SECONDS = 15


def _connect() -> sqlite3.Connection:
    """Open a configured connection, creating the data directory if needed."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB, timeout=BUSY_TIMEOUT_SECONDS)
    except OSError as exc:
        raise RuntimeError(f"Cannot access simulator data directory {DATA_DIR}: {exc}") from exc
    except sqlite3.Error as exc:
        raise RuntimeError(f"Cannot open simulator database {DB}: {exc}") from exc
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_SECONDS * 1000}")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_database() -> None:
    """Create or upgrade the small SQLite schema without deleting user data."""
    with _connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("CREATE TABLE IF NOT EXISTS accounts (name TEXT PRIMARY KEY, account TEXT NOT NULL)")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                datetime TEXT NOT NULL DEFAULT (datetime('now')),
                type TEXT NOT NULL,
                message TEXT NOT NULL
            )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_logs_name_id ON logs(name, id)")


initialize_database()


def read_account(name: str) -> dict[str, Any] | None:
    """Return an account payload, or ``None`` when no row exists."""
    with _connect() as conn:
        row = conn.execute("SELECT account FROM accounts WHERE name = ?", (name.strip().lower(),)).fetchone()
    return json.loads(row["account"]) if row else None


@contextmanager
def atomic_account(name: str, *, initial: dict[str, Any] | None = None) -> Iterator[dict[str, Any] | None]:
    """Lock, load, and atomically save one account across threads/processes.

    The caller may modify the yielded dict. Raising an exception rolls back both
    the account update and any log entries written on this connection.
    """
    key = name.strip().lower()
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT account FROM accounts WHERE name = ?", (key,)).fetchone()
        payload = json.loads(row["account"]) if row else initial
        yield payload
        if payload is not None:
            conn.execute(
                """INSERT INTO accounts(name, account) VALUES (?, ?)
                ON CONFLICT(name) DO UPDATE SET account = excluded.account""",
                (key, json.dumps(payload, separators=(",", ":"), allow_nan=False)),
            )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def write_log(name: str, kind: str, message: str, *, conn: sqlite3.Connection | None = None) -> None:
    """Append an activity log row, optionally within an account transaction."""
    values = (name.strip().lower(), kind, message)
    if conn is not None:
        conn.execute("INSERT INTO logs(name, type, message) VALUES (?, ?, ?)", values)
        return
    with _connect() as connection:
        connection.execute("INSERT INTO logs(name, type, message) VALUES (?, ?, ?)", values)


def read_log(name: str, last_n: int = 10) -> list[tuple[str, str, str]]:
    """Return up to ``last_n`` recent log entries in chronological order."""
    limit = max(0, min(int(last_n), 1000))
    with _connect() as conn:
        rows = conn.execute(
            "SELECT datetime, type, message FROM logs WHERE name = ? ORDER BY id DESC LIMIT ?",
            (name.strip().lower(), limit),
        ).fetchall()
    return [(row["datetime"], row["type"], row["message"]) for row in reversed(rows)]


def list_accounts() -> list[str]:
    """Return normalized names for accounts already persisted."""
    with _connect() as conn:
        rows = conn.execute("SELECT name FROM accounts ORDER BY name").fetchall()
    return [row["name"] for row in rows]


def check_database() -> bool:
    """Return whether a simple SQLite query succeeds on the configured database."""
    try:
        with _connect() as conn:
            conn.execute("SELECT 1").fetchone()
    except (OSError, RuntimeError, sqlite3.Error):
        return False
    return True
