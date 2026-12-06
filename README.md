# BrewQueue

BrewQueue is the companion code for *The Autonomous Engineer*
(<https://theautonomousengineer.com>): a small order-ahead cafe app built to show,
with runnable code, how to make AI coding agents verify their own work. Customers
order on `/menu/two-shots`, baristas work the queue on `/board`, and the owner manages
the menu on `/portal`.

It is a teaching codebase, not a product: the app is small on purpose, and the
guardrails, tests and evals around it are the point.

## Prerequisites

- **Python 3.11 or newer** (tested on 3.11 and 3.13; CI runs 3.11 and 3.14)
- **Node.js 20.19+ or 22.13+** (`web/.nvmrc` says 22) with npm
- **git**
- Linux, macOS or Windows. Commands below are for bash or zsh; in PowerShell, set an
  environment variable with `$env:BQ_ENV = "dev"` instead of the `BQ_ENV=dev` prefix.

## Install

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\Activate.ps1
pip install --require-hashes -r requirements-dev.txt
npm --prefix web ci
npx --prefix web playwright install --with-deps chromium
```

`requirements-dev.txt` is a hash-checked lock generated from `requirements-dev.in`.
`--with-deps` installs the system libraries Chromium needs on Linux and may ask for
`sudo`; on macOS and Windows it only downloads the browser.

## Run the app

```bash
python -m api.seed --cafe two-shots --open-orders 40
BQ_ENV=dev python -m uvicorn api.main:app --port 8000
```

In a second terminal:

```bash
BQ_ENV=dev npm --prefix web run dev
```

Open <http://127.0.0.1:5173/board>. Changes (marking orders ready, refunds, menu edits)
need a staff token. With `BQ_ENV=dev` or `BQ_ENV=test` the API accepts the public dev
tokens in `api/auth.py`, and the Vite dev proxy adds the owner token for you. With
`BQ_ENV` unset the API accepts only `BQ_OWNER_TOKEN` and `BQ_BARISTA_TOKEN`, and
refuses every change if they are not set (fail closed). The test-only reset route
`/api/test/seed` exists only when `BQ_ENV=test`.

## Verify everything

```bash
python scripts/verify.py
```

One command, nine stages: ruff, mypy, pytest (API, guardrail and eval tests), the
feature-map drift check, ESLint, dependency-cruiser, the production build, a clean
database seed, and the Playwright end-to-end specs against freshly started servers.
It stops if port 8000 or 5173 is already in use (set `BQ_API_PORT` and `BQ_WEB_PORT`
to run several checkouts side by side) and writes server logs to `.verify-logs/`.

`npm --prefix web run test:e2e` also works on its own: Playwright starts both servers
on a separate `brewqueue.e2e.db`.

Deterministic outputs (test counts, render counts, rule messages) should match the
book exactly. Timings and live agent runs will not.

## Where each chapter lives

| Chapter | Files |
|---|---|
| 1. Earned autonomy | `AGENTS.md`, `docs/trust-log.md`, `scripts/verify.py` |
| 2. Inside an AI coding agent | `api/routes/menu.py`, `tests/api/test_menu_sync.py`, `web/src/features/menu/state/useCafeMenu.ts`, `web/tests/e2e/menu-sold-out.spec.ts` |
| 3. Trust ladder and Sleep Test | `docs/trust-register.md`, `docs/trust-log.md` |
| 4. Closing the verification loop | `scripts/verify.py`, `web/tests/e2e/board-lag.spec.ts`, `web/tools/perf/measure_board.mjs`, `web/src/features/board/`, `.github/pull_request_template.md` |
| 5. Context engineering | `AGENTS.md`, `CLAUDE.md`, `docs/features/`, `docs/data/loyalty-ledger.md`, `tools/checks/check_feature_maps.py` |
| 6. Reusable skills and evaluations | `skills/`, `.claude/skills/`, `.agents/skills/`, `evals/debug-evidence-first/`, `api/services/payments.py`, `tests/api/test_loyalty_retry.py` |
| 7. Agent-first architecture | `web/src/features/`, `web/src/features/loyalty/api.ts`, `web/.dependency-cruiser.cjs` |
| 8. Review comments into hard CI rules | `web/eslint.config.mjs`, `api/money.py`, `tools/checks/test_bq007_boundaries.py`, `test_bq012_money.py`, `test_bq019_security.py`, `docs/rules/`, `tests/api/test_data_contracts.py` |
| 9. Atomic PRs, verifiers and auto-merge | `.github/workflows/`, `.github/CODEOWNERS`, `tools/checks/check_label_scope.py`, `docs/rules/BQ-020.md`, `skills/verify-pr-as-a-stranger/`, `tools/demos/run_git_bisect_demo.py` |
| 10. Multi-agent teams | `tools/demos/run_all_demos.py`, `web/vite.config.ts`, `web/playwright.config.ts`, `docs/runbooks/kill-switch.md` |
| 11. Other roles and operations | `skills/investigate-data-anomaly/`, `tests/api/test_data_contracts.py`, `docs/data/` |
| 12. In practice | `docs/trust-register.md`, `docs/trust-log.md`, `skills/` |
| Appendix A. Starter kit | `AGENTS.md`, `.github/pull_request_template.md`, `docs/rules/`, `.github/workflows/ci.yml`, `evals/debug-evidence-first/rubric.md` |

## Layout

- `api/` FastAPI app: routes, staff auth, SQLite schema, `Money` (integer cents), payments
- `web/` React + TypeScript (Vite), one folder per feature under `web/src/features/`
- `tests/api/` API, data-contract, concurrency and eval tests
- `tools/checks/` structural guardrails (rules BQ-007, BQ-012, BQ-019, BQ-020)
- `docs/` feature maps, rule docs, data contracts, trust register and log, runbooks
- `skills/` agent skills, mirrored byte for byte into `.claude/skills/` and `.agents/skills/`
- `evals/` the skill eval harness, recorded runs and a preregistered design

## License

MIT, see `LICENSE`. Third-party packages are listed in `THIRD_PARTY_NOTICES.md`.
