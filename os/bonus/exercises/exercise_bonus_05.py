"""
Exercise -- Bonus 05: Dynamic Instrumentation (kprobes, uprobes, ftrace, eBPF)
===============================================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_bonus_05.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: When a kprobe is registered on a kernel function, what happens at the
    instruction level to enable the probe?
    A) The kernel inserts a jump instruction to the probe handler at the
       target address, overwriting the first 5 bytes of the function
    B) The kernel saves the original opcode at the target address and
       replaces it with INT3 (0xCC). When the CPU hits the breakpoint,
       the kprobe pre_handler runs, then the original instruction is
       single-stepped (via TF flag) on a copy, and the post_handler runs
       after the single-step trap
    C) The kernel patches the function to call a trampoline via the
       compiler-inserted NOP sled at the function entry
    D) The kernel uses hardware debug registers (DR0-DR3) to set a
       breakpoint at the target address, limiting the system to 4
       simultaneous kprobes

Q2: Rank these dynamic instrumentation mechanisms from LOWEST to HIGHEST
    per-invocation overhead:
    A) uprobes < kprobes < ftrace < tracepoints
    B) tracepoints (~1-5ns) < ftrace (~10-20ns) < kprobes (~100-300ns)
       < uprobes (~1-2us)
    C) ftrace < tracepoints < kprobes < uprobes
    D) kprobes < uprobes < tracepoints < ftrace

Q3: Why is eBPF preferred over kernel modules for production tracing?
    A) eBPF programs run faster than native C kernel modules because the
       JIT compiler produces more optimized code
    B) eBPF programs are verified by an in-kernel verifier that proves
       termination (no infinite loops), memory safety (bounded array
       access), and safe helper usage before loading -- making them
       safe for production without risk of kernel panic or data corruption
    C) eBPF can only read kernel data, never write it, so it is
       inherently safe
    D) eBPF programs are interpreted (never JIT-compiled) so they cannot
       execute dangerous instructions

Q4: What is the difference between ftrace's "function" tracer and
    "function_graph" tracer?
    A) "function" records entry and exit timestamps with call depth;
       "function_graph" only records entry points
    B) "function" records which function was called (callee) at each
       call site; "function_graph" additionally records function entry
       AND exit, showing return values, execution duration, and nested
       call depth -- producing a visual call-tree indented by depth
    C) "function_graph" traces only graph-structured code (DAGs);
       "function" traces all code paths including recursive ones
    D) They are identical but "function_graph" outputs in DOT format
       for graphviz visualization

Q5: When should you use tracepoints vs kprobes vs uprobes?
    A) Tracepoints for any kernel function, kprobes for stable ABI
       hooks, uprobes for user-space functions
    B) Tracepoints when a stable, maintained hook exists at the point
       of interest (lowest overhead, stable ABI across kernel versions);
       kprobes when no tracepoint exists and you need to probe an
       arbitrary kernel instruction (higher overhead, may break across
       kernel versions); uprobes when you need to instrument a
       user-space function without modifying or restarting the process
    C) Always prefer kprobes because they can probe any instruction;
       tracepoints and uprobes are deprecated
    D) Use uprobes for kernel functions and kprobes for user-space
       functions -- the names refer to "upstream" and "kernel" probes

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  INT3 (0xCC) replaces original opcode. Trap -> pre_handler ->
        single-step original on per-CPU copy (TF flag) -> post_handler.
        C describes ftrace (NOP patching). D describes HW breakpoints
        (DR0-DR3), not kprobes. A is the jump optimization, not the
        fundamental mechanism.
Q2 = B  Tracepoints ~1-5ns (static branch patch). Ftrace ~10-20ns
        (compiler NOP -> call). Kprobes ~100-300ns (two traps: INT3 +
        single-step). Uprobes ~1-2us (user-kernel transitions for both
        traps plus TLB/cache disruption).
Q3 = B  The in-kernel verifier proves termination, memory safety, and
        valid helper usage before loading. eBPF IS JIT-compiled (D wrong),
        CAN write via maps/bpf_probe_write_user (C wrong), and JIT does
        not beat native C modules (A wrong).
Q4 = B  "function" records callee name at entry only. "function_graph"
        instruments entry AND return (via return trampoline), computing
        per-call duration and displaying nested call trees indented by
        depth.
Q5 = B  Tracepoints: stable ABI, lowest overhead, use when hook exists.
        Kprobes: arbitrary kernel instruction, may break across versions.
        Uprobes: user-space functions without recompilation or restart.
"""

