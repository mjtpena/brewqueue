"""Health check endpoint."""

import os

from fastapi import APIRouter, Response

router = APIRouter(tags=["health"])


@router.get("/api/health")
def health(response: Response) -> dict[str, str]:
    """Return service readiness status."""
    # scripts/verify.py sets BQ_INSTANCE_ID so it can prove it is talking to
    # the server it started, not a stale one left on the same port.
    instance = os.environ.get("BQ_INSTANCE_ID")
    if instance:
        response.headers["X-BrewQueue-Instance"] = instance
    return {"status": "ok"}
