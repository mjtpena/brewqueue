"""SQLite persistence layer with PostgreSQL-compatible schema."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "brewqueue.db"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cafes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    notice TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS menu_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cafe_id INTEGER NOT NULL REFERENCES cafes(id),
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    is_available INTEGER NOT NULL DEFAULT 1,
    description TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cafe_id INTEGER NOT NULL REFERENCES cafes(id),
    order_number INTEGER NOT NULL,
    customer_id INTEGER NOT NULL,
    customer_name TEXT NOT NULL,
    items_json TEXT NOT NULL,
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    status TEXT NOT NULL CHECK (status IN ('open', 'ready', 'refunded')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
    idempotency_key TEXT NOT NULL UNIQUE,
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
    status TEXT NOT NULL CHECK (status IN ('pending', 'captured', 'refunded')),
    attempt_count INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS loyalty_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    entry_type TEXT NOT NULL CHECK (entry_type IN ('earn', 'redeem', 'adjust')),
    points INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(order_id, entry_type)
);
"""


def get_db_path() -> Path:
    """Return the configured SQLite database file path."""
    raw = os.environ.get("BQ_DB_PATH")
    return Path(raw) if raw else DEFAULT_DB_PATH


def init_db(db_path: Path | None = None) -> None:
    """Create schema tables if they do not already exist."""
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target) as conn:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(SCHEMA_SQL)
        conn.commit()


def utc_timestamp(moment: datetime | None = None) -> str:
    """Format a UTC instant the one way BrewQueue stores it (microseconds)."""
    return (moment or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="microseconds")


@contextmanager
def get_conn(
    db_path: Path | None = None, *, write: bool = False
) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection configured with row factory and foreign keys.

    ``write=True`` starts the request with ``BEGIN IMMEDIATE``: the write lock is
    taken before the first read, so concurrent mutations queue up instead of
    interleaving a stale read with a write. Any exception rolls everything back.
    """
    target = db_path or get_db_path()
    conn = sqlite3.connect(target, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        if write:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
