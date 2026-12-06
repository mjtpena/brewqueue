"""Capture real CLI discovery and read-only stranger review outputs from installed CLIs."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

BQ_ROOT = Path(__file__).resolve().parents[2]
OUT_PATH = Path(__file__).resolve().parent / "cli_outputs.json"
# Committed (see .gitignore): which CLI versions produced the book's evidence.
VERSIONS_PATH = Path(__file__).resolve().parent / "cli_versions.json"


def _find_cli(name: str) -> str:
    """PATH first; then the default Windows install locations."""
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        candidates = {
            "claude": Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd",
            "copilot": Path(os.environ.get("LOCALAPPDATA", ""))
            / "Microsoft" / "WinGet" / "Links" / "copilot.exe",
        }
        if name in candidates and candidates[name].exists():
            return str(candidates[name])
    return name


def main() -> int:
    claude_ver = subprocess.run(
        [_find_cli("claude"), "--version"],
        cwd=BQ_ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()

    copilot_ver = subprocess.run(
        [_find_cli("copilot"), "--version"],
        cwd=BQ_ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.splitlines()[0].strip()

    agy_ver_file = (
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Antigravity" / "version"
    )
    agy_ver = (
        agy_ver_file.read_text(encoding="utf-8").strip()
        if os.name == "nt" and agy_ver_file.exists()
        else ""
    )

    copilot_inst = subprocess.run(
        [_find_cli("copilot"), "instruction", "list"],
        cwd=BQ_ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()

    stranger_prompt = (
        "Act as a fresh-context PR reviewer following skills/verify-pr-as-a-stranger/SKILL.md. "
        "Inspect git show --stat HEAD and git diff HEAD~1 -- api/ evals/ AGENTS.md CLAUDE.md tools/checks/ "
        "in read-only mode against BQ-007, BQ-012, and BQ-019, and return a concise static review VERDICT "
        "(PASS or FAIL) plus 3 concise findings without modifying any files."
    )
    review_proc = subprocess.run(
        [
            _find_cli("claude"),
            "-p",
            stranger_prompt,
            "--permission-mode",
            "plan",
            "--permission-prompts",
            "none",
            # Named read-only git subcommands only: "Bash(git*)" would also
            # match git push, git reset --hard and gitk.
            "--allowedTools",
            "Read,Grep,Glob,Bash(git show *),Bash(git diff *),Bash(git log *)",
            "--disallowedTools",
            "Bash(git push *)",
            "--model",
            "sonnet",
            "--effort",
            "low",
            "--no-session-persistence",
            "--max-budget-usd",
            "1.00",
        ],
        cwd=BQ_ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
        check=False,
    )

    payload = {
        "versions": {
            "claude_code": claude_ver,
            "copilot_cli": copilot_ver,
            "antigravity": agy_ver,
        },
        "copilot_instruction_list": copilot_inst,
        "claude_stranger_review": {
            "exit_code": review_proc.returncode,
            "output": review_proc.stdout.strip(),
        },
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    VERSIONS_PATH.write_text(json.dumps(payload["versions"], indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH} and {VERSIONS_PATH.name}")
    print("Versions:", payload["versions"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
