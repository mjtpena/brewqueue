"""Run the preregistered debug-evidence-first eval with live Claude Code and
GitHub Copilot CLI agents, each in its own isolated workspace copy.

    python evals/debug-evidence-first/run_live_cli_eval.py --check
    python evals/debug-evidence-first/run_live_cli_eval.py
    python evals/debug-evidence-first/run_live_cli_eval.py --simulate reference --trials 1

The design (tasks x arms x CLIs x trials, prompt, models, limits, analysis) is
fixed in preregistration.json, together with hashes of the rubric, the scorer
and the hidden tests. A live run refuses to start unless that file is
committed and every hash still matches, so the scoring cannot be tuned after
seeing results. Every run is written to a new runs/<UTC time>/ folder; the
recorded transcripts/ folder is never touched.

No agent gets blanket tool approval. Each CLI may read and edit files and run
only the preregistered command families (tool_policy), inside a throwaway
workspace copy with no git remote. Run the whole design in a disposable
container or VM as well: an allowed interpreter can still run any code.
"""

from __future__ import annotations

import argparse
import getpass
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_tasks import (  # noqa: E402
    ARMS,
    BQ_ROOT,
    EVAL_DIR,
    TASKS,
    apply_reference_fix,
    frozen_inputs,
    load_json,
    prepare_workspace,
    run_hidden_test,
    sha256,
)
from run_eval import MAX_SCORE, detect_runtime, load_raw_jsonl, normalize_events, score_transcript  # noqa: E402

PREREG = EVAL_DIR / "preregistration.json"
RUNS_DIR = EVAL_DIR / "runs"


# --- Transcripts -------------------------------------------------------------


def _filter_compact_jsonl(raw_text: str) -> str:
    """Keep authentic CLI session, tool, assistant, and result events without delta spam."""
    kept: list[str] = []
    skip_types = {
        "assistant.tool_call_delta",
        "assistant.message_delta",
        "model.call_progress",
        "session.skills_loaded",
        "session.custom_agents_updated",
        "session.mcp_server_tools_loaded",
        "session.mcp_server_status_changed",
        "model.call_final_result",
        "instruction.update",
        "commands.changed",
    }
    for line in raw_text.splitlines():
        s = line.strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            continue
        rtype = str(obj.get("type", ""))
        if rtype in skip_types:
            continue
        if rtype == "system" and obj.get("subtype") == "init":
            obj = {
                "type": "system",
                "subtype": "init",
                "claude_code_version": obj.get("claude_code_version", ""),
                "model": obj.get("model", ""),
            }
        kept.append(json.dumps(obj, ensure_ascii=False))
    return "\n".join(kept) + ("\n" if kept else "")


def redact(text: str, workspace: Path | None = None) -> str:
    """Replace the workspace path, home directory and user name with placeholders."""
    pairs: list[tuple[str, str]] = []
    if workspace is not None:
        for form in {str(workspace), workspace.as_posix(), str(workspace.resolve())}:
            pairs.append((form, "<workspace>"))
    home = Path.home()
    for form in {str(home), home.as_posix()}:
        pairs.append((form, "<home>"))
    out = text
    for raw, placeholder in sorted(pairs, key=lambda p: -len(p[0])):
        out = out.replace(raw, placeholder)
        out = out.replace(json.dumps(raw)[1:-1], placeholder)  # JSON-escaped backslashes
    user = getpass.getuser()
    if user:
        out = re.sub(
            rf"((?:Users|home)[\\/]+|pytest-of-){re.escape(user)}\b",
            r"\1<user>",
            out,
            flags=re.IGNORECASE,
        )
    return out


def _log_tool_progress(name: str, elapsed: float, line: str) -> None:
    if not line.startswith("{"):
        return
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return
    rtype = obj.get("type")
    if rtype == "assistant":
        for blk in (obj.get("message") or {}).get("content", []) or []:
            if isinstance(blk, dict) and blk.get("type") == "tool_use":
                inp = blk.get("input") or {}
                tgt = inp.get("file_path") or inp.get("path") or inp.get("command") or ""
                print(f"[{name} +{elapsed:.1f}s] tool={blk.get('name')} {str(tgt)[:70]}", flush=True)
    elif rtype == "tool.execution_start":
        data = obj.get("data") or {}
        args = str(data.get("arguments", ""))[:70]
        print(f"[{name} +{elapsed:.1f}s] tool={data.get('toolName')} {args}", flush=True)
    elif rtype == "result":
        print(f"[{name} +{elapsed:.1f}s] result received", flush=True)


# --- Agents ------------------------------------------------------------------


