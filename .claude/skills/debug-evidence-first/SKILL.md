---
name: debug-evidence-first
description: Reproduce a bug and capture observable evidence before proposing a root cause or editing code.
---

# Skill: Evidence-First Debugging

## Use when
Investigating a bug report, unexpected API behavior, or failing end-to-end flow.

## Do not use when
Applying a purely mechanical formatting change or refactoring already covered by a passing characterization suite.

## Steps
1. Reproduce the failure on a clean seeded state (`python -m api.seed` or `POST /api/test/seed`).
2. Capture observable evidence: failing test output, HTTP status/body, console logs, or performance trace.
3. Read the exact execution path implicated by the evidence.
4. Name the root cause with file path, symbol name, and line number before editing.
5. Apply the minimal fix and re-run the exact same reproduction path.

## Definition of done
- The original reproduction passes with zero workarounds.
- Full verification (`python scripts/verify.py`) exits 0.

## Evidence to attach
- Failing command output before the fix and passing command output after the fix.

## Known traps
- Do not blame an external service (payment gateway, webhook, network)
  without a log line or captured response that shows it misbehaving.
- Do not edit code before the reproduction fails on a clean seed.
