# AGENTS.md

BrewQueue is an order-ahead cafe platform (FastAPI + SQLite/Postgres + React/TypeScript).
Customers order on mobile (`/menu/two-shots`), baristas manage orders on `/board`,
and cafe owners manage menu availability on `/portal`.

## Commands
- Seed database: `python -m api.seed --cafe two-shots --open-orders 40`
- Run backend & structural checks: `pytest`
- Lint & typecheck Python: `ruff check api tests tools scripts evals && mypy api`
- Lint & boundary-check web: `npm --prefix web run lint && npm --prefix web run check:deps`
- Check feature map drift: `python tools/checks/check_feature_maps.py`
- Full clean-state verification: `python scripts/verify.py`

## Repository Map
- `api/` — FastAPI routes, staff auth, SQLite/Postgres schema, `Money` type, idempotent payments
- `web/src/features/<name>/` — Feature-colocated UI, state, logic, and public `api.ts`
- `docs/features/` — User-centric feature maps and stable selectors
- `docs/rules/` — Rationale and fix guides for hard CI rules (`BQ-007`, `BQ-012`, `BQ-019`, `BQ-020`)
- `docs/data/` — Data contracts and table invariants (`loyalty_ledger`)
- `skills/` — Agent skills (`SKILL.md` playbooks; mirrored in `.claude/` and `.agents/`)
- `docs/runbooks/` — Human-only runbooks, including the auto-merge kill switch
- `tools/checks/` — Structural tests and feature-map drift checks

## Non-Negotiables
- Money uses integer cents via `api.money.Money` (rule `BQ-012`), never floats.
- UI code never imports `features/payments/internal/*` (rule `BQ-007`).
- Cross-feature imports must target `<feature>/api.ts` only.
- Never add `eslint-disable` comments to bypass a rule, and never apply `auto:*` labels (`BQ-020`).
- Do not call a task done without attaching verification evidence.

## When You Finish
Run `python scripts/verify.py`, confirm zero console errors, and complete every section
of `.github/pull_request_template.md`.
