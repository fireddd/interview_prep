#!/usr/bin/env python3
"""
Math Sprint — out-loud timed mental arithmetic (Optiver / IMC screen style)
===========================================================================

The quant track's Phase 1 capstone (quant/phase1_mental_math/capstone/) is the
canonical 80-in-8 benchmark. This tool is the cross-curriculum REHEARSAL
version of the same skill: say the answer OUT LOUD before you type it (the
real screens are verbal or so fast that subvocal longhand fails), and get
per-question timing + a weak-category breakdown so you know exactly what to
drill next. It deliberately imports nothing from quant/ — same style, zero
coupling.

Question categories (mirroring the firm-attributed bank in
quant/phase1_mental_math/interview_questions.md):
    mul     2-digit x 2-digit, difference-of-squares pairs, near-1000 anchors
    div     clean quotients
    addsub  decimals and negatives
    frac    fraction <-> decimal <-> percent conversions (exact decimals)
    pct     percent-of, percent moves on prices, basis points
    trick   squares, x11 / x25 shortcuts, powers of two, square roots
    ev      expected-value one-liners (die EV, flips to first head, quick bets)

Pacing: default 80 questions / 8 minutes = 6 s/question, the Optiver bar.
Answers are numeric (type decimals for fractions/percents as asked).

Usage
-----
    python math_sprint.py                          # full 80-in-8 sprint
    python math_sprint.py -n 20 --minutes 3        # short warm-up
    python math_sprint.py --categories ev,pct      # target weak areas
    python math_sprint.py --seed 7                 # reproducible set
    python math_sprint.py --self-test              # non-interactive check

Stdlib only. Session logs land in session_logs/.
"""

import argparse
import json
import os
import random
import statistics
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "session_logs")

CATEGORIES = ("mul", "div", "addsub", "frac", "pct", "trick", "ev")
PASS_PCT = 80.0          # same bar as the quant phase1 capstone
TOL = 1e-6


# ===========================================================================
# Question generators — every answer is an exact decimal
# ===========================================================================

def q_mul(rng):
    style = rng.choice(["plain", "dos", "anchor"])
    if style == "dos":                       # difference-of-squares pair
        mid = rng.randint(15, 85)
        d = rng.choice([1, 2, 3, 4, 5])
        a, b = mid - d, mid + d              # e.g. 47 x 53 = 50^2 - 3^2
    elif style == "anchor":                  # near-1000 anchor, Flow-Traders style
        a = rng.choice([98, 99, 101, 102, 998, 999, 1001])
        b = rng.randint(11, 49)
    else:
        a, b = rng.randint(11, 99), rng.randint(11, 99)
    return f"{a} x {b}", float(a * b)


def q_div(rng):
    b = rng.randint(3, 25)
    q = rng.randint(2, 40)
    return f"{b * q} / {b}", float(q)


def q_addsub(rng):
    a = round(rng.uniform(-50, 50), 1)
    b = round(rng.uniform(-50, 50), 1)
    if rng.random() < 0.5:
        return f"{a} + {b}", round(a + b, 1)
    return f"{a} - ({b})", round(a - b, 1)


def q_frac(rng):
    # denominators with exact decimal expansions only
    den = rng.choice([2, 4, 5, 8, 10, 16, 20, 25, 40, 50])
    num = rng.randint(1, den - 1)
    style = rng.choice(["dec", "pctform"])
    if style == "dec":
        return f"{num}/{den} as a decimal", round(num / den, 6)
    return f"{num}/{den} as a percent", round(100.0 * num / den, 4)


