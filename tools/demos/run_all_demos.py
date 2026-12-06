"""Run the eval replay, violation demos, git bisect, worktree, SQL contract and perf demos."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
WEB_DIR = ROOT / "web"
DB_PATH = ROOT / "brewqueue.verify.db"


def resolve_bin(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        found_cmd = shutil.which(f"{name}.cmd")
        if found_cmd:
            return found_cmd
    return name


def run_worktree_demo() -> dict[str, str]:
    with tempfile.TemporaryDirectory(prefix="bq-wt-") as tmp:
        base = Path(tmp)
        repo = base / "brewqueue"
        # A scratch repository keeps the demo independent of how brewqueue/ is hosted.
        repo.mkdir()
        (repo / "README.md").write_text("BrewQueue worktree demo\n", encoding="utf-8")
        for cmd in (
            ["git", "init", "-q", "-b", "main"],
            ["git", "config", "user.email", "ci@brewqueue.example"],
            ["git", "config", "user.name", "BrewQueue CI"],
            ["git", "add", "."],
            ["git", "commit", "-q", "-m", "Demo baseline"],
        ):
            subprocess.run(cmd, cwd=repo, check=True)
        wt1 = base / "bq-board-lag"
        wt2 = base / "bq-menu-sync"
        # Same relative commands the book shows: sibling folders next to the clone.
        subprocess.run(
            ["git", "worktree", "add", "-q", "../bq-board-lag", "-b", "fix/board-lag"],
            cwd=repo,
            check=True,
        )
        subprocess.run(
            ["git", "worktree", "add", "-q", "../bq-menu-sync", "-b", "fix/menu-sync"],
            cwd=repo,
            check=True,
        )
        wt_list = subprocess.run(
            ["git", "worktree", "list"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        # Hide the machine-specific temp directory (it contains the local user name).
        for prefix in {base.resolve().as_posix(), base.as_posix()}:
            wt_list = wt_list.replace(prefix, "~/src")
        subprocess.run(["git", "worktree", "remove", str(wt1)], cwd=repo, check=True)
        subprocess.run(["git", "worktree", "remove", str(wt2)], cwd=repo, check=True)
        return {"worktree_list": wt_list}


def run_sql_contract_demo() -> dict[str, object]:
    from api.seed import seed_database
    from tests.api.test_data_contracts import INVARIANT_SQL

    with tempfile.TemporaryDirectory(prefix="bq-sql-", ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "contract_demo.db"
        seed_database(db_path=db, open_orders=3)
        conn = sqlite3.connect(db)
        try:
            conn.row_factory = sqlite3.Row
            # Simulate a broken refund that updated orders/payments without inserting an adjust row
            conn.execute(
                "INSERT INTO loyalty_ledger (customer_id, order_id, entry_type, points, created_at) "
                "VALUES (2, 10, 'earn', 1, '2026-11-20T08:00:00+00:00')"
            )
            conn.execute("UPDATE payments SET status = 'refunded' WHERE order_id = 10")
            conn.execute("UPDATE orders SET status = 'refunded' WHERE id = 10")
            bad_rows = [dict(r) for r in conn.execute(INVARIANT_SQL).fetchall()]

            conn.execute(
                "INSERT INTO loyalty_ledger (customer_id, order_id, entry_type, points, created_at) "
                "VALUES (2, 10, 'adjust', -1, '2026-11-20T08:05:00+00:00')"
            )
            clean_rows = [dict(r) for r in conn.execute(INVARIANT_SQL).fetchall()]
            conn.commit()
        finally:
            conn.close()
        return {"broken_rows": bad_rows, "clean_rows": clean_rows}


def main() -> int:
    env = os.environ.copy()
    env["BQ_ENV"] = "test"
    env["BQ_DB_PATH"] = str(DB_PATH)
    env["PYTHONUTF8"] = "1"
    node = resolve_bin("node")

    # 1. Run eval, violation demos, bisect demo, worktree demo, SQL contract demo
    subprocess.run([sys.executable, "evals/debug-evidence-first/run_eval.py"], cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, "tools/demos/run_violation_demos.py"], cwd=ROOT, env=env, check=True)
    subprocess.run([sys.executable, "tools/demos/run_git_bisect_demo.py"], cwd=ROOT, env=env, check=True)

    extra = {
        "worktree": run_worktree_demo(),
        "sql_contract": run_sql_contract_demo(),
    }
    (ROOT / "tools" / "demos" / "extra_outputs.json").write_text(
        json.dumps(extra, indent=2), encoding="utf-8"
    )

    # 2. Boot API + Vite (same checked startup as verify.py) and measure the board
    from scripts.verify import running_stack

    with running_stack(env):
        subprocess.run([node, "tools/perf/measure_board.mjs"], cwd=WEB_DIR, env=env, check=True)

    print("ALL DEMOS AND PERF MEASUREMENTS COMPLETE.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
