# Repository Instructions for GitHub Copilot

Read [AGENTS.md](../AGENTS.md) as the primary index for build commands,
repository layout, and non-negotiable architectural rules (`BQ-007`, `BQ-012`,
`BQ-019`, `BQ-020`).

- Feature maps live in `docs/features/` (verify changes with
  `python tools/checks/check_feature_maps.py`).
- Rule guides live in `docs/rules/`.
- Data invariants live in `docs/data/loyalty-ledger.md`.
- Task playbooks live in `skills/` (mirrored in `.agents/skills/` and `.claude/skills/`).
- Run `python scripts/verify.py` on a clean state before claiming done.
