"""Fixtures: isolated metadata database, a FastAPI client, a demo SQLite db."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

from db33studio import db as meta_db
from tests.helpers import create_connection

SCHEMA = """
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE,
    city TEXT,
    vip INTEGER NOT NULL DEFAULT 0,
    balance REAL,
    avatar BLOB,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'paid', 'cancelled')),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    notes TEXT,
    created_at TEXT
);

CREATE INDEX idx_orders_status_created ON orders (status, created_at DESC);

CREATE VIEW daily_revenue AS
    SELECT date(created_at) AS day, sum(total_cents) AS total_cents
    FROM orders
    GROUP BY date(created_at);
"""

STATUSES = ("paid", "pending", "cancelled")


def seed_sqlite(path: Path) -> None:
    """Create a small schema with a FK, an index, a view, NULLs and many types."""
    connection = sqlite3.connect(path)
    try:
        connection.executescript(SCHEMA)
        connection.executemany(
            "INSERT INTO customers (id, name, email, city, vip, balance, avatar, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    index,
                    f"Customer {index:02d}",
                    f"customer{index:02d}@example.test",
                    None if index % 3 == 0 else ("Berlin" if index % 2 else "Lisbon"),
                    index % 2,
                    None if index % 5 == 0 else index * 1.5,
                    sqlite3.Binary(b"\x00\x01\x02\xff") if index == 1 else None,
                    f"2026-01-{index:02d}T10:00:00",
                )
                for index in range(1, 11)
            ],
        )
        connection.executemany(
            "INSERT INTO orders (id, customer_id, status, total_cents, notes, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    index,
                    (index % 10) + 1,
                    STATUSES[index % 3],
                    index * 100,
                    None if index % 4 == 0 else f"note {index}",
                    f"2026-02-{(index % 28) + 1:02d}T12:{index:02d}:00",
                )
                for index in range(1, 41)
            ],
        )
        connection.commit()
    finally:
        connection.close()


@pytest.fixture()
def metadata_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the app metadata store at a throwaway file before startup."""
    path = tmp_path / "app.db"
    monkeypatch.setattr(meta_db, "DB_PATH", str(path))
    monkeypatch.setenv("MIGRATIONS_STATE_PATH", str(tmp_path / "app.migrations.json"))
    return path


@pytest.fixture()
def api_client(metadata_path: Path) -> Any:
    """A TestClient whose lifespan runs migrations against ``metadata_path``."""
    from db33studio.server import create_app

    with TestClient(create_app()) as client:
        yield client


@pytest.fixture()
def sqlite_db(tmp_path: Path) -> Path:
    path = tmp_path / "target.db"
    seed_sqlite(path)
    return path


@pytest.fixture()
def sqlite_connection(api_client: TestClient, sqlite_db: Path) -> dict[str, Any]:
    return create_connection(
        api_client,
        name="Demo",
        engine="sqlite",
        file_path=str(sqlite_db),
    )


@pytest_asyncio.fixture()
async def sqlite_engine(sqlite_db: Path) -> Any:
    from db33studio.engines.sqlite import open as open_sqlite

    engine = await open_sqlite(
        {"engine": "sqlite", "file_path": str(sqlite_db), "params": "{}"}
    )
    try:
        yield engine
    finally:
        await engine.close()
