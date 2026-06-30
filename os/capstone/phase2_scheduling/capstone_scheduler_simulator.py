"""
Phase 2 Capstone: Scheduler Simulator
======================================
Simulates 5 CPU scheduling algorithms (FCFS, SJF, Round Robin, CFS, SCHED_FIFO),
computes metrics (turnaround, waiting, response, tail latency), and prints ASCII
Gantt charts with a comparison table. Targets OS concepts tested at HFT firms
(HRT, Jane Street, Jump Trading).

Usage: python3 capstone_scheduler_simulator.py
"""

from collections import deque, namedtuple
import copy

Process = namedtuple("Process", ["pid", "name", "arrival", "burst", "priority"])

# ---------------------------------------------------------------------------
# Scheduling algorithms
# Each returns a timeline: list of (pid | None) per tick, plus completion times.
# ---------------------------------------------------------------------------

def _ready_sort(procs, key_fn):
    """Non-preemptive generic: pick from ready queue using key_fn."""
    procs = [dict(p._asdict(), remaining=p.burst, start=-1, done=-1) for p in procs]
    procs.sort(key=lambda p: p["arrival"])
    timeline, finished, t = [], [], 0
    pending = list(procs)
    while pending or any(p["remaining"] > 0 for p in procs if p not in finished):
        ready = [p for p in pending if p["arrival"] <= t and p["remaining"] > 0]
        if not ready:
            timeline.append(None)
            t += 1
            continue
        chosen = min(ready, key=key_fn)
        for _ in range(chosen["remaining"]):
            if chosen["start"] < 0:
                chosen["start"] = t
            timeline.append(chosen["pid"])
            t += 1
        chosen["remaining"] = 0
        chosen["done"] = t
        pending.remove(chosen)
        finished.append(chosen)
    completions = {p["pid"]: (p["start"], p["done"]) for p in finished}
    return timeline, completions


def schedule_fcfs(processes):
    """First Come First Served -- pure FIFO by arrival, non-preemptive."""
    return _ready_sort(processes, key_fn=lambda p: (p["arrival"], p["pid"]))


def schedule_sjf(processes):
    """Shortest Job First -- non-preemptive, pick shortest burst among ready."""
    return _ready_sort(processes, key_fn=lambda p: (p["burst"], p["arrival"]))


def schedule_rr(processes, quantum=2):
    """Round Robin with configurable time quantum (preemptive)."""
    procs = sorted(
        [dict(p._asdict(), remaining=p.burst, start=-1, done=-1) for p in processes],
        key=lambda p: p["arrival"],
    )
    timeline, completions = [], {}
    q = deque()
    arrived = set()
    idx, t = 0, 0

    def _admit(up_to):
        nonlocal idx
        while idx < len(procs) and procs[idx]["arrival"] <= up_to:
            if procs[idx]["pid"] not in arrived:
                q.append(procs[idx])
                arrived.add(procs[idx]["pid"])
            idx += 1

    _admit(0)
    while q or idx < len(procs):
        if not q:
            timeline.append(None)
            t += 1
            _admit(t)
            continue
        cur = q.popleft()
        run_for = min(quantum, cur["remaining"])
        for _ in range(run_for):
            if cur["start"] < 0:
                cur["start"] = t
            timeline.append(cur["pid"])
            t += 1
            _admit(t)  # admit arrivals each tick
        cur["remaining"] -= run_for
        if cur["remaining"] == 0:
            cur["done"] = t
            completions[cur["pid"]] = (cur["start"], cur["done"])
        else:
            q.append(cur)  # re-enqueue with remaining burst
    return timeline, completions


def schedule_cfs(processes):
    """Simplified CFS: vruntime tracks virtual runtime.
    weight = 1024 * 1.25^(-(priority - 20)).  Lower vruntime runs next.
    vruntime += delta * (NICE_0_WEIGHT / weight).  Preemptive each tick."""
    NICE_0_WEIGHT = 1024
    procs = sorted(
        [dict(p._asdict(), remaining=p.burst, start=-1, done=-1, vruntime=0.0)
         for p in processes],
        key=lambda p: p["arrival"],
    )
    weights = {}
    for p in procs:
        nice = p["priority"] - 20  # map priority to nice-like value
        weights[p["pid"]] = NICE_0_WEIGHT * (1.25 ** (-nice))

    timeline, completions = [], {}
    t = 0
    total_burst = sum(p.burst for p in processes)
    while len(completions) < len(processes):
        ready = [p for p in procs if p["arrival"] <= t and p["remaining"] > 0]
        if not ready:
            timeline.append(None)
            t += 1
            continue
        # pick lowest vruntime; tie-break by pid for determinism
        chosen = min(ready, key=lambda p: (p["vruntime"], p["pid"]))
        if chosen["start"] < 0:
            chosen["start"] = t
        timeline.append(chosen["pid"])
        chosen["vruntime"] += NICE_0_WEIGHT / weights[chosen["pid"]]
        chosen["remaining"] -= 1
        t += 1
        if chosen["remaining"] == 0:
            chosen["done"] = t
            completions[chosen["pid"]] = (chosen["start"], chosen["done"])
        if t > total_burst + len(processes) * 10:
            break  # safety net
    return timeline, completions


