---
name: split-verifiable-prs
description: Split multi-part work into small, independently verifiable, easily reversible pull requests.
---

# Skill: Split Verifiable PRs

## Use when
A feature or migration touches more than one architectural layer or exceeds roughly 200 changed lines.

## Steps
1. List the distinct responsibilities in the task (schema, backend endpoint, UI surface, data backfill).
2. Order them so each unit leaves main green and deployable on its own.
3. Separate structural refactoring PRs from behavioral feature PRs.
4. Put partial user-facing work behind a flag or internal route until all units land.
5. Isolate any one-way-door operation (dropping columns, deleting customer rows) into its own human-approved PR.
