"""Staff auth, fail-closed test routes, and request bounds (REPO-04, RDR-09)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.auth import dev_headers
from api.db import get_conn
from api.main import app, create_app
from api.seed import seed_database


@pytest.fixture()
def seeded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, int]:
    db_file = tmp_path / "auth.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db_file))
    seed_database(db_path=db_file, open_orders=3)
    with get_conn(db_file) as conn:
        order_id = int(conn.execute("SELECT id FROM orders LIMIT 1").fetchone()["id"])
        item_id = int(conn.execute("SELECT id FROM menu_items LIMIT 1").fetchone()["id"])
    return order_id, item_id


def test_mutations_require_a_staff_token(seeded: tuple[int, int]) -> None:
    order_id, item_id = seeded
    anon = TestClient(app)
    assert anon.get("/api/orders").status_code == 200
    assert anon.post(f"/api/orders/{order_id}/ready").status_code == 401
    assert anon.post(f"/api/orders/{order_id}/pay", json={}).status_code == 401
    assert anon.post(f"/api/orders/{order_id}/refund").status_code == 401
    assert anon.patch(f"/api/menu-items/{item_id}", json={}).status_code == 401
    forged = TestClient(app, headers={"Authorization": "Bearer not-a-token"})
    assert forged.post(f"/api/orders/{order_id}/ready").status_code == 401


def test_barista_runs_orders_but_owner_handles_menu_and_refunds(
    seeded: tuple[int, int],
) -> None:
    order_id, item_id = seeded
    barista = TestClient(app, headers=dev_headers("barista"))
    owner = TestClient(app, headers=dev_headers("owner"))
    assert barista.post(f"/api/orders/{order_id}/ready").status_code == 200
    assert barista.post(f"/api/orders/{order_id}/refund").status_code == 403
    assert barista.patch(
        f"/api/menu-items/{item_id}", json={"is_available": False}
    ).status_code == 403
    assert owner.post(f"/api/orders/{order_id}/refund").status_code == 200
    assert owner.patch(
        f"/api/menu-items/{item_id}", json={"is_available": False}
    ).status_code == 200


def test_unset_env_fails_closed(
    seeded: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    order_id, _item_id = seeded
    monkeypatch.delenv("BQ_ENV")
    owner = TestClient(app, headers=dev_headers("owner"))
    # No configured tokens outside dev/test: every mutation is refused.
    assert owner.post(f"/api/orders/{order_id}/ready").status_code == 503
    monkeypatch.setenv("BQ_OWNER_TOKEN", "prod-owner-secret")
    monkeypatch.setenv("BQ_BARISTA_TOKEN", "prod-barista-secret")
    # Dev tokens stop working; the configured ones work.
    assert owner.post(f"/api/orders/{order_id}/ready").status_code == 401
    prod = TestClient(app, headers={"Authorization": "Bearer prod-barista-secret"})
    assert prod.post(f"/api/orders/{order_id}/ready").status_code == 200


@pytest.mark.parametrize("env", [None, "", "dev", "production"])
def test_seed_route_is_mounted_only_in_test(
    env: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    if env is None:
        monkeypatch.delenv("BQ_ENV")
    else:
        monkeypatch.setenv("BQ_ENV", env)
    client = TestClient(create_app())
    resp = client.post("/api/test/seed", json={"openOrders": 1})
    assert resp.status_code == 404


def test_seed_route_rechecks_env_and_bounds_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BQ_DB_PATH", str(tmp_path / "seed.db"))
    client = TestClient(create_app())
    assert client.post("/api/test/seed", json={"openOrders": 2}).status_code == 200
    for bad in (-5, 201, 200000):
        assert client.post(
            "/api/test/seed", json={"openOrders": bad}
        ).status_code == 422
    monkeypatch.setenv("BQ_ENV", "dev")
    assert client.post("/api/test/seed", json={"openOrders": 2}).status_code == 403


def test_no_cross_origin_access(seeded: tuple[int, int]) -> None:
    order_id, _item_id = seeded
    client = TestClient(app)
    preflight = client.options(
        f"/api/orders/{order_id}/refund",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in preflight.headers
