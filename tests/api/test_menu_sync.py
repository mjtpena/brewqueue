"""Integration tests for Owner Portal menu sync and delta queries."""

from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from api.auth import dev_headers
from api.main import app
from api.seed import seed_database


def test_sold_out_updates_updated_at_for_delta_sync(
    tmp_path: Path, monkeypatch
) -> None:
    db_file = tmp_path / "test_menu.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db_file))
    seed_database(db_path=db_file, open_orders=5)

    client = TestClient(app, headers=dev_headers("owner"))
    initial = client.get("/api/cafes/two-shots/menu").json()
    banana = next(it for it in initial["items"] if it["name"] == "Banana Bread")
    since = banana["updated_at"]

    patched = client.patch(
        f"/api/menu-items/{banana['id']}",
        json={"is_available": False},
    )
    assert patched.status_code == 200
    assert patched.json()["is_available"] is False
    # The write must advance updated_at, or delta-sync clients never see it.
    new_ts = datetime.fromisoformat(patched.json()["updated_at"])
    assert new_ts > datetime.fromisoformat(since)

    # params= URL-encodes the "+00:00" offset; a raw "+" decodes to a space.
    delta = client.get(
        "/api/cafes/two-shots/menu", params={"since": since}
    ).json()
    changed_ids = {it["id"] for it in delta["items"]}
    assert changed_ids == {banana["id"]}


def test_delta_is_empty_once_client_has_the_change(
    tmp_path: Path, monkeypatch
) -> None:
    db_file = tmp_path / "test_menu_empty.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db_file))
    seed_database(db_path=db_file, open_orders=0)

    client = TestClient(app, headers=dev_headers("owner"))
    items = client.get("/api/cafes/two-shots/menu").json()["items"]
    first = client.patch(f"/api/menu-items/{items[0]['id']}", json={"is_available": False})
    second = client.patch(f"/api/menu-items/{items[1]['id']}", json={"description": "Fresh"})
    # Each write gets a later cursor than the one before it, in commit order.
    assert second.json()["updated_at"] > first.json()["updated_at"]

    after_first = client.get(
        "/api/cafes/two-shots/menu", params={"since": first.json()["updated_at"]}
    ).json()
    assert [it["id"] for it in after_first["items"]] == [items[1]["id"]]
    after_second = client.get(
        "/api/cafes/two-shots/menu", params={"since": second.json()["updated_at"]}
    ).json()
    assert after_second["items"] == []


def test_unencoded_since_is_rejected_not_misread(
    tmp_path: Path, monkeypatch
) -> None:
    db_file = tmp_path / "test_menu_raw.db"
    monkeypatch.setenv("BQ_DB_PATH", str(db_file))
    seed_database(db_path=db_file, open_orders=0)

    client = TestClient(app)
    since = client.get("/api/cafes/two-shots/menu").json()["items"][0]["updated_at"]
    # Interpolating the cursor into the URL turns "+00:00" into " 00:00".
    raw = client.get(f"/api/cafes/two-shots/menu?since={since}")
    assert raw.status_code == 422
