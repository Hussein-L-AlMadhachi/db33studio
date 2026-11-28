"""Create the demo SQLite database used in the README walkthrough.

Run it from anywhere:

    python scripts/seed_demo.py

It rewrites ``data/demo.db`` in the repository root from scratch, so it is safe
to re-run and always produces the same data. No other database is touched.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "demo.db"

STATUSES = ("paid", "pending", "cancelled")
CITIES = ("Berlin", "Lisbon", "Oslo", None)

SCHEMA = """
DROP VIEW IF EXISTS daily_revenue;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS customers;

CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE,
    city TEXT,
    vip INTEGER NOT NULL DEFAULT 0,
    balance REAL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'paid', 'cancelled')),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    shipped_at TEXT
);

CREATE INDEX idx_orders_status_created ON orders (status, created_at DESC);
CREATE INDEX idx_orders_customer ON orders (customer_id);

CREATE VIEW daily_revenue AS
    SELECT date(created_at) AS day,
           count(*) AS orders,
           sum(total_cents) AS total_cents
    FROM orders
    GROUP BY date(created_at);
"""


def seed(path: Path = DB_PATH) -> tuple[int, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.executescript(SCHEMA)
        connection.executemany(
            "INSERT INTO customers "
            "(id, name, email, city, vip, balance, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    index,
                    f"Customer {index:02d}",
                    f"customer{index:02d}@example.test",
                    CITIES[index % len(CITIES)],
                    index % 3 == 0,
                    None if index % 5 == 0 else round(index * 12.5, 2),
                    f"2026-01-{index:02d}T09:00:00",
                )
                for index in range(1, 11)
            ],
        )
        connection.executemany(
            "INSERT INTO orders "
            "(id, customer_id, status, total_cents, currency, notes, created_at, shipped_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    index,
                    (index % 10) + 1,
                    STATUSES[index % 3],
                    1500 + index * 275,
                    "USD" if index % 7 else "EUR",
                    None if index % 4 == 0 else f"Order note {index}",
                    f"2026-02-{(index % 28) + 1:02d}T{8 + index % 12:02d}:{index % 60:02d}:00",
                    None
                    if STATUSES[index % 3] != "paid"
                    else f"2026-02-{(index % 28) + 2:02d}T14:00:00",
                )
                for index in range(1, 41)
            ],
        )
        connection.commit()
        return (
            connection.execute("SELECT count(*) FROM customers").fetchone()[0],
            connection.execute("SELECT count(*) FROM orders").fetchone()[0],
        )
    finally:
        connection.close()


def main() -> None:
    customers, orders = seed()
    print(f"Seeded {DB_PATH} with {customers} customers and {orders} orders.")


if __name__ == "__main__":
    main()
