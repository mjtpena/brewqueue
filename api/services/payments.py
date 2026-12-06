"""Idempotent payment capture and loyalty point awarding.

Every payment transition is guarded in SQL (``WHERE status = ...``) and
checked by ``rowcount``, so a racing request can never move a payment out of
a state it did not see. Routes call these inside one write transaction
(``get_conn(write=True)``, which issues ``BEGIN IMMEDIATE``).
"""

from __future__ import annotations

import sqlite3

from api.db import utc_timestamp
from api.money import Money


class PaymentStateError(Exception):
    """The requested payment transition is not allowed from the current state."""


def _payment_status(conn: sqlite3.Connection, payment_id: int) -> str:
    row = conn.execute(
        "SELECT status FROM payments WHERE id = ?", (payment_id,)
    ).fetchone()
    return str(row["status"])


def capture_order_payment(
    conn: sqlite3.Connection,
    *,
    order_id: int,
    retry_succeeds: bool = True,
) -> dict[str, str | int]:
    """Capture a pending payment idempotently and award loyalty points once."""
    row = conn.execute(
        """
        SELECT p.id, p.amount_cents, o.customer_id
        FROM payments p
        JOIN orders o ON o.id = p.order_id
        WHERE p.order_id = ?
        """,
        (order_id,),
    ).fetchone()
    if row is None:
        raise PaymentStateError(f"Order {order_id} has no payment record")
    amount = Money(int(row["amount_cents"])).format()

    if not retry_succeeds:
        # Declined attempt: count it, but only while the payment is pending.
        conn.execute(
            """
            UPDATE payments SET attempt_count = attempt_count + 1
            WHERE id = ? AND status = 'pending'
            """,
            (row["id"],),
        )
        return {
            "order_id": order_id,
            "payment_status": _payment_status(conn, row["id"]),
            "amount": amount,
            "points_awarded": 0,
        }

    captured = conn.execute(
        """
        UPDATE payments
        SET status = 'captured', attempt_count = attempt_count + 1
        WHERE id = ? AND status = 'pending'
        """,
        (row["id"],),
    )
    if captured.rowcount != 1:
        # Already settled (captured or refunded): a late retry must never
        # re-capture a refunded payment or award points a second time.
        return {
            "order_id": order_id,
            "payment_status": _payment_status(conn, row["id"]),
            "amount": amount,
            "points_awarded": 0,
        }

    # Award 1 stamp only after this request captured the payment;
    # UNIQUE(order_id, entry_type) backs that up.
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO loyalty_ledger
        (customer_id, order_id, entry_type, points, created_at)
        VALUES (?, ?, 'earn', 1, ?)
        """,
        (int(row["customer_id"]), order_id, utc_timestamp()),
    )
    return {
        "order_id": order_id,
        "payment_status": "captured",
        "amount": amount,
        "points_awarded": 1 if cur.rowcount == 1 else 0,
    }


def refund_order_payment(
    conn: sqlite3.Connection,
    *,
    order_id: int,
) -> dict[str, str | int]:
    """Refund a captured payment and insert the matching negative loyalty adjustment."""
    row = conn.execute(
        """
        SELECT p.id, o.customer_id
        FROM payments p
        JOIN orders o ON o.id = p.order_id
        WHERE p.order_id = ?
        """,
        (order_id,),
    ).fetchone()
    if row is None:
        raise PaymentStateError(f"Order {order_id} has no payment record")

    refunded = conn.execute(
        "UPDATE payments SET status = 'refunded' WHERE id = ? AND status = 'captured'",
        (row["id"],),
    )
    if refunded.rowcount != 1:
        status = _payment_status(conn, row["id"])
        if status == "refunded":
            # Repeated refund: already done, nothing more to record.
            return {"order_id": order_id, "payment_status": "refunded"}
        raise PaymentStateError(
            f"Order {order_id} cannot be refunded: its payment is {status}, "
            "and only captured payments can be refunded"
        )

    now = utc_timestamp()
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
            INSERT OR IGNORE INTO loyalty_ledger
            (customer_id, order_id, entry_type, points, created_at)
            VALUES (?, ?, 'adjust', ?, ?)
            """,
            (int(row["customer_id"]), order_id, -int(earned["points"]), now),
        )
    return {"order_id": order_id, "payment_status": "refunded"}
