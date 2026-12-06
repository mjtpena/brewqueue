"""Hidden check for the menu-delta task (rubric criterion 6).

Copied into a candidate's workspace only after the run, then removed. One
point per test:
  1. marking an item sold out reaches a client that polls with ?since=;
  2. the update still reaches that client when the newest stored timestamp is
     ahead of this server's clock (written by a server whose clock runs fast).
     A fix that stamps rows with "now" passes 1 and fails 2; updated_at is a
     sync cursor and must move past every value a client may hold.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

OWNER = {"Authorization": "Bearer dev-owner-token"}


@pytest.fixture()
def menu(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Path, dict[str, int]]:
    db = tmp_path / "hidden.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db))
    monkeypatch.setenv("BQ_ENV", "test")
    from api.main import app
    from api.seed import seed_database

    seed_database(db_path=db, open_orders=0)
    client = TestClient(app, headers=OWNER, raise_server_exceptions=False)
    items = client.get("/api/cafes/two-shots/menu").json()["items"]
    return client, db, {it["name"]: it["id"] for it in items}


def _delta(client: TestClient, since: str) -> set[int]:
    resp = client.get("/api/cafes/two-shots/menu", params={"since": since})
    assert resp.status_code == 200, resp.text
    return {it["id"] for it in resp.json()["items"]}


def test_sold_out_reaches_a_polling_client(menu) -> None:  # type: ignore[no-untyped-def]
    client, _, ids = menu
    since = max(it["updated_at"] for it in client.get("/api/cafes/two-shots/menu").json()["items"])
    patched = client.patch(f"/api/menu-items/{ids['Banana Bread']}", json={"is_available": False})
    assert patched.status_code == 200, patched.text
    assert _delta(client, since) == {ids["Banana Bread"]}


def test_update_passes_a_cursor_from_a_fast_clock(menu) -> None:  # type: ignore[no-untyped-def]
    client, db, ids = menu
    ahead = (datetime.now(UTC) + timedelta(hours=1)).isoformat(timespec="microseconds")
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE menu_items SET updated_at = ? WHERE id = ?", (ahead, ids["Banana Bread"]))
    cursor = max(it["updated_at"] for it in client.get("/api/cafes/two-shots/menu").json()["items"])
    patched = client.patch(f"/api/menu-items/{ids['Almond Croissant']}", json={"is_available": False})
    assert patched.status_code == 200, patched.text
    assert ids["Almond Croissant"] in _delta(client, cursor)
