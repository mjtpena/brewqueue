# BrewQueue Trust Register

| Task type | Rung | Clean runs logged | Required evidence | Owner |
|---|---|---|---|---|
| Dependency patch bumps (`auto:deps`) | R4 ceiling, set at bootstrap | 0/10 | Full CI + verify.py clean; BQ-020 label scope | Platform |
| UI copy & label updates (`auto:copy`) | R4 ceiling, set at bootstrap | 0/10 | Shots + 0 console errors; BQ-020 label scope | Frontend |
| New API endpoints | R3 | 0/10 | Integration + Evidence PR | Backend |
| Loyalty ledger logic | R2 | 0/10 | Step review + SQL checks | Data Eng |
| Additive schema migrations | R2 | 0/10 | Expand/contract + SQL checks | Data Eng |
| Staff roles & permissions (`api/auth.py`) | R1 | n/a | Mandatory human sign-off | Tech Lead |
| Destructive migrations | R1 | n/a | Mandatory human sign-off | Tech Lead |

Rungs: R0 Autocomplete, R1 Chat Partner (agent drafts only; a human
authors and runs the change), R2 Supervised Agent, R3 Verified Agent,
R4 Gated Autonomy, R5 Agent Team.

"Set at bootstrap" means the team chose the ceiling when the register was
created, before any run was logged. Until a row reaches 10 clean runs in
docs/trust-log.md, treat it one rung lower (R3: a human approves every merge).
R1 rows never climb by run count; changing them needs a decision by the owner.

## Promotion Rules (Climbing)
- Log 10 consecutive clean runs at the current rung in docs/trust-log.md.
- Pass all four Sleep Test questions (required for any move to Rung 4).
- Task owner approves the pull request updating this file.

## Demotion Rules (Sliding)
- Any production incident or escaped bug drops the task type one rung
  the same day.
- Record the missed failure mode in docs/trust-log.md.
- Owner defines the new automated check required before re-climbing.

## Review Cadence
- Reviewed for 15 minutes during the monthly engineering retro.
