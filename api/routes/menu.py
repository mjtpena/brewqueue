"""Menu synchronization and Owner Portal update endpoints."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.auth import require_staff
from api.db import get_conn, utc_timestamp
from api.money import Money

router = APIRouter(tags=["menu"])


class MenuItemPatch(BaseModel):
    """Payload for toggling item availability or editing description."""

    is_available: bool | None = None
    description: str | None = Field(default=None, max_length=500)


def parse_since(raw: str) -> str:
    """Normalize a ``since`` cursor to the stored UTC timestamp format."""
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise HTTPException(
            status_code=422,
            detail="since must be an ISO-8601 timestamp with a UTC offset; "
            "URL-encode it, because a raw '+' decodes to a space",
        )
    return utc_timestamp(moment)


def next_menu_timestamp(conn: sqlite3.Connection) -> str:
    """Return a sync timestamp later than any stored one.

    Call it inside the write transaction, so timestamps follow commit order
    and a delta-sync client can never skip an update.
    """
    moment = datetime.now(UTC)
    latest = conn.execute("SELECT MAX(updated_at) AS latest FROM menu_items").fetchone()
    if latest is not None and latest["latest"]:
        floor = datetime.fromisoformat(latest["latest"]) + timedelta(microseconds=1)
        moment = max(moment, floor)
    return utc_timestamp(moment)


@router.get("/api/cafes/{slug}/menu")
def get_menu(
    slug: str,
    since: str | None = Query(default=None, max_length=64),
) -> dict[str, object]:
    """Return cafe metadata and menu items, optionally filtered by updated_at."""
    since_ts = parse_since(since) if since else None
    with get_conn() as conn:
        cafe = conn.execute(
            "SELECT id, slug, name, notice FROM cafes WHERE slug = ?",
            (slug,),
        ).fetchone()
        if cafe is None:
            raise HTTPException(status_code=404, detail="Cafe not found")

        if since_ts:
            rows = conn.execute(
                """
                SELECT id, name, category, price_cents, is_available, description, updated_at
                FROM menu_items
                WHERE cafe_id = ? AND updated_at > ?
                ORDER BY id
                """,
                (cafe["id"], since_ts),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, name, category, price_cents, is_available, description, updated_at
                FROM menu_items
                WHERE cafe_id = ?
                ORDER BY id
                """,
                (cafe["id"],),
            ).fetchall()

    items = [
        {
            "id": int(r["id"]),
            "name": r["name"],
            "category": r["category"],
            "price_cents": int(r["price_cents"]),
            "price_formatted": Money(int(r["price_cents"])).format(),
            "is_available": bool(r["is_available"]),
            "description": r["description"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]
    return {
        "cafe": {"slug": cafe["slug"], "name": cafe["name"], "notice": cafe["notice"]},
        "items": items,
    }


@router.patch(
    "/api/menu-items/{item_id}",
    dependencies=[Depends(require_staff("owner"))],
)
def patch_menu_item(item_id: int, patch: MenuItemPatch) -> dict[str, object]:
    """Update menu item availability or description and advance updated_at."""
    with get_conn(write=True) as conn:
        existing = conn.execute(
            "SELECT id, name, is_available, description FROM menu_items WHERE id = ?",
            (item_id,),
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Menu item not found")

        new_avail = (
            int(patch.is_available)
            if patch.is_available is not None
            else int(existing["is_available"])
        )
        new_desc = (
            patch.description if patch.description is not None else existing["description"]
        )
        now = next_menu_timestamp(conn)
        conn.execute(
            """
            UPDATE menu_items
            SET is_available = ?, description = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_avail, new_desc, now, item_id),
        )
        updated = conn.execute(
            """
            SELECT id, name, category, price_cents, is_available, description, updated_at
            FROM menu_items WHERE id = ?
            """,
            (item_id,),
        ).fetchone()
    assert updated is not None
    return {
        "id": int(updated["id"]),
        "name": updated["name"],
        "category": updated["category"],
        "price_cents": int(updated["price_cents"]),
        "price_formatted": Money(int(updated["price_cents"])).format(),
        "is_available": bool(updated["is_available"]),
        "description": updated["description"],
        "updated_at": updated["updated_at"],
    }
