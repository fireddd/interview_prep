#!/usr/bin/env python3
"""
Timed Mock Interview Harness (with scoring + readiness gate)
============================================================

Cross-curriculum capstone for interview prep. Reading content is necessary but
not sufficient -- offers are won by performing under a clock. This harness runs
a realistic HFT systems loop: timed sections across rapid-fire, deep-dive,
coding, system design, estimation, and live debugging, each scored against a
rubric, ending in a per-section scorecard and a go / not-yet readiness verdict.

It ORCHESTRATES the other cross-curriculum tools rather than duplicating them:
  - coding      -> leetcode_concurrency.run_timed_set / validate
  - c++ coding  -> cpp_interview_coding.validate (timed, compiled C++ drills)
  - estimation  -> estimation_practice.run_timed_drill
  - system design -> system_design_methodology (the 45-min framework)
  - debugging   -> debugging_playbook (symptom -> tool hierarchy)

Usage
-----
    python mock_interview.py                      # blueprint + profiles + sample scorecard
    >>> from mock_interview import run_mock, list_profiles
    >>> list_profiles()
    >>> run_mock("hft_systems")                   # interactive, timed, scored
    >>> run_mock("hft_cpp_coding")                # C++ low-latency coding round
    >>> run_mock("market_making")

Scoring: each question is self-graded 0-3
    3 = crisp, correct, would satisfy a senior interviewer
    2 = mostly right, minor gaps or needed a nudge
    1 = partial, missed the core insight
    0 = wrong / blank / did not finish in time
Readiness gate: >= 80% overall AND no section below 60%.
"""
import time
import random
from typing import Callable


# ===========================================================================
# Question bank -- (prompt, model-answer key points the grader looks for)
# Drawn from the firm-attributed banks; HFT-flavored across conc/os/net.
# ===========================================================================

RAPID_FIRE = [
    ("Thread vs process: what's shared, what's not?",
     "Threads share address space/heap/fds; each has own stack+registers. "
     "Processes: separate address space, isolation, IPC to share."),
    ("What is false sharing and how do you fix it?",
     "Two threads write different vars on the same 64B cache line -> line "
     "bounces (MESI). Fix: pad/align each to its own cache line."),
    ("What does TCP_NODELAY do?",
     "Disables Nagle's algorithm -> small writes sent immediately instead of "
     "coalescing while an ACK is outstanding. Lower latency, more packets."),
    ("How long is TIME_WAIT on Linux and what sets it?",
     "Hardcoded 60s (TCP_TIMEWAIT_LEN), NOT tunable; tcp_fin_timeout controls "
     "FIN_WAIT_2, not TIME_WAIT. RFC concept is 2*MSL."),
    ("Cost of a context switch and why?",
     "~1-5us: save/restore registers, scheduler, TLB flush (unless PCID), cache "
     "pollution. The cache/TLB effects usually dominate the direct cost."),
    ("What is a TLB miss and why care in HFT?",
     "Virtual->physical translation not cached -> page-table walk (~100+ cycles). "
     "Huge pages reduce TLB pressure; matters on large working sets."),
    ("Spin lock vs mutex -- when spin?",
     "Spin when the critical section is shorter than a syscall/context switch "
     "and the lock is held briefly; on a dedicated core. Else block (futex)."),
    ("Why UDP multicast for market data?",
     "One send -> many subscribers (fan-out), no per-consumer state, lowest "
     "latency. No retransmit -> arbitrate A/B feeds + gap recovery."),
    ("Explain CAS and the ABA problem.",
     "compare_exchange(addr, expected, new) atomic. ABA: value goes A->B->A so "
     "CAS succeeds though state changed. Fix: tagged pointer / hazard ptr / epoch."),
    ("epoll level- vs edge-triggered?",
     "Level: notified while data remains. Edge: notified on transitions -> must "
     "drain in a loop with non-blocking fds or you stall."),
    ("GIL: what it protects and how to escape it.",
     "Serializes bytecode / protects refcounts. Escape: multiprocessing, C "
     "extension releasing the GIL, or free-threaded build (PEP 703)."),
    ("What is a futex?",
     "Fast userspace mutex: atomic in userspace on the fast path, only syscalls "
     "into the kernel (FUTEX_WAIT/WAKE) on contention."),
]