import random
import statistics
import sys
import time
from typing import Dict, List, Optional, Tuple
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Simulated Kprobe Mechanism
# =============================================================================
def exercise_1() -> dict:
    """Simulate the full kprobe lifecycle on a mock instruction stream.

    Model a simplified instruction stream as a list of dicts, each
    representing one instruction:
        {"addr": int, "opcode": str, "operand": str}

    Build a stream of 10 instructions (addresses 0x1000 through 0x1024,
    stepping by 4):
        opcode="MOV", operand="R1, R2"  for all of them.

    Implement a KprobeSimulator class with:
      - register_probe(addr, pre_handler, post_handler):
            Save the original opcode at addr, replace it with "INT3".
            Store the handlers.
      - execute(instruction_stream):
            Walk the stream. For each instruction:
              - If opcode is "INT3" and a probe is registered at that addr:
                  1. Call pre_handler(addr) -- increment a pre_count
                  2. Single-step: execute the saved original instruction
                     (just record it in a single_step_log as
                     {"addr": addr, "original_opcode": str})
                  3. Call post_handler(addr) -- increment a post_count
              - Otherwise: normal execution (increment exec_count)
      - unregister_probe(addr):
            Restore the original opcode. Remove handlers.

    Steps:
      1. Create the instruction stream.
      2. Register probes at 0x1000, 0x1010, and 0x1020.
      3. Execute the stream (simulating one pass).
      4. Unregister the probe at 0x1010.
      5. Execute the stream again.

    Return a dict with:
      "pre_handler_hits":   total pre_handler calls across both runs
      "post_handler_hits":  total post_handler calls across both runs
      "single_step_count":  len(single_step_log) across both runs
      "normal_exec_count":  total normal executions across both runs
      "restored_opcode_at_0x1010": the opcode at addr 0x1010 after
                                    unregistration (should be "MOV")

    TODO: Implement the kprobe simulation.
    """
    pass


# =============================================================================
# EXERCISE 2: Tracing Overhead Comparison
# =============================================================================
def exercise_2() -> dict:
    """Compare overhead of different tracing mechanisms using Python analogues.

    Define a target function:
        def target(n):
            return n * n + 1

    Measure per-call overhead for 4 approaches, each calling target()
    50,000 times:

    1. "baseline": No tracing at all. Just call target(i) in a loop.

    2. "settrace" (analogous to kprobes -- per-instruction overhead):
       Use sys.settrace() with a trace function that counts "call"
       events. After the loop, call sys.settrace(None).

    3. "setprofile" (analogous to ftrace -- per-call/return overhead):
       Use sys.setprofile() with a profile function that counts "call"
       events. After the loop, call sys.setprofile(None).

    4. "decorator" (analogous to tracepoints -- compiled-in hooks):
       Wrap target with a decorator that increments a counter on each
       call. No sys.settrace/setprofile needed.

    For each approach, measure total wall-clock time using
    time.perf_counter_ns().

    Return a dict mapping approach name -> {
        "total_ns": int,          # total time for all calls
        "per_call_ns": float,     # total_ns / 50000
        "overhead_ns": float,     # per_call_ns - baseline per_call_ns
        "trace_events": int       # number of trace events counted
                                  #   (0 for baseline, count for others)
    }

    Note: overhead_ns for "baseline" should be 0.0.

    TODO: Implement the overhead comparison.
    """
    pass


