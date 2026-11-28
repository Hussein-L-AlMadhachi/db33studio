#!/usr/bin/env python3
"""Build the Svelte UI and stage the compiled output into the Python package.

Usage:
    python scripts/build_ui.py                # works from any cwd
    python scripts/build_ui.py --skip-install # reuse existing web/node_modules

What it does:
    1. Installs web dependencies (`npm ci`, or `npm install` without a lockfile)
       only when web/node_modules is missing.
    2. Runs `npm run build` in web/ (vite build -> web/dist).
    3. Copies web/dist to src/db33studio/webui.

src/db33studio/webui is gitignored build output, but it IS included in the
wheel, which is how the published package serves the UI.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DIST = WEB / "dist"
TARGET = ROOT / "src" / "db33studio" / "webui"


def ensure_npm() -> str:
    npm = shutil.which("npm")
    if npm is None:
        print(
            "error: npm not found on PATH; install Node.js 20.19+ (includes npm) to build the UI.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return npm


def install_deps(npm: str) -> None:
    if (WEB / "node_modules").is_dir():
        return
    command = [npm, "ci"] if (WEB / "package-lock.json").is_file() else [npm, "install"]
    print(f"==> web/node_modules missing, running {' '.join(command[1:])}", flush=True)
    try:
        subprocess.run(command, cwd=WEB, check=True)
    except subprocess.CalledProcessError:
        print("error: npm install failed", file=sys.stderr)
        raise SystemExit(1) from None


def build(npm: str) -> None:
    print("==> npm run build", flush=True)
    try:
        subprocess.run([npm, "run", "build"], cwd=WEB, check=True)
    except subprocess.CalledProcessError:
        print("UI build failed", file=sys.stderr)
        raise SystemExit(1) from None
    if not (DIST / "index.html").is_file():
        print(f"error: UI build failed, {DIST / 'index.html'} was not produced", file=sys.stderr)
        raise SystemExit(1)


def human_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KiB", "MiB"):
        if size < 1024:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GiB"


def stage() -> tuple[int, int]:
    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(DIST, TARGET)
    files = [path for path in TARGET.rglob("*") if path.is_file()]
    return len(files), sum(path.stat().st_size for path in files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Svelte UI into src/db33studio/webui.")
    parser.add_argument("--skip-install", action="store_true", help="skip the npm install step")
    args = parser.parse_args(argv)

    started = time.monotonic()
    npm = ensure_npm()
    if not args.skip_install:
        install_deps(npm)
    build(npm)
    file_count, total = stage()
    print(f"Staged {file_count} files ({human_size(total)}) into {TARGET}")
    print(f"Done in {time.monotonic() - started:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
