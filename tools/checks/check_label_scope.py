"""Rule BQ-020: an `auto:*` label may only auto-merge the paths it allows.

GitHub cannot relax a branch rule for a label: rulesets require the same
review for every pull request, and their bypass lists name actors, not labels.
So BrewQueue's ruleset requires one approval on every PR, and this check is the
only thing that can supply it without a human. With --sync-review (CI) it
approves the PR's head commit as github-actions[bot] when an in-scope `auto:*`
label is present, and dismisses that approval as soon as it is not. It fails when:

- the PR carries more than one `auto:*` label, or one this file doesn't know;
- any changed path (or the old path of a rename) falls outside the label's
  allowlist, or inside PROTECTED, which never auto-merges;
- `auto:deps` changes anything in package.json except the version of a
  dependency that is already there (no new packages, no script edits);
- (with --pr) a bot or the PR's own author applied the `auto:*` label;
- (with --sync-review) an earlier BQ-020 approval could not be dismissed.

Local:  python tools/checks/check_label_scope.py --labels auto:copy --git origin/main
CI:     python tools/checks/check_label_scope.py --repo OWNER/NAME --pr 123 --sync-review
Docs:   docs/rules/BQ-020.md
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterable
from functools import cache
from typing import Any

ALLOWLISTS: dict[str, tuple[str, ...]] = {
    # Copy, labels and styling: presentational files only.
    "auto:copy": (
        "web/src/features/*/ui/**",
        "web/src/styles.css",
        "web/index.html",
        "docs/features/*.md",
    ),
    # Version bumps of packages that are already approved and locked.
    "auto:deps": (
        "web/package.json",
        "web/package-lock.json",
        "requirements-dev.in",
        "requirements-dev.txt",
    ),
}

# Never auto-merged, whatever the label says. Keep in sync with
# .github/CODEOWNERS (tools/checks/test_label_scope.py checks that).
PROTECTED: tuple[str, ...] = (
    # The guardrails and the instructions agents read.
    ".github/**",
    "AGENTS.md",
    "CLAUDE.md",
    "skills/**",
    ".claude/**",
    ".agents/**",
    "tools/checks/**",
    "docs/rules/**",
    "docs/runbooks/**",
    "docs/trust-register.md",
    "docs/trust-log.md",
    "evals/**",
    "scripts/verify.py",
    "conftest.py",
    "pyproject.toml",
    "web/eslint.config.mjs",
    "web/.dependency-cruiser.cjs",
    "web/playwright.config.ts",
    # Money, payments, loyalty, staff permissions and the schema.
    "api/money.py",
    "api/auth.py",
    "api/db.py",
    "api/services/payments.py",
    "api/routes/orders.py",
    "api/routes/loyalty.py",
    "docs/data/**",
    "web/src/features/payments/**",
    "web/src/features/loyalty/**",
)

TEACHING = """x BQ-020 auto-label-scope
{hits}
Why: an auto:* label lets this check approve the PR in place of a human, so
it may only cover the paths it was granted. Guardrails, money, payments,
loyalty and permissions always get a human.
Fix: remove the auto:* label (a human reviews the PR), or split the
out-of-scope change into its own PR.
Docs: docs/rules/BQ-020.md"""


@cache
def _glob_re(pattern: str) -> re.Pattern[str]:
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def matches(path: str, patterns: Iterable[str]) -> bool:
    return any(_glob_re(p).match(path) for p in patterns)


def package_json_problems(base_text: str, head_text: str) -> list[str]:
    """auto:deps may change the version of an existing dependency, nothing else."""
    base, head = json.loads(base_text), json.loads(head_text)
    problems = []
    sections = ("dependencies", "devDependencies")
    for section in sections:
        before, after = set(base.get(section, {})), set(head.get(section, {}))
        if after - before:
            problems.append(f"adds {section}: {', '.join(sorted(after - before))}")
        if before - after:
            problems.append(f"removes {section}: {', '.join(sorted(before - after))}")
    rest_before = {k: v for k, v in base.items() if k not in sections}
    rest_after = {k: v for k, v in head.items() if k not in sections}
    changed = sorted(
        k for k in rest_before.keys() | rest_after.keys() if rest_before.get(k) != rest_after.get(k)
    )
    if changed:
        problems.append(f"changes {', '.join(changed)} (only dependency versions may change)")
    return problems


def check(
    labels: Iterable[str],
    files: Iterable[str],
    read_file: Callable[[str, str], str | None] | None = None,
    label_actors: dict[str, tuple[str, str]] | None = None,
    pr_author: str | None = None,
) -> list[str]:
    """Return one line per problem; empty means the PR may proceed.

    read_file(ref, path) returns a file at "base" or "head" (None if absent).
    label_actors maps an auto:* label to (login, account type) of whoever
    last applied it.
    """
    autos = sorted({label for label in labels if label.startswith("auto:")})
    if not autos:
        return []
    hits: list[str] = []
    unknown = [label for label in autos if label not in ALLOWLISTS]
    if unknown:
        hits.append(f"  unknown label {', '.join(unknown)} (known: {', '.join(ALLOWLISTS)})")
    if len(autos) > 1:
        hits.append(f"  more than one auto:* label: {', '.join(autos)}")
    if hits:
        return hits
    label = autos[0]
    for path in sorted(set(files)):
        if matches(path, PROTECTED):
            hits.append(f"  {path} is protected and never auto-merges")
        elif not matches(path, ALLOWLISTS[label]):
            hits.append(f"  {path} is outside the {label} allowlist")
    if label == "auto:deps" and "web/package.json" in files:
        base = read_file("base", "web/package.json") if read_file else None
        head = read_file("head", "web/package.json") if read_file else None
        if base is None or head is None:
            hits.append("  web/package.json could not be compared with the base branch")
        else:
            hits.extend(f"  web/package.json {p}" for p in package_json_problems(base, head))
    if label_actors is not None:
        login, kind = label_actors.get(label, ("", ""))
        if not login:
            hits.append(f"  could not tell who applied {label}")
        elif kind != "User":
            hits.append(f"  {label} was applied by {login} ({kind}); only a human may apply it")
        elif pr_author and login.lower() == pr_author.lower():
            hits.append(f"  {label} was applied by the PR author {login}; ask another human")
    return hits


# --- Plumbing: where labels and files come from. ---


def _run(cmd: list[str]) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def _gh_json(endpoint: str, paginate: bool = False) -> Any:
    cmd = ["gh", "api", "-H", "Accept: application/vnd.github+json", endpoint]
    if paginate:
        cmd[2:2] = ["--paginate", "--slurp"]
    return json.loads(_run(cmd))


def _gh_send(method: str, endpoint: str, fields: dict[str, str]) -> None:
    cmd = ["gh", "api", "-X", method, "-H", "Accept: application/vnd.github+json", endpoint]
    for key, value in fields.items():
        cmd += ["-f", f"{key}={value}"]
    _run(cmd)


# The login GitHub shows for reviews made with a workflow's GITHUB_TOKEN.
BOT_REVIEWER = "github-actions[bot]"


def sync_bot_review(
    repo: str,
    pr: int,
    head_sha: str,
    approve: bool,
    get: Callable[..., Any] = _gh_json,
    send: Callable[[str, str, dict[str, str]], None] = _gh_send,
) -> tuple[list[str], str]:
    """Keep this check's own approval in step with its verdict.

    approve=True: make sure github-actions[bot] has approved head_sha.
    approve=False: dismiss every approval github-actions[bot] gave this PR.
    Returns (problems, note). A failed dismissal is a problem (fail closed);
    a failed approval is only a note, because the PR then waits for a human.
    """
    pages = get(f"repos/{repo}/pulls/{pr}/reviews?per_page=100", paginate=True)
    mine = [
        review
        for page in pages
        for review in page
        if (review.get("user") or {}).get("login") == BOT_REVIEWER
        and review.get("state") == "APPROVED"
    ]
    if approve:
        if any(review.get("commit_id") == head_sha for review in mine):
            return [], f"BQ-020 approval already on {head_sha[:7]}."
        try:
            send(
                "POST",
                f"repos/{repo}/pulls/{pr}/reviews",
                {
                    "event": "APPROVE",
                    "commit_id": head_sha,
                    "body": "BQ-020: every changed path is inside the auto:* allowlist, "
                    "and a human applied the label.",
                },
            )
        except subprocess.CalledProcessError:
            return [], (
                "Could not approve as github-actions[bot] (is 'Allow GitHub Actions to create "
                "and approve pull requests' off?). A human must approve this PR."
            )
        return [], f"Approved {head_sha[:7]} as {BOT_REVIEWER}."
    problems = []
    for review in mine:
        try:
            send(
                "PUT",
                f"repos/{repo}/pulls/{pr}/reviews/{review['id']}/dismissals",
                {"message": "BQ-020: no in-scope auto:* label any more; a human must review.",
                 "event": "DISMISS"},
            )
        except subprocess.CalledProcessError:
            problems.append(
                f"  could not dismiss BQ-020 approval {review['id']}; a maintainer must dismiss it"
            )
    note = f"Dismissed {len(mine) - len(problems)} earlier BQ-020 approval(s)." if mine else ""
    return problems, note


def from_github(repo: str, pr: int) -> dict[str, Any]:
    meta = _gh_json(f"repos/{repo}/pulls/{pr}")
    pages = _gh_json(f"repos/{repo}/pulls/{pr}/files?per_page=100", paginate=True)
    files: list[str] = []
    for page in pages:
        for entry in page:
            files.append(entry["filename"])
            if entry.get("previous_filename"):
                files.append(entry["previous_filename"])
    event_pages = _gh_json(f"repos/{repo}/issues/{pr}/events?per_page=100", paginate=True)
    actors: dict[str, tuple[str, str]] = {}
    for page in event_pages:
        for event in page:
            if event.get("event") == "labeled" and event.get("actor"):
                actors[event["label"]["name"]] = (event["actor"]["login"], event["actor"]["type"])
    shas = {"base": meta["base"]["sha"], "head": meta["head"]["sha"]}

    def read_file(ref: str, path: str) -> str | None:
        try:
            blob = _gh_json(f"repos/{repo}/contents/{path}?ref={shas[ref]}")
        except subprocess.CalledProcessError:
            return None
        return base64.b64decode(blob["content"]).decode("utf-8")

    return {
        "labels": [label["name"] for label in meta["labels"]],
        "files": files,
        "read_file": read_file,
        "label_actors": actors,
        "pr_author": meta["user"]["login"],
        "head_sha": shas["head"],
    }


def from_git(base: str) -> tuple[list[str], Callable[[str, str], str | None]]:
    files: list[str] = []
    for line in _run(["git", "diff", "--relative", "--name-status", "-M", f"{base}...HEAD"]).splitlines():
        files.extend(line.split("\t")[1:])
    merge_base = _run(["git", "merge-base", base, "HEAD"]).strip()

    def read_file(ref: str, path: str) -> str | None:
        rev = merge_base if ref == "base" else "HEAD"
        try:
            return _run(["git", "show", f"{rev}:./{path}"])
        except subprocess.CalledProcessError:
            return None

    return files, read_file


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", help="OWNER/NAME, with --pr: read the PR through gh")
    parser.add_argument("--pr", type=int, help="pull request number")
    parser.add_argument("--labels", default="", help="comma-separated labels (local use)")
    parser.add_argument("--git", metavar="BASE", help="diff BASE...HEAD in this checkout")
    parser.add_argument(
        "--sync-review",
        action="store_true",
        help="with --pr (CI only): approve the head commit when in scope, else dismiss "
        "this check's earlier approvals",
    )
    parser.add_argument("files", nargs="*", help="changed paths (local use)")
    args = parser.parse_args(argv)

    labels: list[str] = [x for x in args.labels.split(",") if x]
    files: list[str] = list(args.files)
    extra: dict[str, Any] = {}
    head_sha = ""
    if args.sync_review and not args.pr:
        parser.error("--sync-review needs --repo and --pr")
    if args.pr:
        if not args.repo:
            parser.error("--pr needs --repo")
        pr = from_github(args.repo, args.pr)
        labels, files, head_sha = pr.pop("labels"), pr.pop("files"), pr.pop("head_sha")
        extra = pr
    elif args.git:
        files, extra["read_file"] = from_git(args.git)

    hits = check(labels, files, **extra)
    autos = [x for x in labels if x.startswith("auto:")]
    note = ""
    if args.sync_review:
        problems, note = sync_bot_review(
            args.repo, args.pr, head_sha, approve=bool(autos) and not hits
        )
        hits += problems
    if hits:
        print(TEACHING.format(hits="\n".join(hits)))
        if note:
            print(note)
        return 1
    if autos:
        print(f"{autos[0]}: all {len(set(files))} changed path(s) are in scope.")
    else:
        print("No auto:* label: this PR needs a human review.")
    if note:
        print(note)
    return 0


if __name__ == "__main__":
    sys.exit(main())
