"""Tests for BQ-020 (tools/checks/check_label_scope.py)."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from tools.checks.check_label_scope import (
    BOT_REVIEWER,
    PROTECTED,
    check,
    main,
    matches,
    sync_bot_review,
)

ROOT = Path(__file__).resolve().parents[2]

PACKAGE = {
    "name": "brewqueue-web",
    "scripts": {"lint": "eslint . --max-warnings 0"},
    "dependencies": {"react": "^19.2.0"},
    "devDependencies": {"vite": "^6.4.0"},
}


def _reader(base: dict[str, object], head: dict[str, object]) -> Callable[[str, str], str]:
    texts = {"base": json.dumps(base), "head": json.dumps(head)}
    return lambda ref, path: texts[ref]


def test_unlabelled_prs_are_left_to_human_review() -> None:
    assert check([], [".github/workflows/ci.yml", "api/money.py"]) == []


def test_auto_copy_inside_its_allowlist_passes() -> None:
    files = ["web/src/features/board/ui/OrderCard.tsx", "docs/features/board.md", "web/index.html"]
    assert check(["auto:copy", "ready-for-review"], files) == []


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        "AGENTS.md",
        "CLAUDE.md",
        "skills/debug-evidence-first/SKILL.md",
        ".claude/skills/verify-app/SKILL.md",
        ".agents/skills/verify-app/SKILL.md",
        "tools/checks/test_bq012_money.py",
        "api/money.py",
        "api/services/payments.py",
        "api/routes/loyalty.py",
        "docs/rules/BQ-007.md",
        "web/src/features/loyalty/ui/PointsBadge.tsx",
        "web/src/features/payments/internal/chargeClient.ts",
    ],
)
def test_protected_paths_never_auto_merge(path: str) -> None:
    hits = check(["auto:copy"], [path])
    assert hits == [f"  {path} is protected and never auto-merges"]


def test_paths_outside_the_allowlist_fail() -> None:
    hits = check(["auto:copy"], ["web/src/features/board/state/useOpenOrders.ts", "api/seed.py"])
    assert hits == [
        "  api/seed.py is outside the auto:copy allowlist",
        "  web/src/features/board/state/useOpenOrders.ts is outside the auto:copy allowlist",
    ]


def test_unknown_or_multiple_auto_labels_fail() -> None:
    assert "unknown label auto:merge" in check(["auto:merge"], ["web/index.html"])[0]
    assert "more than one auto:* label" in check(["auto:copy", "auto:deps"], ["web/index.html"])[0]


def test_auto_deps_may_only_bump_existing_versions() -> None:
    files = ["web/package.json", "web/package-lock.json"]
    bumped = {**PACKAGE, "dependencies": {"react": "^19.2.1"}}
    assert check(["auto:deps"], files, read_file=_reader(PACKAGE, bumped)) == []

    new_pkg = {**PACKAGE, "dependencies": {"react": "^19.2.0", "left-padz": "^1.0.0"}}
    hits = check(["auto:deps"], files, read_file=_reader(PACKAGE, new_pkg))
    assert hits == ["  web/package.json adds dependencies: left-padz"]

    gutted = {**PACKAGE, "scripts": {"lint": "true"}}
    hits = check(["auto:deps"], files, read_file=_reader(PACKAGE, gutted))
    assert hits == ["  web/package.json changes scripts (only dependency versions may change)"]

    hits = check(["auto:deps"], files)  # no way to compare: fail closed
    assert hits == ["  web/package.json could not be compared with the base branch"]


def test_auto_label_must_be_applied_by_another_human() -> None:
    files = ["web/index.html"]
    ok = {"auto:copy": ("lead-reviewer", "User")}
    assert check(["auto:copy"], files, label_actors=ok, pr_author="builder") == []
    bot = {"auto:copy": ("brewqueue-builder[bot]", "Bot")}
    assert "only a human may apply it" in check(["auto:copy"], files, label_actors=bot)[0]
    own = {"auto:copy": ("builder", "User")}
    hits = check(["auto:copy"], files, label_actors=own, pr_author="builder")
    assert "applied by the PR author" in hits[0]


def test_glob_matching() -> None:
    assert matches("web/src/features/board/ui/deep/Card.tsx", ["web/src/features/*/ui/**"])
    assert not matches("web/src/features/board/uix/Card.tsx", ["web/src/features/*/ui/**"])
    assert not matches("docs/features/sub/board.md", ["docs/features/*.md"])
    assert not matches("AGENTS.md.bak", ["AGENTS.md"])


def test_cli_reports_teaching_message(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--labels", "auto:copy", "web/index.html"]) == 0
    assert main(["--labels", "auto:copy", "AGENTS.md"]) == 1
    out = capsys.readouterr().out
    assert "x BQ-020 auto-label-scope" in out
    assert "Docs: docs/rules/BQ-020.md" in out


def test_codeowners_covers_every_protected_path() -> None:
    owned = set()
    for line in (ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            owned.add(line.split()[0])
    expected = {"/" + p.removesuffix("**") for p in PROTECTED}
    assert owned == expected


class FakeGitHub:
    """Stands in for gh api: holds the PR's reviews, records writes."""

    def __init__(self, reviews: list[dict[str, object]], fail: str = "") -> None:
        self.reviews, self.fail = reviews, fail
        self.sent: list[tuple[str, str, dict[str, str]]] = []

    def get(self, endpoint: str, paginate: bool = False) -> list[list[dict[str, object]]]:
        return [self.reviews]

    def send(self, method: str, endpoint: str, fields: dict[str, str]) -> None:
        if method == self.fail:
            raise subprocess.CalledProcessError(1, ["gh", "api"])
        self.sent.append((method, endpoint, fields))


