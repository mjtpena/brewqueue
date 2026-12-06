"""FastAPI application entry point for BrewQueue."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from api.db import init_db
from api.routes import health, loyalty, menu, orders, test_support


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Ensure the SQLite schema exists on startup."""
    init_db()
    yield


def create_app() -> FastAPI:
    """Build the app. No CORS middleware: the Vite dev server proxies /api,
    so browsers only ever call the API from its own origin."""
    application = FastAPI(title="BrewQueue API", version="0.1.0", lifespan=lifespan)
    application.include_router(health.router)
    application.include_router(menu.router)
    application.include_router(orders.router)
    application.include_router(loyalty.router)
    # The database-wiping seed route exists only when BQ_ENV is exactly
    # "test". Unset means production, so the route is never mounted there.
    if os.environ.get("BQ_ENV") == "test":
        application.include_router(test_support.router)
    return application


app = create_app()