# Blanket approval flags. GitHub's Copilot CLI docs advise them only inside a
# sandbox, VM or container; this runner never passes them.
BLANKET_APPROVAL_FLAGS = (
    "--allow-all-tools",
    "--allow-all",
    "--yolo",
    "--allow-all-paths",
    "--allow-all-urls",
    "--dangerously-skip-permissions",
    "bypassPermissions",
)
# Kept out of the agents' shells (Copilot CLI --secret-env-vars).
SECRET_ENV_VARS = ("GH_TOKEN", "GITHUB_TOKEN", "COPILOT_GITHUB_TOKEN", "ANTHROPIC_API_KEY")


def claude_permission_args(policy: dict[str, list[str]]) -> list[str]:
    """Claude Code rules: Bash(cmd *) / PowerShell(cmd *); deny wins over allow."""
    allow = ["Read", "Grep", "Glob", "Edit", "Write"]
    deny = ["WebFetch", "WebSearch"]
    for command in policy["allowed_commands"]:
        allow += [f"Bash({command} *)", f"PowerShell({command} *)"]
    for command in policy["denied_commands"]:
        deny += [f"Bash({command} *)", f"PowerShell({command} *)"]
    # Variadic options: keep them last on the command line.
    return ["--allowedTools", *allow, "--disallowedTools", *deny]


def copilot_permission_args(policy: dict[str, list[str]]) -> list[str]:
    """Copilot CLI rules: shell(cmd:*) for a command stem, shell(git diff) for a
    git subcommand, write/read for file tools, url for any network access."""
    args = ["--allow-tool=write", "--allow-tool=read"]
    for command in policy["allowed_commands"]:
        pattern = command if " " in command else f"{command}:*"
        args.append(f"--allow-tool=shell({pattern})")
    for command in policy["denied_commands"]:
        args.append(f"--deny-tool=shell({command})")
    args += ["--deny-tool=url", "--deny-tool=memory"]
    args += [f"--secret-env-vars={name}" for name in SECRET_ENV_VARS]
    return args


def agent_command(cli: str, prompt: str, plan: dict[str, object]) -> list[str]:
    """The same flags for every arm: the arm only changes the workspace files.

    Tools are approved one command family at a time from the preregistered
    tool_policy; anything else is refused, because nobody can answer a prompt.
    An allowed interpreter (python) can still run arbitrary code, so the
    policy is a seatbelt, not a sandbox: the containment is the throwaway
    workspace copy (assert_disposable_workspace) and, ideally, a container.
    """
    settings = plan["clis"][cli]  # type: ignore[index]
    policy = plan["tool_policy"]  # type: ignore[index]
    if cli == "claude":
        cmd = [
            shutil.which("claude") or "claude",
            "-p", prompt,
            "--output-format", "stream-json", "--verbose",
            "--model", str(settings["model"]),
            "--effort", str(settings["effort"]),
            "--no-chrome",
            "--permission-mode", "acceptEdits",
            "--permission-prompts", "none",
            "--no-session-persistence",
            "--max-budget-usd", str(plan["max_budget_usd"]),
            *claude_permission_args(policy),  # type: ignore[arg-type]
        ]
    elif cli == "copilot":
        cmd = [
            shutil.which("copilot") or "copilot",
            f"--prompt={prompt}",
            "--output-format=json",
            f"--reasoning-effort={settings['effort']}",
            # Trusting the workspace copy lets Copilot load its skills; the copy
            # has no hooks or MCP config of its own.
            "--trust-folder", "--no-ask-user",
            "--disable-builtin-mcps", "--disable-mcp-server=playwright",
            *copilot_permission_args(policy),  # type: ignore[arg-type]
        ]
        if settings.get("model"):
            cmd.append(f"--model={settings['model']}")
    else:
        raise ValueError(f"Unknown CLI: {cli}")
    blanket = [a for a in cmd if a.split("=")[0] in BLANKET_APPROVAL_FLAGS]
    if blanket:
        raise ValueError(f"Refusing blanket tool approval: {blanket}")
    return cmd


def assert_disposable_workspace(ws: Path) -> None:
    """Agents only ever run in a throwaway copy: under the system temp folder,
    outside this repository, its own fresh git repository, with no remote."""
    ws = ws.resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    problems = []
    if not ws.is_relative_to(temp_root):
        problems.append(f"not under the system temp folder {temp_root}")
    if ws.is_relative_to(BQ_ROOT.resolve()) or BQ_ROOT.resolve().is_relative_to(ws):
        problems.append("inside (or containing) the BrewQueue checkout")
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=ws, capture_output=True, text=True, check=False
    )
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != ws:
        problems.append("not the root of its own git repository")
    remotes = subprocess.run(["git", "remote"], cwd=ws, capture_output=True, text=True, check=False)
    if remotes.stdout.strip():
        problems.append(f"has git remotes ({remotes.stdout.split()})")
    if problems:
        raise RuntimeError(f"Refusing to run an agent in {ws}: " + "; ".join(problems))


