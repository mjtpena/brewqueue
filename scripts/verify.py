"""One-command clean-state verification harness for BrewQueue (Chapter 4)."""

from __future__ import annotations

import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / "web"
DB_PATH = ROOT / "brewqueue.verify.db"
LOG_DIR = ROOT / ".verify-logs"
# Override per worktree so parallel verify runs never collide on ports.
API_PORT = os.environ.get("BQ_API_PORT", "8000")
WEB_PORT = os.environ.get("BQ_WEB_PORT", "5173")


def resolve_bin(name: str) -> str:
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        found_cmd = shutil.which(f"{name}.cmd")
        if found_cmd:
            return found_cmd
    return name


def run_step(
    title: str,
    cmd: list[str],
    cwd: Path = ROOT,
    env: dict[str, str] | None = None,
) -> None:
    print(f"\n=== {title} ===", flush=True)
    proc = subprocess.run(cmd, cwd=cwd, env=env, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Step failed ({proc.returncode}): {' '.join(cmd)}")


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    """True if anything already listens on host:port (we must not reuse it)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        if probe.connect_ex((host, port)) == 0:
            return True
    if os.name == "nt":  # SO_REUSEADDR means "share the port" on Windows.
        return False
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        # Like uvicorn and Vite, ignore TIME_WAIT leftovers; still fails on a
        # live listener (including one bound to 0.0.0.0).
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return True
    return False


def require_free_ports(*ports: str) -> None:
    busy = [p for p in ports if port_in_use(int(p))]
    if busy:
        raise RuntimeError(
            f"Port(s) {', '.join(busy)} already in use. A server left over from another "
            "run would answer our health checks and the tests would run against it. "
            "Stop it, or pick free ports with BQ_API_PORT / BQ_WEB_PORT."
        )


def wait_http(url: str, proc: subprocess.Popen[bytes], timeout_s: float = 30.0) -> dict[str, str]:
    """Poll url until it answers 200; fail fast if the server process dies."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Server exited ({proc.returncode}) before {url} answered")
        try:
            with urllib.request.urlopen(url, timeout=2.0) as resp:
                if resp.status == 200:
                    return dict(resp.headers)
        except OSError:
            pass
        time.sleep(0.4)
    raise TimeoutError(f"Timed out waiting for {url}")


def tail(path: Path, lines: int = 40) -> str:
    if not path.exists():
        return "(no log)"
    return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])


@contextmanager
def running_stack(env: dict[str, str], api_port: str = API_PORT, web_port: str = WEB_PORT) -> Iterator[None]:
    """Start uvicorn and Vite on free ports, prove they are *our* servers,
    and stop them afterwards. Server output goes to .verify-logs/."""
    require_free_ports(api_port, web_port)
    LOG_DIR.mkdir(exist_ok=True)
    instance = secrets.token_hex(8)
    env = {**env, "BQ_INSTANCE_ID": instance, "BQ_API_PORT": api_port, "BQ_WEB_PORT": web_port}
    api_log, web_log = LOG_DIR / "api.log", LOG_DIR / "web.log"
    node = resolve_bin("node")
    with ExitStack() as stack:
        api_out = stack.enter_context(api_log.open("wb"))
        web_out = stack.enter_context(web_log.open("wb"))
        api_proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", api_port],
            cwd=ROOT,
            env=env,
            stdout=api_out,
            stderr=subprocess.STDOUT,
        )
        web_proc = subprocess.Popen(
            [
                node,
                "node_modules/vite/bin/vite.js",
                "--host",
                "127.0.0.1",
                "--port",
                web_port,
                "--strictPort",
            ],
            cwd=WEB_DIR,
            env=env,
            stdout=web_out,
            stderr=subprocess.STDOUT,
        )
        procs = {"API": (api_proc, api_log), "Web": (web_proc, web_log)}
        try:
            api_headers = wait_http(f"http://127.0.0.1:{api_port}/api/health", api_proc, 25)
            wait_http(f"http://127.0.0.1:{web_port}/", web_proc, 25)
            # The Vite proxy must reach the API we just started, not a stray one.
            proxied = wait_http(f"http://127.0.0.1:{web_port}/api/health", web_proc, 25)
            for where, headers in (("API", api_headers), ("Vite proxy", proxied)):
                seen = {k.lower(): v for k, v in headers.items()}.get("x-brewqueue-instance")
                if seen != instance:
                    raise RuntimeError(
                        f"{where} health check answered from another server "
                        f"(instance {seen!r}, expected {instance!r})"
                    )
            yield
            for name, (proc, _) in procs.items():
                if proc.poll() is not None:
                    raise RuntimeError(f"{name} server died during the run ({proc.returncode})")
        except BaseException:
            for name, (_, log) in procs.items():
                print(f"\n--- last lines of {log.relative_to(ROOT)} ({name}) ---\n{tail(log)}")
            raise
        finally:
            for proc, _ in procs.values():
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()


def main() -> int:
    env = os.environ.copy()
    env["BQ_ENV"] = "test"
    env["BQ_DB_PATH"] = str(DB_PATH)
    env["PYTHONUTF8"] = "1"
    # Playwright must use the servers started (and checked) below.
    env["BQ_E2E_SERVERS"] = "external"

    npm = resolve_bin("npm")
    npx = resolve_bin("npx")

    # Fail in seconds, not after the whole suite, if a stray server holds a port.
    require_free_ports(API_PORT, WEB_PORT)

    run_step(
        "1. Python Lint (ruff)",
        [sys.executable, "-m", "ruff", "check", "api", "tests", "tools", "scripts", "evals"],
        env=env,
    )
    run_step("2. Python Types (mypy)", [sys.executable, "-m", "mypy", "api"], env=env)
    run_step(
        "3. Backend & Structural Tests (pytest)",
        [sys.executable, "-m", "pytest", "-v"],
        env=env,
    )
    run_step(
        "4. Feature Map Drift Check",
        [sys.executable, "tools/checks/check_feature_maps.py"],
        env=env,
    )
    run_step("5. Frontend ESLint (BQ-007)", [npm, "run", "lint"], cwd=WEB_DIR, env=env)
    run_step(
        "6. Frontend Dependency Graph (depcruise)",
        [npm, "run", "check:deps"],
        cwd=WEB_DIR,
        env=env,
    )
    run_step(
        "7. Frontend TypeScript & Vite Build",
        [npm, "run", "build"],
        cwd=WEB_DIR,
        env=env,
    )
    run_step(
        "8. Seed Clean Database",
        [sys.executable, "-m", "api.seed", "--cafe", "two-shots", "--open-orders", "40"],
        env=env,
    )

    print(f"\nStarting API and Vite (logs in {LOG_DIR.name}/api.log, web.log)", flush=True)
    with running_stack(env):
        run_step(
            "9. Playwright Runtime Verification (--trace on)",
            [npx, "playwright", "test", "--trace", "on"],
            cwd=WEB_DIR,
            env=env,
        )

    print("\nALL VERIFICATION CHECKS PASSED.", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, TimeoutError) as exc:
        print(f"\nVERIFICATION FAILED: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(1) from None
