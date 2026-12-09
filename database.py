"""Accès SQLite : schéma, connexion, transactions."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from config import SCHEMA_VERSION


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS merchants (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    phone         TEXT,
    created_at    TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    id            TEXT PRIMARY KEY,
    merchant_id   TEXT NOT NULL,
    name          TEXT NOT NULL,
    nickname      TEXT,
    phone         TEXT,
    address       TEXT,
    notes         TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'ACTIVE',
    FOREIGN KEY (merchant_id) REFERENCES merchants(id)
);
CREATE INDEX IF NOT EXISTS idx_customers_merchant ON customers(merchant_id);
CREATE INDEX IF NOT EXISTS idx_customers_name ON customers(name);

CREATE TABLE IF NOT EXISTS suppliers (
    id            TEXT PRIMARY KEY,
    merchant_id   TEXT NOT NULL,
    name          TEXT NOT NULL,
    phone         TEXT,
    address       TEXT,
    notes         TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'ACTIVE',
    FOREIGN KEY (merchant_id) REFERENCES merchants(id)
);
CREATE INDEX IF NOT EXISTS idx_suppliers_merchant ON suppliers(merchant_id);

CREATE TABLE IF NOT EXISTS products (
    id             TEXT PRIMARY KEY,
    merchant_id    TEXT NOT NULL,
    name           TEXT NOT NULL,
    sku            TEXT,
    unit           TEXT NOT NULL DEFAULT 'unit',
    unit_cost      REAL NOT NULL DEFAULT 0,
    unit_price     REAL NOT NULL DEFAULT 0,
    stock_qty      REAL NOT NULL DEFAULT 0,
    low_stock_threshold REAL NOT NULL DEFAULT 5,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'ACTIVE',
    FOREIGN KEY (merchant_id) REFERENCES merchants(id)
);
CREATE INDEX IF NOT EXISTS idx_products_merchant ON products(merchant_id);

CREATE TABLE IF NOT EXISTS transactions (
    id             TEXT PRIMARY KEY,
    merchant_id    TEXT NOT NULL,
    type           TEXT NOT NULL,
    customer_id    TEXT,
    supplier_id    TEXT,
    amount         REAL NOT NULL,
    paid_amount    REAL NOT NULL DEFAULT 0,
    due_date       TEXT,
    reference_id   TEXT,
    description    TEXT,
    status         TEXT NOT NULL DEFAULT 'ACTIVE',
    correction_of  TEXT,
    cancel_reason  TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    occurred_at    TEXT NOT NULL,
    FOREIGN KEY (merchant_id) REFERENCES merchants(id),
    FOREIGN KEY (customer_id) REFERENCES customers(id),
    FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
);
CREATE INDEX IF NOT EXISTS idx_tx_merchant_type ON transactions(merchant_id, type);
CREATE INDEX IF NOT EXISTS idx_tx_customer ON transactions(customer_id);
CREATE INDEX IF NOT EXISTS idx_tx_supplier ON transactions(supplier_id);

CREATE TABLE IF NOT EXISTS transaction_lines (
    id             TEXT PRIMARY KEY,
    transaction_id TEXT NOT NULL,
    product_id     TEXT NOT NULL,
    quantity       REAL NOT NULL,
    unit_price     REAL NOT NULL,
    FOREIGN KEY (transaction_id) REFERENCES transactions(id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES products(id)
);
CREATE INDEX IF NOT EXISTS idx_lines_tx ON transaction_lines(transaction_id);

CREATE TABLE IF NOT EXISTS payments (
    id             TEXT PRIMARY KEY,
    merchant_id    TEXT NOT NULL,
    transaction_id TEXT,
    customer_id    TEXT,
    supplier_id    TEXT,
    amount         REAL NOT NULL,
    method         TEXT,
    notes          TEXT,
    status         TEXT NOT NULL DEFAULT 'ACTIVE',
    correction_of  TEXT,
    cancel_reason  TEXT,
    created_at     TEXT NOT NULL,
    occurred_at    TEXT NOT NULL,
    FOREIGN KEY (merchant_id) REFERENCES merchants(id),
    FOREIGN KEY (transaction_id) REFERENCES transactions(id),
    FOREIGN KEY (customer_id) REFERENCES customers(id),
    FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
);
CREATE INDEX IF NOT EXISTS idx_pay_merchant ON payments(merchant_id);
CREATE INDEX IF NOT EXISTS idx_pay_customer ON payments(customer_id);
CREATE INDEX IF NOT EXISTS idx_pay_supplier ON payments(supplier_id);

CREATE TABLE IF NOT EXISTS stock_movements (
    id             TEXT PRIMARY KEY,
    merchant_id    TEXT NOT NULL,
    product_id     TEXT NOT NULL,
    movement_type  TEXT NOT NULL,
    quantity       REAL NOT NULL,
    unit_cost      REAL,
    reference_id   TEXT,
    notes          TEXT,
    created_at     TEXT NOT NULL,
    occurred_at    TEXT NOT NULL,
    FOREIGN KEY (merchant_id) REFERENCES merchants(id),
    FOREIGN KEY (product_id) REFERENCES products(id)
);
CREATE INDEX IF NOT EXISTS idx_stock_product ON stock_movements(product_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id             TEXT PRIMARY KEY,
    merchant_id    TEXT NOT NULL,
    entity         TEXT NOT NULL,
    entity_id      TEXT NOT NULL,
    action         TEXT NOT NULL,
    payload        TEXT,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log(entity, entity_id);
"""


class Database:
    """Wrapper SQLite avec transactions explicites."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = sqlite3.connect(str(self.db_path), isolation_level=None, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA synchronous = NORMAL")
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Transaction avec COMMIT/ROLLBACK garantis."""
        conn = self.connect()
        conn.execute("BEGIN")
        try:
            yield conn
        except Exception:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")

    def initialize(self, merchant_id: str, merchant_name: str) -> None:
        conn = self.connect()
        conn.executescript(SCHEMA_SQL)
        conn.execute(
            "INSERT OR IGNORE INTO schema_meta(key, value) VALUES (?, ?)",
            ("schema_version", str(SCHEMA_VERSION)),
        )
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """INSERT OR IGNORE INTO merchants(id, name, created_at, schema_version)
               VALUES (?, ?, ?, ?)""",
            (merchant_id, merchant_name, now, SCHEMA_VERSION),
        )

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return list(self.connect().execute(sql, params).fetchall())

    def query_one(self, sql: str, params: tuple = ()) -> sqlite3.Row | None:
        return self.connect().execute(sql, params).fetchone()

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        return self.connect().execute(sql, params)