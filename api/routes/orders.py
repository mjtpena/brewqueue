"""Order queue and Barista Board transition endpoints."""

from __future__ import annotations

import json
import sqlite3
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from api.auth import require_staff
from api.db import get_conn, utc_timestamp
from api.money import Money
from api.services.payments import (
    PaymentStateError,
    capture_order_payment,
    refund_order_payment,
)

router = APIRouter(tags=["orders"])

OrderStatus = Literal["open", "ready", "refunded"]


class PayRequest(BaseModel):
    """Payment attempt request; ``retry_succeeds`` simulates the gateway outcome."""

    retry_succeeds: bool = True


def _require_order(conn: sqlite3.Connection, order_id: int) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT id, order_number, status, updated_at FROM orders WHERE id = ?",
        (order_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return row


@router.get("/api/orders")
def list_orders(
    cafe: str = Query(default="two-shots", max_length=64),
    status: Annotated[OrderStatus | None, Query()] = None,
) -> dict[str, object]:
    """List orders for the Barista Board."""
    with get_conn() as conn:
        cafe_row = conn.execute(
            "SELECT id FROM cafes WHERE slug = ?",
            (cafe,),
        ).fetchone()
        if cafe_row is None:
            raise HTTPException(status_code=404, detail="Cafe not found")

        if status:
            rows = conn.execute(
                """
                SELECT id, order_number, customer_id, customer_name, items_json,
                       total_cents, status, created_at, updated_at
                FROM orders
                WHERE cafe_id = ? AND status = ?
                ORDER BY order_number ASC
                """,
                (cafe_row["id"], status),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, order_number, customer_id, customer_name, items_json,
                       total_cents, status, created_at, updated_at
                FROM orders
                WHERE cafe_id = ?
                ORDER BY order_number ASC
                """,
                (cafe_row["id"],),
            ).fetchall()

    orders = [
        {
            "id": int(r["id"]),
            "order_number": int(r["order_number"]),
            "customer_id": int(r["customer_id"]),
            "customer_name": r["customer_name"],
            "items": json.loads(r["items_json"]),
            "total_cents": int(r["total_cents"]),
            "total_formatted": Money(int(r["total_cents"])).format(),
            "status": r["status"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]
    return {"orders": orders}


@router.post(
    "/api/orders/{order_id}/ready",
    dependencies=[Depends(require_staff("barista", "owner"))],
)
def mark_order_ready(order_id: int) -> dict[str, object]:
    """Mark an open order ready and capture its payment in one transaction."""
    with get_conn(write=True) as conn:
        row = _require_order(conn, order_id)
        if row["status"] == "refunded":
            raise HTTPException(
                status_code=409,
                detail=f"Order {order_id} was refunded and cannot be marked ready",
            )
        try:
            payment = capture_order_payment(conn, order_id=order_id, retry_succeeds=True)
        except PaymentStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if payment["payment_status"] != "captured":
            raise HTTPException(
                status_code=409,
                detail=f"Order {order_id} payment is {payment['payment_status']}",
            )

        updated_at = str(row["updated_at"])
        if row["status"] == "open":
            updated_at = utc_timestamp()
            conn.execute(
                "UPDATE orders SET status = 'ready', updated_at = ? "
                "WHERE id = ? AND status = 'open'",
                (updated_at, order_id),
            )
    return {
        "id": order_id,
        "order_number": int(row["order_number"]),
        "status": "ready",
        "updated_at": updated_at,
        "payment": payment,
    }


@router.post(
    "/api/orders/{order_id}/pay",
    dependencies=[Depends(require_staff("barista", "owner"))],
)
def pay_order(order_id: int, body: PayRequest) -> dict[str, str | int]:
    """Process or retry a customer payment without duplicating loyalty points."""
    with get_conn(write=True) as conn:
        _require_order(conn, order_id)
        try:
            return capture_order_payment(
                conn,
                order_id=order_id,
                retry_succeeds=body.retry_succeeds,
            )
        except PaymentStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post(
    "/api/orders/{order_id}/refund",
    dependencies=[Depends(require_staff("owner"))],
)
def refund_order(order_id: int) -> dict[str, str | int]:
    """Refund a paid order and record a compensating loyalty ledger adjustment."""
    with get_conn(write=True) as conn:
        _require_order(conn, order_id)
        try:
            return refund_order_payment(conn, order_id=order_id)
        except PaymentStateError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
