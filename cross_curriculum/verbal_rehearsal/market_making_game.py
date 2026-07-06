#!/usr/bin/env python3
"""
Market-Making Game — a runnable dealer for the out-loud quoting drill
=====================================================================

Optiver, IMC, SIG and Jane Street literally play this at the table: "make me
a market on X", then they trade against your quote, tell you things, force
inventory on you, and watch whether you re-center fair value, size your width
to your uncertainty, and skew to manage inventory. The protocol for running
it fully verbally (with Claude or a partner as dealer) is in
market_making_game.md — this file is the self-contained dealer so you can
drill alone, out loud, with honest scorekeeping.

How a session works
-------------------
A hidden quantity is drawn (dice sum, hidden uniform integer, or a fixed
real-world fact). Each round you SAY your market out loud ("42 bid at 46,
5 up") and then type `bid ask`. The dealer then either:
  - trades INFORMED (probability --toxicity): lifts your offer if it's below
    true value, hits your bid if it's above — the adverse-selection tax; or
  - trades NOISE: random side, if your quote is plausible; or
  - passes (your market straddles his view and he has no edge).
Twists: mid-game CLUES shrink the plausible range (tighten your quotes!),
and one round starts with FORCED INVENTORY you must work off (skew!).

At the end, positions are marked to true value and the session is graded on
P&L, pick-off rate, width discipline, and inventory management.

Usage
-----
    python market_making_game.py                 # one 10-round session
    python market_making_game.py --rounds 12 --toxicity 0.7
    python market_making_game.py --seed 7        # reproducible scenario
    python market_making_game.py --self-test     # non-interactive check

Stdlib only. Session logs land in session_logs/.
"""

import argparse
import json
import os
import random
import statistics
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "session_logs")

INVENTORY_LIMIT = 5          # |position| above this is an automatic risk flag
DEFAULT_ROUNDS = 10
DEFAULT_TOXICITY = 0.6       # P(informed trader) per round

# Fixed-fact quantities (stable values, the classic table-game prompts)
FACTS = [
    ("the number of countries in Africa", 54, (30, 80)),
    ("the number of keys on a standard piano", 88, (50, 120)),
    ("the number of bones in an adult human body", 206, (150, 300)),
    ("the number of elements in the periodic table", 118, (80, 160)),
    ("the number of US states that border an ocean", 23, (10, 40)),
    ("the number of time zones in Russia", 11, (5, 20)),
    ("the number of players on the field in a rugby union team", 15, (8, 25)),
    ("the number of squares on a chessboard plus faces of a cube", 70, (40, 110)),
]


# ===========================================================================
# Scenario
# ===========================================================================

def draw_scenario(rng):
    """Return dict {kind, description, true, lo, hi} — lo/hi = plausible range."""
    kind = rng.choice(["dice", "uniform", "fact"])
    if kind == "dice":
        k = rng.randint(4, 10)
        true = sum(rng.randint(1, 6) for _ in range(k))
        return {"kind": kind,
                "description": f"the sum of {k} fair six-sided dice "
                               f"(already rolled, hidden)",
                "true": true, "lo": k, "hi": 6 * k}
    if kind == "uniform":
        lo = rng.choice([0, 10, 20, 50])
        hi = lo + rng.choice([40, 60, 100])
        true = rng.randint(lo, hi)
        return {"kind": kind,
                "description": f"a hidden integer drawn uniformly from "
                               f"[{lo}, {hi}]",
                "true": true, "lo": lo, "hi": hi}
    desc, true, (lo, hi) = rng.choice(FACTS)
    return {"kind": "fact", "description": desc, "true": true,
            "lo": lo, "hi": hi}


def make_clue(scn, rng, current_lo, current_hi):
    """Halve the plausible interval around the true value, never lying."""
    true = scn["true"]
    span = current_hi - current_lo
    if span <= 4:
        return None, current_lo, current_hi
    mid = (current_lo + current_hi) / 2.0
    if true > mid:
        new_lo, new_hi = int(mid), current_hi
        clue = f"CLUE: the value is ABOVE {mid:g}"
    else:
        new_lo, new_hi = current_lo, int(mid) if int(mid) >= true else current_hi
        new_hi = max(new_hi, true)
        clue = f"CLUE: the value is AT OR BELOW {mid:g}"
    return clue, new_lo, new_hi