DEEP_DIVE = [
    ("Walk through a lock-free SPSC ring buffer. What memory ordering is the "
     "minimum required, and why is seq_cst unnecessary?",
     "Power-of-2 size + bitmask; producer owns head, consumer owns tail. "
     "Producer: write slot, then release-store head. Consumer: acquire-load "
     "head, read slot. Acquire/release pairs suffice because there's one "
     "reader and one writer -- no need for a single total order (seq_cst)."),
    ("Design a thread-safe LRU cache with reads 1000x writes. Compare a single "
     "lock, a read-write lock, and sharding.",
     "Single lock: simple, contention bottleneck at high read rate. RW lock: "
     "readers concurrent but LRU update is a write -> still contends. Sharding "
     "by key hash: N independent locks, near-linear read scaling; per-shard LRU."),
    ("Trace what happens at the CPU/cache level when two cores contend on a lock.",
     "Lock line ping-pongs between L1s (MESI M/S/I transitions), each acquire "
     "an RFO + coherence traffic; loser spins invalidating. TTAS/backoff/MCS "
     "reduce the bouncing; a futex parks the loser to stop burning coherence."),
    ("Explain congestion control (Reno vs CUBIC vs BBR) and which you'd pick "
     "for a low-latency intra-DC link.",
     "Reno: AIMD, loss-based, sawtooth. CUBIC: cubic growth, better on high BDP. "
     "BBR: models bottleneck bw+RTT, avoids bufferbloat. Intra-DC low-latency: "
     "often BBR or tuned CUBIC + small buffers + ECN; NODELAY + right window."),
    ("How does kernel bypass (DPDK/AF_XDP) cut latency, and what do you give up?",
     "Poll-mode driver in userspace, no per-packet syscalls/IRQs/copies, "
     "hugepages, pinned cores. Give up: kernel stack/tools, a whole core to "
     "busy-poll, portability, and you must reimplement TCP or use UDP."),
    ("Your lock-free stack use-after-frees under load. Fix it with hazard "
     "pointers -- walk the protect / retire / scan cycle.",
     "Before dereferencing a node, publish it in your single-writer hazard slot "
     "(seq_cst) then RE-READ head to validate (closes the race). On pop, RETIRE "
     "the node instead of freeing; when the retire list grows, SCAN every "
     "thread's hazard slot and free only nodes nobody protects. Alternatives: "
     "epoch-based reclamation (cheap reads, a stalled thread pins memory) or "
     "atomic refcounting (simplest, slowest -- a write on every read)."),
    ("std::atomic memory_order: when is relaxed enough, when acquire/release, "
     "when seq_cst?",
     "relaxed: standalone counters/flags where only atomicity matters, no "
     "ordering of surrounding data (fetch_add on a stat). acquire/release: "
     "publish/consume a payload -- a release-store on a flag makes prior writes "
     "visible to an acquire-load reader (SPSC ring, seqlock, Treiber push/pop). "
     "seq_cst: only when you need one global total order across multiple atomics "
     "(store-load pairs that must not reorder, Dekker/Peterson); costs an mfence "
     "on x86."),
]

