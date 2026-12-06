"""Integration tests for idempotent payment retries and loyalty stamps."""

from pathlib import Path

from fastapi.testclient import TestClient

from api.auth import dev_headers
from api.db import get_conn
from api.main import app
from api.seed import seed_database


def test_payment_retry_awards_points_only_once(
    tmp_path: Path, monkeypatch
) -> None:
    db_file = tmp_path / "test_loyalty.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db_file))
    seed_database(db_path=db_file, open_orders=5)

    with get_conn(db_file) as conn:
        row = conn.execute(
            "SELECT id, customer_id FROM orders WHERE order_number = 1"
        ).fetchone()
        assert row is not None
        order_id = int(row["id"])
        customer_id = int(row["customer_id"])

    client = TestClient(app, headers=dev_headers("owner"))
    # First attempt declines: zero points awarded.
    r1 = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": False})
    assert r1.status_code == 200
    assert r1.json()["payment_status"] == "pending"
    assert r1.json()["points_awarded"] == 0

    # Second attempt succeeds: 1 point awarded.
    r2 = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": True})
    assert r2.status_code == 200
    assert r2.json()["payment_status"] == "captured"
    assert r2.json()["points_awarded"] == 1

    # Duplicate retry after capture: 0 additional points.
    r3 = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": True})
    assert r3.status_code == 200
    assert r3.json()["points_awarded"] == 0

    loyalty = client.get(f"/api/customers/{customer_id}/loyalty").json()
    assert loyalty["points"] == 1


def test_payment_retry_after_refund_stays_refunded(
    tmp_path: Path, monkeypatch
) -> None:
    db_file = tmp_path / "test_loyalty_refund.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db_file))
    seed_database(db_path=db_file, open_orders=5)

    with get_conn(db_file) as conn:
        row = conn.execute(
            "SELECT id, customer_id FROM orders WHERE order_number = 1"
        ).fetchone()
        assert row is not None
        order_id = int(row["id"])
        customer_id = int(row["customer_id"])

    client = TestClient(app, headers=dev_headers("owner"))
    paid = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": True})
    assert paid.json()["points_awarded"] == 1
    refunded = client.post(f"/api/orders/{order_id}/refund")
    assert refunded.json()["payment_status"] == "refunded"

    # A late gateway retry after the refund must not re-capture the payment.
    late = client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": True})
    assert late.status_code == 200
    assert late.json()["payment_status"] == "refunded"
    assert late.json()["points_awarded"] == 0
    assert "amount" in late.json()

    with get_conn(db_file) as conn:
        status = conn.execute(
            "SELECT status FROM payments WHERE order_id = ?", (order_id,)
        ).fetchone()["status"]
    assert status == "refunded"

    loyalty = client.get(f"/api/customers/{customer_id}/loyalty").json()
    assert loyalty["points"] == 0
