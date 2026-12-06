"""Staff authentication for state-changing routes (rule BQ-019).

Two roles: ``owner`` (menu edits and refunds) and ``barista`` (the order
flow). Each role has a bearer token read from ``BQ_OWNER_TOKEN`` and
``BQ_BARISTA_TOKEN``. The well-known development tokens below apply only
when ``BQ_ENV`` is ``dev`` or ``test``, so a deployment that sets neither
the tokens nor ``BQ_ENV`` refuses every mutation (fails closed).
"""

from __future__ import annotations

import hmac
import os
from collections.abc import Callable
from typing import Literal

from fastapi import Header, HTTPException

Role = Literal["owner", "barista"]

TOKEN_ENV_VARS: dict[Role, str] = {
    "owner": "BQ_OWNER_TOKEN",
    "barista": "BQ_BARISTA_TOKEN",
}
# Public by design: valid only while BQ_ENV is dev or test. The Vite dev
# proxy (web/vite.config.ts) sends the owner token on the developer's behalf.
DEV_TOKENS: dict[Role, str] = {
    "owner": "dev-owner-token",
    "barista": "dev-barista-token",
}


def dev_or_test_env() -> bool:
    """True only when BQ_ENV is explicitly set to dev or test."""
    return os.environ.get("BQ_ENV", "") in {"dev", "test"}


def staff_tokens() -> dict[Role, str]:
    """Return the configured token for each role (env first, dev fallback)."""
    tokens: dict[Role, str] = {}
    for role, var in TOKEN_ENV_VARS.items():
        token = os.environ.get(var, "")
        if not token and dev_or_test_env():
            token = DEV_TOKENS[role]
        if token:
            tokens[role] = token
    return tokens


def dev_headers(role: Role) -> dict[str, str]:
    """Authorization header for a development token (tests and demos)."""
    return {"Authorization": f"Bearer {DEV_TOKENS[role]}"}


def require_staff(*allowed: Role) -> Callable[..., Role]:
    """Build a dependency that admits only staff holding one of ``allowed``."""
    if not allowed:
        raise ValueError("require_staff() needs at least one role")

    def dependency(authorization: str | None = Header(default=None)) -> Role:
        tokens = staff_tokens()
        if not tokens:
            raise HTTPException(
                status_code=503,
                detail="Staff authentication is not configured: set "
                "BQ_OWNER_TOKEN and BQ_BARISTA_TOKEN",
            )
        if len(set(tokens.values())) != len(tokens):
            raise HTTPException(
                status_code=503,
                detail="Owner and barista tokens must differ",
            )
        scheme, _, presented = (authorization or "").partition(" ")
        role: Role | None = None
        if scheme.lower() == "bearer" and presented:
            for candidate, token in tokens.items():
                if hmac.compare_digest(presented.encode(), token.encode()):
                    role = candidate
        if role is None:
            raise HTTPException(
                status_code=401,
                detail="Staff token required",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if role not in allowed:
            raise HTTPException(
                status_code=403,
                detail=f"The {role} role cannot do this; "
                f"it needs: {', '.join(allowed)}",
            )
        return role

    return dependency


def require_test_env() -> None:
    """Admit a request only while BQ_ENV is exactly ``test``."""
    if os.environ.get("BQ_ENV") != "test":
        raise HTTPException(
            status_code=403, detail="Test seeding runs only when BQ_ENV=test"
        )
