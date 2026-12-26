#!/usr/bin/env python3
"""Create the MediVision AI database schema.

Usage:
    python scripts/init_db.py                # create database + tables (MySQL)
    python scripts/init_db.py --reset --yes  # drop tables first (destroys data)
    python scripts/init_db.py --engine sqlite

The engine defaults to DB_ENGINE from the environment/.env file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402  (path bootstrap must run first)

TABLES = [
    "admin_settings",
    "notifications",
    "activity_logs",
    "reports",
    "predictions",
    "medical_images",
    "training_runs",
    "ai_models",
    "datasets",
    "admins",
    "users",
]


def split_statements(script: str) -> list[str]:
    statements: list[str] = []
    buffer: list[str] = []
    for raw_line in script.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("--"):
            continue
        buffer.append(raw_line)
        if line.endswith(";"):
            statement = "\n".join(buffer).strip().rstrip(";").strip()
            if statement:
                statements.append(statement)
            buffer = []
    tail = "\n".join(buffer).strip().rstrip(";").strip()
    if tail:
        statements.append(tail)
    return statements


def _confirm(reset: bool, assume_yes: bool) -> bool:
    if not reset:
        return True
    if assume_yes:
        return True
    answer = input("This will DELETE all existing MediVision data. Continue? [y/N] ").strip().lower()
    return answer in {"y", "yes"}


def init_mysql(reset: bool, assume_yes: bool) -> None:
    import mysql.connector

    config = {
        "host": Config.MYSQL_HOST,
        "port": int(Config.MYSQL_PORT),
        "user": Config.MYSQL_USER,
        "password": Config.MYSQL_PASSWORD,
        "charset": "utf8mb4",
        "autocommit": True,
    }
    database = Config.MYSQL_DATABASE
    print(f"Connecting to MySQL at {Config.MYSQL_HOST}:{Config.MYSQL_PORT} …")
    connection = mysql.connector.connect(**config)
    cursor = connection.cursor()
    cursor.execute(
        f"CREATE DATABASE IF NOT EXISTS `{database}` "
        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
    )
    cursor.execute(f"USE `{database}`")

    if reset:
        if not _confirm(reset, assume_yes):
            print("Aborted.")
            return
        print("Dropping existing tables …")
        cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
        for table in TABLES:
            cursor.execute(f"DROP TABLE IF EXISTS `{table}`")
        cursor.execute("SET FOREIGN_KEY_CHECKS = 1")

    schema_path = Config.SQL_DIR / "schema.sql"
    if not schema_path.exists():
        raise SystemExit(f"Schema file not found: {schema_path}")

    print(f"Applying {schema_path.name} …")
    for statement in split_statements(schema_path.read_text(encoding="utf-8")):
        upper = statement.upper()
        if upper.startswith("CREATE DATABASE") or upper.startswith("USE "):
            continue
        cursor.execute(statement)

    cursor.execute("SHOW TABLES")
    tables = sorted(row[0] for row in cursor.fetchall())
    cursor.close()
    connection.close()
    print(f"Done. {len(tables)} tables present in `{database}`: {', '.join(tables)}")


def init_sqlite(reset: bool, assume_yes: bool) -> None:
    import sqlite3

    path = Path(Config.SQLITE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(path))
    try:
        if reset:
            if not _confirm(reset, assume_yes):
                print("Aborted.")
                return
            print("Dropping existing tables …")
            connection.execute("PRAGMA foreign_keys = OFF")
            for table in TABLES:
                connection.execute(f"DROP TABLE IF EXISTS {table}")
            connection.execute("PRAGMA foreign_keys = ON")

        schema_path = Config.SQL_DIR / "schema_sqlite.sql"
        if not schema_path.exists():
            raise SystemExit(f"Schema file not found: {schema_path}")
        print(f"Applying {schema_path.name} to {path} …")
        connection.executescript(schema_path.read_text(encoding="utf-8"))
        connection.commit()
        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
    finally:
        connection.close()
    print(f"Done. {len(tables)} tables present: {', '.join(tables)}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialise the MediVision AI schema.")
    parser.add_argument("--engine", choices=["mysql", "sqlite"], default=Config.DB_ENGINE)
    parser.add_argument("--reset", action="store_true", help="Drop existing tables first")
    parser.add_argument("--yes", action="store_true", help="Skip the reset confirmation")
    args = parser.parse_args()

    if args.engine == "mysql":
        init_mysql(args.reset, args.yes)
    else:
        init_sqlite(args.reset, args.yes)
    print("Next: python scripts/seed.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
