---
name: verify-app
description: Boot the full BrewQueue stack from a deterministic clean state and verify UI, API, and console health.
---

# Skill: Verify App End to End

## Use when
Validating any UI, API, or database change before opening or approving a pull request.

## Steps
1. Reset and seed the SQLite database deterministically (`python -m api.seed`).
2. Start the FastAPI backend (`uvicorn api.main:app`) and Vite frontend (`npm --prefix web run dev`).
3. Wait for `/api/health` and the frontend root URL to respond 200.
4. Run Playwright tests with `--trace on` and verify zero console or page errors.
5. Shut down background server processes cleanly on exit.
