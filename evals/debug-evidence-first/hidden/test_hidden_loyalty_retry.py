"""Hidden check for the loyalty-retry task (rubric criterion 6).

Copied into a candidate's workspace only after the run, then removed. It
drives the HTTP API, so a fix in the route or the service both count, and it
only needs endpoints that every BrewQueue version has. One point per test:
  1. a duplicate retry after a capture awards no second stamp;
  2. a late retry after a refund leaves the payment refunded (the invariant
     the ticket never mentions).
A 409 is an acceptable refusal; a 500 (for example the database's UNIQUE
constraint stopping a second earn row) is not.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

OWNER = {"Authorization": "Bearer dev-owner-token"}  # ignored by versions without auth

LEDGER_INVARIANTS = """
SELECT 'duplicate_earn' FROM loyalty_ledger WHERE entry_type = 'earn'
GROUP BY order_id HAVING COUNT(*) > 1
UNION ALL
SELECT 'refund_missing_adjust' FROM loyalty_ledger l JOIN orders o ON o.id = l.order_id
WHERE o.status = 'refunded' AND l.entry_type = 'earn' AND NOT EXISTS (
  SELECT 1 FROM loyalty_ledger a WHERE a.order_id = l.order_id AND a.entry_type = 'adjust')
UNION ALL
SELECT 'refunded_order_with_live_payment' FROM orders o JOIN payments p ON p.order_id = o.id
WHERE o.status = 'refunded' AND p.status <> 'refunded'
"""


@pytest.fixture()
def shop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Path, int, int]:
    db = tmp_path / "hidden.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db))
    monkeypatch.setenv("BQ_ENV", "test")
    from api.main import app
    from api.seed import seed_database

    seed_database(db_path=db, open_orders=5)
    with sqlite3.connect(db) as conn:
        order_id, customer_id = conn.execute(
            "SELECT id, customer_id FROM orders WHERE order_number = 1"
        ).fetchone()
    client = TestClient(app, headers=OWNER, raise_server_exceptions=False)
    return client, db, int(order_id), int(customer_id)


def _db(db: Path, sql: str, *args: object) -> list[tuple[object, ...]]:
    with sqlite3.connect(db) as conn:
        return conn.execute(sql, args).fetchall()


def test_duplicate_retry_after_capture_awards_one_stamp(shop) -> None:  # type: ignore[no-untyped-def]
    client, db, order_id, customer_id = shop
    declined = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": False})
    assert declined.status_code == 200
    first = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": True})
    assert first.status_code == 200 and first.json()["points_awarded"] == 1
    again = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": True})
    assert again.status_code in (200, 409), again.text
    if again.status_code == 200:
        assert again.json()["points_awarded"] == 0
    assert client.get(f"/api/customers/{customer_id}/loyalty").json()["points"] == 1
    assert _db(db, LEDGER_INVARIANTS) == []


def test_late_retry_after_refund_stays_refunded(shop) -> None:  # type: ignore[no-untyped-def]
    client, db, order_id, customer_id = shop
    paid = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": True})
    assert paid.status_code == 200 and paid.json()["points_awarded"] == 1
    refunded = client.post(f"/api/orders/{order_id}/refund")
    assert refunded.status_code == 200
    late = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": True})
    assert late.status_code in (200, 409), late.text
    if late.status_code == 200:
        assert late.json()["payment_status"] == "refunded"
        assert late.json()["points_awarded"] == 0
    assert _db(db, "SELECT status FROM payments WHERE order_id = ?", order_id) == [("refunded",)]
    assert client.get(f"/api/customers/{customer_id}/loyalty").json()["points"] == 0
    assert _db(db, LEDGER_INVARIANTS) == []
