"""Run temporary guardrail violation demos and capture authentic CLI outputs."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = ROOT / "web"


def npm_cmd() -> str:
    return "npm.cmd" if os.name == "nt" else "npm"


def npx_cmd() -> str:
    return "npx.cmd" if os.name == "nt" else "npx"


def run_cmd(cmd: list[str], cwd: Path = ROOT) -> dict[str, object]:
    # Decode as UTF-8 explicitly: Windows' default code page garbles "→" and "✖".
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return {
        "command": " ".join(cmd).replace(sys.executable, "python"),
        "returncode": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }


def main() -> int:
    outputs: dict[str, object] = {}

    # 1. BQ-012 Money(4.35) runtime TypeError
    proc = subprocess.run(
        [sys.executable, "-c", "from api.money import Money; Money(4.35)"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    outputs["bq012_runtime"] = {
        "returncode": proc.returncode,
        "stderr": proc.stderr.strip(),
    }

    # 2. Temporary UI violation inside web/src/features/board/ui/__tmp_violation__.tsx
    bad_ui = WEB_DIR / "src" / "features" / "board" / "ui" / "TmpViolation.tsx"
    try:
        bad_ui.write_text(
            'import { submitDirectCharge } from "../../payments/internal/chargeClient";\n'
            'import { stampsUntilFree } from "../../loyalty/logic/stamps";\n'
            "export function TmpViolation() { return { submitDirectCharge, stampsUntilFree }; }\n",
            encoding="utf-8",
        )
        outputs["eslint_bq007"] = run_cmd(
            [npx_cmd(), "eslint", "src/features/board/ui/TmpViolation.tsx"],
            cwd=WEB_DIR,
        )
        outputs["depcruise_boundary"] = run_cmd(
            [npx_cmd(), "depcruise", "src", "--config", ".dependency-cruiser.cjs"],
            cwd=WEB_DIR,
        )
        outputs["pytest_bq007"] = run_cmd(
            [sys.executable, "-m", "pytest", "tools/checks/test_bq007_boundaries.py"],
            cwd=ROOT,
        )
    finally:
        if bad_ui.exists():
            bad_ui.unlink()

    out_file = Path(__file__).resolve().parent / "violation_outputs.json"
    out_file.write_text(json.dumps(outputs, indent=2), encoding="utf-8")
    print(f"Saved violation outputs to {out_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
