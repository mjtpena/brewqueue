"""SQL data-contract tests validating loyalty ledger invariants."""

from pathlib import Path

from fastapi.testclient import TestClient

from api.auth import dev_headers
from api.db import get_conn
from api.main import app
from api.seed import seed_database

INVARIANT_SQL = """
-- 1. Negative customer balances
SELECT customer_id, SUM(points) AS detail, 'negative_balance' AS violation
FROM loyalty_ledger
GROUP BY customer_id
HAVING SUM(points) < 0

UNION ALL

-- 2. Duplicate earn rows on the same order
SELECT customer_id, COUNT(*) AS detail, 'duplicate_earn' AS violation
FROM loyalty_ledger
WHERE entry_type = 'earn'
GROUP BY order_id, customer_id
HAVING COUNT(*) > 1

UNION ALL

-- 3. Earn row whose order was not captured
SELECT l.customer_id, l.order_id AS detail, 'earn_without_paid_order' AS violation
FROM loyalty_ledger l
JOIN payments p ON p.order_id = l.order_id
WHERE l.entry_type = 'earn'
  AND p.status NOT IN ('captured', 'refunded')

UNION ALL

-- 4. Refunded order with an earn row but no compensating adjust row
SELECT l.customer_id, l.order_id AS detail, 'refund_missing_adjust' AS violation
FROM loyalty_ledger l
JOIN orders o ON o.id = l.order_id
WHERE o.status = 'refunded'
  AND l.entry_type = 'earn'
  AND NOT EXISTS (
    SELECT 1 FROM loyalty_ledger adj
    WHERE adj.order_id = l.order_id AND adj.entry_type = 'adjust'
  );
"""


def test_loyalty_invariants_hold_after_pay_and_refund(
    tmp_path: Path, monkeypatch
) -> None:
    db_file = tmp_path / "test_contracts.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db_file))
    seed_database(db_path=db_file, open_orders=5)

    with get_conn(db_file) as conn:
        row = conn.execute(
            "SELECT id FROM orders WHERE order_number = 2"
        ).fetchone()
        assert row is not None
        order_id = int(row["id"])

    client = TestClient(app, headers=dev_headers("owner"))
    client.post(f"/api/orders/{order_id}/pay", json={"retry_succeeds": True})
    client.post(f"/api/orders/{order_id}/refund")

    with get_conn(db_file) as conn:
        violations = conn.execute(INVARIANT_SQL).fetchall()
        assert violations == []