def q_pct(rng):
    style = rng.choice(["of", "move", "bps"])
    if style == "of":
        p = rng.choice([4, 5, 8, 10, 12, 15, 17, 20, 25, 40, 75])
        n = rng.choice([20, 40, 60, 80, 120, 200, 240, 300, 340])
        return f"{p}% of {n}", round(p / 100 * n, 4)
    if style == "move":
        px = rng.choice([20.0, 40.0, 50.0, 80.0, 120.0, 200.0])
        p = rng.choice([0.5, 1.0, 2.0, 2.5, 5.0, 10.0])
        up = rng.random() < 0.5
        word = "up" if up else "down"
        ans = px * (1 + p / 100) if up else px * (1 - p / 100)
        return f"a ${px:.2f} stock moves {word} {p}% — new price?", round(ans, 4)
    # basis points: move/price * 10000, kept exact
    px = rng.choice([50.0, 100.0, 200.0, 400.0])
    bps = rng.choice([1, 2, 5, 10, 20, 25, 50])
    new = round(px * (1 + bps / 10000.0), 4)
    return f"{px:.2f} -> {new} : how many bps?", float(bps)


def q_trick(rng):
    style = rng.choice(["square", "x11", "x25", "pow2", "sqrt"])
    if style == "square":
        a = rng.randint(11, 99)
        return f"{a}^2", float(a * a)
    if style == "x11":
        a = rng.randint(12, 98)
        return f"{a} x 11", float(a * 11)
    if style == "x25":
        a = rng.randint(12, 96)
        return f"{a} x 25", float(a * 25)      # a/4 x 100 out loud
    if style == "pow2":
        k = rng.randint(8, 20)
        return f"2^{k}", float(2 ** k)
    root = rng.choice([12, 16, 25, 40, 64])
    if rng.random() < 0.5:
        return f"sqrt({root * root})", float(root)
    return f"sqrt({root * root / 10 ** 6})", root / 1000.0   # e.g. sqrt(0.0016)


def q_ev(rng):
    style = rng.choice(["die", "kdice", "firsthead", "firstsix", "bet", "paytoplay"])
    if style == "die":
        return "EV of one fair die roll?", 3.5
    if style == "kdice":
        k = rng.randint(2, 6)
        return f"EV of the sum of {k} fair dice?", 3.5 * k
    if style == "firsthead":
        return "expected fair-coin flips to see the first head?", 2.0
    if style == "firstsix":
        return "expected fair-die rolls to see the first 6?", 6.0
    if style == "bet":
        w = rng.choice([12, 18, 24, 30, 36])
        l = rng.choice([3, 6, 9, 12])
        den = rng.choice([2, 3, 4, 6])
        # win w with prob 1/den, lose l otherwise
        ans = w / den - l * (den - 1) / den
        return (f"win ${w} with prob 1/{den}, else lose ${l} — EV?",
                round(ans, 4))
    c = rng.choice([2, 3, 4])
    return (f"pay ${c} to roll a die and receive the face value — "
            f"expected profit?", round(3.5 - c, 4))


GENERATORS = {"mul": q_mul, "div": q_div, "addsub": q_addsub, "frac": q_frac,
              "pct": q_pct, "trick": q_trick, "ev": q_ev}


def generate_sprint(n, seed=None, categories=CATEGORIES):
    """Deterministic (per seed) list of (category, prompt, answer)."""
    rng = random.Random(seed)
    cats = list(categories)
    out = []
    for _ in range(n):
        cat = rng.choice(cats)
        prompt, ans = GENERATORS[cat](rng)
        out.append((cat, prompt, ans))
    return out


# ===========================================================================
# Grading + reporting
# ===========================================================================

def grade_answer(given, key):
    return given is not None and abs(given - key) <= TOL


def build_report(records, total_seconds):
    """records: list of dicts {category, prompt, key, given, correct, seconds}."""
    attempted = [r for r in records if r["given"] is not None]
    correct = [r for r in records if r["correct"]]
    pct = 100.0 * len(correct) / len(records) if records else 0.0
    times = [r["seconds"] for r in records]

    by_cat = {}
    for r in records:
        by_cat.setdefault(r["category"], []).append(r)
    cat_stats = {}
    for cat, rs in sorted(by_cat.items()):
        n_ok = sum(1 for r in rs if r["correct"])
        cat_stats[cat] = {
            "asked": len(rs),
            "correct": n_ok,
            "pct": round(100.0 * n_ok / len(rs), 1),
            "avg_seconds": round(statistics.fmean(r["seconds"] for r in rs), 2),
        }
    # weak = lowest accuracy among categories asked >=3 times; ties -> slowest
    eligible = {c: s for c, s in cat_stats.items() if s["asked"] >= 3}
    weak = (min(eligible, key=lambda c: (eligible[c]["pct"],
                                         -eligible[c]["avg_seconds"]))
            if eligible else None)
    return {
        "asked": len(records),
        "attempted": len(attempted),
        "correct": len(correct),
        "pct": round(pct, 1),
        "passed": pct >= PASS_PCT,
        "total_seconds": round(total_seconds, 1),
        "avg_seconds": round(statistics.fmean(times), 2) if times else 0.0,
        "median_seconds": round(statistics.median(times), 2) if times else 0.0,
        "per_category": cat_stats,
        "weak_category": weak,
    }


