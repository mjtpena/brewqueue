"""Structural check BQ-019: SQL sinks, staff auth on mutation routes, dep provenance."""

from __future__ import annotations

import ast
import json
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "api"

REVIEWED_MUTATION_ROUTES = {
    "/api/menu-items/{item_id}",
    "/api/orders/{order_id}/ready",
    "/api/orders/{order_id}/pay",
    "/api/orders/{order_id}/refund",
    "/api/test/seed",
}
# A mutating route must depend on one of these (see api/auth.py).
AUTH_DEPENDENCIES = {"require_staff", "require_test_env"}
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
SQL_METHODS = {"execute", "executemany", "executescript"}

APPROVED_PYTHON_DEPS = {"fastapi", "uvicorn", "pydantic"}
# Every package in the hashed lock, transitive ones included. A new name
# needs a human to approve it here; tools/checks/ is a protected path.
APPROVED_PYTHON_LOCK = {
    "annotated-doc", "annotated-types", "anyio", "ast-serialize", "click",
    "colorama", "fastapi", "h11", "httpcore2", "httpx2", "httpx2-jsfetch",
    "idna", "iniconfig", "librt", "mypy", "mypy-extensions", "packaging",
    "pathspec", "pluggy", "pydantic", "pydantic-core", "pygments", "pytest",
    "ruff", "starlette", "truststore", "typing-extensions",
    "typing-inspection", "uvicorn",
}
APPROVED_NPM_PACKAGES = {
    "react", "react-dom", "@eslint/js", "@playwright/test", "@types/react",
    "@types/react-dom", "@vitejs/plugin-react", "dependency-cruiser",
    "eslint", "typescript", "typescript-eslint", "vite",
}
NPM_REGISTRY = "https://registry.npmjs.org/"


def _py_files(api_dir: Path) -> list[tuple[str, ast.Module]]:
    out = []
    for py_file in sorted(api_dir.rglob("*.py")):
        try:
            rel = py_file.relative_to(ROOT).as_posix()
        except ValueError:
            rel = py_file.as_posix()
        out.append((rel, ast.parse(py_file.read_text(encoding="utf-8"))))
    return out


def _literal_strings(tree: ast.Module) -> set[str]:
    """Module-level names bound to a plain string literal (e.g. SCHEMA_SQL)."""
    names = set()
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return names


