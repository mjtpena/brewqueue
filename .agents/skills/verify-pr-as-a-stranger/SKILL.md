---
name: verify-pr-as-a-stranger
description: Independently verify a pull request you did not author using only public artifacts.
---

# Skill: Verify PR as a Stranger

## Inputs
Read only the pull request description, linked issue, diff, and `docs/features/` maps.
Never read the builder agent's reasoning trace or chat history.

## Steps
1. Summarize the pull request's claim in one sentence. If impossible, fail immediately.
2. Run `python scripts/verify.py` from a clean seeded database.
3. Walk the primary user path described in the PR via Playwright.
4. Walk at least one adjacent user path in the same feature area.
5. Probe boundary cases: 40 open orders, empty state, slow CPU, and reload persistence.
6. Return `PASS` or `FAIL` with captured screenshots, console counts, and timings.