# =============================================================================
# EXERCISE 3: Function-Graph Tracer
# =============================================================================
def exercise_3() -> list:
    """Build a function_graph-style tracer using sys.settrace.

    Create a tracer that records function call/return events with:
      - depth (nesting level, starting at 0)
      - function name
      - event type ("call" or "return")
      - timestamp_ns (time.perf_counter_ns())

    Define these nested functions to trace:
        def order_pipeline():
            validate_order()
            match_engine()

        def validate_order():
            check_risk_limits()
            check_margin()

        def check_risk_limits():
            pass  # leaf

        def check_margin():
            pass  # leaf

        def match_engine():
            find_counterparty()
            execute_trade()

        def find_counterparty():
            pass  # leaf

        def execute_trade():
            settle()

        def settle():
            pass  # leaf

    Install a sys.settrace handler that:
      - On "call" events: records {"event": "call", "func": name,
        "depth": current_depth, "ts_ns": timestamp}, then increments
        depth.
      - On "return" events: decrements depth, then records
        {"event": "return", "func": name, "depth": current_depth,
        "ts_ns": timestamp}.
      - Only traces functions whose names are in the set of functions
        defined above (filter out internal/other functions).

    Call order_pipeline() with the tracer active, then disable it.

    Return the trace log: a list of dicts in chronological order, each
    with keys "event", "func", "depth", "ts_ns".

    Expected call sequence (depth shown):
      0 call  order_pipeline
      1 call  validate_order
      2 call  check_risk_limits
      2 ret   check_risk_limits
      2 call  check_margin
      2 ret   check_margin
      1 ret   validate_order
      1 call  match_engine
      2 call  find_counterparty
      2 ret   find_counterparty
      2 call  execute_trade
      3 call  settle
      3 ret   settle
      2 ret   execute_trade
      1 ret   match_engine
      0 ret   order_pipeline

    TODO: Implement the function-graph tracer.
    """
    pass