def find_unsafe_sinks(api_dir: Path = API_DIR) -> list[str]:
    """Detect eval/exec, shell=True, and any SQL that is not a literal string."""
    hits: list[str] = []
    for rel, tree in _py_files(api_dir):
        literal_names = _literal_strings(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec"}:
                hits.append(f"  {rel}:{node.lineno} calls {node.func.id}()")
            if isinstance(node.func, ast.Attribute) and node.func.attr in SQL_METHODS:
                sql = node.args[0] if node.args else None
                if isinstance(sql, ast.JoinedStr):
                    hits.append(f"  {rel}:{node.lineno} executes f-string SQL")
                elif not (
                    (isinstance(sql, ast.Constant) and isinstance(sql.value, str))
                    or (isinstance(sql, ast.Name) and sql.id in literal_names)
                ):
                    hits.append(f"  {rel}:{node.lineno} executes non-literal SQL")
            for kw in node.keywords:
                if (
                    kw.arg == "shell"
                    and isinstance(kw.value, ast.Constant)
                    and kw.value.value is True
                ):
                    hits.append(f"  {rel}:{node.lineno} passes shell=True")
    return hits


def _uses_auth(node: ast.AST | None) -> bool:
    """True if ``node`` contains Depends(require_staff(...)) or similar."""
    if node is None:
        return False
    for sub in ast.walk(node):
        if not isinstance(sub, ast.Call):
            continue
        func = sub.func
        name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        if name != "Depends" or not sub.args:
            continue
        dep = sub.args[0]
        if isinstance(dep, ast.Call):
            dep = dep.func
        if isinstance(dep, ast.Name) and dep.id in AUTH_DEPENDENCIES:
            return True
    return False


def _kw(call: ast.Call, name: str) -> ast.expr | None:
    return next((k.value for k in call.keywords if k.arg == name), None)


def _route_spec(call: ast.Call) -> tuple[ast.expr | None, set[str] | None]:
    """Return (path node, HTTP methods or None if not literal) for a route call."""
    attr = call.func.attr if isinstance(call.func, ast.Attribute) else ""
    path = call.args[0] if call.args else _kw(call, "path")
    if attr.upper() in MUTATING_METHODS | {"GET", "HEAD", "OPTIONS"}:
        return path, {attr.upper()}
    methods_node = _kw(call, "methods")
    if methods_node is None:
        return path, {"GET"}
    if isinstance(methods_node, (ast.List, ast.Tuple, ast.Set)) and all(
        isinstance(e, ast.Constant) and isinstance(e.value, str)
        for e in methods_node.elts
    ):
        return path, {str(e.value).upper() for e in methods_node.elts}  # type: ignore[attr-defined]
    return path, None


def find_unreviewed_mutations(api_dir: Path = API_DIR) -> list[str]:
    """Every mutating route (sync or async, decorator or add_api_route) must be
    in the reviewed list and depend on staff auth (or the test-env gate)."""
    hits: list[str] = []
    route_attrs = {"post", "put", "patch", "delete", "api_route", "add_api_route"}
    for rel, tree in _py_files(api_dir):
        authed_routers = {
            t.id
            for node in tree.body
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
            and _uses_auth(_kw(node.value, "dependencies"))
            for t in node.targets
            if isinstance(t, ast.Name)
        }
        found: list[tuple[ast.Call, ast.AST | None]] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call):
                        found.append((dec, node))
            elif isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add_api_route":
                found.append((node, None))
        for call, func in found:
            if not isinstance(call.func, ast.Attribute) or call.func.attr not in route_attrs:
                continue
            path_node, methods = _route_spec(call)
            if methods is not None and not methods & MUTATING_METHODS:
                continue
            label = "/".join(sorted(methods)) if methods else "methods=<non-literal>"
            if not (isinstance(path_node, ast.Constant) and isinstance(path_node.value, str)):
                hits.append(f"  {rel}:{call.lineno} {label} route has a non-literal path")
                continue
            path_str = path_node.value
            if path_str not in REVIEWED_MUTATION_ROUTES:
                hits.append(f"  {rel}:{call.lineno} unreviewed {label} {path_str}")
            router = call.func.value
            authed = (
                _uses_auth(_kw(call, "dependencies"))
                or (isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and _uses_auth(func.args))
                or (isinstance(router, ast.Name) and router.id in authed_routers)
            )
            if not authed:
                hits.append(
                    f"  {rel}:{call.lineno} {label} {path_str} has no staff auth "
                    "(Depends(require_staff(...)))"
                )
    return hits


def _requirement_name(line: str) -> str:
    return re.split(r"[<>=\[!~;\s@]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")


def find_unpinned_or_unknown_deps(root: Path = ROOT) -> list[str]:
    """Catch unapproved, unpinned, unhashed, or off-registry dependencies."""
    hits: list[str] = []
    pyproj = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    for raw_dep in pyproj.get("project", {}).get("dependencies", []):
        name = _requirement_name(raw_dep)
        if name not in APPROVED_PYTHON_DEPS:
            hits.append(f"  pyproject.toml declares unapproved package: {name}")

    lock_text = (root / "requirements-dev.txt").read_text(encoding="utf-8")
    entries = re.split(r"\n(?=\S)", lock_text.replace("\\\n", " "))
    for entry in entries:
        line = entry.split("#", 1)[0].strip()
        if not line:
            continue
        name = _requirement_name(line)
        if name not in APPROVED_PYTHON_LOCK:
            hits.append(f"  requirements-dev.txt pins unapproved package: {name}")
        if not re.match(r"^[A-Za-z0-9._-]+==[^\s;]+", line):
            hits.append(f"  requirements-dev.txt does not pin {name} with ==")
        if "--hash=sha256:" not in line:
            hits.append(f"  requirements-dev.txt has no --hash for {name}")

    pkg = json.loads((root / "web" / "package.json").read_text(encoding="utf-8"))
    lock = json.loads((root / "web" / "package-lock.json").read_text(encoding="utf-8"))
    locked_pkgs = lock.get("packages", {})
    for sec in ("dependencies", "devDependencies"):
        for name in pkg.get(sec, {}):
            if name not in APPROVED_NPM_PACKAGES:
                hits.append(f"  web/package.json declares unapproved package: {name}")
            if f"node_modules/{name}" not in locked_pkgs:
                hits.append(f"  web/package.json package missing from package-lock.json: {name}")
    for key, meta in locked_pkgs.items():
        if not key or meta.get("link"):
            continue
        if not str(meta.get("resolved", "")).startswith(NPM_REGISTRY) or not str(
            meta.get("integrity", "")
        ).startswith("sha512-"):
            hits.append(f"  web/package-lock.json {key} is not from {NPM_REGISTRY} with sha512")
    return hits


