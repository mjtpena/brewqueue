"""Deterministic test-seeding endpoint, mounted only when BQ_ENV=test."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.auth import require_test_env
from api.seed import MAX_OPEN_ORDERS, seed_database

router = APIRouter(tags=["test"])


class SeedRequest(BaseModel):
    """Seed configuration for automated browser and API verification."""

    cafe: str = Field(default="two-shots", pattern=r"^[a-z0-9-]{1,40}$")
    openOrders: int = Field(default=40, ge=0, le=MAX_OPEN_ORDERS)


@router.post("/api/test/seed", dependencies=[Depends(require_test_env)])
def seed_for_test(body: SeedRequest) -> dict[str, int | str]:
    """Reset and seed the database (api/main.py mounts this only in test)."""
    return seed_database(cafe_slug=body.cafe, open_orders=body.openOrders)
