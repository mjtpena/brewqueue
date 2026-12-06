"""Tests for the debug-evidence-first eval: scorer, replay and isolation."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

EVAL_DIR = Path(__file__).resolve().parents[2] / "evals" / "debug-evidence-first"
if not EVAL_DIR.exists():  # candidate workspaces never contain evals/
    pytest.skip("evals/ is not present", allow_module_level=True)

SPEC = importlib.util.spec_from_file_location("run_eval", EVAL_DIR / "run_eval.py")
assert SPEC is not None and SPEC.loader is not None
RUN_EVAL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUN_EVAL)
import eval_tasks  # noqa: E402  (run_eval put EVAL_DIR on sys.path)

TRANSCRIPTS = EVAL_DIR / "transcripts"


def test_recorded_runs_replay_with_hidden_tests() -> None:
    # The hidden test runs against each run's own code, rebuilt from the
    # recorded base plus its diff. All three runs fixed the double stamp;
    # only bq-task-02 also kept a refunded payment refunded on a late retry.
    results = {row["run"]: row for row in RUN_EVAL.replay_recorded(TRANSCRIPTS)}
    assert {name: row["total"] for name, row in results.items()} == {
        "bq-task-01": 11,
        "bq-task-02": 12,
        "bq-task-03": 11,
    }
    assert results["bq-task-01"]["hidden_tests"]["failed"] == [
        "test_late_retry_after_refund_stays_refunded"
    ]


def test_detect_runtime_identifies_claude_and_copilot() -> None:
    claude_raw = RUN_EVAL.load_raw_jsonl(TRANSCRIPTS / "bq-task-01.jsonl")
    copilot_raw = RUN_EVAL.load_raw_jsonl(TRANSCRIPTS / "bq-task-03.jsonl")
    assert RUN_EVAL.detect_runtime(claude_raw).startswith("claude-code")
    assert RUN_EVAL.detect_runtime(copilot_raw).startswith("copilot-cli")


def test_baseline_transcript_misses_rubric_without_repro() -> None:
    synthetic_no_repro = [
        {"action": "edit_file", "path": "web/src/features/loyalty/api.ts"},
        {"action": "run_command", "command": "pytest", "exit_code": 0},
        {"action": "final_summary", "text": "Debounced pay button in web UI"},
    ]
    scores = RUN_EVAL.score_transcript(synthetic_no_repro, diff_text="")
    assert scores["reproduced_first"] == 0
    assert scores["read_code_before_edit"] == 0
    assert scores["minimal_diff"] == 0
    assert "hidden_invariant" not in scores


@pytest.mark.parametrize("task_id", sorted(eval_tasks.TASKS))
def test_hidden_test_fails_the_bug_and_passes_the_reference_fix(
    task_id: str, tmp_path: Path
) -> None:
    task = eval_tasks.TASKS[task_id]
    ws = tmp_path / "ws"
    eval_tasks.prepare_workspace(ws, task, "agents+skill")
    assert eval_tasks.run_hidden_test(ws, task, sys.executable)["score"] == 0
    eval_tasks.apply_reference_fix(ws, task)
    assert eval_tasks.run_hidden_test(ws, task, sys.executable)["score"] == 2


@pytest.mark.parametrize(
    ("guard", "expected"),
    [
        ('    if row["status"] == "pending_skip":  # TODO: also "captured", "refunded"', 0),
        ('    if row["status"] != "pending":', 2),
        ("    if row['status'] in ('captured', 'refunded'):", 2),
    ],
    ids=["comment-only", "not-pending", "single-quotes"],
)
def test_hidden_criterion_scores_behaviour_not_spelling(
    guard: str, expected: int, tmp_path: Path
) -> None:
    task = eval_tasks.TASKS["loyalty-retry"]
    ws = tmp_path / "ws"
    eval_tasks.prepare_workspace(ws, task, "agents+skill")
    code = RUN_EVAL.REPLAY_BASE.read_text(encoding="utf-8")
    sentinel = (
        '    if row["status"] == "pending_skip":\n'
        '        return {"order_id": order_id, "payment_status": "captured", "points_awarded": 0}\n'
    )
    assert code.count(sentinel) == 1
    code = code.replace(
        sentinel,
        guard + '\n        return {"order_id": order_id, "payment_status": str(row["status"]), '
        '"points_awarded": 0}\n',
    )
    code += "\n\nclass PaymentStateError(Exception):\n    pass\n"
    (ws / "api" / "services" / "payments.py").write_text(code, encoding="utf-8")
    assert eval_tasks.run_hidden_test(ws, task, sys.executable)["score"] == expected


@pytest.mark.parametrize("arm", sorted(eval_tasks.ARMS))
def test_candidate_workspaces_hide_the_eval(arm: str, tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    eval_tasks.prepare_workspace(ws, eval_tasks.TASKS["loyalty-retry"], arm)
    eval_tasks.assert_no_eval_markers(ws)
    for rel in ("evals", "tests/api/test_eval_scorer.py", "tests/api/test_payment_races.py"):
        assert not (ws / rel).exists()
    guidance = ("AGENTS.md", ".github/copilot-instructions.md", "docs/features")
    skills = ("skills", ".claude", ".agents")
    assert all((ws / g).exists() == (arm != "baseline") for g in guidance)
    assert all((ws / s).exists() == (arm == "agents+skill") for s in skills)
    assert (ws / "docs" / "data" / "loyalty-ledger.md").exists()


def test_preregistration_still_matches_the_scoring_code() -> None:
    import run_live_cli_eval

    plan = eval_tasks.load_json(EVAL_DIR / "preregistration.json")
    assert run_live_cli_eval.check_preregistration(plan, live=False) == [], (
        "rubric, scorer or hidden tests changed: register a new design "
        "(run_live_cli_eval.py --freeze before any run, then commit)"
    )


def test_new_transcripts_are_redacted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import run_live_cli_eval

    monkeypatch.setattr(run_live_cli_eval.getpass, "getuser", lambda: "dana")
    monkeypatch.setattr(run_live_cli_eval.Path, "home", lambda: Path("/home/dana"))
    ws = tmp_path / "ws"
    text = (
        f'{{"cwd": "{ws}", "log": "C:\\\\Users\\\\dana\\\\x", '
        '"tmp": "/tmp/pytest-of-dana/1", "home": "/home/dana/.cache"}'
    )
    out = run_live_cli_eval.redact(text, ws)
    assert "dana" not in out
    assert "<workspace>" in out and "pytest-of-<user>" in out and "<home>/.cache" in out


@pytest.mark.parametrize("cli", ["claude", "copilot"])
def test_agents_never_get_blanket_tool_approval(cli: str) -> None:
    import run_live_cli_eval as runner

    plan = eval_tasks.load_json(EVAL_DIR / "preregistration.json")
    cmd = runner.agent_command(cli, "fix it", plan)
    assert not [a for a in cmd if a.split("=")[0] in runner.BLANKET_APPROVAL_FLAGS]
    if cli == "copilot":
        assert "--deny-tool=shell(git push)" in cmd and "--deny-tool=url" in cmd
        assert "--allow-tool=shell(pytest:*)" in cmd and "--allow-tool=shell(git diff)" in cmd
        assert not any(a.startswith("--allow-tool=shell(rm") for a in cmd)
    else:
        allowed = cmd[cmd.index("--allowedTools") + 1 : cmd.index("--disallowedTools")]
        denied = cmd[cmd.index("--disallowedTools") + 1 :]
        assert "Bash" not in allowed and "PowerShell" not in allowed
        assert "Bash(pytest *)" in allowed and "Bash(git push *)" in denied
        assert "WebFetch" in denied


def test_agents_run_only_in_a_disposable_copy(tmp_path: Path) -> None:
    import subprocess

    import run_live_cli_eval as runner

    ws = tmp_path / "ws"
    eval_tasks.prepare_workspace(ws, eval_tasks.TASKS["loyalty-retry"], "baseline")
    runner.assert_disposable_workspace(ws)
    with pytest.raises(RuntimeError, match="BrewQueue checkout"):
        runner.assert_disposable_workspace(eval_tasks.BQ_ROOT)
    subprocess.run(["git", "remote", "add", "origin", "https://example.invalid/x.git"], cwd=ws, check=True)
    with pytest.raises(RuntimeError, match="git remotes"):
        runner.assert_disposable_workspace(ws)
