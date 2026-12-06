---
name: investigate-data-anomaly
description: Diagnose unexpected loyalty or order metrics using read-only SQL checks before touching application code.
---

# Skill: Investigate Data Anomaly

## Use when
A dashboard metric, loyalty stamp balance, or reconciliation report disagrees with expectations.

## Do not use when
The anomaly is already reproduced as a failing application test; use
`debug-evidence-first` instead.

## Steps
1. Check data freshness (`MAX(updated_at)` and `MAX(created_at)`).
2. Run row-count and duplicate-key checks against the natural unique keys (`order_id, entry_type`).
3. Execute the read-only invariant queries in `tests/api/test_data_contracts.py`.
4. Trace any violating `order_id` through `payments` and `loyalty_ledger` before proposing a fix.
5. Run every query read-only; never `UPDATE` or `DELETE` while diagnosing.

## Definition of done
- Every violating row is explained by a named code path or data event.
- The invariant queries return 0 rows after the proposed fix.

## Evidence to attach
- The invariant query output before and after, with violating `order_id`s.
