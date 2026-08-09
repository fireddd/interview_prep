#!/usr/bin/env python3
"""Smoke-test every reference solution in this repo.

Runs `python3 problems/<slug>/solution.py` for all 90 problems and reports any
that fail to execute cleanly. Intended as a cheap regression check after edits.

    python3 run_all.py            # run everything
    python3 run_all.py cache      # run only slugs containing "cache"
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent
TIMEOUT_SECONDS = 30


def load_slugs() -> list[tuple[str, str]]:
    catalog = json.loads((ROOT / "catalog.json").read_text())
    return [
        (slug, title)
        for problems in catalog["archetypes"].values()
        for slug, title in problems
    ]


def main() -> int:
    needle = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    entries = [(s, t) for s, t in load_slugs() if needle in s.lower()]
    if not entries:
        print(f"no problems matched {needle!r}")
        return 1

    failures: list[tuple[str, str]] = []
    missing: list[str] = []
    started = time.time()

    for slug, title in entries:
        script = ROOT / "problems" / slug / "solution.py"
        if not script.exists():
            missing.append(slug)
            print(f"MISSING  {slug}")
            continue
        try:
            proc = subprocess.run(
                [sys.executable, str(script)],
                capture_output=True,
                text=True,
                timeout=TIMEOUT_SECONDS,
                cwd=script.parent,
            )
        except subprocess.TimeoutExpired:
            failures.append((slug, f"timed out after {TIMEOUT_SECONDS}s"))
            print(f"TIMEOUT  {slug}")
            continue

        if proc.returncode == 0:
            print(f"ok       {slug}  ({title})")
        else:
            tail = (proc.stderr or proc.stdout).strip().splitlines()
            failures.append((slug, tail[-1] if tail else f"exit {proc.returncode}"))
            print(f"FAIL     {slug}  -> {failures[-1][1]}")

    elapsed = time.time() - started
    passed = len(entries) - len(failures) - len(missing)
    print(f"\n{passed}/{len(entries)} passed in {elapsed:.1f}s")
    if missing:
        print(f"{len(missing)} missing: {', '.join(missing)}")
    if failures:
        print(f"{len(failures)} failed:")
        for slug, reason in failures:
            print(f"  {slug}: {reason}")
    return 1 if (failures or missing) else 0


if __name__ == "__main__":
    raise SystemExit(main())
