#!/usr/bin/env python3
"""
Pop Quiz Runner — the pre-interview mastery gate
================================================

`recall_runner.py` drills a spaced-repetition SUBSET of each lesson over time.
This tool is different: each `pop_quiz.md` holds a tight per-TECHNOLOGY quiz —
the ~90% high-signal core an interviewer actually asks, not every edge case. The
contract is simple: if you can answer every item in a technology's quiz, you've
learned it and can SKIP the lesson. So this runner drills one technology at a
time and marks it MASTERED only when you got everything right — the thing you
glance at before an interview.

Usage
-----
    python pop_quiz_runner.py --list                    # techs + item counts + status
    python pop_quiz_runner.py --status                  # just the mastery scoreboard
    python pop_quiz_runner.py --track system_design/phase2_scaling   # drill every tech in a phase
    python pop_quiz_runner.py --tech caching            # drill one tech (substring match)
    python pop_quiz_runner.py --tech "consistent hashing" --shuffle
    python pop_quiz_runner.py --self-test               # non-interactive parse/sanity check

Grading each item: [y] knew it · [n] missed/vague · [s] skip · [q] quit.
A technology is MASTERED only if you answered every item and missed none.
State (per-tech mastery + last-missed) persists in pop_quiz_state.json, so the
scoreboard tells you what's interview-ready and what still needs a look.

Quiz format (pop_quiz.md)
-------------------------
Questions live at the top (so you can read them without seeing answers); all
answers live under a `# ANSWERS` banner at the bottom, keyed by technology name
+ number:

    ## <Technology> — `day_NN_file.py`
    1. <question>
    2. <question>

    # ANSWERS
    ## <Technology>
    1. <answer>
    2. <answer>

`##` = a technology (a quiz unit); numbered items pair Q↔A by number. Stdlib
only. Read-only over the quiz files; writes only pop_quiz_state.json.
"""

import argparse
import glob
import hashlib
import json
import os
import random
import re
import sys
import textwrap
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
STATE_PATH = os.path.join(HERE, "pop_quiz_state.json")


class Item:
    __slots__ = ("question", "answer", "subgroup")

    def __init__(self, question, answer, subgroup):
        self.question = question
        self.answer = answer
        self.subgroup = subgroup


class Technology:
    __slots__ = ("name", "lesson", "track", "path", "items")

    def __init__(self, name, lesson, track, path):
        self.name = name
        self.lesson = lesson        # e.g. day_07_caching.py
        self.track = track          # e.g. system_design/phase2_scaling
        self.path = path
        self.items = []

    @property
    def key(self):
        h = hashlib.sha1(f"{self.track}::{self.name}".encode()).hexdigest()[:12]
        return h


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def _track_of(path):
    rel = os.path.relpath(path, REPO)
    # ".../<track>/pop_quiz.md" -> "<track>" (the two dirs above the file join,
    # e.g. system_design/phase2_scaling)
    parts = rel.split(os.sep)
    return os.sep.join(parts[:-1])


def _norm(name):
    return re.sub(r"\s+", " ", name).strip().lower()


def _numbered_sections(lines):
    """Parse `## Tech — file` blocks of `N. text` items (answers or questions).

    Returns a list of (name, lesson, {num: text}) in file order. Continuation
    lines (indented, non-empty) append to the current numbered item.
    """
    out, name, lesson, items = [], None, "", {}
    num, buf = None, []

    def flush_item():
        nonlocal num, buf
        if num is not None and buf:
            items[num] = " ".join(x.strip() for x in buf).strip()
        num, buf = None, []

    def flush_sec():
        nonlocal name, lesson, items
        flush_item()
        if name is not None and items:
            out.append((name, lesson, items))
        name, lesson, items = None, "", {}

    for line in lines:
        m_tech = re.match(r"^##\s+(.*)", line)
        if m_tech and not line.startswith("###"):
            flush_sec()
            title = m_tech.group(1).strip()
            name, lesson = title, ""
            for sep in (" — ", " -- ", " - "):
                if sep in title:
                    name, rest = title.split(sep, 1)
                    lesson = rest.strip().strip("`")
                    break
            name = name.strip()
            continue
        m_num = re.match(r"^\s*(\d+)\.\s+(.*)", line)
        if m_num and name is not None:
            flush_item()
            num, buf = int(m_num.group(1)), [m_num.group(2)]
            continue
        if num is not None and line.strip() and line.startswith(" "):
            buf.append(line)
            continue
        if not line.strip():
            flush_item()
    flush_sec()
    return out


def parse_quiz_file(path):
    """Parse a pop_quiz.md (questions at top, answers under `# ANSWERS`) into
    Technology objects, pairing each question with its answer by number."""
    track = _track_of(path)
    lines = open(path, encoding="utf-8").read().splitlines()
    ans_idx = next((i for i, l in enumerate(lines)
                    if re.match(r"^#\s+ANSWERS\b", l.strip(), re.I)), len(lines))
    q_secs = _numbered_sections(lines[:ans_idx])
    a_by_name = {_norm(n): items for n, _l, items in _numbered_sections(lines[ans_idx:])}

    techs = []
    for name, lesson, qitems in q_secs:
        tech = Technology(name, lesson, track, path)
        answers = a_by_name.get(_norm(name), {})
        for n in sorted(qitems):
            tech.items.append(Item(qitems[n], answers.get(n, ""), ""))
        if tech.items:
            techs.append(tech)
    return techs