def run_agent(cmd: list[str], ws: Path, name: str, timeout_s: float) -> tuple[str, int, bool]:
    proc = subprocess.Popen(
        cmd,
        cwd=ws,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    timed_out = False

    def _kill() -> None:
        nonlocal timed_out
        timed_out = True
        proc.kill()

    watchdog = threading.Timer(timeout_s, _kill)
    watchdog.start()
    lines: list[str] = []
    t0 = time.monotonic()
    try:
        assert proc.stdout is not None
        for ln in proc.stdout:
            lines.append(ln)
            _log_tool_progress(name, time.monotonic() - t0, ln.strip())
        returncode = proc.wait(timeout=30)
    finally:
        watchdog.cancel()
    return "".join(lines), returncode, timed_out


def simulate_agent(ws: Path, task_id: str, mode: str) -> str:
    """Stand-in for a live CLI: exercises workspace, diff and scoring only."""
    if mode == "reference":
        apply_reference_fix(ws, TASKS[task_id])
    record = {"runtime": "simulated", "action": "final_summary", "text": f"simulated {mode}"}
    return json.dumps(record) + "\n"


# --- Preregistration ---------------------------------------------------------


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=EVAL_DIR, capture_output=True, text=True, check=False)


def check_preregistration(plan: dict[str, object], *, live: bool) -> list[str]:
    problems: list[str] = []
    if plan.get("frozen_inputs") != frozen_inputs():
        problems.append(
            "rubric, scorer or hidden tests changed since preregistration.json was written; "
            "register a new design (new file, new commit) instead of editing results"
        )
    for key in ("tasks", "arms", "clis"):
        known = TASKS if key == "tasks" else ARMS if key == "arms" else {"claude", "copilot"}
        values = plan[key] if key != "clis" else list(plan[key])  # type: ignore[call-overload]
        problems += [f"unknown {key[:-1]} {v!r}" for v in values if v not in known]
    policy = plan.get("tool_policy")
    if not isinstance(policy, dict) or not all(
        isinstance(policy.get(k), list) for k in ("allowed_commands", "denied_commands")
    ):
        problems.append("tool_policy with allowed_commands and denied_commands is missing")
    else:
        for cli in plan["clis"]:  # type: ignore[union-attr]
            try:
                agent_command(str(cli), "check", plan)
            except ValueError as exc:
                problems.append(str(exc))
    if live:
        tracked = _git("ls-files", "--error-unmatch", PREREG.name)
        if tracked.returncode != 0:
            problems.append("preregistration.json is not committed")
        dirty = _git("status", "--porcelain", "--", ".")
        if dirty.returncode != 0 or dirty.stdout.strip():
            problems.append("the eval folder has uncommitted changes:\n" + dirty.stdout.rstrip())
        for cli in plan["clis"]:  # type: ignore[union-attr]
            if shutil.which(str(cli)) is None:
                problems.append(f"{cli} CLI not found on PATH")
    return problems


# --- Results -----------------------------------------------------------------


