"""SQLite persistence.

A single file database is enough for the intended scale (a small merchant
reconciling their own incoming payments) and keeps deployment to one
process with no external services. All writes that decide whether an order
is paid happen inside a transaction so two concurrent notifications cannot
both claim the same order.
"""

from __future__ import annotations

import sqlite3
import threading

from .models import Order, OrderStatus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    base_amount_paise INTEGER NOT NULL,
    payable_amount_paise INTEGER NOT NULL,
    status TEXT NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    paid_at REAL,
    reference TEXT,
    metadata TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_orders_status_amount
    ON orders (status, payable_amount_paise);

CREATE TABLE IF NOT EXISTS processed_events (
    event_key TEXT PRIMARY KEY,
    order_id TEXT,
    processed_at REAL NOT NULL
);

-- Amounts recently released by a paid/expired order stay quarantined for a
-- short window. A delayed duplicate notification for the previous order
-- must not be able to match a new order that reused the same amount.
CREATE TABLE IF NOT EXISTS amount_quarantine (
    payable_amount_paise INTEGER PRIMARY KEY,
    released_at REAL NOT NULL
);
"""


class Store:
    def __init__(self, path: str = ":memory:") -> None:
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock, self._conn:
            self._conn.executescript(_SCHEMA)

    # -- orders ---------------------------------------------------------
    def insert_order(self, order: Order) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    order.id,
                    order.base_amount_paise,
                    order.payable_amount_paise,
                    order.status.value,
                    order.created_at,
                    order.expires_at,
                    order.paid_at,
                    order.reference,
                    order.metadata,
                ),
            )

    def get_order(self, order_id: str) -> Order | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM orders WHERE id = ?", (order_id,)
            ).fetchone()
        return _to_order(row) if row else None

    def pending_orders(self, now: float) -> list[Order]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM orders WHERE status = 'pending' AND expires_at > ?",
                (now,),
            ).fetchall()
        return [_to_order(row) for row in rows]

    def reserved_amounts(self, now: float, quarantine_seconds: float) -> set[int]:
        """Payable amounts that must not be handed to a new order."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT payable_amount_paise FROM orders "
                "WHERE status = 'pending' AND expires_at > ?",
                (now,),
            ).fetchall()
            quarantined = self._conn.execute(
                "SELECT payable_amount_paise FROM amount_quarantine "
                "WHERE released_at > ?",
                (now - quarantine_seconds,),
            ).fetchall()
        return {row[0] for row in rows} | {row[0] for row in quarantined}

    def mark_paid(self, order_id: str, reference: str | None, now: float) -> bool:
        """Transition pending -> paid exactly once. Returns False if the
        order was no longer pending (already paid, expired, or cancelled)."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE orders SET status = 'paid', paid_at = ?, reference = ? "
                "WHERE id = ? AND status = 'pending'",
                (now, reference, order_id),
            )
            if cursor.rowcount:
                row = self._conn.execute(
                    "SELECT payable_amount_paise FROM orders WHERE id = ?",
                    (order_id,),
                ).fetchone()
                self._quarantine(row[0], now)
            return bool(cursor.rowcount)

    def cancel_order(self, order_id: str, now: float) -> bool:
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE orders SET status = 'cancelled' "
                "WHERE id = ? AND status = 'pending'",
                (order_id,),
            )
            if cursor.rowcount:
                row = self._conn.execute(
                    "SELECT payable_amount_paise FROM orders WHERE id = ?",
                    (order_id,),
                ).fetchone()
                self._quarantine(row[0], now)
            return bool(cursor.rowcount)

    def expire_orders(self, now: float) -> int:
        with self._lock, self._conn:
            rows = self._conn.execute(
                "SELECT payable_amount_paise FROM orders "
                "WHERE status = 'pending' AND expires_at <= ?",
                (now,),
            ).fetchall()
            cursor = self._conn.execute(
                "UPDATE orders SET status = 'expired' "
                "WHERE status = 'pending' AND expires_at <= ?",
                (now,),
            )
            for row in rows:
                self._quarantine(row[0], now)
            return cursor.rowcount

    # -- event idempotency ---------------------------------------------
    def seen_event(self, event_key: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM processed_events WHERE event_key = ?",
                (event_key,),
            ).fetchone()
        return row is not None

    def record_event(self, event_key: str, order_id: str | None, now: float) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT OR IGNORE INTO processed_events VALUES (?, ?, ?)",
                (event_key, order_id, now),
            )

    def _quarantine(self, payable_amount_paise: int, now: float) -> None:
        self._conn.execute(
            "INSERT INTO amount_quarantine VALUES (?, ?) "
            "ON CONFLICT(payable_amount_paise) DO UPDATE SET released_at = ?",
            (payable_amount_paise, now, now),
        )


def _to_order(row: sqlite3.Row) -> Order:
    return Order(
        id=row["id"],
        base_amount_paise=row["base_amount_paise"],
        payable_amount_paise=row["payable_amount_paise"],
        status=OrderStatus(row["status"]),
        created_at=row["created_at"],
        expires_at=row["expires_at"],
        paid_at=row["paid_at"],
        reference=row["reference"],
        metadata=row["metadata"],
    )
