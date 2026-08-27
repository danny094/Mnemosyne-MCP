"""SQLite connection and migration boundary for Mnemosyne."""

from __future__ import annotations

import sqlite3
from pathlib import Path


SUPPORTED_SCHEMA_VERSION = 1
MIGRATIONS_DIRECTORY = Path(__file__).with_name("migrations")


class DatabaseConfigurationError(RuntimeError):
    """Raised when SQLite does not apply the required runtime settings."""


class UnsupportedSchemaVersion(RuntimeError):
    """Raised when the database schema is newer than this application."""


def connect_database(path: str | Path) -> sqlite3.Connection:
    """Open one configured SQLite connection and fail closed on pragma drift."""

    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row

    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")
        connection.execute("PRAGMA busy_timeout = 5000")
        _verify_runtime_settings(connection)
    except BaseException:
        connection.close()
        raise

    return connection


def migrate_database(connection: sqlite3.Connection) -> None:
    """Apply the numbered foundation migration to an empty database."""

    current_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if current_version > SUPPORTED_SCHEMA_VERSION:
        raise UnsupportedSchemaVersion(
            f"schema version {current_version} is newer than supported version "
            f"{SUPPORTED_SCHEMA_VERSION}"
        )

    for version in range(current_version + 1, SUPPORTED_SCHEMA_VERSION + 1):
        migration_path = MIGRATIONS_DIRECTORY / f"{version:04d}_workspace_foundation.sql"
        script = migration_path.read_text(encoding="utf-8")
        try:
            connection.executescript(
                "BEGIN IMMEDIATE;\n"
                f"{script}\n"
                f"PRAGMA user_version = {version};\n"
                "COMMIT;"
            )
        except BaseException:
            if connection.in_transaction:
                connection.rollback()
            raise


def _verify_runtime_settings(connection: sqlite3.Connection) -> None:
    settings = {
        "foreign_keys": connection.execute("PRAGMA foreign_keys").fetchone()[0],
        "journal_mode": connection.execute("PRAGMA journal_mode").fetchone()[0],
        "synchronous": connection.execute("PRAGMA synchronous").fetchone()[0],
        "busy_timeout": connection.execute("PRAGMA busy_timeout").fetchone()[0],
    }
    expected = {
        "foreign_keys": 1,
        "journal_mode": "wal",
        "synchronous": 2,
        "busy_timeout": 5000,
    }
    if settings != expected:
        raise DatabaseConfigurationError(
            f"SQLite runtime settings differ: expected {expected}, observed {settings}"
        )
