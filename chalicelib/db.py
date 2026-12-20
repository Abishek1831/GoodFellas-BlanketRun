"""SQLite connection and transaction helpers for Blanket Run."""

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "blanketrun.db"
DEFAULT_BUSY_TIMEOUT_MS = 3000


class StoreError(Exception):
    """Domain or storage error mapped cleanly to an HTTP response."""

    def __init__(self, code, message, status, retry_after_ms=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retry_after_ms = retry_after_ms

    def to_payload(self):
        error = {"code": self.code, "message": self.message}
        if self.retry_after_ms is not None:
            error["retry_after_ms"] = self.retry_after_ms
        return {"error": error}


def get_db_path(db_path=None):
    if db_path is not None:
        return Path(db_path)
    env_path = os.environ.get("BLANKETRUN_DB")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def get_busy_timeout_ms():
    raw = os.environ.get("BLANKETRUN_BUSY_TIMEOUT_MS")
    if raw is None or raw == "":
        return DEFAULT_BUSY_TIMEOUT_MS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_BUSY_TIMEOUT_MS
    return max(value, 0)


def _is_busy_error(exc):
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg


def _busy_error(exc):
    return StoreError(
        "BUSY",
        "Server busy, please retry",
        503,
        retry_after_ms=250,
    )


def _rollback(conn):
    try:
        conn.execute("ROLLBACK")
    except sqlite3.Error:
        pass


def connect(db_path=None):
    """Open a fresh SQLite connection configured per CONTRACT.md section 5."""
    path = get_db_path(db_path)
    busy_timeout_ms = get_busy_timeout_ms()
    timeout_s = busy_timeout_ms / 1000.0
    conn = sqlite3.connect(str(path), timeout=timeout_s, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute(f"PRAGMA busy_timeout = {busy_timeout_ms}")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
    except sqlite3.OperationalError as exc:
        conn.close()
        if _is_busy_error(exc):
            raise _busy_error(exc) from exc
        raise
    except BaseException:
        conn.close()
        raise
    return conn


@contextmanager
def write_txn(db_path=None):
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except sqlite3.OperationalError as exc:
        _rollback(conn)
        if _is_busy_error(exc):
            raise _busy_error(exc) from exc
        raise
    except BaseException:
        _rollback(conn)
        raise
    finally:
        conn.close()


@contextmanager
def read_txn(db_path=None):
    conn = connect(db_path)
    try:
        conn.execute("BEGIN")
        yield conn
        conn.execute("COMMIT")
    except sqlite3.OperationalError as exc:
        _rollback(conn)
        if _is_busy_error(exc):
            raise _busy_error(exc) from exc
        raise
    except BaseException:
        _rollback(conn)
        raise
    finally:
        conn.close()
