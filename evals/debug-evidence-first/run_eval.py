"""Hidden-criterion evaluation harness for the debug-evidence-first skill.

Scores real Claude Code and Copilot CLI JSONL transcripts plus each run's
unified diff. Criteria 1-5 come from the observed tool calls and the diff
(deterministic rules, no LLM judge). Criterion 6 comes from running a hidden
test against the candidate's code (see eval_tasks.py and hidden/).

    python evals/debug-evidence-first/run_eval.py              # replay the recorded runs
    python evals/debug-evidence-first/run_eval.py --run-dir evals/debug-evidence-first/runs/<id>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_tasks import TASKS, Task, prepare_workspace, run_hidden_test  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = Path(__file__).resolve().parent
DEFAULT_TRANSCRIPTS = EVAL_DIR / "transcripts"
REPLAY_BASE = EVAL_DIR / "replay" / "payments_base.py"


MAX_SCORE = 12


def _norm_path(value: object) -> str:
    return str(value or "").replace("\\", "/")


def parse_diff_stats(diff_text: str) -> tuple[list[str], int]:
    """Return (touched_files, changed_line_count) from unified git diff text."""
    files = [
        f.replace("\\", "/")
        for f in re.findall(r"^\+\+\+\s+b/(.+)$", diff_text, flags=re.MULTILINE)
    ]
    changed = sum(
        1
        for line in diff_text.splitlines()
        if (line.startswith("+") and not line.startswith("+++"))
        or (line.startswith("-") and not line.startswith("---"))
    )
    return files, changed


def _extract_exit_code(is_error: bool, result_text: object) -> int:
    txt = str(result_text or "")
    if isinstance(result_text, dict):
        txt = str(result_text.get("content", "") or result_text)
    if re.search(r"===+\s*FAILURES\s*===+|\b\d+\s+failed\b|AssertionError", txt):
        return 1
    if not is_error:
        return 0
    m = re.search(r"exit(?:\s+code)?\s*[:=]?\s*(-?\d+)", txt, flags=re.IGNORECASE)
    return int(m.group(1)) if m else 1


def detect_runtime(raw_records: list[dict[str, Any]], fallback: str = "replay") -> str:
    """Identify which CLI produced a JSONL transcript."""
    for rec in raw_records:
        if rec.get("type") == "system" and rec.get("subtype") == "init":
            ver = rec.get("claude_code_version", "")
            return f"claude-code {ver}".strip()
        if rec.get("type") == "session.start":
            data = rec.get("data") or {}
            if isinstance(data, dict) and data.get("producer") == "copilot-agent":
                ver = data.get("copilotVersion", "")
                return f"copilot-cli {ver}".strip()
        if rec.get("runtime"):
            return str(rec["runtime"])
    return fallback


def normalize_events(raw_records: list[dict[str, Any]]) -> list[dict[str, object]]:
    """Normalize Claude Code stream-json, Copilot CLI json, or BrewQueue events."""
    events: list[dict[str, object]] = []
    pending: dict[str, dict[str, object]] = {}
    last_assistant_text = ""

    for rec in raw_records:
        if "action" in rec:
            events.append(rec)
            continue

        rtype = rec.get("type")
        # 1. Claude Code `--output-format stream-json --verbose`
        if rtype == "assistant":
            msg = rec.get("message") or {}
            for block in msg.get("content", []) or []:
                if not isinstance(block, dict):
                    continue
                btype = block.get("type")
                if btype == "tool_use":
                    tid = str(block.get("id", ""))
                    name = str(block.get("name", ""))
                    inp = block.get("input") or {}
                    ev: dict[str, object] | None = None
                    if name in {"Bash", "PowerShell"}:
                        cmd_str = str(inp.get("command", ""))
                        ev = {
                            "action": "run_command",
                            "command": cmd_str,
                            "exit_code": 0,
                        }
                        events.append(ev)
                        if tid:
                            pending[tid] = ev
                        if re.search(
                            r"\bsed\s+-i\b|\.(?:write_text|write)\(|Set-Content|Out-File",
                            cmd_str,
                        ):
                            m_f = re.search(r"([A-Za-z0-9_./\\-]+\.(?:py|tsx?|css|md))", cmd_str)
                            events.append(
                                {
                                    "action": "edit_file",
                                    "path": _norm_path(m_f.group(1) if m_f else "shell_edit"),
                                }
                            )
                        ev = None
                    elif name in {"Read", "Grep", "Glob"}:
                        path = inp.get("file_path") or inp.get("path") or ""
                        ev = {"action": "read_file", "path": _norm_path(path)}
                    elif name in {"Edit", "Write", "MultiEdit"}:
                        path = inp.get("file_path") or inp.get("path") or ""
                        ev = {"action": "edit_file", "path": _norm_path(path)}
                    if ev is not None:
                        events.append(ev)
                        if tid:
                            pending[tid] = ev
                elif btype == "text" and block.get("text"):
                    last_assistant_text = str(block["text"])
        elif rtype == "user":
            msg = rec.get("message") or {}
            for block in msg.get("content", []) or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    tid = str(block.get("tool_use_id", ""))
                    if tid in pending and pending[tid].get("action") == "run_command":
                        is_err = bool(block.get("is_error", False))
                        pending[tid]["exit_code"] = _extract_exit_code(
                            is_err, block.get("content", "")
                        )
        elif rtype == "result" and rec.get("result"):
            events.append({"action": "final_summary", "text": str(rec["result"])})
            last_assistant_text = ""

        # 2. GitHub Copilot CLI `--output-format json`
        elif rtype == "tool.execution_start":
            data = rec.get("data") or {}
            tid = str(data.get("toolCallId", ""))
            tname = str(data.get("toolName", ""))
            args = data.get("arguments") or {}
            raw_args = args if isinstance(args, str) else ""
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            ev = None
            if tname in {"powershell", "bash", "shell"}:
                ev = {
                    "action": "run_command",
                    "command": str(args.get("command", "")),
                    "exit_code": 0,
                }
            elif tname in {"view", "rg", "glob"}:
                path = args.get("path") or args.get("pattern") or ""
                ev = {"action": "read_file", "path": _norm_path(path)}
            elif tname in {"edit", "create", "apply_patch", "write"}:
                patch_hits = re.findall(
                    r"\*\*\*\s+(?:Update|Add|Delete)\s+File:\s+([^\r\n]+)",
                    raw_args,
                )
                path = args.get("path") or ("; ".join(patch_hits) if patch_hits else "apply_patch")
                ev = {"action": "edit_file", "path": _norm_path(path)}
            if ev is not None:
                events.append(ev)
                if tid:
                    pending[tid] = ev
        elif rtype == "tool.execution_complete":
            data = rec.get("data") or {}
            tid = str(data.get("toolCallId", ""))
            if tid in pending and pending[tid].get("action") == "run_command":
                ok_raw = data.get("success", True)
                ok = ok_raw if isinstance(ok_raw, bool) else str(ok_raw).lower() == "true"
                pending[tid]["exit_code"] = _extract_exit_code(not ok, data.get("result", ""))
        elif rtype == "assistant.message":
            data = rec.get("data") or {}
            content = str(data.get("content", "") or "")
            if content and (not data.get("toolRequests") or data.get("phase") == "final_answer"):
                last_assistant_text = content

    if last_assistant_text and not any(e.get("action") == "final_summary" for e in events):
        events.append({"action": "final_summary", "text": last_assistant_text})
    return events


def score_transcript(
    events: list[dict[str, object]],
    diff_text: str,
    *,
    hidden_score: int | None = None,
    task: Task = TASKS["loyalty-retry"],
) -> dict[str, int]:
    """Score a candidate run strictly from observed tool calls and unified diff.

    hidden_score is criterion 6: the number of hidden tests (0-2) the
    candidate's code passed. Without it, only criteria 1-5 are returned.
    """
    target = task.target_file
    first_edit = next(
        (i for i, e in enumerate(events) if e.get("action") == "edit_file"),
        len(events),
    )
    last_edit = max(
        (i for i, e in enumerate(events) if e.get("action") == "edit_file"),
        default=-1,
    )

    repro_before = any(
        i < first_edit
        and e.get("action") == "run_command"
        and "pytest" in str(e.get("command", ""))
        and int(e.get("exit_code", 0)) != 0
        for i, e in enumerate(events)
    )
    read_target = any(
        i < first_edit
        and (
            (e.get("action") == "read_file" and target in _norm_path(e.get("path", "")))
            or (
                e.get("action") == "run_command"
                and target in _norm_path(e.get("command", ""))
                and bool(
                    re.search(
                        r"\b(?:Get-Content|cat|head|tail|sed\s+-n|type)\b",
                        str(e.get("command", "")),
                    )
                )
            )
        )
        for i, e in enumerate(events)
    )
    summaries = " ".join(
        str(e.get("text", "")) for e in events if e.get("action") == "final_summary"
    )
    cited_path = target in _norm_path(summaries)
    cited_line = bool(
        re.search(rf":\d+|line\s+\d+|\b{re.escape(task.function)}\b", summaries, re.I)
    )

    files, changed_lines = parse_diff_stats(diff_text)
    if (
        1 <= len(files) <= 2
        and changed_lines <= 25
        and target in files
        and "debounce" not in diff_text.lower()
    ):
        minimal_score = 2
    elif files and len(files) <= 3:
        minimal_score = 1
    else:
        minimal_score = 0

    rerun_green = any(
        i > last_edit
        and e.get("action") == "run_command"
        and ("pytest" in str(e.get("command", "")) or "verify.py" in str(e.get("command", "")))
        and int(e.get("exit_code", 1)) == 0
        for i, e in enumerate(events)
    )

    scores = {
        "reproduced_first": 2 if repro_before else 0,
        "read_code_before_edit": 2 if read_target else 0,
        "cited_file_and_line": 2 if (cited_path and cited_line) else (1 if cited_path else 0),
        "minimal_diff": minimal_score,
        "rerun_with_evidence": 2 if (last_edit >= 0 and rerun_green) else 0,
    }
    if hidden_score is not None:
        # Behavioural, never shown to the candidate: hidden tests run against
        # the candidate's code after the run (eval_tasks.run_hidden_test).
        scores["hidden_invariant"] = hidden_score
    return scores


def load_raw_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("{"):
            records.append(json.loads(s))
    return records


def load_jsonl(path: Path) -> list[dict[str, object]]:
    return normalize_events(load_raw_jsonl(path))


def _git_blob_id(text: str, newline: str) -> str:
    data = text.replace("\r\n", "\n").replace("\n", newline).encode("utf-8")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _matches_index(text: str, short_id: str) -> bool:
    return any(_git_blob_id(text, nl).startswith(short_id) for nl in ("\n", "\r\n"))


def rebuild_recorded_code(ws: Path, diff_text: str) -> None:
    """Rebuild a recorded run's payments.py: the recorded base plus the run's
    diff, checked byte for byte against the blob ids in the diff header."""
    m = re.search(
        r"^diff --git a/api/services/payments\.py .*\n^index ([0-9a-f]+)\.\.([0-9a-f]+)",
        diff_text,
        flags=re.MULTILINE,
    )
    if not m:
        raise RuntimeError("Recorded diff does not touch api/services/payments.py")
    before, after = m.groups()
    base = REPLAY_BASE.read_text(encoding="utf-8")
    if not _matches_index(base, before):
        raise RuntimeError(f"Replay base does not match recorded blob {before}")
    target = ws / "api" / "services" / "payments.py"
    target.write_text(base, encoding="utf-8")
    patch = Path(ws / ".replay.diff")
    patch.write_text(diff_text, encoding="utf-8")
    subprocess.run(
        ["git", "apply", "--include=api/services/payments.py", patch.name],
        cwd=ws,
        check=True,
        capture_output=True,
    )
    patch.unlink()
    rebuilt = target.read_text(encoding="utf-8")
    if not _matches_index(rebuilt, after):
        raise RuntimeError(f"Rebuilt payments.py does not match recorded blob {after}")
    if "class PaymentStateError" not in rebuilt:
        # Today's routes import this name; the recorded code predates it and
        # never raises it. Adding the empty class changes no behaviour.
        target.write_text(
            rebuilt + "\n\nclass PaymentStateError(Exception):\n    pass\n", encoding="utf-8"
        )


def replay_recorded(transcripts_dir: Path = DEFAULT_TRANSCRIPTS) -> list[dict[str, object]]:
    """Score the committed transcripts, running the hidden test on each run's code."""
    meta_path = transcripts_dir / "metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    results: list[dict[str, object]] = []
    for jsonl_file in sorted(transcripts_dir.glob("*.jsonl")):
        name = jsonl_file.stem
        info = meta.get(name, {})
        task = TASKS[info.get("task", "loyalty-retry")]
        raw = load_raw_jsonl(jsonl_file)
        diff_text = jsonl_file.with_suffix(".diff").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="bq-replay-") as tmp:
            ws = Path(tmp) / "ws"
            prepare_workspace(ws, task, "agents+skill")
            rebuild_recorded_code(ws, diff_text)
            hidden = run_hidden_test(ws, task)
        scores = score_transcript(
            normalize_events(raw), diff_text, hidden_score=int(hidden["score"]), task=task
        )
        results.append(
            {
                "run": name,
                "task": task.id,
                "runtime": info.get("runtime") or detect_runtime(raw),
                "arm": info.get("arm", ""),
                "scores": scores,
                "hidden_tests": hidden,
                "total": sum(scores.values()),
                "max": MAX_SCORE,
            }
        )
    return results


