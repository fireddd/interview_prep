#!/usr/bin/env python3
"""
Oral Quiz Runner — speak the answer, on a clock
===============================================

Every track in this repo ships an `interview_questions.md` bank of
firm-attributed questions. Reading them silently builds recognition;
interviews demand *recall out loud under time pressure*, which is a different
skill. This tool turns those banks into a timed oral drill:

  1. Discovers every interview_questions.md across the repo (read-only walk).
  2. Samples N random questions from a chosen track/phase (deterministic
     with --seed).
  3. Shows one question at a time with a countdown running in the background.
     You answer OUT LOUD — full sentences, as if the interviewer is across
     the table — then press Enter and self-grade.
  4. Writes a JSON session log to session_logs/ with per-question timing and
     scores, so weak phases surface over time.

Grading scale (same as cross_curriculum/mock_interview.py):
    3 = crisp, correct, would satisfy a senior interviewer
    2 = mostly right, minor gaps or needed a nudge
    1 = partial, missed the core insight
    0 = wrong / blank / did not finish in time
    c = mark for Claude review (paste the log into a Claude session and ask
        it to re-ask the flagged questions and grade your spoken answers)

Usage
-----
    python oral_quiz_runner.py --list                    # all tracks + counts
    python oral_quiz_runner.py --track quant -n 10       # 10 random quant Qs
    python oral_quiz_runner.py --track os/phase8 -n 8 --budget 90
    python oral_quiz_runner.py --track networks --seed 42 -n 5
    python oral_quiz_runner.py --self-test               # non-interactive check

Stdlib only. Read-only over the rest of the repo; writes only session_logs/.
"""

import argparse
import json
import os
import random
import re
import sys
import threading
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
LOG_DIR = os.path.join(HERE, "session_logs")

QUESTIONS_FILENAME = "interview_questions.md"
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}

GRADE_HELP = "3/2/1/0 = self-grade, c = flag for Claude review, q = quit early"


# ===========================================================================
# Discovery + parsing
# ===========================================================================

def find_question_files(root=REPO_ROOT):
    """Walk the repo and return sorted paths of every interview_questions.md."""
    hits = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames
                             if d not in SKIP_DIRS and not d.startswith("."))
        if QUESTIONS_FILENAME in filenames:
            hits.append(os.path.join(dirpath, QUESTIONS_FILENAME))
    return sorted(hits)


def parse_question_file(path, root=REPO_ROOT):
    """
    Parse one interview_questions.md into question dicts.

    Repo convention: one `- ` bullet per question, usually
        - "Question text?" — Firm (Day N)
    grouped under optional `##` section headings. Indented lines directly
    below a bullet are wrapped continuations and get joined.
    """
    rel_dir = os.path.relpath(os.path.dirname(path), root).replace(os.sep, "/")
    track = rel_dir.split("/")[0]
    questions, section, current = [], "General", None

    def flush():
        nonlocal current
        if current is not None:
            text = re.sub(r"\s+", " ", current).strip()
            if len(text) > 8:  # guard against stray empty bullets
                questions.append({"track": track, "phase": rel_dir,
                                  "section": section, "question": text})
        current = None

    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            if line.startswith("#"):
                flush()
                if line.startswith("##"):
                    section = line.lstrip("#").strip() or "General"
                continue
            if line.startswith("- ") or line.startswith("* "):
                flush()
                current = line[2:].strip()
            elif current is not None and line.startswith("  ") and line.strip():
                current += " " + line.strip()          # wrapped continuation
            else:
                flush()
    flush()
    return questions


def load_all_questions(root=REPO_ROOT):
    """Return (questions, files). Questions from every bank in the repo."""
    files = find_question_files(root)
    questions = []
    for path in files:
        questions.extend(parse_question_file(path, root))
    return questions, files


def filter_questions(questions, track_filter):
    """Keep questions whose phase path contains the filter, matched at token
    boundaries so --track quant, --track quant/phase4 and --track phase8 all
    work, while quant/phase1 does NOT also match quant/phase10_*."""
    if not track_filter:
        return questions
    needle = track_filter.strip("/").lower()
    pat = re.compile(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])")
    return [q for q in questions if pat.search(q["phase"].lower())]


