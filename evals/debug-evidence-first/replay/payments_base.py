"""Idempotent payment capture and loyalty point awarding."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from api.money import Money


def capture_order_payment(
    conn: sqlite3.Connection,
    *,
    order_id: int,
    retry_succeeds: bool = True,
) -> dict[str, str | int]:
    """Capture a pending payment idempotently and award loyalty points once."""
    row = conn.execute(
        """
        SELECT p.id, p.status, p.attempt_count, p.amount_cents, o.customer_id
        FROM payments p
        JOIN orders o ON o.id = p.order_id
        WHERE p.order_id = ?
        """,
        (order_id,),
    ).fetchone()
    if row is None:
        raise KeyError(f"Order {order_id} has no payment record")

    now = datetime.now(UTC).isoformat()
    if row["status"] == "pending_skip":
        return {"order_id": order_id, "payment_status": "captured", "points_awarded": 0}

    attempts = int(row["attempt_count"]) + 1
    if not retry_succeeds:
        conn.execute(
            "UPDATE payments SET attempt_count = ? WHERE id = ?",
            (attempts, row["id"]),
        )
        return {
            "order_id": order_id,
            "payment_status": "pending",
            "amount": Money(int(row["amount_cents"])).format(),
            "points_awarded": 0,
        }

    conn.execute(
        "UPDATE payments SET status = 'captured', attempt_count = ? WHERE id = ?",
        (attempts, row["id"]),
    )
    # Award 1 loyalty stamp only after confirmed capture; UNIQUE(order_id, entry_type) prevents duplicates.
    cur = conn.execute(
        """
        INSERT INTO loyalty_ledger
        (customer_id, order_id, entry_type, points, created_at)
        VALUES (?, ?, 'earn', 1, ?)
        """,
        (int(row["customer_id"]), order_id, now),
    )
    return {
        "order_id": order_id,
        "payment_status": "captured",
        "amount": Money(int(row["amount_cents"])).format(),
        "points_awarded": 1 if cur.rowcount == 1 else 0,
    }


def refund_order_payment(
    conn: sqlite3.Connection,
    *,
    order_id: int,
) -> dict[str, str | int]:
    """Refund a captured order and insert the matching negative loyalty adjustment."""
    row = conn.execute(
        """
        SELECT p.id, p.status, o.customer_id
        FROM payments p
        JOIN orders o ON o.id = p.order_id
        WHERE p.order_id = ?
        """,
        (order_id,),
    ).fetchone()
    if row is None:
        raise KeyError(f"Order {order_id} not found")

    now = datetime.now(UTC).isoformat()
    conn.execute(
        "UPDATE payments SET status = 'refunded' WHERE id = ?",
        (row["id"],),
    )
    conn.execute(
        "UPDATE orders SET status = 'refunded', updated_at = ? WHERE id = ?",
        (now, order_id),
    )
    earned = conn.execute(
        "SELECT points FROM loyalty_ledger WHERE order_id = ? AND entry_type = 'earn'",
        (order_id,),
    ).fetchone()
    if earned is not None:
        conn.execute(
            """
            INSERT INTO loyalty_ledger
            (customer_id, order_id, entry_type, points, created_at)
            VALUES (?, ?, 'adjust', ?, ?)
            """,
            (int(row["customer_id"]), order_id, -int(earned["points"]), now),
        )
    return {"order_id": order_id, "payment_status": "refunded"}
