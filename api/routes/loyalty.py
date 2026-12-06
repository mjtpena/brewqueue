"""Loyalty balance and ledger inspection endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from api.db import get_conn

router = APIRouter(tags=["loyalty"])


@router.get("/api/customers/{customer_id}/loyalty")
def get_loyalty_balance(customer_id: int) -> dict[str, object]:
    """Compute a customer's current stamp balance from the loyalty ledger."""
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT COALESCE(SUM(points), 0) AS balance,
                   COUNT(*) AS entry_count
            FROM loyalty_ledger
            WHERE customer_id = ?
            """,
            (customer_id,),
        ).fetchone()
    balance = int(row["balance"]) if row else 0
    return {
        "customer_id": customer_id,
        "points": balance,
        "free_coffee_ready": balance >= 9 and balance % 10 == 9,
        "next_free_in": 10 - (balance % 10),
        "entries": int(row["entry_count"]) if row else 0,
    }