# =============================================================================
# EXERCISE 4: HFT Latency Spike Detector
# =============================================================================
def exercise_4() -> dict:
    """Instrument a simulated trading pipeline to find latency spikes.

    Simulate a pipeline of 5 stages. Each stage is a function that
    sleeps for a duration (simulating work). Use random.Random(seed=99).

    Stage functions and their NORMAL latency (microseconds):
      - "parse_message":    rng.uniform(1.0, 3.0) us
      - "validate_order":   rng.uniform(2.0, 5.0) us
      - "risk_check":       rng.uniform(1.0, 4.0) us
      - "match_engine":     rng.uniform(3.0, 8.0) us
      - "send_execution":   rng.uniform(1.0, 3.0) us

    Run the pipeline 200 times. On iterations where (i % 47 == 0),
    inject a spike into "risk_check": multiply its latency by 50 (to
    simulate a cache miss or page fault).

    For each iteration, record the per-stage latencies (use
    time.perf_counter_ns around time.sleep(latency_us / 1e6) for each
    stage).

    After all iterations, analyze:
      - For each stage, compute: mean_us, p50_us, p99_us, max_us,
        stddev_us.
      - The "suspect" stage is the one with the highest
        (p99_us / p50_us) ratio -- this ratio reveals intermittent
        spikes even when the mean looks normal.

    Return a dict with:
      "stage_stats": dict mapping stage_name -> {
          "mean_us": float, "p50_us": float, "p99_us": float,
          "max_us": float, "stddev_us": float
      }
      "suspect_function": str   -- name of the stage with highest
                                   p99/p50 ratio
      "suspect_p99_p50_ratio": float -- the ratio itself
      "spike_iterations": list[int] -- which iterations had the spike

    TODO: Implement the latency spike detector.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1() -> dict:
    """Simulate the full kprobe lifecycle."""

    class KprobeSimulator:
        def __init__(self):
            self.probes = {}          # addr -> {original_opcode, pre, post}
            self.pre_count = 0
            self.post_count = 0
            self.single_step_log = []
            self.normal_exec_count = 0

        def register_probe(self, addr, stream, pre_handler, post_handler):
            # Save original opcode and replace with INT3
            for instr in stream:
                if instr["addr"] == addr:
                    self.probes[addr] = {
                        "original_opcode": instr["opcode"],
                        "original_operand": instr["operand"],
                        "pre": pre_handler,
                        "post": post_handler,
                    }
                    instr["opcode"] = "INT3"
                    instr["operand"] = ""
                    break

        def unregister_probe(self, addr, stream):
            if addr in self.probes:
                info = self.probes.pop(addr)
                for instr in stream:
                    if instr["addr"] == addr:
                        instr["opcode"] = info["original_opcode"]
                        instr["operand"] = info["original_operand"]
                        break

        def execute(self, stream):
            for instr in stream:
                addr = instr["addr"]
                if instr["opcode"] == "INT3" and addr in self.probes:
                    probe = self.probes[addr]
                    # 1. Pre-handler
                    probe["pre"](addr)
                    self.pre_count += 1
                    # 2. Single-step the original instruction
                    self.single_step_log.append({
                        "addr": addr,
                        "original_opcode": probe["original_opcode"],
                    })
                    # 3. Post-handler
                    probe["post"](addr)
                    self.post_count += 1
                else:
                    # Normal execution
                    self.normal_exec_count += 1

    # Build instruction stream: 10 instructions at 0x1000..0x1024 step 4
    stream = []
    for i in range(10):
        stream.append({
            "addr": 0x1000 + i * 4,
            "opcode": "MOV",
            "operand": "R1, R2",
        })

    sim = KprobeSimulator()
    handler_log = {"pre": [], "post": []}

    def pre_handler(addr):
        handler_log["pre"].append(addr)

    def post_handler(addr):
        handler_log["post"].append(addr)

    # Register probes at 0x1000, 0x1010, 0x1020
    sim.register_probe(0x1000, stream, pre_handler, post_handler)
    sim.register_probe(0x1010, stream, pre_handler, post_handler)
    sim.register_probe(0x1020, stream, pre_handler, post_handler)

    # First execution pass
    sim.execute(stream)

    # Unregister probe at 0x1010
    sim.unregister_probe(0x1010, stream)

    # Find opcode at 0x1010 after unregistration
    restored_opcode = None
    for instr in stream:
        if instr["addr"] == 0x1010:
            restored_opcode = instr["opcode"]
            break

    # Second execution pass (only 2 probes active now)
    sim.execute(stream)

    return {
        "pre_handler_hits": sim.pre_count,       # 3 + 2 = 5
        "post_handler_hits": sim.post_count,      # 3 + 2 = 5
        "single_step_count": len(sim.single_step_log),  # 3 + 2 = 5
        "normal_exec_count": sim.normal_exec_count,      # 7 + 8 = 15
        "restored_opcode_at_0x1010": restored_opcode,     # "MOV"
    }


def solution_2() -> dict:
    """Compare overhead of different tracing mechanisms."""
    CALL_COUNT = 50_000

    def target(n):
        return n * n + 1

    # --- Baseline: no tracing ---
    t0 = time.perf_counter_ns()
    for i in range(CALL_COUNT):
        target(i)
    baseline_ns = time.perf_counter_ns() - t0
    baseline_per_call = baseline_ns / CALL_COUNT

    # --- sys.settrace (kprobe analogue) ---
    settrace_events = [0]

    def trace_func(frame, event, arg):
        if event == "call":
            settrace_events[0] += 1
        return trace_func

    sys.settrace(trace_func)
    t0 = time.perf_counter_ns()
    for i in range(CALL_COUNT):
        target(i)
    settrace_ns = time.perf_counter_ns() - t0
    sys.settrace(None)
    settrace_count = settrace_events[0]

    # --- sys.setprofile (ftrace analogue) ---
    setprofile_events = [0]

    def profile_func(frame, event, arg):
        if event == "call":
            setprofile_events[0] += 1

    sys.setprofile(profile_func)
    t0 = time.perf_counter_ns()
    for i in range(CALL_COUNT):
        target(i)
    setprofile_ns = time.perf_counter_ns() - t0
    sys.setprofile(None)
    setprofile_count = setprofile_events[0]

    # --- Decorator (tracepoint analogue) ---
    decorator_events = [0]

    def tracepoint_decorator(func):
        def wrapper(*args, **kwargs):
            decorator_events[0] += 1
            return func(*args, **kwargs)
        return wrapper

    traced_target = tracepoint_decorator(target)
    t0 = time.perf_counter_ns()
    for i in range(CALL_COUNT):
        traced_target(i)
    decorator_ns = time.perf_counter_ns() - t0
    decorator_count = decorator_events[0]

    return {
        "baseline": {
            "total_ns": baseline_ns,
            "per_call_ns": round(baseline_per_call, 2),
            "overhead_ns": 0.0,
            "trace_events": 0,
        },
        "settrace": {
            "total_ns": settrace_ns,
            "per_call_ns": round(settrace_ns / CALL_COUNT, 2),
            "overhead_ns": round(settrace_ns / CALL_COUNT - baseline_per_call, 2),
            "trace_events": settrace_count,
        },
        "setprofile": {
            "total_ns": setprofile_ns,
            "per_call_ns": round(setprofile_ns / CALL_COUNT, 2),
            "overhead_ns": round(setprofile_ns / CALL_COUNT - baseline_per_call, 2),
            "trace_events": setprofile_count,
        },
        "decorator": {
            "total_ns": decorator_ns,
            "per_call_ns": round(decorator_ns / CALL_COUNT, 2),
            "overhead_ns": round(decorator_ns / CALL_COUNT - baseline_per_call, 2),
            "trace_events": decorator_count,
        },
    }


def solution_3() -> list:
    """Build a function_graph-style tracer using sys.settrace."""

    # Define the functions to trace
    def settle():
        pass

    def execute_trade():
        settle()

    def find_counterparty():
        pass

    def match_engine():
        find_counterparty()
        execute_trade()

    def check_risk_limits():
        pass

    def check_margin():
        pass

    def validate_order():
        check_risk_limits()
        check_margin()

    def order_pipeline():
        validate_order()
        match_engine()

    traced_names = {
        "order_pipeline", "validate_order", "check_risk_limits",
        "check_margin", "match_engine", "find_counterparty",
        "execute_trade", "settle",
    }

    trace_log = []
    depth = [0]

    def tracer(frame, event, arg):
        name = frame.f_code.co_name
        if name not in traced_names:
            return tracer
        ts = time.perf_counter_ns()
        if event == "call":
            trace_log.append({
                "event": "call",
                "func": name,
                "depth": depth[0],
                "ts_ns": ts,
            })
            depth[0] += 1
        elif event == "return":
            depth[0] -= 1
            trace_log.append({
                "event": "return",
                "func": name,
                "depth": depth[0],
                "ts_ns": ts,
            })
        return tracer

    sys.settrace(tracer)
    order_pipeline()
    sys.settrace(None)

    return trace_log


def solution_4() -> dict:
    """Instrument a simulated trading pipeline to find latency spikes."""
    import math

    rng = random.Random(99)

    stage_names = [
        "parse_message",
        "validate_order",
        "risk_check",
        "match_engine",
        "send_execution",
    ]

    # Normal latency ranges in microseconds
    latency_ranges = {
        "parse_message":  (1.0, 3.0),
        "validate_order": (2.0, 5.0),
        "risk_check":     (1.0, 4.0),
        "match_engine":   (3.0, 8.0),
        "send_execution": (1.0, 3.0),
    }

    # Collect per-stage latencies across all iterations
    stage_latencies = {name: [] for name in stage_names}
    spike_iterations = []

    for iteration in range(200):
        is_spike = (iteration % 47 == 0)
        if is_spike:
            spike_iterations.append(iteration)

        for stage in stage_names:
            lo, hi = latency_ranges[stage]
            latency_us = rng.uniform(lo, hi)

            # Inject spike into risk_check
            if is_spike and stage == "risk_check":
                latency_us *= 50

            # Sleep and measure actual wall-clock time
            t0 = time.perf_counter_ns()
            time.sleep(latency_us / 1e6)
            elapsed_ns = time.perf_counter_ns() - t0
            elapsed_us = elapsed_ns / 1000.0

            stage_latencies[stage].append(elapsed_us)

    # Compute stats for each stage
    stage_stats = {}
    for name in stage_names:
        lats = stage_latencies[name]
        sorted_lats = sorted(lats)
        n = len(sorted_lats)
        p50 = sorted_lats[int(math.ceil(0.50 * n)) - 1]
        p99 = sorted_lats[int(math.ceil(0.99 * n)) - 1]
        stage_stats[name] = {
            "mean_us": round(statistics.mean(lats), 2),
            "p50_us": round(p50, 2),
            "p99_us": round(p99, 2),
            "max_us": round(max(lats), 2),
            "stddev_us": round(statistics.stdev(lats), 2),
        }

    # Find suspect: highest p99/p50 ratio
    suspect = None
    max_ratio = 0.0
    for name, stats in stage_stats.items():
        if stats["p50_us"] > 0:
            ratio = stats["p99_us"] / stats["p50_us"]
        else:
            ratio = 0.0
        if ratio > max_ratio:
            max_ratio = ratio
            suspect = name

    return {
        "stage_stats": stage_stats,
        "suspect_function": suspect,
        "suspect_p99_p50_ratio": round(max_ratio, 2),
        "spike_iterations": spike_iterations,
    }


# =====================================================================
# MAIN -- run solutions as demos
# =====================================================================
if __name__ == "__main__":
    print("\n" + "=" * 65)
    print("  EXERCISE -- BONUS 05: DYNAMIC INSTRUMENTATION")
    print("=" * 65)

    # -- Exercise 1 demo --
    print("\n--- Exercise 1: Simulated Kprobe Mechanism ---")
    kprobe = solution_1()
    print(f"  Pre-handler hits:        {kprobe['pre_handler_hits']}")
    print(f"  Post-handler hits:       {kprobe['post_handler_hits']}")
    print(f"  Single-step executions:  {kprobe['single_step_count']}")
    print(f"  Normal executions:       {kprobe['normal_exec_count']}")
    print(f"  Opcode at 0x1010 after unregister: "
          f"{kprobe['restored_opcode_at_0x1010']}")

    # -- Exercise 2 demo --
    print("\n--- Exercise 2: Tracing Overhead Comparison ---")
    overheads = solution_2()
    print(f"  {'Mechanism':<14} {'Total (ms)':<14} {'Per-call (ns)':<16} "
          f"{'Overhead (ns)':<16} {'Events'}")
    print(f"  {'-'*14} {'-'*14} {'-'*16} {'-'*16} {'-'*8}")
    for name in ["baseline", "settrace", "setprofile", "decorator"]:
        info = overheads[name]
        print(f"  {name:<14} {info['total_ns']/1e6:<14.2f} "
              f"{info['per_call_ns']:<16.1f} "
              f"{info['overhead_ns']:<16.1f} {info['trace_events']}")

    # -- Exercise 3 demo --
    print("\n--- Exercise 3: Function-Graph Tracer ---")
    trace_log = solution_3()
    for entry in trace_log:
        indent = "  " * entry["depth"]
        arrow = "->" if entry["event"] == "call" else "<-"
        print(f"  {indent}{arrow} {entry['func']}")

    # -- Exercise 4 demo --
    print("\n--- Exercise 4: HFT Latency Spike Detector ---")
    spike_result = solution_4()
    print(f"  {'Stage':<18} {'Mean (us)':<12} {'P50 (us)':<12} "
          f"{'P99 (us)':<12} {'Max (us)':<12} {'Stddev'}")
    print(f"  {'-'*18} {'-'*12} {'-'*12} {'-'*12} {'-'*12} {'-'*8}")
    for name, stats in spike_result["stage_stats"].items():
        print(f"  {name:<18} {stats['mean_us']:<12.1f} "
              f"{stats['p50_us']:<12.1f} {stats['p99_us']:<12.1f} "
              f"{stats['max_us']:<12.1f} {stats['stddev_us']:<8.1f}")
    print(f"\n  Suspect function: {spike_result['suspect_function']}")
    print(f"  P99/P50 ratio:    {spike_result['suspect_p99_p50_ratio']:.1f}x")
    print(f"  Spike iterations: {spike_result['spike_iterations']}")

    print("\n" + "=" * 65)
    print("  ALL DEMOS COMPLETE")
    print("=" * 65 + "\n")
