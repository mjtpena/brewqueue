"""Order and payment state machine: only legal transitions succeed (REPO-09)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.auth import dev_headers
from api.db import get_conn
from api.main import app
from api.money import Money
from api.seed import DEFAULT_MENU, SAMPLE_DRINKS, seed_database


def _setup(tmp_path: Path, monkeypatch, name: str) -> tuple[Path, TestClient, int]:
    db_file = tmp_path / name
    monkeypatch.setenv("BQ_DB_PATH", str(db_file))
    seed_database(db_path=db_file, open_orders=5)
    with get_conn(db_file) as conn:
        order_id = int(
            conn.execute("SELECT id FROM orders WHERE order_number = 1").fetchone()["id"]
        )
    return db_file, TestClient(app, headers=dev_headers("owner")), order_id


def test_refunding_an_unpaid_order_is_refused(tmp_path: Path, monkeypatch) -> None:
    db_file, client, order_id = _setup(tmp_path, monkeypatch, "unpaid.db")
    resp = client.post(f"/api/orders/{order_id}/refund")
    assert resp.status_code == 409
    with get_conn(db_file) as conn:
        row = conn.execute(
            "SELECT p.status AS p, o.status AS o FROM payments p "
            "JOIN orders o ON o.id = p.order_id WHERE o.id = ?",
            (order_id,),
        ).fetchone()
    assert (row["p"], row["o"]) == ("pending", "open")


def test_refunded_order_cannot_be_marked_ready(tmp_path: Path, monkeypatch) -> None:
    db_file, client, order_id = _setup(tmp_path, monkeypatch, "refunded.db")
    assert client.post(f"/api/orders/{order_id}/pay", json={}).status_code == 200
    assert client.post(f"/api/orders/{order_id}/refund").status_code == 200
    resp = client.post(f"/api/orders/{order_id}/ready")
    assert resp.status_code == 409
    with get_conn(db_file) as conn:
        status = conn.execute(
            "SELECT status FROM orders WHERE id = ?", (order_id,)
        ).fetchone()["status"]
    assert status == "refunded"


def test_repeat_refund_and_repeat_ready_are_idempotent(
    tmp_path: Path, monkeypatch
) -> None:
    _db, client, order_id = _setup(tmp_path, monkeypatch, "repeat.db")
    first = client.post(f"/api/orders/{order_id}/ready")
    again = client.post(f"/api/orders/{order_id}/ready")
    assert first.status_code == again.status_code == 200
    assert first.json()["payment"]["points_awarded"] == 1
    assert again.json()["payment"]["points_awarded"] == 0
    assert again.json()["updated_at"] == first.json()["updated_at"]
    assert client.post(f"/api/orders/{order_id}/refund").status_code == 200
    assert client.post(f"/api/orders/{order_id}/refund").status_code == 200


def test_order_without_payment_row_returns_409(tmp_path: Path, monkeypatch) -> None:
    db_file, client, order_id = _setup(tmp_path, monkeypatch, "nopay.db")
    with get_conn(db_file) as conn:
        conn.execute("DELETE FROM payments WHERE order_id = ?", (order_id,))
    for action in ("ready", "pay", "refund"):
        resp = client.post(f"/api/orders/{order_id}/{action}", json={})
        assert resp.status_code == 409, (action, resp.status_code)
    assert client.post("/api/orders/999999/ready").status_code == 404


def test_seeded_basket_totals_come_from_the_menu(tmp_path: Path) -> None:
    db_file = tmp_path / "totals.db"
    seed_database(db_path=db_file, open_orders=len(SAMPLE_DRINKS))
    prices = {name: price for name, _c, price, _a, _d in DEFAULT_MENU}
    with get_conn(db_file) as conn:
        rows = conn.execute(
            "SELECT o.items_json, o.total_cents, p.amount_cents FROM orders o "
            "JOIN payments p ON p.order_id = o.id"
        ).fetchall()
    for row in rows:
        expected = sum((prices[n] for n in json.loads(row["items_json"])), Money(0))
        assert row["total_cents"] == row["amount_cents"] == expected.cents
    # Batch Brew ($4.00) + Almond Croissant ($6.20) is $10.20, not 2 x $4.50.
    assert Money.from_dollars("10.20").cents in {r["total_cents"] for r in rows}