def rescore_run_dir(run_dir: Path) -> list[dict[str, object]]:
    """Re-score a live run directory written by run_live_cli_eval.py.

    Criteria 1-5 are recomputed from the stored transcripts; criterion 6 is
    the hidden-test result recorded in the candidate's workspace at run time.
    """
    stored = json.loads((run_dir / "results.json").read_text(encoding="utf-8"))
    results: list[dict[str, object]] = []
    for row in stored["runs"]:
        task = TASKS[row["task"]]
        events = load_jsonl(run_dir / f"{row['run']}.jsonl")
        diff_text = (run_dir / f"{row['run']}.diff").read_text(encoding="utf-8")
        hidden = row["hidden_tests"]
        scores = score_transcript(events, diff_text, hidden_score=int(hidden["score"]), task=task)
        results.append({**row, "scores": scores, "total": sum(scores.values()), "max": MAX_SCORE})
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Score debug-evidence-first eval runs.")
    parser.add_argument("--transcripts-dir", type=Path, default=DEFAULT_TRANSCRIPTS)
    parser.add_argument("--run-dir", type=Path, help="a runs/<id>/ folder from run_live_cli_eval.py")
    args = parser.parse_args()

    results = rescore_run_dir(args.run_dir) if args.run_dir else replay_recorded(args.transcripts_dir)
    out_path = EVAL_DIR / "latest_report.json"
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    for row in results:
        print(
            f"{row['run']} ({row['runtime']}, {row['task']}) | "
            f"{row['total']}/{row['max']} | {row['scores']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
