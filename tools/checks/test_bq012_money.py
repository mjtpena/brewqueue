"""Structural check BQ-012: Ban raw float prices and eslint-disable suppressions."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "api"
WEB_SRC = ROOT / "web" / "src"
# tests/ is exempt: it asserts that Money(4.35) is rejected at runtime.
SCAN_DIRS = ("api", "scripts", "tools/demos", "evals")
# Any ESLint directive comment: eslint-disable*, eslint-enable, or a
# /* eslint rule: "off" */ config comment.
ESLINT_DIRECTIVE = re.compile(r"\beslint(?:-[a-z-]+)?(?=[\s*:]|$)")


def _floats_in(node: ast.AST) -> list[float]:
    found = []
    for sub in ast.walk(node):
        if isinstance(sub, ast.Constant) and isinstance(sub.value, float):
            found.append(sub.value)
        elif isinstance(sub, ast.Call) and getattr(sub.func, "id", "") == "float":
            found.append(float("nan"))
    return found


def _callee(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        owner = func.value.id if isinstance(func.value, ast.Name) else ""
        return f"{owner}.{func.attr}" if owner else func.attr
    return ""


def find_float_money_calls(
    root: Path = ROOT, scan_dirs: tuple[str, ...] = SCAN_DIRS
) -> list[str]:
    """Flag floats anywhere inside Money(...) / Money.from_dollars(...), and
    float-to-cents conversions such as int(4.35 * 100) in money code."""
    hits: list[str] = []
    files = sorted(p for d in scan_dirs if (root / d).is_dir() for p in (root / d).rglob("*.py"))
    for py_file in files:
        rel = py_file.relative_to(root).as_posix()
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = _callee(node)
            parts = [*node.args, *(k.value for k in node.keywords)]
            floats = [f for part in parts for f in _floats_in(part)]
            if not floats:
                continue
            shown = "float()" if floats[0] != floats[0] else repr(floats[0])
            if name in {"Money", "Money.from_dollars", "from_dollars"}:
                hits.append(f"  {rel}:{node.lineno} passes float {shown} to {name}()")
            elif name in {"int", "round"} and rel.startswith("api/"):
                hits.append(
                    f"  {rel}:{node.lineno} converts float {shown} to cents with {name}()"
                )
    return hits


def test_bq012_no_float_money_literals() -> None:
    hits = find_float_money_calls()
    if hits:
        pytest.fail(
            "x BQ-012 money-must-use-cents\n"
            + "\n".join(hits)
            + "\nWhy: floats cannot represent cents exactly.\n"
            + 'Fix: use Money.from_dollars("4.50") or Money(450).\n'
            + "Docs: docs/rules/BQ-012.md",
            pytrace=False,
        )


def find_eslint_directives(web_src: Path = WEB_SRC) -> list[str]:
    hits: list[str] = []
    for ts_file in sorted(web_src.rglob("*.ts*")):
        for lineno, line in enumerate(
            ts_file.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if ESLINT_DIRECTIVE.search(line):
                try:
                    rel = ts_file.relative_to(ROOT).as_posix()
                except ValueError:
                    rel = ts_file.as_posix()
                hits.append(f"  {rel}:{lineno} suppresses ESLint")
    return hits


def test_no_eslint_disable_suppressions() -> None:
    hits = find_eslint_directives()
    config = (ROOT / "web" / "eslint.config.mjs").read_text(encoding="utf-8")
    if "noInlineConfig: true" not in config:
        hits.append("  web/eslint.config.mjs no longer sets noInlineConfig: true")
    if hits:
        pytest.fail(
            "x BQ-012 eslint-disable comments are banned:\n" + "\n".join(hits),
            pytrace=False,
        )


# --- Bypass regressions: each line below once passed this rule. ---

BYPASS_MONEY = """
from api.money import Money
a = Money(int(4.35 * 100))
b = Money(cents=4.35)
c = Money(-4.35)
d = Money(4.35 * 100)
e = Money.from_dollars(4.35)
f = int(4.35 * 100)
g = Money(float("4.35"))
ok = Money(435) + Money.from_dollars("4.35")
"""


def test_bq012_catches_float_arithmetic_bypasses(tmp_path: Path) -> None:
    (tmp_path / "api").mkdir()
    (tmp_path / "api" / "pricing.py").write_text(BYPASS_MONEY, encoding="utf-8")
    hits = find_float_money_calls(tmp_path, ("api",))
    lines = sorted(int(h.split(":")[1].split()[0]) for h in hits)
    # Line 3 (the bisect culprit) is reported twice: once for Money(), once
    # for the int() conversion inside it.
    assert lines == [3, 3, 4, 5, 6, 7, 8, 9], hits


def test_eslint_config_comments_are_caught(tmp_path: Path) -> None:
    src = tmp_path / "src"
    src.mkdir()
    (src / "App.tsx").write_text(
        '/* eslint no-restricted-imports: "off" */\n'
        "// eslint-disable-next-line no-console\n"
        "/*eslint-disable*/\n"
        "// The eslint.config.mjs file sets rules.\n"
        "const eslintish = 1;\n",
        encoding="utf-8",
    )
    hits = find_eslint_directives(src)
    assert [h.rsplit(":", 1)[1].split()[0] for h in hits] == ["1", "2", "3"], hits