def _review(rid: int, login: str, sha: str, state: str = "APPROVED") -> dict[str, object]:
    return {"id": rid, "user": {"login": login}, "commit_id": sha, "state": state}


def test_in_scope_label_approves_the_head_commit_once() -> None:
    gh = FakeGitHub([_review(1, BOT_REVIEWER, "old")])
    problems, note = sync_bot_review("o/r", 7, "new", True, gh.get, gh.send)
    assert problems == [] and "Approved" in note
    assert gh.sent == [("POST", "repos/o/r/pulls/7/reviews", gh.sent[0][2])]
    assert gh.sent[0][2]["event"] == "APPROVE" and gh.sent[0][2]["commit_id"] == "new"

    already = FakeGitHub([_review(2, BOT_REVIEWER, "new")])
    assert sync_bot_review("o/r", 7, "new", True, already.get, already.send)[0] == []
    assert already.sent == []


def test_no_valid_label_dismisses_only_the_checks_own_approvals() -> None:
    gh = FakeGitHub([
        _review(1, BOT_REVIEWER, "a"),
        _review(2, "a-human", "a"),
        _review(3, BOT_REVIEWER, "a", state="DISMISSED"),
    ])
    problems, note = sync_bot_review("o/r", 7, "a", False, gh.get, gh.send)
    assert problems == [] and "Dismissed 1" in note
    assert [(m, e) for m, e, _ in gh.sent] == [("PUT", "repos/o/r/pulls/7/reviews/1/dismissals")]


def test_review_sync_fails_closed() -> None:
    stuck = FakeGitHub([_review(1, BOT_REVIEWER, "a")], fail="PUT")
    problems, _ = sync_bot_review("o/r", 7, "a", False, stuck.get, stuck.send)
    assert problems and "a maintainer must dismiss it" in problems[0]
    # If GitHub Actions may not approve, nothing is approved: a human must.
    blocked = FakeGitHub([], fail="POST")
    problems, note = sync_bot_review("o/r", 7, "a", True, blocked.get, blocked.send)
    assert problems == [] and "A human must approve" in note and blocked.sent == []


def test_label_scope_workflow_runs_the_base_branch_checker() -> None:
    workflow = (ROOT / ".github/workflows/label-scope.yml").read_text(encoding="utf-8")
    assert "pull_request_target:" in workflow and "merge_group:" in workflow
    assert "--sync-review" in workflow and "pull-requests: write" in workflow
    # pull_request_target must never check out or run the PR's own code.
    assert "head.sha" not in workflow and "head.ref" not in workflow