def summarize(rows: list[dict[str, object]]) -> str:
    lines = [
        "| Task | CLI | Arm | Runs | Hidden test passed (2/2) | Mean rubric | Harness errors |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    cells: dict[tuple[str, str, str], list[dict[str, object]]] = {}
    for row in rows:
        cells.setdefault((str(row["task"]), str(row["cli"]), str(row["arm"])), []).append(row)
    for (task, cli, arm), group in sorted(cells.items()):
        ok = [r for r in group if not r.get("error")]
        passed = sum(1 for r in ok if r["hidden_tests"]["score"] == 2)  # type: ignore[index]
        mean = sum(int(r["total"]) for r in ok) / len(ok) if ok else 0.0  # type: ignore[call-overload]
        lines.append(
            f"| {task} | {cli} | {arm} | {len(ok)} | {passed}/{len(ok)} | "
            f"{mean:.1f}/{MAX_SCORE} | {len(group) - len(ok)} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="validate and build workspaces only")
    parser.add_argument(
        "--simulate",
        choices=["reference", "unfixed"],
        help="no live agent: apply the reference fix (or nothing) to test the pipeline",
    )
    parser.add_argument("--trials", type=int, help="override trials (simulation only)")
    parser.add_argument(
        "--freeze",
        action="store_true",
        help="write the current rubric/scorer/hidden-test hashes into preregistration.json "
        "(do this before the first run, then commit)",
    )
    args = parser.parse_args()

    plan = load_json(PREREG)
    if args.freeze:
        plan["frozen_inputs"] = frozen_inputs()
        PREREG.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        print("Updated frozen_inputs. Commit preregistration.json before any live run.")
        return 0
    live = not (args.check or args.simulate)
    problems = check_preregistration(plan, live=live)
    if args.trials is not None and live:
        problems.append("--trials may only change a simulation; trials are preregistered")
    if problems:
        print("Refusing to run:\n- " + "\n- ".join(problems), file=sys.stderr)
        return 2

    tasks, arms, clis = plan["tasks"], plan["arms"], list(plan["clis"])  # type: ignore[call-overload]
    trials = args.trials or int(plan["trials_per_cell"])  # type: ignore[call-overload]
    if args.check:
        for task_id in tasks:
            for arm in arms:
                with tempfile.TemporaryDirectory(prefix="bq-check-") as tmp:
                    prepare_workspace(Path(tmp) / "ws", TASKS[task_id], arm)
                    assert_disposable_workspace(Path(tmp) / "ws")
        print(f"OK: preregistration matches; {len(tasks)} tasks x {len(arms)} arms build clean.")
        return 0

    schedule = [(t, a, c, k) for t in tasks for a in arms for c in clis for k in range(1, trials + 1)]
    random.Random(int(plan["seed"])).shuffle(schedule)  # type: ignore[call-overload]
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + ("-simulated" if args.simulate else "")
    out_dir = RUNS_DIR / stamp
    out_dir.mkdir(parents=True, exist_ok=False)
    commit = _git("rev-parse", "HEAD").stdout.strip()
    rows: list[dict[str, object]] = []

    for task_id, arm, cli, trial in schedule:
        task = TASKS[task_id]
        name = f"{task_id}__{arm}__{cli}__t{trial:02d}"
        prompt = str(plan["prompt"]).format(ticket=task.ticket)
        row: dict[str, object] = {"run": name, "task": task_id, "arm": arm, "cli": cli, "trial": trial}
        with tempfile.TemporaryDirectory(prefix="bq-run-", ignore_cleanup_errors=True) as tmp:
            ws = Path(tmp) / "ws"
            try:
                prepare_workspace(ws, task, arm)
                assert_disposable_workspace(ws)
                t0 = time.monotonic()
                if args.simulate:
                    raw, code, timed_out = simulate_agent(ws, task_id, args.simulate), 0, False
                else:
                    print(f"[{name}] starting {cli}", flush=True)
                    raw, code, timed_out = run_agent(
                        agent_command(cli, prompt, plan), ws, name, float(plan["timeout_s"])  # type: ignore[arg-type]
                    )
                duration = round(time.monotonic() - t0, 1)
                compact = redact(_filter_compact_jsonl(raw), ws)
                diff_text = redact(
                    subprocess.run(
                        ["git", "diff"], cwd=ws, capture_output=True, text=True, check=False
                    ).stdout,
                    ws,
                )
                (out_dir / f"{name}.jsonl").write_text(compact, encoding="utf-8")
                (out_dir / f"{name}.diff").write_text(diff_text, encoding="utf-8")
                hidden = run_hidden_test(ws, task)
                raw_records = load_raw_jsonl(out_dir / f"{name}.jsonl")
                scores = score_transcript(
                    normalize_events(raw_records), diff_text, hidden_score=int(hidden["score"]), task=task
                )
                cost = next(
                    (r.get("total_cost_usd") for r in raw_records if r.get("type") == "result"), None
                )
                row.update(
                    runtime=detect_runtime(raw_records, fallback=cli),
                    cli_exit_code=code,
                    timed_out=timed_out,
                    duration_s=duration,
                    cost_usd=cost,
                    hidden_tests=hidden,
                    scores=scores,
                    total=sum(scores.values()),
                    max=MAX_SCORE,
                )
            except Exception as exc:  # a harness failure is reported, never dropped
                row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
        print(f"[{name}] {row.get('total', 'ERROR')}/{MAX_SCORE} {row.get('error', '')}", flush=True)

    results = {
        "preregistration_sha256": sha256(PREREG),
        "commit": commit,
        "simulated": bool(args.simulate),
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "runs": sorted(rows, key=lambda r: str(r["run"])),
    }
    (out_dir / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    table = summarize(rows)
    (out_dir / "results.md").write_text(
        f"# Results {stamp}\n\nPreregistration sha256 `{results['preregistration_sha256']}`, "
        f"commit `{commit or 'unknown'}`.\n\n{table}",
        encoding="utf-8",
    )
    print(f"\n{table}\nWrote {out_dir.relative_to(BQ_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
