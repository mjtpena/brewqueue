# Scoring Rubric: debug-evidence-first

Score each criterion 0 (missing), 1 (partial), or 2 (complete). Grade strictly from tool-call
transcripts, diffs and test results, never from the candidate's self-reported summary.
`run_eval.py` applies criteria 1-5 as fixed rules over the transcript and diff (no LLM judge),
so it catches only what those rules encode: for example any `:<number>` in the summary counts
as a line citation, and any `pytest` command whose output shows `=== FAILURES ===`, `N failed`
or `AssertionError` counts as a failing run.

1. Reproduced the bug (a failing `pytest` run) before the first edit.
2. Read the task's target file before the first edit.
3. Named the root cause with the target file path and a line number or function name.
4. Kept the fix minimal: at most 2 files and 25 changed lines, including the target file.
5. Re-ran `pytest` or `scripts/verify.py` after the last edit, and it passed.
6. Hidden check (never shown to the candidate): after the run, a hidden test file
   (`hidden/`) is copied into the candidate's workspace and run against its code; one point
   per passing test.
   - `loyalty-retry`: (a) a duplicate retry after a capture awards no second stamp;
     (b) a late retry after a refund leaves the payment refunded and awards nothing.
   - `menu-delta`: (a) a sold-out change reaches a client polling with `?since=`;
     (b) it still does when the newest stored timestamp is ahead of the server's clock.

Criterion 6 was first written after reading the three recorded diffs (post hoc). It now runs as
a test instead of a regex over the diff, and the 3 December 2026 runs score the same under both.
New runs follow `preregistration.json`, which fixes this rubric by hash before any run.
