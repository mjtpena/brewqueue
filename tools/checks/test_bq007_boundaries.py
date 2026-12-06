"""Structural check BQ-007: UI modules must never import payment internals."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WEB_SRC = ROOT / "web" / "src"
PAYMENTS_INTERNAL = WEB_SRC / "features" / "payments" / "internal"
IMPORT_RE = re.compile(r"""(?:from|import)\s*\(?\s*(['"])(.+?)\1""")

TEACHING_MSG = """x BQ-007 no-ui-to-payments-internal
{hits}
Why: UI code must not call payment internals directly; it charges the
card without marking the order ready.
Fix: call markOrderReady() from @features/orders/api instead.
Docs: docs/rules/BQ-007.md"""


def _resolve(web_src: Path, src: Path, spec: str) -> Path:
    if spec.startswith("@features/"):
        return (web_src / "features" / spec.removeprefix("@features/")).resolve()
    if spec.startswith("."):
        return (src.parent / spec).resolve()
    return (web_src / spec).resolve()


def find_bq007_violations(web_src: Path = WEB_SRC) -> list[str]:
    """Scan all of src/ for imports that reach payments/internal from outside
    the payments feature, and every public api.ts for imports or re-exports
    of any feature's internal/ folder (a barrel must not launder internals)."""
    internal_dir = (web_src / "features" / "payments" / "internal").resolve()
    payments_dir = (web_src / "features" / "payments").resolve()
    hits: list[str] = []
    for src in sorted(web_src.rglob("*.ts*")):
        text = src.read_text(encoding="utf-8")
        is_public_api = src.name == "api.ts" and src.parent.parent.name == "features"
        try:
            rel_src = src.relative_to(ROOT).as_posix()
        except ValueError:
            rel_src = src.as_posix()
        for _, spec in IMPORT_RE.findall(text):
            dst = _resolve(web_src, src, spec)
            try:
                dst_parts = dst.relative_to(web_src.resolve()).parts
            except ValueError:
                dst_parts = ()
            reaches_payments_internal = dst.is_relative_to(internal_dir)
            outside_payments = not src.resolve().is_relative_to(payments_dir)
            if (reaches_payments_internal and outside_payments) or (
                is_public_api and "internal" in dst_parts
            ):
                hits.append(f"  {rel_src} imports {spec}")
    return hits


def test_bq007_ui_never_imports_payment_internals() -> None:
    hits = find_bq007_violations()
    if hits:
        pytest.fail(TEACHING_MSG.format(hits="\n".join(hits)), pytrace=False)


def test_bq007_catches_barrel_and_app_level_bypasses(tmp_path: Path) -> None:
    src = tmp_path / "src"
    internal = src / "features" / "payments" / "internal"
    internal.mkdir(parents=True)
    (internal / "chargeClient.ts").write_text("export const x = 1;\n", encoding="utf-8")
    (src / "features" / "payments" / "api.ts").write_text(
        'export { submitDirectCharge } from "./internal/chargeClient";\n',
        encoding="utf-8",
    )
    (src / "App.tsx").write_text(
        'import { submitDirectCharge } from "./features/payments/internal/chargeClient";\n',
        encoding="utf-8",
    )
    (src / "features" / "board" / "state").mkdir(parents=True)
    (src / "features" / "board" / "state" / "hook.ts").write_text(
        'import { x } from "@features/payments/internal/chargeClient";\n',
        encoding="utf-8",
    )
    hits = find_bq007_violations(src)
    assert any("payments/api.ts imports ./internal/chargeClient" in h for h in hits)
    assert any("App.tsx imports" in h for h in hits)
    assert any("board/state/hook.ts imports" in h for h in hits)
