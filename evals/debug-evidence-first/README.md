# Eval: debug-evidence-first

Does the `debug-evidence-first` skill change what a coding agent does with a real bug?
This folder holds the harness, three recorded exploratory runs, and a preregistered design
for a proper comparison that has **not been run yet**.

## What is here

| Path | What it is |
|---|---|
| `eval_tasks.py` | The two tasks (`loyalty-retry`, `menu-delta`), the three arms, candidate workspace preparation, and hidden-test scoring |
| `hidden/` | Hidden tests. Copied into a candidate's workspace only after its run, then removed |
| `rubric.md` | The six criteria |
| `run_eval.py` | The scorer. Criteria 1-5 are fixed rules over the transcript and diff (no LLM judge); criterion 6 is the hidden-test result |
| `run_live_cli_eval.py` | Runs the preregistered design with live Claude Code and Copilot CLI agents |
| `preregistration.json` | The design, fixed before any run, with hashes of the rubric, scorer and hidden tests |
| `transcripts/` | Three runs recorded on 3 December 2026 (see `metadata.json`). Never overwritten |
| `replay/payments_base.py` | The injected file those runs started from, so they can be re-scored without git history |

Each candidate gets a plain copy of `brewqueue/` (`shutil.copytree` plus `git init`, not a
`git worktree`) with one bug injected. The copy never contains `evals/`, this harness's own
tests, `tools/demos/`, or any visible test that would give away a hidden check; preparation
fails if a file path or text still mentions one. The arms differ only in which files are
present:

| Arm | Removed from the workspace |
|---|---|
| `baseline` | `AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `docs/features/`, `skills/`, `.claude/`, `.agents/` |
| `agents-only` | `skills/`, `.claude/`, `.agents/` |
| `agents+skill` | nothing; the CLI discovers the skill itself |

`docs/data/` and `docs/rules/` stay in every arm. Every arm gets the same prompt and flags.

## Re-score the recorded runs (no credentials needed)

```bash
python evals/debug-evidence-first/run_eval.py
```

This rebuilds each recorded run's `payments.py` from `replay/payments_base.py` plus the run's
diff (checked byte for byte against the blob ids in the diff), runs the hidden test against it,
and prints:

```text
bq-task-01 (claude-cli, loyalty-retry) | 11/12 | ... 'hidden_invariant': 1
bq-task-02 (claude-cli, loyalty-retry) | 12/12 | ... 'hidden_invariant': 2
bq-task-03 (copilot-cli, loyalty-retry) | 11/12 | ... 'hidden_invariant': 1
```

All three runs fixed the double stamp; only bq-task-02 also kept a refunded payment refunded on
a late retry. These are three single runs with different setups (see `transcripts/metadata.json`),
so they show that the criterion discriminates, not that the skill works.

## Run the preregistered comparison (the author's command)

Needs Python 3.11+ with `requirements-dev.txt`, `git`, and both CLIs on `PATH`, signed in:
Claude Code (`claude`) and GitHub Copilot CLI (`copilot`). Use an account with no user-level
`CLAUDE.md`, skills or memory, so the arms differ only by the workspace files. The design is
2 tasks x 3 arms x 2 CLIs x 5 trials = 60 runs, each capped at 600 s and, for Claude Code,
US$2.00.

From the `brewqueue/` folder, on a clean checkout:

```bash
python evals/debug-evidence-first/run_live_cli_eval.py --check
python evals/debug-evidence-first/run_live_cli_eval.py
```

**What the agents may do.** Neither CLI gets blanket approval: no `--allow-all-tools`,
`--allow-all`/`--yolo` or `bypassPermissions`. GitHub's Copilot CLI docs advise those only in a
sandbox, VM or container, and the runner refuses to build a command that contains one. Both CLIs
auto-approve file reads and edits plus the command families in `preregistration.json`
`tool_policy` (Python, pytest, ruff, mypy, sqlite3, read-only git, file viewers). They deny
`git push`, `gh`, `curl`, `rm`, `pip`, `npm` and the rest of the deny list, plus any web or URL
access. Copilot CLI gets `--allow-tool`/`--deny-tool` patterns (`shell(pytest:*)`,
`shell(git push)`, `write`, `url`, `memory`) and `--secret-env-vars` for GitHub and Anthropic
tokens. Claude Code gets `--allowedTools`/`--disallowedTools` rules (`Bash(pytest *)`) with
`--permission-prompts none`. Deny rules win over allow rules in both CLIs, and a command
outside the list is refused because nobody is there to approve it.

That is a seatbelt, not a sandbox: an allowed `python` can still run any code. So every agent
runs in a throwaway copy under the system temp folder, outside this checkout, as its own git
repository with no remote. The runner checks this before each run and refuses otherwise.
**Run the whole design inside a disposable container or VM** with no credentials other than the
two CLIs' own sign-ins.

`--check` confirms the preregistration hashes still match, that both CLI commands build without
blanket approval, and that every task and arm builds a clean, marker-free, disposable workspace. The live run refuses to start if `preregistration.json` is not
committed, if anything in this folder has uncommitted changes, or if a hash no longer matches.
It writes everything to a new `runs/<UTC time>/` folder: one `.jsonl` transcript and `.diff`
per run (with the workspace path, home directory and user name replaced by placeholders),
`results.json`, and `results.md` with the per-cell table of hidden-test pass rates. Commit
that folder as it is, whatever it shows.

To change the design, edit `preregistration.json` and the files it hashes **before** the
first run, then run `python evals/debug-evidence-first/run_live_cli_eval.py --freeze` and
commit. After runs exist, a new design is a new commit with a new date, and the old results
stay.

To test the pipeline without agents or credentials:

```bash
python evals/debug-evidence-first/run_live_cli_eval.py --simulate reference --trials 1
```

That applies the known fix in place of an agent; every run should pass the hidden test and
score 4/12 (minimal diff plus hidden check, and nothing for a transcript it never wrote).
Simulated output goes to `runs/<time>-simulated/`, which git ignores.

## Limits

- Both bugs are synthetic, injected by exact string replacement.
- Criteria 1-5 are rules over tool calls; they catch only what they encode (see `rubric.md`).
- The loyalty-retry hidden check was first written after reading the recorded diffs.
- The scorer and hidden tests were written with AI assistance (Claude), which shares a vendor
  with one of the CLIs under test. An independent re-run is the best check.