def print_report(report, budget_per_q):
    print("\n" + "=" * 72)
    print(f"Score: {report['correct']}/{report['asked']} = {report['pct']:.0f}%  "
          f"-> {'PASS' if report['passed'] else 'BELOW BAR'} "
          f"(bar: {PASS_PCT:.0f}%, Optiver pacing)")
    print(f"Time : {report['total_seconds']:.0f}s total, "
          f"avg {report['avg_seconds']:.1f}s / median "
          f"{report['median_seconds']:.1f}s per question "
          f"(budget {budget_per_q:.1f}s)")
    print("\nPer category:")
    print(f"  {'category':8s} {'asked':>5s} {'right':>5s} {'acc%':>6s} {'avg s':>6s}")
    for cat, s in report["per_category"].items():
        print(f"  {cat:8s} {s['asked']:5d} {s['correct']:5d} "
              f"{s['pct']:6.1f} {s['avg_seconds']:6.2f}")
    if report["weak_category"]:
        print(f"\nWeakest category: {report['weak_category']} — "
              f"rerun with --categories {report['weak_category']}")


def write_log(records, report, seed, log_dir=LOG_DIR):
    os.makedirs(log_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(log_dir, f"math_sprint_{stamp}.json")
    payload = {"timestamp": datetime.now().isoformat(timespec="seconds"),
               "seed": seed, "report": report, "questions": records}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    return path


# ===========================================================================
# Live sprint
# ===========================================================================

def run_sprint(n, minutes, seed, categories, answer_source=None, log_dir=LOG_DIR,
               quiet=False):
    """
    answer_source: None for interactive stdin; else a callable
    (prompt, key) -> float|None used by --self-test.
    """
    sprint = generate_sprint(n, seed, categories)
    total_budget = minutes * 60.0
    per_q = total_budget / n
    if not quiet:
        print(f"{n} questions in {minutes:g} min ({per_q:.1f}s each). "
              f"SAY the answer out loud, then type it. Blank = skip.\n")
    records = []
    start = time.monotonic()
    for i, (cat, prompt, key) in enumerate(sprint, 1):
        if time.monotonic() - start > total_budget:
            if not quiet:
                print("\nTime! Sprint over.")
            break
        q_start = time.monotonic()
        if answer_source is not None:
            given = answer_source(prompt, key)
        else:
            try:
                raw = input(f"{i:3d}. {prompt} = ").strip()
            except EOFError:
                break
            try:
                given = float(raw) if raw else None
            except ValueError:
                given = None
        seconds = round(time.monotonic() - q_start, 2)
        ok = grade_answer(given, key)
        if not quiet and answer_source is None:
            flash = "ok" if ok else f"X  (= {key:g})"
            over = "  [over budget]" if seconds > per_q else ""
            print(f"     {flash}  {seconds:.1f}s{over}")
        records.append({"category": cat, "prompt": prompt, "key": key,
                        "given": given, "correct": ok, "seconds": seconds})
    total = time.monotonic() - start
    report = build_report(records, total)
    if not quiet:
        print_report(report, per_q)
    path = write_log(records, report, seed, log_dir)
    if not quiet:
        print(f"Session log: {path}")
        print("Log the score in verbal_rehearsal/PROGRESS.md (benchmark table).")
    return report


# ===========================================================================
# Self-test — simulated candidate, no stdin, temp log dir
# ===========================================================================

def self_test():
    import tempfile
    print("math_sprint self-test")
    print("-" * 40)

    # 1. Determinism: same seed -> same paper.
    a = generate_sprint(80, seed=7)
    b = generate_sprint(80, seed=7)
    assert a == b, "sprint not deterministic under a fixed seed"
    assert generate_sprint(80, seed=8) != a, "different seeds gave same paper"
    print("determinism          : ok")

    # 2. Every category generates and every answer is finite + exact-checkable.
    rng = random.Random(0)
    for cat, gen in GENERATORS.items():
        for _ in range(200):
            prompt, ans = gen(rng)
            assert isinstance(prompt, str) and prompt
            assert isinstance(ans, float) and abs(ans) < 10 ** 9
            assert grade_answer(ans, ans)          # key always grades correct
            assert not grade_answer(ans + 1.0, ans)
    print("generators (7 cats)  : ok")

    # 3. Category filter respected.
    only_ev = generate_sprint(40, seed=3, categories=("ev",))
    assert all(c == "ev" for c, _p, _a in only_ev)
    print("category filter      : ok")

    # 4. Simulated sprint: candidate answers correctly except every 5th
    #    question (wrong) and every 7th (skip). Verify grading + report.
    counter = {"i": 0}

    def bot(_prompt, key):
        counter["i"] += 1
        if counter["i"] % 7 == 0:
            return None
        if counter["i"] % 5 == 0:
            return key + 1.0
        return key

    with tempfile.TemporaryDirectory() as tmp:
        report = run_sprint(n=70, minutes=8, seed=11, categories=CATEGORIES,
                            answer_source=bot, log_dir=tmp, quiet=True)
        expect_wrong = sum(1 for i in range(1, 71)
                           if i % 5 == 0 and i % 7 != 0)
        expect_skip = sum(1 for i in range(1, 71) if i % 7 == 0)
        expect_right = 70 - expect_wrong - expect_skip
        assert report["asked"] == 70
        assert report["correct"] == expect_right, \
            (report["correct"], expect_right)
        assert report["attempted"] == 70 - expect_skip
        assert report["weak_category"] in CATEGORIES or \
            report["weak_category"] is None
        assert sum(s["asked"] for s in report["per_category"].values()) == 70
        logs = os.listdir(tmp)
        assert len(logs) == 1 and logs[0].startswith("math_sprint_")
        with open(os.path.join(tmp, logs[0]), encoding="utf-8") as fh:
            loaded = json.load(fh)
        assert loaded["report"]["correct"] == expect_right
    print(f"simulated 70-q run   : ok "
          f"({expect_right} right / {expect_wrong} wrong / {expect_skip} skip)")

    # 5. Report math sanity on a perfect run.
    with tempfile.TemporaryDirectory() as tmp:
        perfect = run_sprint(n=20, minutes=8, seed=2, categories=CATEGORIES,
                             answer_source=lambda _p, k: k, log_dir=tmp,
                             quiet=True)
        assert perfect["pct"] == 100.0 and perfect["passed"]
    print("perfect-run pass bar : ok")
    print("-" * 40)
    print("SELF-TEST PASSED")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Out-loud timed mental-math "
                                             "sprint (Optiver 80-in-8 style).")
    ap.add_argument("-n", type=int, default=80, help="number of questions")
    ap.add_argument("--minutes", type=float, default=8.0,
                    help="total time budget in minutes")
    ap.add_argument("--seed", type=int, default=None,
                    help="deterministic question seed")
    ap.add_argument("--categories", default=None,
                    help=f"comma list from {','.join(CATEGORIES)}")
    ap.add_argument("--self-test", action="store_true",
                    help="non-interactive verification run")
    args = ap.parse_args(argv)

    if args.self_test:
        self_test()
        return

    cats = CATEGORIES
    if args.categories:
        cats = tuple(c.strip() for c in args.categories.split(",") if c.strip())
        bad = [c for c in cats if c not in CATEGORIES]
        if bad:
            print(f"Unknown categories {bad}; choose from {CATEGORIES}")
            sys.exit(1)
    run_sprint(args.n, args.minutes, args.seed, cats)


if __name__ == "__main__":
    main()