def schedule_fifo(processes):
    """SCHED_FIFO (real-time): strict priority, non-preemptive within same
    priority. Higher-priority (lower number) runs until completion."""
    procs = sorted(
        [dict(p._asdict(), remaining=p.burst, start=-1, done=-1) for p in processes],
        key=lambda p: p["arrival"],
    )
    timeline, completions = [], {}
    t = 0
    while len(completions) < len(processes):
        ready = [p for p in procs if p["arrival"] <= t and p["remaining"] > 0]
        if not ready:
            timeline.append(None)
            t += 1
            continue
        # Strict priority: lowest number = highest priority
        chosen = min(ready, key=lambda p: (p["priority"], p["arrival"], p["pid"]))
        # Run to completion (non-preemptive)
        for _ in range(chosen["remaining"]):
            if chosen["start"] < 0:
                chosen["start"] = t
            timeline.append(chosen["pid"])
            t += 1
        chosen["remaining"] = 0
        chosen["done"] = t
        completions[chosen["pid"]] = (chosen["start"], chosen["done"])
    return timeline, completions


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------

def calculate_metrics(timeline, completions, processes):
    """Return per-process and aggregate metrics."""
    rows = []
    for p in processes:
        first_run, done = completions[p.pid]
        turnaround = done - p.arrival
        waiting = turnaround - p.burst
        response = first_run - p.arrival
        rows.append(dict(pid=p.pid, name=p.name, arrival=p.arrival,
                         burst=p.burst, turnaround=turnaround,
                         waiting=waiting, response=response))
    n = len(rows)
    avg = lambda k: sum(r[k] for r in rows) / n
    total_time = len(timeline)
    busy = sum(1 for x in timeline if x is not None)
    return dict(
        rows=rows,
        avg_turnaround=avg("turnaround"),
        avg_waiting=avg("waiting"),
        avg_response=avg("response"),
        max_turnaround=max(r["turnaround"] for r in rows),
        cpu_util=busy / total_time * 100 if total_time else 0,
        throughput=n / total_time if total_time else 0,
    )


# ---------------------------------------------------------------------------
# Visualization
# ---------------------------------------------------------------------------

def print_gantt_chart(name, timeline, processes, metrics):
    proc_map = {p.pid: p.name for p in processes}
    width = 3
    print(f"\n{'='*60}")
    print(f"  Algorithm: {name}")
    print(f"{'='*60}")
    hdr = "Time: " + "".join(f"{t:<{width}}" for t in range(len(timeline)))
    bar = "      " + "".join(
        f"{(proc_map.get(pid, '--') if pid else '--'):<{width}}"
        for pid in timeline
    )
    print(hdr)
    print(bar)
    # Per-process table
    print(f"\n  {'Process':<8} {'Arrive':>6} {'Burst':>5} {'Turn':>6} "
          f"{'Wait':>6} {'Resp':>6}")
    print(f"  {'-'*8} {'-'*6} {'-'*5} {'-'*6} {'-'*6} {'-'*6}")
    for r in metrics["rows"]:
        print(f"  {r['name']:<8} {r['arrival']:>6} {r['burst']:>5} "
              f"{r['turnaround']:>6} {r['waiting']:>6} {r['response']:>6}")
    print(f"  {'Average':<8} {'':>6} {'':>5} {metrics['avg_turnaround']:>6.2f} "
          f"{metrics['avg_waiting']:>6.2f} {metrics['avg_response']:>6.2f}")
    print(f"  CPU util: {metrics['cpu_util']:.1f}%  |  "
          f"Throughput: {metrics['throughput']:.3f} proc/tick  |  "
          f"Tail (max turn): {metrics['max_turnaround']}")


