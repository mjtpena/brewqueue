"""Concurrency regressions: pay and refund racing on the same order (REPO-02)."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from api.auth import dev_headers
from api.db import get_conn
from api.main import app
from api.seed import seed_database
from api.services.payments import capture_order_payment, refund_order_payment
from tests.api.test_data_contracts import INVARIANT_SQL

# (payment status, order status) pairs a correct system can end in.
CONSISTENT = {
    ("pending", "open"),
    ("captured", "open"),
    ("captured", "ready"),
    ("refunded", "refunded"),
}


def _state(db_file: Path) -> tuple[list[tuple[Any, ...]], set[tuple[str, str]]]:
    with get_conn(db_file) as conn:
        violations = [tuple(r) for r in conn.execute(INVARIANT_SQL).fetchall()]
        pairs = {
            (r["p"], r["o"])
            for r in conn.execute(
                "SELECT p.status AS p, o.status AS o FROM payments p "
                "JOIN orders o ON o.id = p.order_id"
            )
        }
    return violations, pairs


class _HookedConnection:
    """Run ``hook`` once, just before the first ``UPDATE payments``."""

    def __init__(self, conn: sqlite3.Connection, hook: Callable[[], None]) -> None:
        self._conn = conn
        self._hook: Callable[[], None] | None = hook

    def execute(self, sql: str, params: Any = ()) -> sqlite3.Cursor:
        if self._hook and sql.lstrip().upper().startswith("UPDATE PAYMENTS"):
            hook, self._hook = self._hook, None
            hook()
        return self._conn.execute(sql, params)


def _plain_conn(db_file: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_file, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def test_refund_landing_inside_a_capture_keeps_the_ledger_consistent(
    tmp_path: Path,
) -> None:
    """Deterministic interleaving: a refund commits between the capture's
    read and its write. Python-side status checks lose this race; SQL guards
    (``WHERE status = 'pending'`` / ``'captured'``) do not."""
    db_file = tmp_path / "race.db"
    seed_database(db_path=db_file, open_orders=3)
    with get_conn(db_file) as conn:
        order_id = int(
            conn.execute("SELECT id FROM orders WHERE order_number = 1").fetchone()["id"]
        )

    def refund_now() -> None:
        other = _plain_conn(db_file)
        try:
            refund_order_payment(other, order_id=order_id)
            other.commit()
        except Exception:
            other.rollback()  # an unpaid order must refuse the refund
        finally:
            other.close()

    payer = _plain_conn(db_file)
    try:
        capture_order_payment(
            _HookedConnection(payer, refund_now),  # type: ignore[arg-type]
            order_id=order_id,
        )
        payer.commit()
    finally:
        payer.close()

    violations, pairs = _state(db_file)
    assert violations == []
    assert pairs <= CONSISTENT, pairs


def test_concurrent_pay_and_refund_requests_never_break_invariants(
    tmp_path: Path, monkeypatch
) -> None:
    """Stress the HTTP routes: every order gets a pay and a refund at once."""
    db_file = tmp_path / "race_http.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db_file))
    seed_database(db_path=db_file, open_orders=30)
    with get_conn(db_file) as conn:
        order_ids = [int(r["id"]) for r in conn.execute(
            "SELECT id FROM orders WHERE status = 'open'"
        )]

    client = TestClient(app, headers=dev_headers("owner"))
    statuses: list[int] = []
    lock = threading.Lock()

    def call(path: str, body: dict[str, bool] | None, gate: threading.Barrier) -> None:
        gate.wait()
        resp = client.post(path, json=body) if body is not None else client.post(path)
        with lock:
            statuses.append(resp.status_code)

    threads = []
    for oid in order_ids:
        gate = threading.Barrier(2)
        threads.append(threading.Thread(
            target=call, args=(f"/api/orders/{oid}/pay", {"retry_succeeds": True}, gate)
        ))
        threads.append(threading.Thread(
            target=call, args=(f"/api/orders/{oid}/refund", None, gate)
        ))
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)

    assert set(statuses) <= {200, 409}, statuses
    violations, pairs = _state(db_file)
    assert violations == []
    assert pairs <= CONSISTENT, pairs
