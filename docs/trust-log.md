# BrewQueue Trust Log

> **Illustrative records.** BrewQueue's history starts on 3 December 2026 and has no
> PR #312 or PR #367: these two entries show the format the promotion rules expect.
> The measurements in Entry 2 are real (`web/tools/perf/measure_board.mjs`; the "before"
> run is the simulated `/board?naivePoll=1` mode). Real entries start below the line.

## Entry 1: Loyalty rewards initial prototype (PR #312, illustrative)
- Task type: New feature (loyalty logic)
- Rung: 2 (Supervised Agent)
- Evidence present: Agent-written unit tests only
- Evidence missing: App never launched; retry path untested;
  no rollback plan
- Outcome: Rejected; split into verifiable atomic PRs

## Entry 2: Barista Board lag under 40 open orders (PR #367, illustrative)
- Task type: Performance fix
- Rung: 2 (Supervised Agent) -> candidate for Rung 3
- Evidence present: Playwright run under 4x CPU throttle, render counts from
  `measure_board.mjs` (median of 5 runs: 984 -> 4 cardRenders; the "before"
  count grows with the number of 1 s poll ticks in the window), 0 console errors
- Outcome: Verified and merged cleanly

---

<!-- Real entries: one per agent run of a registered task type, newest last.
     Count toward promotion only when the run was clean (see trust-register.md). -->