# ===========================================================================
# Countdown (runs while you speak; input() stays on the main thread)
# ===========================================================================

class Countdown:
    """Background thread that announces remaining time without blocking input."""

    def __init__(self, budget_s):
        self.budget_s = budget_s
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        start = time.monotonic()
        marks = sorted({m for m in (self.budget_s // 2, 30, 10)
                        if 0 < m < self.budget_s}, reverse=True)
        announced = set()
        while not self._stop.is_set():
            remaining = self.budget_s - (time.monotonic() - start)
            if remaining <= 0:
                sys.stdout.write("\n   [TIME] budget spent — wrap up and grade.\n")
                sys.stdout.flush()
                return
            for m in marks:
                if remaining <= m and m not in announced:
                    announced.add(m)
                    sys.stdout.write(f"\n   [{m}s left]\n")
                    sys.stdout.flush()
            self._stop.wait(0.25)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join(timeout=1.0)


# ===========================================================================
# Session
# ===========================================================================

def run_session(questions, n, budget_s, seed, track_filter):
    rng = random.Random(seed)
    picked = rng.sample(questions, min(n, len(questions)))
    print(f"Oral quiz: {len(picked)} questions, {budget_s}s each. "
          f"Answer OUT LOUD, then press Enter.")
    print(f"Grading: {GRADE_HELP}\n")

    entries = []
    for i, q in enumerate(picked, 1):
        print("=" * 72)
        print(f"Q{i}/{len(picked)}  [{q['phase']} / {q['section']}]")
        print(f"\n  {q['question']}\n")
        clock = Countdown(budget_s)
        started = time.monotonic()
        clock.start()
        try:
            input("(speak your answer, Enter when done) ")
        except EOFError:
            clock.stop()
            break
        clock.stop()
        elapsed = round(time.monotonic() - started, 1)

        grade = None
        while grade is None:
            try:
                raw = input(f"grade [{GRADE_HELP}]: ").strip().lower()
            except EOFError:
                raw = "q"
            if raw == "q":
                grade = "quit"
            elif raw == "c":
                grade = "claude_review"
            elif raw in ("0", "1", "2", "3"):
                grade = int(raw)
        if grade == "quit":
            break
        entries.append({**q, "seconds": elapsed, "budget_s": budget_s,
                        "grade": grade})
        print()

    return summarize_and_log(entries, seed, track_filter, budget_s)


def summarize_and_log(entries, seed, track_filter, budget_s, log_dir=LOG_DIR,
                      quiet=False):
    graded = [e for e in entries if isinstance(e["grade"], int)]
    flagged = [e for e in entries if e["grade"] == "claude_review"]
    total = sum(e["grade"] for e in graded)
    max_total = 3 * len(graded)
    pct = 100.0 * total / max_total if max_total else 0.0
    over_budget = [e for e in entries if e["seconds"] > e["budget_s"]]

    summary = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "seed": seed,
        "track_filter": track_filter,
        "budget_s": budget_s,
        "questions": entries,
        "summary": {
            "answered": len(entries),
            "self_graded": len(graded),
            "flagged_for_claude": len(flagged),
            "score": total,
            "max_score": max_total,
            "pct": round(pct, 1),
            "over_budget": len(over_budget),
        },
    }
    os.makedirs(log_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = os.path.join(log_dir, f"oral_quiz_{stamp}.json")
    with open(log_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2, ensure_ascii=False)

    if not quiet:
        print("=" * 72)
        if graded:
            print(f"Self-graded score: {total}/{max_total} = {pct:.0f}%  "
                  f"(target: >=80%, per mock_interview.py readiness gate)")
        if flagged:
            print(f"Flagged for Claude review: {len(flagged)} — open a Claude "
                  f"session, paste the log, ask it to re-quiz you on those.")
        if over_budget:
            print(f"Over time budget on {len(over_budget)} question(s) — "
                  f"tighten the spoken answer, lead with the headline.")
        print(f"Session log: {log_path}")
    return summary, log_path


# ===========================================================================
# CLI modes
# ===========================================================================

def list_tracks(questions, files):
    print(f"Discovered {len(files)} interview_questions.md files, "
          f"{len(questions)} questions total.\n")
    by_phase = {}
    for q in questions:
        by_phase[q["phase"]] = by_phase.get(q["phase"], 0) + 1
    current_track = None
    for phase in sorted(by_phase):
        track = phase.split("/")[0]
        if track != current_track:
            current_track = track
            track_total = sum(v for k, v in by_phase.items()
                              if k.split("/")[0] == track)
            print(f"{track}  ({track_total} questions)")
        print(f"    {phase:58s} {by_phase[phase]:3d}")
    print("\nUse --track <substring of a path above>, e.g. "
          "--track quant/phase4 or --track networks")


def self_test():
    """Non-interactive verification against the real repo. Exits nonzero on fail."""
    print("oral_quiz_runner self-test")
    print("-" * 40)
    questions, files = load_all_questions()
    print(f"question files found : {len(files)}")
    print(f"questions parsed     : {len(questions)}")
    assert len(files) >= 20, "expected >=20 interview_questions.md files"
    assert len(questions) >= 300, "expected >=300 questions across the repo"

    # Every parsed question is non-trivial text with track metadata.
    for q in questions:
        assert q["question"] and len(q["question"]) > 8
        assert "/" in q["phase"] or q["phase"] == q["track"]

    # Known banks parse to sensible sizes.
    for needle, floor in [("quant", 100), ("networks", 50), ("os/", 50)]:
        subset = filter_questions(questions, needle)
        assert len(subset) >= floor, f"{needle}: {len(subset)} < {floor}"
        print(f"filter {needle!r:24s}: {len(subset)} questions")

    # A known question survives parsing verbatim enough to find.
    quant = filter_questions(questions, "quant/phase1")
    assert any("80" in q["question"] and "8" in q["question"] for q in quant), \
        "Optiver 80-in-8 question not found in quant/phase1"

    # Boundary matching: phase1 must not swallow phase10/phase11/...
    assert all(q["phase"].startswith("quant/phase1_") for q in quant), \
        sorted({q["phase"] for q in quant})
    assert filter_questions(questions, "quant/phase10"), \
        "phase10 no longer reachable by its own filter"

    # Deterministic sampling with a seed.
    s1 = random.Random(7).sample(questions, 10)
    s2 = random.Random(7).sample(questions, 10)
    assert s1 == s2, "sampling not deterministic under a fixed seed"

    # Log writing round-trips (to a temp dir, not session_logs/).
    import tempfile
    entries = [{**questions[0], "seconds": 42.0, "budget_s": 120, "grade": 3},
               {**questions[1], "seconds": 130.0, "budget_s": 120,
                "grade": "claude_review"}]
    with tempfile.TemporaryDirectory() as tmp:
        summary, log_path = summarize_and_log(entries, seed=7,
                                              track_filter=None, budget_s=120,
                                              log_dir=tmp, quiet=True)
        with open(log_path, encoding="utf-8") as fh:
            loaded = json.load(fh)
        assert loaded["summary"]["self_graded"] == 1
        assert loaded["summary"]["flagged_for_claude"] == 1
        assert loaded["summary"]["over_budget"] == 1
        assert loaded["summary"]["score"] == 3 and loaded["summary"]["pct"] == 100.0
    print("log round-trip       : ok")
    print("-" * 40)
    print("SELF-TEST PASSED")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Timed oral quiz over the repo's "
                                             "interview_questions.md banks.")
    ap.add_argument("--list", action="store_true",
                    help="list discovered tracks/phases and question counts")
    ap.add_argument("--track", default=None,
                    help="substring filter on phase path (e.g. quant/phase4)")
    ap.add_argument("-n", type=int, default=10, help="questions per session")
    ap.add_argument("--budget", type=int, default=120,
                    help="seconds per question (default 120)")
    ap.add_argument("--seed", type=int, default=None,
                    help="deterministic sampling seed")
    ap.add_argument("--self-test", action="store_true",
                    help="non-interactive verification run")
    args = ap.parse_args(argv)

    if args.self_test:
        self_test()
        return

    questions, files = load_all_questions()
    if args.list:
        list_tracks(questions, files)
        return

    pool = filter_questions(questions, args.track)
    if not pool:
        print(f"No questions match --track {args.track!r}. "
              f"Run with --list to see available tracks.")
        sys.exit(1)
    run_session(pool, args.n, args.budget, args.seed, args.track)


if __name__ == "__main__":
    main()