def test_bq019_security_and_provenance() -> None:
    hits = (
        find_unsafe_sinks()
        + find_unreviewed_mutations()
        + find_unpinned_or_unknown_deps()
    )
    if hits:
        pytest.fail(
            "x BQ-019 security-and-supply-chain\n"
            + "\n".join(hits)
            + "\nWhy: agents can introduce injectable SQL, unauthenticated routes, "
            "or hallucinated packages.\n"
            + "Fix: use literal SQL with ? parameters, add Depends(require_staff(...)) "
            "and register reviewed routes, and lock approved dependencies.\n"
            + "Docs: docs/rules/BQ-019.md",
            pytrace=False,
        )


# --- Bypass regressions: each patch below once slipped past this rule. ---

BYPASS_ROUTES = '''
from fastapi import APIRouter, Depends
from api.auth import require_staff
router = APIRouter()

@router.post("/api/orders/{order_id}/void")
async def void_order(order_id: int, conn) -> None:
    conn.execute("DELETE FROM orders WHERE id = " + str(order_id))

def wipe() -> None: ...
router.add_api_route("/api/orders", wipe, methods=["DELETE"])

@router.api_route("/api/menu-items/{item_id}", methods=["PUT"])
def replace_item(item_id: int) -> None: ...

@router.post("/api/orders/{order_id}/pay")
def unauthenticated_but_reviewed(order_id: int) -> None: ...

@router.patch("/api/menu-items/{item_id}", dependencies=[Depends(require_staff("owner"))])
def fine(item_id: int, conn) -> None:
    conn.execute("UPDATE menu_items SET description = '%s'" % "x")
'''


def test_bq019_catches_known_bypasses(tmp_path: Path) -> None:
    api_dir = tmp_path / "api"
    api_dir.mkdir()
    (api_dir / "evil.py").write_text(BYPASS_ROUTES, encoding="utf-8")
    routes = "\n".join(find_unreviewed_mutations(api_dir))
    sinks = "\n".join(find_unsafe_sinks(api_dir))
    assert "unreviewed POST /api/orders/{order_id}/void" in routes  # async def
    assert "unreviewed DELETE /api/orders" in routes  # add_api_route
    assert "PUT /api/menu-items/{item_id} has no staff auth" in routes  # api_route
    assert "POST /api/orders/{order_id}/pay has no staff auth" in routes
    assert "PATCH /api/menu-items/{item_id}" not in routes
    assert sinks.count("executes non-literal SQL") == 2  # + concat and % format


def test_bq019_catches_unapproved_and_unlocked_packages(tmp_path: Path) -> None:
    (tmp_path / "web").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["fastapi>=0.115", "fastapi-utils2"]\n', encoding="utf-8"
    )
    (tmp_path / "requirements-dev.txt").write_text(
        "fastapi==0.136.3 \\\n    --hash=sha256:abc\n"
        "reqeusts==2.0.0 \\\n    --hash=sha256:def\n"
        "pytest>=9\n",
        encoding="utf-8",
    )
    (tmp_path / "web" / "package.json").write_text(
        json.dumps({"dependencies": {"react": "^19", "react-dom-helpers": "^1"}}),
        encoding="utf-8",
    )
    (tmp_path / "web" / "package-lock.json").write_text(
        json.dumps({"packages": {
            "": {},
            "node_modules/react": {"resolved": NPM_REGISTRY + "react/-/react.tgz",
                                   "integrity": "sha512-x"},
            "node_modules/react-dom-helpers": {
                "resolved": "https://evil.example/react-dom-helpers.tgz",
                "integrity": "sha512-y",
            },
        }}),
        encoding="utf-8",
    )
    hits = "\n".join(find_unpinned_or_unknown_deps(tmp_path))
    assert "pyproject.toml declares unapproved package: fastapi-utils2" in hits
    assert "pins unapproved package: reqeusts" in hits  # typosquat
    assert "does not pin pytest with ==" in hits
    assert "has no --hash for pytest" in hits
    assert "declares unapproved package: react-dom-helpers" in hits
    assert "react-dom-helpers is not from https://registry.npmjs.org/" in hits
    assert "unapproved package: fastapi\n" not in hits + "\n"