SYSTEM_DESIGN = [
    ("Design a market-data feed handler: multicast in -> normalized book -> "
     "strategies. Target p99 < 10us. Walk clarify->scale->design->deep-dive->tradeoffs.",
     "Clarify: feeds, msg rate, #instruments, A/B. Scale: ~M msgs/s, cache-"
     "resident book. Design: NIC(HW timestamp)->kernel-bypass RX->parse(binary,"
     "fixed offset)->SPSC ring->book update->fan-out to strategies. Deep-dive: "
     "lock-free book snapshot (seqlock), A/B arbitration, gap recovery. "
     "Tradeoffs: busy-poll core cost, memory vs depth, drop policy on overload."),
    ("Design an order gateway with per-venue + global rate limits and risk checks "
     "on the hot path.",
     "Pre-trade risk inline (position/notional/fat-finger) in the sender thread; "
     "token-bucket per venue + global; FIX/binary encode; seq numbers + resend; "
     "TCP_NODELAY; measure tick-to-trade with monotonic ns. Tradeoff: risk depth "
     "vs latency; where to put the kill switch."),
]

DEBUGGING = [
    ("Your trading system's p99 latency spikes every ~100ms. Walk your diagnosis.",
     "Periodicity -> suspect GC pause, timer tick, jitter, or a periodic cron/"
     "compaction. Tools: perf sched/record, ftrace, look at pauses; check "
     "THP compaction, GC logs, IRQ affinity, nohz_full. Isolate by correlating "
     "the 100ms period to a subsystem; fix (disable THP, isolate cores, tune GC)."),
    ("Feed handler shows gaps in sequence numbers under load. How do you find why?",
     "Gaps = drops. Where: NIC (ethtool -S rx_dropped/fifo), socket buffer "
     "(ss -m, netstat -su UDP recv errors), or app too slow. Fix per layer: "
     "bigger rcvbuf, RSS/IRQ affinity, faster parse, A/B failover, request "
     "retransmit. Confirm with counters at each layer before changing code."),
]


# ===========================================================================
# Interview profiles -- which sections, how long, weighting
# ===========================================================================

PROFILES = {
    "hft_systems": {
        "label": "HFT systems/infra screen (HRT/Jump/Citadel Sec style)",
        "sections": [
            ("Rapid fire", "rapid", 8, 45),      # (title, kind, count, sec/question)
            ("Deep dive", "deep", 2, 300),
            ("Coding (LC concurrency)", "coding", 1, 900),
            ("System design", "design", 1, 1800),
            ("Debugging", "debug", 1, 420),
        ],
    },
    "market_making": {
        "label": "Market-making dev (Optiver/IMC/SIG style) -- adds estimation",
        "sections": [
            ("Rapid fire", "rapid", 8, 30),
            ("Estimation drill", "estimation", 4, 90),
            ("Deep dive", "deep", 1, 300),
            ("Coding (LC concurrency)", "coding", 1, 900),
        ],
    },
    "quant_dev": {
        "label": "Quant dev / platform (Two Sigma/AQR/Squarepoint style)",
        "sections": [
            ("Rapid fire", "rapid", 6, 45),
            ("System design", "design", 1, 1800),
            ("Debugging", "debug", 1, 420),
            ("Estimation drill", "estimation", 2, 90),
        ],
    },
    "hft_cpp_coding": {
        "label": "C++ low-latency coding screen (HRT/Jump/Optiver/Citadel Sec style)",
        "sections": [
            ("Rapid fire", "rapid", 6, 45),
            ("Deep dive", "deep", 2, 300),
            ("C++ coding #1 (drill)", "cpp_coding", 1, 1500),
            ("C++ coding #2 (drill)", "cpp_coding", 1, 1500),
            ("System design", "design", 1, 1800),
        ],
    },
}

_BANK = {"rapid": RAPID_FIRE, "deep": DEEP_DIVE, "design": SYSTEM_DESIGN, "debug": DEBUGGING}


def list_profiles():
    print("Available mock-interview profiles:")
    for key, prof in PROFILES.items():
        secs = ", ".join(f"{t}({c})" for t, _, c, _ in prof["sections"])
        print(f"  {key:<15} {prof['label']}")
        print(f"  {'':<15} sections: {secs}")


# ===========================================================================
# Runner
# ===========================================================================