def print_comparison(all_results):
    print(f"\n{'#'*65}")
    print(f"  COMPARISON SUMMARY")
    print(f"{'#'*65}")
    print(f"  {'Algorithm':<22} {'Avg Turn':>9} {'Avg Wait':>9} "
          f"{'Avg Resp':>9} {'Tail':>6}")
    print(f"  {'-'*22} {'-'*9} {'-'*9} {'-'*9} {'-'*6}")
    for name, m in all_results:
        print(f"  {name:<22} {m['avg_turnaround']:>9.2f} "
              f"{m['avg_waiting']:>9.2f} {m['avg_response']:>9.2f} "
              f"{m['max_turnaround']:>6}")
    # Determine winners
    best = {}
    for metric_key, label in [("avg_turnaround", "Avg Turnaround"),
                               ("avg_waiting", "Avg Waiting"),
                               ("avg_response", "Avg Response"),
                               ("max_turnaround", "Tail Latency (max turn)")]:
        winner = min(all_results, key=lambda x: x[1][metric_key])
        best[label] = winner[0]
    print(f"\n  Winners:")
    for label, alg in best.items():
        print(f"    {label:<28} -> {alg}")


def print_hft_observations():
    print(f"""
{'='*65}
  HFT-RELEVANT OBSERVATIONS
{'='*65}
  1. SCHED_FIFO minimizes tail latency for the HIGHEST-priority process
     but completely starves lower-priority ones. In HFT, the critical
     order-entry thread gets a real-time SCHED_FIFO policy so it is
     never preempted by housekeeping work.

  2. CFS provides fairness via vruntime but introduces jitter -- each
     context switch adds microseconds of latency. HFT firms pin
     latency-critical threads to isolated cores with SCHED_FIFO to
     avoid CFS scheduling jitter entirely.

  3. Round Robin's fixed quantum creates predictable preemption overhead
     but worst-case latency grows linearly with the number of runnable
     threads -- unacceptable for sub-microsecond strategies.

  4. SJF is optimal for average waiting time but requires burst-length
     knowledge (impossible in general). Approximations exist but add
     misprediction cost -- a form of branch-mispredict-like penalty.

  5. Convoy effect (visible in FCFS): a single long-running process
     arriving first delays every subsequent short process. Analogous
     to head-of-line blocking in network switches -- a key concern
     when multiplexing market data and order flow on shared cores.
""")


# ---------------------------------------------------------------------------
# Sample traces
# ---------------------------------------------------------------------------

TRACE_1 = [
    # Varied arrivals & bursts -- general workload
    Process(1, "P1", arrival=0, burst=6, priority=20),
    Process(2, "P2", arrival=1, burst=3, priority=18),
    Process(3, "P3", arrival=2, burst=1, priority=22),
    Process(4, "P4", arrival=3, burst=4, priority=19),
    Process(5, "P5", arrival=5, burst=2, priority=21),
]

TRACE_2 = [
    # Convoy-effect & starvation demo: one long burst + short bursts
    Process(1, "Long", arrival=0, burst=10, priority=25),
    Process(2, "Med",  arrival=1, burst=4,  priority=20),
    Process(3, "Tiny", arrival=2, burst=1,  priority=15),
    Process(4, "Fast", arrival=3, burst=2,  priority=10),
    Process(5, "Avg",  arrival=4, burst=3,  priority=20),
]

ALGORITHMS = [
    ("FCFS",             lambda p: schedule_fcfs(p)),
    ("SJF",              lambda p: schedule_sjf(p)),
    ("Round Robin (q=2)",lambda p: schedule_rr(p, quantum=2)),
    ("CFS (vruntime)",   lambda p: schedule_cfs(p)),
    ("SCHED_FIFO",       lambda p: schedule_fifo(p)),
]


def run_trace(trace_name, processes):
    print(f"\n{'*'*65}")
    print(f"  TRACE: {trace_name}")
    print(f"  Processes: {', '.join(p.name for p in processes)}")
    print(f"{'*'*65}")
    all_results = []
    for alg_name, alg_fn in ALGORITHMS:
        timeline, completions = alg_fn(processes)
        metrics = calculate_metrics(timeline, completions, processes)
        print_gantt_chart(alg_name, timeline, processes, metrics)
        all_results.append((alg_name, metrics))
    print_comparison(all_results)


if __name__ == "__main__":
    print("Phase 2 Capstone: Scheduler Simulator")
    print("=" * 40)
    run_trace("Trace 1 -- Varied workload", TRACE_1)
    run_trace("Trace 2 -- Convoy / starvation demo", TRACE_2)
    print_hft_observations()
