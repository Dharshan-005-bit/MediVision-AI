"""Database access layer.

MediVision AI targets MySQL 8 through the official ``mysql-connector-python``
driver.  For zero-configuration local demonstrations (and CI) the same queries
run against SQLite; only the placeholder style differs, so every statement in
the application is written once with ``%s`` placeholders.

Connections are created per unit of work so that Flask's threaded dev server and
the background training worker can use the layer safely.  Every statement is
parameterised, which prevents SQL injection.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app

try:  # pragma: no cover - import guard for minimal installs
    import mysql.connector

    MYSQL_AVAILABLE = True
except Exception:  # pragma: no cover
    mysql.connector = None
    MYSQL_AVAILABLE = False


class DatabaseError(RuntimeError):
    """Raised when the configured database cannot be reached."""


def engine() -> str:
    return str(current_app.config["DB_ENGINE"]).lower()


def _is_mysql() -> bool:
    return engine() == "mysql"


def _adapt(sql: str) -> str:
    """Translate ``%s`` placeholders to the SQLite ``?`` style."""
    if _is_mysql():
        return sql
    return sql.replace("%s", "?")


@contextmanager
def connection():
    """Yield a transactional connection, committing on success."""
    cfg = current_app.config
    if _is_mysql():
        if not MYSQL_AVAILABLE:
            raise DatabaseError(
                "mysql-connector-python is not installed; run "
                "`pip install mysql-connector-python` or set DB_ENGINE=sqlite."
            )
        try:
            conn = mysql.connector.connect(
                host=cfg["MYSQL_HOST"],
                port=int(cfg["MYSQL_PORT"]),
                user=cfg["MYSQL_USER"],
                password=cfg["MYSQL_PASSWORD"],
                database=cfg["MYSQL_DATABASE"],
                charset="utf8mb4",
                autocommit=False,
                connection_timeout=10,
            )
        except Exception as exc:  # pragma: no cover - depends on live server
            raise DatabaseError(f"MySQL connection failed: {exc}") from exc
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        path = Path(cfg["SQLITE_PATH"])
        path.parent.mkdir(parents=True, exist_ok=True)
        _ensure_sqlite_schema(path)
        conn = sqlite3.connect(str(path), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 15000")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def _sqlite_schema_path() -> Path:
    return Path(__file__).resolve().parents[1] / "database" / "schema_sqlite.sql"


def _ensure_sqlite_schema(path: Path) -> None:
    """Create the SQLite tables on first use so a fresh checkout is runnable."""
    try:
        conn = sqlite3.connect(str(path), timeout=30)
    except Exception:  # pragma: no cover - filesystem errors
        return
    try:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'"
        ).fetchone()
        if not exists:
            schema_path = _sqlite_schema_path()
            if schema_path.exists():
                conn.executescript(schema_path.read_text(encoding="utf-8"))
                conn.commit()
    finally:
        conn.close()


def _cursor(conn):
    if _is_mysql():
        return conn.cursor(dictionary=True)
    return conn.cursor()


def _as_dict(row):
    if row is None:
        return None
    if isinstance(row, sqlite3.Row):
        return dict(row)
    return dict(row)


def query_all(sql: str, params=()) -> list[dict]:
    with connection() as conn:
        cur = _cursor(conn)
        cur.execute(_adapt(sql), tuple(params))
        rows = [_as_dict(r) for r in cur.fetchall()]
        cur.close()
        return rows


def query_one(sql: str, params=()) -> dict | None:
    with connection() as conn:
        cur = _cursor(conn)
        cur.execute(_adapt(sql), tuple(params))
        row = cur.fetchone()
        cur.close()
        return _as_dict(row)


def query_scalar(sql: str, params=(), default=None):
    row = query_one(sql, params)
    if not row:
        return default
    return next(iter(row.values()))


def execute(sql: str, params=()) -> int:
    """Run a statement and return ``lastrowid`` (or rowcount for updates)."""
    with connection() as conn:
        cur = _cursor(conn)
        cur.execute(_adapt(sql), tuple(params))
        last_id = cur.lastrowid
        rowcount = cur.rowcount
        cur.close()
        return last_id if last_id else rowcount


def execute_many(sql: str, seq_of_params) -> int:
    with connection() as conn:
        cur = _cursor(conn)
        cur.executemany(_adapt(sql), [tuple(p) for p in seq_of_params])
        rowcount = cur.rowcount
        cur.close()
        return rowcount


def insert(table: str, data: dict) -> int:
    """Insert a row from a dict. Keys are code-controlled, values bound."""
    if not data:
        raise ValueError("insert() requires at least one column")
    columns = ", ".join(data.keys())
    placeholders = ", ".join(["%s"] * len(data))
    sql = f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"
    return execute(sql, tuple(data.values()))


def update(table: str, data: dict, where: str, where_params=()) -> int:
    assignments = ", ".join(f"{col} = %s" for col in data)
    sql = f"UPDATE {table} SET {assignments} WHERE {where}"
    return execute(sql, tuple(data.values()) + tuple(where_params))


def healthcheck() -> tuple[bool, str]:
    try:
        with connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
            cur.close()
        return True, f"{engine()} reachable"
    except Exception as exc:  # pragma: no cover - live dependency
        return False, str(exc)
