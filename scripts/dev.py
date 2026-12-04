"""`make dev`: start the API (:8000), the dashboard dev server (:5173) and the demo shop (:8765) together.

Cross-platform process supervisor: prefixes each process's output, stops everything on Ctrl+C or when one exits.
Set DEV_NO_DEMO=1 to skip the demo shop.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COLORS = {"api": "\033[36m", "web": "\033[35m", "demo": "\033[33m"}
RESET = "\033[0m"


def which(cmd: str) -> str:
    path = shutil.which(cmd)
    if not path:
        sys.exit(f"`{cmd}` not found on PATH. Install it first (see README → Quick start).")
    return path


def pump(name: str, proc: subprocess.Popen[bytes]) -> None:
    assert proc.stdout
    for raw in iter(proc.stdout.readline, b""):
        line = raw.decode("utf-8", errors="replace").rstrip()
        sys.stdout.write(f"{COLORS.get(name, '')}[{name}]{RESET} {line}\n")
        sys.stdout.flush()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    uv, npm = which("uv"), which("npm")
    frontend = ROOT / "frontend"
    if not (frontend / "node_modules").exists():
        print("[dev] installing frontend dependencies (npm install)…")
        subprocess.run([npm, "install"], cwd=frontend, check=True)
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "FORCE_COLOR": "1"}
    procs: dict[str, list[str] | tuple[list[str], Path]] = {
        "api": ([uv, "run", "qa", "serve", "--no-frontend", "--port", "8000"], ROOT / "backend"),
        "web": ([npm, "run", "dev", "--", "--port", "5173", "--strictPort"], frontend),
    }
    if not os.environ.get("DEV_NO_DEMO"):
        procs["demo"] = (
            [
                uv,
                "run",
                "--project",
                "backend",
                "python",
                "demo-apps/buggy-shop-web/server.py",
                "--port",
                "8765",
            ],
            ROOT,
        )
    running: dict[str, subprocess.Popen[bytes]] = {}
    kwargs: dict[str, object] = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    for name, spec in procs.items():
        cmd, cwd = spec  # type: ignore[misc]
        p = subprocess.Popen(
            cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kwargs
        )  # type: ignore[call-overload]
        running[name] = p
        threading.Thread(target=pump, args=(name, p), daemon=True).start()
    print(
        "\n  Dashboard: http://127.0.0.1:5173   API: http://127.0.0.1:8000/docs   Demo shop: http://127.0.0.1:8765\n"
    )
    code = 0
    try:
        while True:
            for name, p in running.items():
                rc = p.poll()
                if rc is not None:
                    print(f"[dev] {name} exited with code {rc}; stopping the others.")
                    code = rc or 0
                    raise KeyboardInterrupt
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in running.values():
            if p.poll() is None:
                try:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
                    else:
                        p.send_signal(signal.SIGINT)
                except OSError:
                    pass
        for p in running.values():
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
