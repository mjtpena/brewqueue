"""Create a scratch 40-commit repo and run real git bisect to find a regression."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path


def git(cmd: list[str], cwd: Path) -> str:
    proc = subprocess.run(
        ["git", *cmd],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="bq-bisect-") as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        git(["init", "-b", "main"], repo)
        git(["config", "user.email", "ci@brewqueue.example"], repo)
        git(["config", "user.name", "BrewQueue CI"], repo)

        pricing = repo / "pricing.py"
        test_file = repo / "test_pricing.py"
        pricing.write_text(
            "def small_flat_white_cents() -> int:\n    return 435  # $4.35\n",
            encoding="utf-8",
        )
        test_file.write_text(
            "from pricing import small_flat_white_cents\n"
            "assert small_flat_white_cents() == 435\n",
            encoding="utf-8",
        )
        git(["add", "."], repo)
        git(["commit", "-m", "v1.42.0 baseline pricing"], repo)
        git(["tag", "v1.42.0"], repo)

        culprit_idx = 23
        for i in range(1, 41):
            if i == culprit_idx:
                pricing.write_text(
                    "def small_flat_white_cents() -> int:\n    return int(4.35 * 100)\n",
                    encoding="utf-8",
                )
                msg = f"pr-{573 + i}: refactor small flat white helper"
            else:
                (repo / f"note_{i:02d}.txt").write_text(f"change {i}\n", encoding="utf-8")
                msg = f"pr-{573 + i}: small atomic update {i}"
            git(["add", "."], repo)
            git(["commit", "-m", msg], repo)

        git(["bisect", "start", "HEAD", "v1.42.0"], repo)
        bisect_run = subprocess.run(
            ["git", "bisect", "run", sys.executable, "test_pricing.py"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
        git(["bisect", "reset"], repo)

        out = {
            "returncode": bisect_run.returncode,
            # Show the interpreter as plain `python`; the full path names the local user.
            "stdout": bisect_run.stdout.strip().replace(sys.executable, "python"),
            "stderr": bisect_run.stderr.strip().replace(tmp, "<scratch>"),
        }
        out_path = Path(__file__).resolve().parent / "bisect_output.json"
        out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
        print(bisect_run.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
