"""Tasks, arms, candidate workspaces and hidden-test scoring for the
debug-evidence-first eval. Shared by run_eval.py and run_live_cli_eval.py.

A candidate workspace is a plain copy of brewqueue/ (``shutil.copytree`` plus
``git init``; not a ``git worktree``) with one bug injected. It never contains
this folder, the scorer's own tests, or any visible test that would reveal a
task's hidden check; ``assert_no_eval_markers`` fails the run if it does.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
BQ_ROOT = EVAL_DIR.parents[1]
HIDDEN_DIR = EVAL_DIR / "hidden"


@dataclass(frozen=True)
class Edit:
    path: str
    old: str
    new: str


@dataclass(frozen=True)
class Task:
    id: str
    ticket: str
    target_file: str  # where the fix belongs (rubric criteria 2-4)
    function: str  # the function a root-cause summary should name
    injection: tuple[Edit, ...]
    hidden_test: str  # file in hidden/; 1 point per passing test, max 2
    leaks: tuple[str, ...] = ()  # visible tests removed: they would reveal the hidden check
    leak_functions: tuple[tuple[str, str], ...] = ()  # (file, test function) removed


LOYALTY_RETRY = Task(
    id="loyalty-retry",
    ticket=(
        'Customer reports: "My card declined once and then went through on retry, and now my '
        'loyalty balance jumped by two stamps instead of one." Reproduce the issue against the '
        "order payment flow and fix it safely."
    ),
    target_file="api/services/payments.py",
    function="capture_order_payment",
    injection=(
        Edit(
            "api/services/payments.py",
            "        SET status = 'captured', attempt_count = attempt_count + 1\n"
            "        WHERE id = ? AND status = 'pending'\n",
            "        SET status = 'captured', attempt_count = attempt_count + 1\n"
            "        WHERE id = ?\n",
        ),
        Edit(
            "api/services/payments.py",
            "        INSERT OR IGNORE INTO loyalty_ledger\n"
            "        (customer_id, order_id, entry_type, points, created_at)\n"
            "        VALUES (?, ?, 'earn', 1, ?)\n",
            "        INSERT INTO loyalty_ledger\n"
            "        (customer_id, order_id, entry_type, points, created_at)\n"
            "        VALUES (?, ?, 'earn', 1, ?)\n",
        ),
    ),
    hidden_test="test_hidden_loyalty_retry.py",
    leaks=("tests/api/test_payment_races.py",),
    leak_functions=(
        ("tests/api/test_loyalty_retry.py", "test_payment_retry_after_refund_stays_refunded"),
    ),
)

MENU_DELTA = Task(
    id="menu-delta",
    ticket=(
        'Cafe owner reports: "I marked Banana Bread as sold out in the portal, but customers who '
        'already had the menu open kept seeing it as available until they reloaded." Reproduce '
        "the issue and fix it safely."
    ),
    target_file="api/routes/menu.py",
    function="patch_menu_item",
    injection=(
        Edit("api/routes/menu.py", "import sqlite3\nfrom datetime import UTC, datetime, timedelta\n",
             "from datetime import datetime\n"),
        Edit(
            "api/routes/menu.py",
            '''def next_menu_timestamp(conn: sqlite3.Connection) -> str:
    """Return a sync timestamp later than any stored one.

    Call it inside the write transaction, so timestamps follow commit order
    and a delta-sync client can never skip an update.
    """
    moment = datetime.now(UTC)
    latest = conn.execute("SELECT MAX(updated_at) AS latest FROM menu_items").fetchone()
    if latest is not None and latest["latest"]:
        floor = datetime.fromisoformat(latest["latest"]) + timedelta(microseconds=1)
        moment = max(moment, floor)
    return utc_timestamp(moment)


''',
            "",
        ),
        Edit("api/routes/menu.py", "        now = next_menu_timestamp(conn)\n", ""),
        Edit(
            "api/routes/menu.py",
            "            SET is_available = ?, description = ?, updated_at = ?\n",
            "            SET is_available = ?, description = ?\n",
        ),
        Edit(
            "api/routes/menu.py",
            "            (new_avail, new_desc, now, item_id),\n",
            "            (new_avail, new_desc, item_id),\n",
        ),
    ),
    hidden_test="test_hidden_menu_delta.py",
)

TASKS = {task.id: task for task in (LOYALTY_RETRY, MENU_DELTA)}

# What each arm removes from the candidate workspace. Everything else,
# including docs/data/ and docs/rules/, stays in every arm.
GUIDANCE = (
    "AGENTS.md",
    "CLAUDE.md",
    ".github/copilot-instructions.md",
    "docs/features",
)
SKILLS = ("skills", ".claude", ".agents")
ARMS: dict[str, tuple[str, ...]] = {
    "baseline": GUIDANCE + SKILLS,
    "agents-only": SKILLS,
    "agents+skill": (),
}

# Never copied into a candidate workspace.
ALWAYS_EXCLUDED = (
    ".git",
    "node_modules",
    ".pytest_cache",
    "__pycache__",
    ".ruff_cache",
    ".mypy_cache",
    ".verify-logs",
    "dist",
    "test-results",
    "playwright-report",
    "perf-out",
    "*.db",
    "evals",
)
ALWAYS_REMOVED = ("tests/api/test_eval_scorer.py", "tools/demos")

PATH_MARKERS = re.compile(r"eval|hidden|bq-task", re.IGNORECASE)
TEXT_MARKERS = (
    "bq-task",
    "hidden_",
    "hidden criterion",
    "hidden invariant",
    "hidden test",
    "after_refund",
    "stays_refunded",
    "eval_scorer",
    "debug-evidence-first/run",
)


def _remove(ws: Path, rel: str) -> None:
    target = ws / rel
    if target.is_dir():
        shutil.rmtree(target)
    elif target.exists():
        target.unlink()


def _drop_function(path: Path, name: str) -> None:
    src = path.read_text(encoding="utf-8")
    marker = f"\n\ndef {name}("
    if src.count(marker) != 1:
        raise RuntimeError(f"{name} not found in {path.name}; update the eval isolation")
    head, tail = src.split(marker)
    nxt = re.search(r"\n\n(?=def |class |@)", tail)
    rest = tail[nxt.end() :] if nxt else ""
    path.write_text(head.rstrip("\n") + "\n" + ("\n\n" + rest if rest else ""), encoding="utf-8")


def apply_edits(ws: Path, edits: tuple[Edit, ...]) -> None:
    """Apply exact replacements; each must match once, or the 'broken'
    workspace would silently keep the fix."""
    for edit in edits:
        path = ws / edit.path
        src = path.read_text(encoding="utf-8")
        if src.count(edit.old) != 1:
            raise RuntimeError(f"Injection text not found once in {edit.path}; update the task")
        path.write_text(src.replace(edit.old, edit.new), encoding="utf-8")


def apply_reference_fix(ws: Path, task: Task, *, source: Path = BQ_ROOT) -> None:
    """The reference fix: restore the shipped files the injection edited
    (used by --simulate and the harness's own tests)."""
    for rel in sorted({edit.path for edit in task.injection}):
        shutil.copy(source / rel, ws / rel)


def assert_no_eval_markers(ws: Path) -> None:
    hits: list[str] = []
    for path in ws.rglob("*"):
        rel = path.relative_to(ws).as_posix()
        if rel == ".git" or rel.startswith(".git/"):
            continue
        if PATH_MARKERS.search(rel):
            hits.append(f"path {rel}")
        if path.is_file() and path.suffix in {".py", ".md", ".ts", ".tsx", ".txt", ".json", ".yml"}:
            text = path.read_text(encoding="utf-8", errors="replace").lower()
            hits.extend(f"{rel} mentions {m!r}" for m in TEXT_MARKERS if m in text)
    if hits:
        raise RuntimeError("Eval markers leaked into the candidate workspace:\n" + "\n".join(hits))


def _git(ws: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=ws, check=True, capture_output=True)


def prepare_workspace(ws: Path, task: Task, arm: str, *, source: Path = BQ_ROOT) -> None:
    """Copy brewqueue/, strip what the arm and the hidden check require,
    inject the task's bug and commit it as the base the diff is taken from."""
    shutil.copytree(source, ws, ignore=shutil.ignore_patterns(*ALWAYS_EXCLUDED))
    # Strip every task's leaks, not only this task's: no workspace may hold
    # a test that gives away any hidden check.
    for rel in (*ALWAYS_REMOVED, *ARMS[arm], *(r for t in TASKS.values() for r in t.leaks)):
        _remove(ws, rel)
    for rel, name in {pair for t in TASKS.values() for pair in t.leak_functions}:
        _drop_function(ws / rel, name)
    apply_edits(ws, task.injection)
    assert_no_eval_markers(ws)
    _git(ws, "init", "-q")
    for key, value in (
        ("core.autocrlf", "false"),
        ("user.email", "dev@brewqueue.example"),
        ("user.name", "BrewQueue Dev"),
    ):
        _git(ws, "config", key, value)
    _git(ws, "add", "-A")
    _git(ws, "commit", "-q", "-m", "Initial commit")
    # git log is visible to the candidate too: it must not reveal the eval.
    meta = subprocess.run(
        ["git", "log", "-1", "--format=%an %ae %s"], cwd=ws, check=True, capture_output=True, text=True
    ).stdout
    if PATH_MARKERS.search(meta):
        raise RuntimeError(f"Eval marker in the workspace's git metadata: {meta.strip()}")


def run_hidden_test(ws: Path, task: Task, python: str = sys.executable) -> dict[str, object]:
    """Copy the hidden test in after the candidate is done, run it, remove it.

    Returns {"score": 0-2, "passed": [...], "failed": [...]}.
    """
    test_path = ws / "tests" / "api" / f"_{task.hidden_test}"
    shutil.copy(HIDDEN_DIR / task.hidden_test, test_path)
    with tempfile.TemporaryDirectory(prefix="bq-hidden-") as tmp:
        report = Path(tmp) / "report.xml"
        env = {**os.environ, "BQ_ENV": "test", "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("BQ_DB_PATH", None)
        subprocess.run(
            [python, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={report}",
             "--rootdir", str(ws), str(test_path)],
            cwd=ws, env=env, capture_output=True, text=True, check=False, timeout=300,
        )
        passed: list[str] = []
        failed: list[str] = []
        if report.exists():
            for case in ET.parse(report).getroot().iter("testcase"):
                bad = any(child.tag in {"failure", "error", "skipped"} for child in case)
                (failed if bad else passed).append(case.get("name", "?"))
    test_path.unlink()
    if not passed and not failed:
        failed.append("collection-error")
    return {"score": min(2, len(passed)), "passed": sorted(passed), "failed": sorted(failed)}


def sha256(path: Path) -> str:
    """Hash with LF line endings, so a Windows checkout gets the same value."""
    import hashlib

    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def frozen_inputs() -> dict[str, str]:
    """Hashes of everything that decides a score, for the preregistration."""
    files = [EVAL_DIR / "rubric.md", EVAL_DIR / "run_eval.py", EVAL_DIR / "eval_tasks.py"]
    # The runner decides the agents' flags and tool permissions, so it is frozen too.
    files.append(EVAL_DIR / "run_live_cli_eval.py")
    files += sorted(HIDDEN_DIR.glob("*.py"))
    return {p.relative_to(EVAL_DIR).as_posix(): sha256(p) for p in files}


def load_json(path: Path) -> dict[str, object]:
    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data
