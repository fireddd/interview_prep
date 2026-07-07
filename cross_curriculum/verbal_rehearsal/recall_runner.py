#!/usr/bin/env python3
"""
Recall Runner — spaced-repetition active recall for the lessons
================================================================

The `interview_questions.md` banks (see oral_quiz_runner.py) drill *interview*
retrieval. This tool drills the *lessons themselves*: the core concept and
mechanism each day taught, turned into retrieval cards and scheduled with a
Leitner spaced-repetition system so you review a card right before you'd
forget it — not on a fixed loop.

How it works
------------
  1. Each phase ships a `recall.md` deck of cards (prompt -> answer), grouped
     by lesson. Cover the answer, retrieve OUT LOUD, then reveal and grade.
  2. Every card lives in a Leitner box (1..5). Grading moves it:
       good  -> box + 1  (longer interval)
       hard  -> stays in the same box
       again -> back to box 1 (see it next session)
     Box intervals (days): 1->0, 2->1, 3->3, 4->7, 5->21. A card is "due" when
     today >= its next-review date. New cards start in box 1 (due now).
  3. State (box + next-due per card) persists in recall_state.json, so the
     schedule survives across sessions and weak cards resurface fast.

Usage
-----
    python recall_runner.py --list                 # decks + due counts
    python recall_runner.py --track lld             # review due cards in lld
    python recall_runner.py --track lld/phase1_solid -n 15
    python recall_runner.py --due                    # all due cards, any track
    python recall_runner.py --cram --track ai_systems  # ignore schedule, drill all
    python recall_runner.py --self-test              # non-interactive sanity check
    python recall_runner.py --stats                  # box distribution + due soon

Deck format (recall.md)
-----------------------
    # Recall — <phase title>
    ## Day 09 — Liskov Substitution Principle
    - Q: When is a class hierarchy "wrong" under LSP?
      A: When a subclass can't stand in for its parent without a caller,
         written against the parent, breaking. Substitutability is the test.
    - Q: How do input/output contracts vary in a valid subclass?
      A: Preconditions may weaken (accept more), postconditions may strengthen
         (promise more). Never the reverse.

Cards are `- Q:` ... `A:` blocks; answer lines continue while indented. The
`##` heading is the lesson label. Stdlib only. Read-only over decks; writes
only recall_state.json.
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
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
STATE_PATH = os.path.join(HERE, "recall_state.json")

# Leitner box -> interval in days until the card is due again.
BOX_INTERVALS = {1: 0, 2: 1, 3: 3, 4: 7, 5: 21}
MAX_BOX = 5


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
class Card:
    __slots__ = ("deck", "lesson", "question", "answer")

    def __init__(self, deck, lesson, question, answer):
        self.deck = deck
        self.lesson = lesson
        self.question = question
        self.answer = answer

    @property
    def id(self):
        # Stable across edits to the answer, keyed on deck path + question text.
        h = hashlib.sha1(f"{self.deck}::{self.question}".encode()).hexdigest()
        return h[:16]


def parse_deck(path):
    """Parse a recall.md file into a list of Card."""
    cards = []
    lesson = os.path.basename(os.path.dirname(path))
    q, a_lines = None, []

    def flush():
        nonlocal q, a_lines
        if q is not None and a_lines:
            cards.append(Card(path, lesson, q.strip(),
                              " ".join(x.strip() for x in a_lines).strip()))
        q, a_lines = None, []

    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            m_h = re.match(r"^##\s+(.*)", line)
            if m_h:
                flush()
                lesson = m_h.group(1).strip()
                continue
            m_q = re.match(r"^\s*-\s*Q:\s*(.*)", line)
            if m_q:
                flush()
                q = m_q.group(1)
                continue
            m_a = re.match(r"^\s*A:\s*(.*)", line)
            if m_a:
                a_lines = [m_a.group(1)]
                continue
            # continuation of an answer (indented, non-empty, not a new card)
            if q is not None and a_lines and line.strip() and line.startswith(" "):
                a_lines.append(line)
                continue
            if not line.strip():
                # blank line ends the current card's answer
                flush()
    flush()
    return cards


def discover_decks(track_filter=None):
    """Find all recall.md files, optionally filtered by a track/phase prefix."""
    decks = sorted(glob.glob(os.path.join(REPO, "**", "recall.md"), recursive=True))
    out = []
    for d in decks:
        rel = os.path.relpath(d, REPO)
        if track_filter and not rel.startswith(track_filter.rstrip("/")):
            continue
        out.append(d)
    return out


def load_cards(track_filter=None):
    cards = []
    for d in discover_decks(track_filter):
        cards.extend(parse_deck(d))
    return cards


# --------------------------------------------------------------------------- #
# State (Leitner scheduling)
# --------------------------------------------------------------------------- #
def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def save_state(state):
    with open(STATE_PATH, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)


def card_state(state, card):
    return state.get(card.id, {"box": 1, "due": date.today().isoformat(),
                               "seen": 0})


def is_due(st, today):
    return date.fromisoformat(st["due"]) <= today


def grade_card(state, card, grade, today):
    st = card_state(state, card)
    if grade == "again":
        st["box"] = 1
    elif grade == "hard":
        st["box"] = max(1, st["box"])          # stay
    elif grade == "good":
        st["box"] = min(MAX_BOX, st["box"] + 1)
    st["seen"] = st.get("seen", 0) + 1
    st["due"] = (today + timedelta(days=BOX_INTERVALS[st["box"]])).isoformat()
    state[card.id] = st
    return st


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #
def cmd_list(state):
    today = date.today()
    decks = discover_decks()
    if not decks:
        print("No recall.md decks found yet.")
        return
    print(f"{'DECK':<58}{'CARDS':>7}{'DUE':>6}")
    print("-" * 71)
    total = due_total = 0
    for d in decks:
        cards = parse_deck(d)
        due = sum(1 for c in cards if is_due(card_state(state, c), today))
        total += len(cards)
        due_total += due
        print(f"{os.path.relpath(d, REPO):<58}{len(cards):>7}{due:>6}")
    print("-" * 71)
    print(f"{'TOTAL':<58}{total:>7}{due_total:>6}")


def cmd_stats(state):
    today = date.today()
    cards = load_cards()
    boxes = {b: 0 for b in range(1, MAX_BOX + 1)}
    new = 0
    for c in cards:
        if c.id in state:
            boxes[state[c.id]["box"]] += 1
        else:
            new += 1
    print(f"Total cards: {len(cards)}   New (unseen): {new}")
    for b in range(1, MAX_BOX + 1):
        bar = "#" * boxes[b]
        print(f"  box {b} (every {BOX_INTERVALS[b]:>2}d): {boxes[b]:>4} {bar}")
    due = sum(1 for c in cards if is_due(card_state(state, c), today))
    print(f"Due now: {due}")


def _wrap(text, indent="     "):
    return textwrap.fill(text, width=76,
                         initial_indent=indent, subsequent_indent=indent)


def run_session(state, cards, cram=False, limit=None, seed=None,
                interactive=True):
    today = date.today()
    if cram:
        pool = list(cards)
    else:
        pool = [c for c in cards if is_due(card_state(state, c), today)]
    rng = random.Random(seed)
    rng.shuffle(pool)
    if limit:
        pool = pool[:limit]

    if not pool:
        print("Nothing due. You're caught up "
              "(use --cram to drill anyway, --stats to see the schedule).")
        return {"reviewed": 0}

    if not interactive:  # --self-test path: grade everything "good", no prompts
        for c in pool:
            grade_card(state, c, "good", today)
        return {"reviewed": len(pool)}

    print(f"\n{len(pool)} card(s) to review. Retrieve OUT LOUD, then reveal.\n"
          "Grade:  [g]ood (knew it)   [h]ard (shaky)   [a]gain (missed)   "
          "[s]kip   [q]uit\n")
    reviewed = 0
    for i, c in enumerate(pool, 1):
        st = card_state(state, c)
        print(f"[{i}/{len(pool)}]  {c.lesson}   (box {st['box']})")
        print(_wrap("Q: " + c.question))
        try:
            cmd = input("\n   ...retrieve, then Enter to reveal (q to quit): ")
        except (EOFError, KeyboardInterrupt):
            print("\nStopping.")
            break
        if cmd.strip().lower() == "q":
            break
        print(_wrap("A: " + c.answer))
        try:
            g = input("\n   grade [g/h/a/s/q]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nStopping.")
            break
        if g == "q":
            break
        if g == "s":
            print()
            continue
        grade = {"g": "good", "h": "hard", "a": "again"}.get(g, "hard")
        nst = grade_card(state, c, grade, today)
        reviewed += 1
        print(f"   -> box {nst['box']}, next due {nst['due']}\n")
    save_state(state)
    print(f"\nSession done: {reviewed} card(s) reviewed. State saved.")
    return {"reviewed": reviewed}


def cmd_self_test():
    """Non-interactive: verify discovery, parsing, and scheduling math."""
    decks = discover_decks()
    cards = load_cards()
    print(f"[self-test] decks found: {len(decks)}  cards parsed: {len(cards)}")
    if not cards:
        print("[self-test] WARNING: no cards parsed (no recall.md decks yet).")
        return 0
    # scheduling round-trip on an in-memory state
    state = {}
    c = cards[0]
    today = date.today()
    st = grade_card(state, c, "good", today)
    assert st["box"] == 2, st
    exp = (today + timedelta(days=BOX_INTERVALS[2])).isoformat()
    assert st["due"] == exp, (st["due"], exp)
    st = grade_card(state, c, "again", today)
    assert st["box"] == 1 and st["due"] == today.isoformat(), st
    # every card has a non-empty Q and A
    bad = [c.id for c in cards if not c.question or not c.answer]
    assert not bad, f"cards with empty Q/A: {bad[:5]}"
    print("[self-test] parsing + Leitner scheduling OK")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Spaced-repetition recall drill.")
    p.add_argument("--track", help="track or phase prefix, e.g. lld or lld/phase1_solid")
    p.add_argument("--list", action="store_true", help="list decks + due counts")
    p.add_argument("--stats", action="store_true", help="box distribution")
    p.add_argument("--due", action="store_true", help="review all due cards")
    p.add_argument("--cram", action="store_true", help="ignore schedule; drill all")
    p.add_argument("-n", type=int, default=None, help="max cards this session")
    p.add_argument("--seed", type=int, default=None, help="deterministic order")
    p.add_argument("--self-test", action="store_true", help="non-interactive check")
    args = p.parse_args(argv)

    if args.self_test:
        return cmd_self_test()

    state = load_state()
    if args.list:
        cmd_list(state)
        return 0
    if args.stats:
        cmd_stats(state)
        return 0

    cards = load_cards(args.track)
    if not cards:
        where = f" for '{args.track}'" if args.track else ""
        print(f"No recall cards found{where}. "
              f"(Add a recall.md deck, or check --list.)")
        return 1
    run_session(state, cards, cram=args.cram, limit=args.n, seed=args.seed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