def _ask(prompt: str, limit_s: int):
    """Prompt, time the answer, return (elapsed, answered?). EOF-safe."""
    t0 = time.perf_counter()
    try:
        input(f"    [answer aloud/in notes, press Enter when done, <= {limit_s}s] ")
        answered = True
    except EOFError:
        answered = False
    return time.perf_counter() - t0, answered


def _grade():
    try:
        g = input("    self-grade 0-3 (3=crisp,2=minor gap,1=partial,0=miss): ").strip()
        return int(g) if g in {"0", "1", "2", "3"} else 0
    except (EOFError, ValueError):
        return 0


def _run_qa_section(title, kind, count, sec_each, interactive):
    bank = _BANK[kind]
    picks = random.sample(bank, min(count, len(bank)))
    print(f"\n{'=' * 70}\nSECTION: {title}  ({len(picks)} x {sec_each}s)\n{'=' * 70}")
    got = 0
    for i, (q, model) in enumerate(picks, 1):
        print(f"\n  Q{i}: {q}")
        if interactive:
            elapsed, _ = _ask(q, sec_each)
            over = "  *** OVER TIME ***" if elapsed > sec_each else ""
            print(f"    [{elapsed:.0f}s]{over}")
        print("    MODEL-ANSWER KEY POINTS:")
        for line in _wrap(model):
            print(f"      {line}")
        got += _grade() if interactive else 0
    return got, 3 * len(picks)


def _run_external_section(title, kind, count, interactive):
    """Sections handled by the sibling tools."""
    print(f"\n{'=' * 70}\nSECTION: {title}\n{'=' * 70}")
    if kind == "coding":
        print("  Coding round -> implement a LeetCode-concurrency problem cold.")
        try:
            import leetcode_concurrency as lc
            pid = random.choice(list(lc.PROBLEMS))
            name = lc.PROBLEMS[pid]["name"]
            print(f"  YOUR TASK: implement LC {pid} ({name}) from the stub, then:")
            print(f"      >>> from leetcode_concurrency import validate, {name.replace(' ', '')}Stub")
            print(f"      >>> validate('{pid}', YourClass)   # must PASS")
            if interactive:
                s = time.perf_counter()
                input("      [press Enter when your validate() passes] ")
                print(f"      [{(time.perf_counter()-s):.0f}s]  target <= 900s")
                return _grade(), 3
        except Exception as exc:                       # noqa: BLE001
            print(f"  (could not load leetcode_concurrency: {exc})")
        return 0, 3
    if kind == "cpp_coding":
        print("  C++ coding round -> implement a drill from its stub, then compile + pass.")
        try:
            import cpp_interview_coding as cpp
            pid = random.choice(list(cpp.PROBLEMS))
            p = cpp.PROBLEMS[pid]
            firms = ", ".join(p.get("firms", []))
            print(f"  YOUR TASK: implement '{p['title']}' [{p.get('difficulty', '')}]")
            print(f"      file: cross_curriculum/cpp_drills/{pid}_stub.cpp")
            if firms:
                print(f"      (representative of the style asked at: {firms})")
            print(f"      >>> from cpp_interview_coding import validate")
            print(f"      >>> validate('{pid}', which='stub')   # compiles + runs; must print PASS")
            if interactive:
                s = time.perf_counter()
                input("      [press Enter when validate() passes] ")
                tgt = p.get("target_minutes", 20) * 60
                elapsed = time.perf_counter() - s
                over = "  *** OVER TIME ***" if elapsed > tgt else ""
                print(f"      [{elapsed:.0f}s]  target <= {tgt}s{over}")
                return _grade(), 3
        except Exception as exc:                       # noqa: BLE001
            print(f"  (could not load cpp_interview_coding: {exc})")
        return 0, 3
    if kind == "estimation":
        print("  Estimation round -> run the timed drill and score it there:")
        print(f"      >>> from estimation_practice import run_timed_drill")
        print(f"      >>> run_timed_drill(n={count}, seconds_per_problem=90)")
        if interactive:
            g = _grade()
            return g, 3
        return 0, 3
    if kind == "design":
        print("  System design -> use the 45-min framework "
              "(system_design_methodology.py):")
        print("      clarify(0-5) estimate(5-10) design(10-25) deepdive(25-40) tradeoffs(40-45)")
        return _run_qa_section("System design prompt", "design", count, 1800, interactive)
    return 0, 0