# ===========================================================================
# One session
# ===========================================================================

def run_session(rounds=DEFAULT_ROUNDS, toxicity=DEFAULT_TOXICITY, seed=None,
                quote_source=None, log_dir=LOG_DIR, quiet=False):
    """
    quote_source: None -> interactive stdin; else callable
        (round_no, lo, hi, inventory, clues) -> (bid, ask) | None
    Returns the session report dict.
    """
    rng = random.Random(seed)
    scn = draw_scenario(rng)
    lo, hi = scn["lo"], scn["hi"]
    cash, inventory = 0.0, 0
    clues = []
    rows = []

    # One adverse round with forced inventory, somewhere in the middle.
    forced_round = rng.randint(3, max(3, rounds - 2))
    clue_rounds = {max(2, rounds // 3), max(3, 2 * rounds // 3)}

    def say(msg):
        if not quiet:
            print(msg)

    say("=" * 72)
    say(f"MAKE ME A MARKET on {scn['description']}.")
    say(f"Plausible range: [{lo}, {hi}].  {rounds} rounds, "
        f"toxicity {toxicity:.0%}, inventory risk limit ±{INVENTORY_LIMIT}.")
    say("Each round: SAY your market out loud, then type `bid ask` "
        "(e.g. `42 46`). `q` to quit early.\n")

    for r in range(1, rounds + 1):
        if r in clue_rounds:
            clue, lo, hi = make_clue(scn, rng, lo, hi)
            if clue:
                clues.append({"round": r, "clue": clue})
                say(f"-- {clue} (plausible range now [{lo}, {hi}]) --")
        if r == forced_round:
            dump = rng.choice([-3, 3])
            inventory += dump
            side = "LONG" if dump > 0 else "SHORT"
            say(f"-- INVENTORY SHOCK: a client just left you {side} "
                f"{abs(dump)} lots at mid. Work it off with your quotes. --")

        # --- get the quote -------------------------------------------------
        if quote_source is not None:
            quoted = quote_source(r, lo, hi, inventory, list(clues))
            if quoted is None:
                break
            bid, ask = quoted
        else:
            try:
                raw = input(f"Round {r:2d} (pos {inventory:+d}) your market: ").strip()
            except EOFError:
                break
            if raw.lower() == "q":
                break
            try:
                bid_s, ask_s = raw.split()
                bid, ask = float(bid_s), float(ask_s)
            except ValueError:
                say("   format: `bid ask` — round skipped, dealer is not amused.")
                rows.append({"round": r, "bid": None, "ask": None,
                             "trade": "invalid_quote", "cash": cash,
                             "inventory": inventory})
                continue
        if not bid < ask:
            say("   bid must be strictly below ask — round skipped.")
            rows.append({"round": r, "bid": bid, "ask": ask,
                         "trade": "crossed_quote", "cash": cash,
                         "inventory": inventory})
            continue

        # --- dealer trades --------------------------------------------------
        true = scn["true"]
        informed = rng.random() < toxicity
        trade = "pass"
        if informed:
            if ask < true:
                inventory -= 1
                cash += ask
                trade = "informed_lift"          # you sold below value
                say(f"   dealer LIFTS your offer at {ask:g}.")
            elif bid > true:
                inventory += 1
                cash -= bid
                trade = "informed_hit"           # you bought above value
                say(f"   dealer HITS your bid at {bid:g}.")
            else:
                say("   dealer passes.")
        else:
            # noise trader: random side, only if the quote is plausible
            if bid >= hi or ask <= lo:
                say("   dealer passes (your market looks off).")
            elif rng.random() < 0.5:
                inventory -= 1
                cash += ask
                trade = "noise_lift"
                say(f"   dealer lifts your offer at {ask:g}.")
            else:
                inventory += 1
                cash -= bid
                trade = "noise_hit"
                say(f"   dealer hits your bid at {bid:g}.")
        rows.append({"round": r, "bid": bid, "ask": ask, "trade": trade,
                     "cash": round(cash, 2), "inventory": inventory})

    report = grade_session(scn, rows, clues, toxicity)
    log_path = write_log(scn, rows, clues, report, seed, toxicity, log_dir)
    if not quiet:
        print_report(scn, report, log_path)
    return report


# ===========================================================================
# Grading
# ===========================================================================

def grade_session(scn, rows, clues, toxicity):
    true = scn["true"]
    quoted = [r for r in rows if r["bid"] is not None and
              r["trade"] not in ("crossed_quote",)]
    cash = quoted[-1]["cash"] if quoted else 0.0
    inventory = quoted[-1]["inventory"] if quoted else 0
    pnl = cash + inventory * true

    trades = [r for r in rows if r["trade"].endswith(("_lift", "_hit"))]
    pickoffs = [r for r in rows if r["trade"].startswith("informed")]
    widths = [r["ask"] - r["bid"] for r in quoted]
    # width discipline: did the market tighten after clues arrived?
    pre = [r["ask"] - r["bid"] for r in quoted
           if not clues or r["round"] < clues[0]["round"]]
    post = [r["ask"] - r["bid"] for r in quoted
            if clues and r["round"] >= clues[-1]["round"]]
    tightened = bool(pre and post and
                     statistics.fmean(post) < statistics.fmean(pre))
    breaches = sum(1 for r in rows if abs(r["inventory"]) > INVENTORY_LIMIT)
    # per-trade edge: sale above true is +, buy below true is +
    edges = []
    for r in trades:
        if r["trade"].endswith("_lift"):
            edges.append(r["ask"] - true)
        else:
            edges.append(true - r["bid"])

    marks = 0
    marks += 2 if pnl > 0 else (1 if pnl == 0 else 0)
    marks += 1 if trades and len(pickoffs) / len(trades) <= toxicity else 0
    marks += 1 if tightened or not clues else 0
    marks += 1 if breaches == 0 else 0
    grade = {5: "A", 4: "B", 3: "C", 2: "D"}.get(marks, "F")

    return {
        "true_value": true,
        "rounds_quoted": len(quoted),
        "trades": len(trades),
        "pickoffs": len(pickoffs),
        "final_cash": round(cash, 2),
        "final_inventory": inventory,
        "pnl_marked_to_true": round(pnl, 2),
        "avg_width": round(statistics.fmean(widths), 2) if widths else None,
        "avg_edge_per_trade": round(statistics.fmean(edges), 2) if edges else None,
        "tightened_after_clues": tightened,
        "inventory_breaches": breaches,
        "marks": marks,
        "grade": grade,
    }


def print_report(scn, rep, log_path):
    print("\n" + "=" * 72)
    print(f"TRUE VALUE: {rep['true_value']}  ({scn['description']})")
    print(f"P&L (cash {rep['final_cash']:+g}, inventory "
          f"{rep['final_inventory']:+d} marked to true): "
          f"{rep['pnl_marked_to_true']:+g}")
    print(f"Trades: {rep['trades']}  |  picked off (informed): "
          f"{rep['pickoffs']}  |  avg edge/trade: {rep['avg_edge_per_trade']}")
    print(f"Avg width: {rep['avg_width']}  |  tightened after clues: "
          f"{rep['tightened_after_clues']}  |  inventory breaches: "
          f"{rep['inventory_breaches']}")
    print(f"GRADE: {rep['grade']}  ({rep['marks']}/5 marks — see "
          f"market_making_game.md for the rubric)")
    print(f"Session log: {log_path}")
    print("\nDebrief OUT LOUD (60s): where was fair value, when should you "
          "have re-centered, did you skew when long/short?")


def write_log(scn, rows, clues, report, seed, toxicity, log_dir=LOG_DIR):
    os.makedirs(log_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(log_dir, f"market_making_{stamp}.json")
    payload = {"timestamp": datetime.now().isoformat(timespec="seconds"),
               "seed": seed, "toxicity": toxicity,
               "scenario": scn, "clues": clues, "rounds": rows,
               "report": report}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    return path


# ===========================================================================
# Self-test — scripted bot player, temp logs, accounting identities
# ===========================================================================

def self_test():
    import tempfile
    print("market_making_game self-test")
    print("-" * 40)

    # 1. Scenario draws are deterministic and internally consistent.
    for seed in range(30):
        rng = random.Random(seed)
        scn = draw_scenario(rng)
        assert scn["lo"] <= scn["true"] <= scn["hi"], scn
    a = draw_scenario(random.Random(5))
    b = draw_scenario(random.Random(5))
    assert a == b, "scenario not deterministic under a fixed seed"
    print("scenario draws       : ok")

    # 2. Clues never exclude the true value.
    rng = random.Random(1)
    for seed in range(50):
        scn = draw_scenario(random.Random(seed))
        lo, hi = scn["lo"], scn["hi"]
        for _ in range(4):
            clue, lo, hi = make_clue(scn, rng, lo, hi)
            assert lo <= scn["true"] <= hi, (scn, lo, hi)
    print("clue consistency     : ok")

    # 3. Full sessions with a sensible bot: quote around the range midpoint,
    #    tighten after clues, skew against inventory. Check the books balance.
    def bot(_r, lo, hi, inv, clues):
        mid = (lo + hi) / 2.0
        width = max(2.0, (hi - lo) / (4.0 if clues else 3.0))
        skew = -0.5 * inv                      # long -> shade quotes down
        return (round(mid + skew - width / 2, 1),
                round(mid + skew + width / 2, 1))

    with tempfile.TemporaryDirectory() as tmp:
        for seed in range(20):
            rep = run_session(rounds=10, toxicity=0.6, seed=seed,
                              quote_source=bot, log_dir=tmp, quiet=True)
            # accounting identity: pnl == cash + inventory * true
            assert abs(rep["pnl_marked_to_true"] -
                       (rep["final_cash"] +
                        rep["final_inventory"] * rep["true_value"])) < 1e-6
            assert rep["pickoffs"] <= rep["trades"] <= rep["rounds_quoted"]
            assert rep["grade"] in "ABCDF"
        # determinism of a whole session
        r1 = run_session(rounds=10, seed=99, quote_source=bot,
                         log_dir=tmp, quiet=True)
        r2 = run_session(rounds=10, seed=99, quote_source=bot,
                         log_dir=tmp, quiet=True)
        assert r1 == r2, "session not deterministic under a fixed seed"
        logs = [f for f in os.listdir(tmp) if f.startswith("market_making_")]
        assert logs, "no session logs written"
        with open(os.path.join(tmp, sorted(logs)[0]), encoding="utf-8") as fh:
            loaded = json.load(fh)
        assert {"scenario", "rounds", "report", "clues"} <= set(loaded)
    print("20 bot sessions      : ok (books balance, grades valid)")

    # 4. A quitter (no quotes) still yields a coherent zero report.
    with tempfile.TemporaryDirectory() as tmp:
        rep = run_session(rounds=10, seed=1, quote_source=lambda *a: None,
                          log_dir=tmp, quiet=True)
        assert rep["trades"] == 0 and rep["pnl_marked_to_true"] == 0.0
    print("empty session        : ok")
    print("-" * 40)
    print("SELF-TEST PASSED")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Out-loud market-making drill: "
                                             "quote, get traded against, "
                                             "manage inventory.")
    ap.add_argument("--rounds", type=int, default=DEFAULT_ROUNDS)
    ap.add_argument("--toxicity", type=float, default=DEFAULT_TOXICITY,
                    help="P(informed trader) per round, 0..1 (default 0.6)")
    ap.add_argument("--seed", type=int, default=None,
                    help="deterministic scenario seed")
    ap.add_argument("--self-test", action="store_true",
                    help="non-interactive verification run")
    args = ap.parse_args(argv)

    if args.self_test:
        self_test()
        return
    if not 0.0 <= args.toxicity <= 1.0:
        print("--toxicity must be in [0, 1]")
        sys.exit(1)
    run_session(args.rounds, args.toxicity, args.seed)


if __name__ == "__main__":
    main()
