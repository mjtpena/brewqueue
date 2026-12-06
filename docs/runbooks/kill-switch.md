# Runbook: Stop Agent Auto-Merge (Kill Switch)

**For humans.** Agents may read this file; they never run it. Anyone on the team may pull
the switch; the Tech Lead decides when to turn it back on.

GitHub has no single "pause the merge queue" button, and no rule that a label can switch off.
In BrewQueue, a PR merges without a human only when two things hold: the ruleset's one
required approval comes from the BQ-020 job (`github-actions[bot]`), and auto-merge is on.
Each step below removes one of those, using a setting GitHub actually has. Do them in order;
step 1 alone stops new agent merges.

## 1. Stop new merges (minutes)
1. **Stop the approvals.** Settings, Actions, General, Workflow permissions: turn off **Allow
   GitHub Actions to create and approve pull requests**. The BQ-020 job can no longer approve
   anything, so every new PR waits for a human approval.
2. **Remove the labels and turn off auto-merge on each open PR.** Without its label, a PR makes
   the BQ-020 job dismiss the approval it already gave:
   ```bash
   for label in auto:copy auto:deps; do
     gh pr list --label "$label" --state open --json number --jq '.[].number' |
       while read -r pr; do
         gh pr edit "$pr" --remove-label "$label"
         gh pr merge "$pr" --disable-auto
       done
   done
   ```
   Then check that no open PR still shows an approval from `github-actions[bot]`. Dismiss any
   that remain in the PR's review list. GitHub can't dismiss approvals in bulk, and with step 1
   off the job may be unable to do it either.
3. **Turn off auto-merge for the repository.** Settings, General, Pull Requests: clear **Allow
   auto-merge**. Two limits: this setting does not apply to branches that require a merge queue,
   and GitHub's docs don't say whether PRs that already have auto-merge enabled keep it. That is
   why step 2 disables it on each PR.
4. **If you use a merge queue,** remove the queued PRs from the branch's merge queue page.
5. **To hold every merge,** raise the ruleset's required approvals to 2 (Settings, Rules,
   Rulesets). An approval from the BQ-020 job can then never be enough on its own.

## 2. Stop the agents (minutes)
1. Suspend the builder bot's GitHub App installation (Settings, GitHub Apps, Suspend), or
   revoke its token. Do the same for any verifier bot.
2. Cancel running workflow runs started by the bots:
   `gh run list --status in_progress --json databaseId --jq '.[].databaseId' | xargs -n1 gh run cancel`
3. Check the ruleset's bypass list. It names actors, not labels. Remove any agent, bot or App
   that was added there.

## 3. Record it
Add an entry to `docs/trust-log.md`: what happened, who pulled the switch, and which task
types drop a rung (see the demotion rules in `docs/trust-register.md`).

## Turning it back on
Reverse the steps in the opposite order (section 2, then 1.5 back to 1.1) only after the failure
mode has an automated check, and say which check in the trust log entry. Re-apply labels by
hand: the BQ-020 job only approves a label applied by a human.