def run_mock(profile: str = "hft_systems", interactive: bool = True):
    """Run a full timed, scored mock interview for the given profile."""
    if profile not in PROFILES:
        print(f"Unknown profile '{profile}'. Options: {', '.join(PROFILES)}")
        return
    prof = PROFILES[profile]
    print("=" * 70)
    print(f"MOCK INTERVIEW -- {prof['label']}")
    print("=" * 70)
    print("Rules: answer out loud as if to an interviewer; commit before the")
    print("timer; then compare to the key points and self-grade honestly.")

    section_scores = []
    total_start = time.perf_counter()
    for title, kind, count, *rest in prof["sections"]:
        if kind in ("rapid", "deep", "debug"):
            sec_each = rest[0]
            got, best = _run_qa_section(title, kind, count, sec_each, interactive)
        else:
            got, best = _run_external_section(title, kind, count, interactive)
        section_scores.append((title, got, best))

    total = time.perf_counter() - total_start
    _scorecard(profile, section_scores, total)


def _scorecard(profile, section_scores, total_s):
    print("\n" + "=" * 70)
    print(f"SCORECARD -- {profile}")
    print("=" * 70)
    tot_got = tot_best = 0
    weakest = 1.0
    for title, got, best in section_scores:
        pct = (got / best) if best else 0.0
        weakest = min(weakest, pct if best else 1.0)
        tot_got += got
        tot_best += best
        bar = "#" * int(pct * 20)
        print(f"  {title:<28} {got:>3}/{best:<3} {pct*100:5.0f}%  |{bar:<20}|")
    overall = (tot_got / tot_best) if tot_best else 0.0
    print("  " + "-" * 60)
    print(f"  {'OVERALL':<28} {tot_got:>3}/{tot_best:<3} {overall*100:5.0f}%   "
          f"({total_s:.0f}s)")
    print("=" * 70)
    ready = overall >= 0.80 and weakest >= 0.60
    if ready:
        print("VERDICT: READY -- >=80% overall and no section below 60%. Book the loop.")
    else:
        why = []
        if overall < 0.80: why.append(f"overall {overall*100:.0f}% < 80%")
        if weakest < 0.60: why.append(f"weakest section {weakest*100:.0f}% < 60%")
        print(f"VERDICT: NOT YET -- {', '.join(why)}. Drill the weak sections and re-run.")
    print("=" * 70)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _wrap(text, width=64):
    words, line, out = text.split(), "", []
    for w in words:
        if len(line) + len(w) + 1 > width:
            out.append(line); line = w
        else:
            line = f"{line} {w}".strip()
    if line: out.append(line)
    return out


def demo():
    """Non-interactive: show the blueprint + a sample (mocked) scorecard."""
    list_profiles()
    print("\nRunning hft_systems blueprint (non-interactive preview)...")
    run_mock("hft_systems", interactive=False)
    print("\nSample of a completed scored run (illustrative numbers):")
    _scorecard("hft_systems", [
        ("Rapid fire", 21, 24), ("Deep dive", 5, 6),
        ("Coding (LC concurrency)", 3, 3), ("System design", 2, 3),
        ("Debugging", 3, 3),
    ], 3120)


if __name__ == "__main__":
    print(__doc__.split("Usage")[0].strip())
    print()
    demo()
    print("\nTo take it for real (timed + interactive):")
    print("  >>> from mock_interview import run_mock, list_profiles")
    print("  >>> run_mock('hft_systems')       # or 'hft_cpp_coding' for the C++ coding round")
