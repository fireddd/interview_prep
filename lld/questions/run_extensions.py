#!/usr/bin/env python3
"""Smoke-test every extension solution in this repo.

Runs `python3 problems/<slug>/extension_*.py` for all problems and reports any that fail to
execute cleanly. Same contract as `run_all.py`: a non-zero exit or a traceback is a failure,
and each file is expected to assert its own behaviour rather than merely print.

    python3 run_extensions.py            # run everything
    python3 run_extensions.py parking    # only slugs containing "parking"
    python3 run_extensions.py --missing  # list problems with no extensions yet
"""
from __future__ import annotations

import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent
PROBLEMS = ROOT / "problems"
TIMEOUT_SECONDS = 60


def extension_files(filter_text: str = "") -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    for d in sorted(PROBLEMS.iterdir()):
        if not d.is_dir() or (filter_text and filter_text not in d.name):
            continue
        out.extend(sorted(d.glob("extension_*.py")))
    return out


def missing() -> list[str]:
    return [
        d.name
        for d in sorted(PROBLEMS.iterdir())
        if d.is_dir() and not list(d.glob("extension_*.py"))
    ]


def main() -> int:
    args = [a for a in sys.argv[1:]]
    if "--missing" in args:
        gaps = missing()
        print("\n".join(gaps) if gaps else "every problem has at least one extension")
        print(f"\n{len(gaps)}/90 problems have no extensions")
        return 0

    filter_text = args[0] if args else ""
    files = extension_files(filter_text)
    if not files:
        print("no extension files found")
        return 1

    started = time.time()
    failures: list[tuple[str, str]] = []
    for f in files:
        rel = f.relative_to(ROOT)
        try:
            proc = subprocess.run(
                [sys.executable, f.name],
                cwd=f.parent,
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            failures.append((str(rel), f"timed out after {TIMEOUT_SECONDS}s"))
            print(f"TIMEOUT  {rel}")
            continue

        if proc.returncode == 0:
            print(f"ok       {rel}")
        else:
            tail = (proc.stderr or proc.stdout).strip().splitlines()
            failures.append((str(rel), tail[-1] if tail else f"exit {proc.returncode}"))
            print(f"FAIL     {rel}")

    elapsed = time.time() - started
    print(f"\n{len(files) - len(failures)}/{len(files)} passed in {elapsed:.1f}s")
    for name, why in failures:
        print(f"  {name}: {why}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