def discover(track_filter=None):
    techs = []
    for path in sorted(glob.glob(os.path.join(REPO, "**", "pop_quiz.md"),
                                 recursive=True)):
        for t in parse_quiz_file(path):
            if track_filter and not t.track.startswith(track_filter.rstrip("/")):
                continue
            techs.append(t)
    return techs


# --------------------------------------------------------------------------- #
# State
# --------------------------------------------------------------------------- #
def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def save_state(state):
    with open(STATE_PATH, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)


def status_of(state, tech):
    st = state.get(tech.key)
    if not st:
        return "— never taken"
    if st.get("mastered"):
        return f"✅ MASTERED ({st.get('last_reviewed', '?')})"
    n = len(st.get("missed", []))
    return f"❌ {n} to review ({st.get('last_reviewed', '?')})"


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def cmd_list(state, track_filter=None, status_only=False):
    techs = discover(track_filter)
    if not techs:
        print("No pop_quiz.md decks found"
              + (f" under '{track_filter}'." if track_filter else "."))
        return
    if not status_only:
        print(f"{'TECHNOLOGY':<42}{'ITEMS':>6}   STATUS")
        print("-" * 78)
    by_track = {}
    for t in techs:
        by_track.setdefault(t.track, []).append(t)
    ready = total = 0
    for track in sorted(by_track):
        print(f"\n{track}")
        for t in by_track[track]:
            total += 1
            st = state.get(t.key, {})
            if st.get("mastered"):
                ready += 1
            print(f"  {t.name:<40}{len(t.items):>6}   {status_of(state, t)}")
    print("-" * 78)
    print(f"Interview-ready: {ready}/{total} technologies mastered.")


def _wrap(text, indent="     "):
    return textwrap.fill(text, width=76, initial_indent=indent,
                         subsequent_indent=indent)


def drill(state, tech, shuffle=False):
    items = list(tech.items)
    if shuffle:
        rng = random.Random(len(items))   # deterministic order; no wall-clock
        rng.shuffle(items)
    print(f"\n{'='*72}\nPOP QUIZ: {tech.name}"
          f"  ({len(items)} items · lesson: {tech.lesson or '?'})\n"
          f"Answer OUT LOUD, then Enter to reveal. Grade honestly — this is the\n"
          f"gate that says whether you can skip the lesson.\n{'='*72}")
    missed, last_sub = [], None
    for i, it in enumerate(items, 1):
        if it.subgroup and it.subgroup != last_sub:
            print(f"\n-- {it.subgroup} --")
            last_sub = it.subgroup
        print(f"\n[{i}/{len(items)}]")
        print(_wrap("Q: " + it.question))
        try:
            if input("   ...Enter to reveal (q to quit): ").strip().lower() == "q":
                print("Stopping early — technology not marked (incomplete).")
                return
        except (EOFError, KeyboardInterrupt):
            print("\nStopping.")
            return
        print(_wrap("A: " + it.answer))
        try:
            g = input("   knew it? [y/n/s/q]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nStopping.")
            return
        if g == "q":
            print("Stopping early — technology not marked (incomplete).")
            return
        if g in ("n", ""):
            missed.append(it.question)
        elif g == "s":
            missed.append(it.question)   # a skip counts as not-yet-known

    mastered = not missed
    state[tech.key] = {"track": tech.track, "name": tech.name,
                       "lesson": tech.lesson, "n": len(items),
                       "mastered": mastered,
                       "missed": missed,
                       "last_reviewed": date.today().isoformat()}
    save_state(state)
    print(f"\n{'='*72}")
    if mastered:
        print(f"✅ MASTERED: {tech.name}. You can skip the lesson.")
    else:
        print(f"❌ {len(missed)}/{len(items)} to review in {tech.name}. Re-read:")
        for qn in missed:
            print(_wrap("• " + qn, indent="   "))
    print("=" * 72)


def cmd_self_test():
    techs = discover()
    print(f"[self-test] pop_quiz.md files parsed -> {len(techs)} technologies, "
          f"{sum(len(t.items) for t in techs)} items")
    if not techs:
        print("[self-test] WARNING: no pop_quiz.md decks yet.")
        return 0
    bad = [(t.name, it.question[:40]) for t in techs for it in t.items
           if not it.question or not it.answer]
    assert not bad, f"items with empty Q/A: {bad[:5]}"
    # keys are unique per (track, tech)
    keys = [t.key for t in techs]
    assert len(keys) == len(set(keys)), "duplicate technology keys"
    print("[self-test] parsing OK; every item has a Q and an A.")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Pre-interview pop-quiz mastery gate.")
    p.add_argument("--track", help="track/phase prefix, e.g. system_design/phase2_scaling")
    p.add_argument("--tech", help="drill one technology (case-insensitive substring)")
    p.add_argument("--list", action="store_true", help="list technologies + status")
    p.add_argument("--status", action="store_true", help="mastery scoreboard only")
    p.add_argument("--shuffle", action="store_true", help="randomize item order")
    p.add_argument("--self-test", action="store_true", help="non-interactive check")
    args = p.parse_args(argv)

    if args.self_test:
        return cmd_self_test()

    state = load_state()
    if args.list or args.status:
        cmd_list(state, args.track, status_only=args.status)
        return 0

    techs = discover(args.track)
    if args.tech:
        needle = args.tech.lower()
        techs = [t for t in techs if needle in t.name.lower()]
    if not techs:
        print("No matching technologies. Try --list.")
        return 1
    for t in techs:
        drill(state, t, shuffle=args.shuffle)
    return 0


if __name__ == "__main__":
    sys.exit(main())
