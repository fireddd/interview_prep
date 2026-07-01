#!/usr/bin/env python3
"""
Structured Debugging Playbook for HFT Systems
===============================================

Cross-curriculum supplement covering systematic debugging methodology
for systems/infrastructure interview questions.

Firms like Jane Street, HRT, and QRT frequently ask "how would you
debug X" questions.  This playbook provides a structured framework.

=============================================================================
1. SYMPTOM CATEGORIZATION
=============================================================================

    Category         Typical Manifestation          First Tool
    ───────────────  ─────────────────────────────  ──────────────────
    Latency spike    p99 jumps, tail latency grows  perf record / sched
    Packet loss      Gaps in sequence numbers       ethtool -S / ss -s
    Throughput drop  Messages/sec falls             perf top / vmstat
    CPU spike        Core pegged at 100%            top → perf record
    Memory leak      RSS grows over hours           /proc/meminfo / pmap
    Jitter           Periodic latency spikes        cyclictest / ftrace

=============================================================================
2. TOOL HIERARCHY PER SYMPTOM
=============================================================================

    LATENCY SPIKE:
    ┌──────────────────────────────────────────────────────────┐
    │  1. perf record -g -p <pid>   → flamegraph              │
    │     (Where is CPU time spent? Hot function?)             │
    │  2. perf sched record/latency                            │
    │     (Is the thread being preempted? By what?)            │
    │  3. cyclictest --mlockall -p80 -i200                     │
    │     (Is the OS/kernel introducing jitter?)               │
    │  4. ftrace (function_graph tracer)                       │
    │     (Exact function call sequence and timing)            │
    │  5. perf c2c (cache-to-cache transfers)                  │
    │     (False sharing between cores?)                       │
    └──────────────────────────────────────────────────────────┘

    PACKET LOSS:
    ┌──────────────────────────────────────────────────────────┐
    │  1. ethtool -S eth0 | grep -i drop                      │
    │     (NIC-level drops? Ring buffer overflow?)             │
    │  2. ss -s / netstat -su                                  │
    │     (Socket receive buffer overflows? UDP drops?)        │
    │  3. cat /proc/net/snmp | grep Udp                       │
    │     (RcvbufErrors = kernel dropped before app read)      │
    │  4. tcpdump -i eth0 -c 1000 'udp port 12345'            │
    │     (Are packets arriving at the NIC at all?)            │
    │  5. Check SO_RCVBUF size, net.core.rmem_max              │
    └──────────────────────────────────────────────────────────┘

    CPU SPIKE:
    ┌──────────────────────────────────────────────────────────┐
    │  1. top -H -p <pid>                                      │
    │     (Which thread? User vs kernel time?)                 │
    │  2. perf top -p <pid>                                    │
    │     (Live: which function is hottest?)                   │
    │  3. perf record -g -p <pid> -- sleep 10                  │
    │     (Capture profile → flamegraph for deeper analysis)   │
    │  4. strace -c -p <pid>                                   │
    │     (Excessive syscalls? Which ones?)                    │
    │  5. perf stat -e cache-misses,LLC-load-misses -p <pid>   │
    │     (Cache miss storm causing CPU stall?)                │
    └──────────────────────────────────────────────────────────┘

    MEMORY LEAK / GROWTH:
    ┌──────────────────────────────────────────────────────────┐
    │  1. cat /proc/<pid>/status | grep VmRSS                 │
    │     (Confirm growth. How fast?)                          │
    │  2. pmap -x <pid> | sort -k3 -n | tail                  │
    │     (Which mappings are growing?)                        │
    │  3. numastat <pid>                                       │
    │     (NUMA node distribution. Wrong-node growth?)         │
    │  4. perf mem record -p <pid>                             │
    │     (Where are allocations happening?)                   │
    │  5. valgrind --tool=massif ./program                     │
    │     (Heap profiler with allocation stacks)               │
    └──────────────────────────────────────────────────────────┘

=============================================================================
3. ELIMINATION METHODOLOGY
=============================================================================

    Binary search the problem space:

    1. REPRODUCE: Can you trigger it reliably? If intermittent, correlate
       with time, load, market hours, other system events.

    2. ISOLATE LAYER: Is it hardware, OS, network, or application?
       - Hardware: check dmesg, MCE logs, NIC counters
       - OS: check kernel logs, scheduler, interrupts
       - Network: check packet captures, socket stats
       - Application: check application logs, profiling

    3. BISECT IN TIME: When did it start? Correlate with:
       - Deployments (code change?)
       - Config changes (sysctl, NIC settings?)
       - Kernel updates
       - Market conditions (volume spike?)

    4. BISECT IN SPACE: Which component?
       - Disable components one at a time
       - Add timestamps at each pipeline stage
       - Check if issue follows a specific symbol/instrument

    5. FORM HYPOTHESIS → TEST → CONFIRM/REJECT

    Decision tree:
                    Symptom
                      │
            ┌─────────┼──────────┐
            ▼         ▼          ▼
         Latency   Throughput   Memory
            │         │          │
       ┌────┴────┐    │     ┌───┴───┐
       ▼         ▼    ▼     ▼       ▼
    Constant  Spiky  Low   Growing  High
       │        │     │      │       │
    Profile  Check  Check  Track   Check
    code    sched  lock   allocs  NUMA
            irqs   contnt         node

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "p99 latency spiked from 5us to 50us. Walk me through debugging."
    [Jane Street] [HRT]
A1: 1. When did it start? Check deployment logs, kernel updates, config
       changes. Correlate with time-of-day (market open = more volume).
    2. Is it continuous or periodic? If periodic (e.g., every 10s),
       suspect a scheduled task: timer interrupt, THP compaction,
       RCU grace period, or a cron job.
    3. perf sched: is the trading thread being preempted? By what?
       Check for rogue kernel threads on isolated cores.
    4. perf record → flamegraph: new hot function? Memory allocation
       in the hot path?
    5. Check NUMA: numastat — any numa_miss events? Thread migrated
       to wrong node?
    6. perf c2c: false sharing introduced by recent code change?

Q2: "We're losing 0.1% of market data packets. How do you investigate?"
    [HRT] [QRT]
A2: 1. ethtool -S: check rx_dropped, rx_missed_errors at NIC level.
       If drops here → ring buffer too small (ethtool -G to increase).
    2. ss -s / /proc/net/snmp Udp.RcvbufErrors: kernel dropping before
       app reads? Increase SO_RCVBUF and net.core.rmem_max.
    3. Application gap detection: which sequence numbers are missing?
       Bursty or random? If bursty → CPU can't keep up during peak.
    4. Check if consumer thread is being preempted (perf sched).
    5. Check IRQ affinity: NIC IRQ should be on same core as consumer
       thread, or at least same NUMA node.

Q3: "Thread shows 100% CPU but throughput is low. What's happening?"
    [Jane Street] [QRT]
A3: Classic symptoms of either: (a) spin-waiting on a lock or CAS retry
    loop, (b) cache miss storm, or (c) false sharing.
    1. perf top: is the hot function a lock acquire or CAS loop?
    2. perf stat cache-misses, LLC-load-misses: high cache miss rate?
    3. perf c2c: false sharing between this thread and another?
    4. strace -c: excessive syscalls (e.g., futex from lock contention)?
    5. Check if the thread is doing useful work or burning cycles waiting.

Q4: "Process works fine for 6 hours then performance degrades."  [HRT]
A4: Time-dependent degradation usually means: (a) memory fragmentation
    or leak, (b) hash table degradation (poor load factor), (c) log
    buffer filling up, or (d) THP compaction pressure.
    1. Track RSS over time: growing? (leak or fragmentation)
    2. Check /proc/vmstat compact_stall: THP compaction pausing threads?
    3. Application: any unbounded data structures? (growing maps/lists)
    4. Check if GC (in managed languages) is kicking in more frequently.
    5. JIT: check if code cache is being invalidated/recompiled.
"""

import collections
import time


DEBUGGING_SCENARIOS = [
    {
        "title": "p99 Latency Spike at Market Open",
        "symptoms": ["p99 latency jumped from 5us to 50us", "Started at 9:30 AM",
                      "Affects all symbols equally"],
        "investigation": [
            "Check if volume spike correlates (market open = 10x normal volume)",
            "perf sched: check if trading thread is being preempted",
            "Check NIC ring buffer: ethtool -S for rx_missed_errors",
            "Increase SO_RCVBUF, enable busy_poll (net.core.busy_poll=50)",
            "If still bad: move to DPDK or increase ring buffer size",
        ],
        "root_cause": "NIC receive ring buffer overflow during volume spike, "
                      "causing packet retransmission and processing delays",
        "fix": "Increase ring buffer (ethtool -G eth0 rx 4096), "
               "enable busy polling, consider DPDK for sustained high throughput",
    },
    {
        "title": "0.1% Market Data Packet Loss",
        "symptoms": ["Sequence number gaps in feed", "~100 gaps per 100K messages",
                      "Gaps are clustered, not random"],
        "investigation": [
            "ethtool -S eth0 | grep drop → NIC-level drops?",
            "ss -s → socket buffer overflows?",
            "/proc/net/snmp → UdpInErrors count increasing?",
            "Check consumer thread CPU affinity and preemption",
            "Check IRQ affinity vs consumer core (same NUMA node?)",
        ],
        "root_cause": "Consumer thread interrupted by timer IRQ on isolated core, "
                      "causing socket buffer overflow during burst",
        "fix": "Move timer IRQs off isolated cores (irqbalance --banirq), "
               "increase SO_RCVBUF to 16MB",
    },
    {
        "title": "Orders Arriving in Bursts",
        "symptoms": ["Orders sent every 100us but arrive in groups of 5-10",
                      "Exchange reports burst pattern"],
        "investigation": [
            "Check if Nagle's algorithm is enabled (TCP_NODELAY missing?)",
            "Check socket send buffer behavior",
            "Trace order timestamps: is the app producing evenly?",
            "Network capture: are packets batched at kernel level?",
            "Check for GRO/GSO offloading batching small packets",
        ],
        "root_cause": "TCP_NODELAY not set on exchange connection, "
                      "Nagle's algorithm coalescing small order messages",
        "fix": "Set TCP_NODELAY on the socket, consider UDP for order flow "
               "if exchange supports it",
    },
    {
        "title": "100% CPU But Low Throughput",
        "symptoms": ["Trading thread at 100% CPU utilization",
                      "Message processing rate is only 10K/sec (should be 500K/sec)"],
        "investigation": [
            "perf top: identify hot function",
            "If hot function is lock-related: check lock contention",
            "perf stat LLC-load-misses: cache miss rate?",
            "perf c2c: false sharing between cores?",
            "strace -c: excessive syscall overhead?",
        ],
        "root_cause": "False sharing: statistics counters for two threads packed "
                      "into adjacent memory, causing L1 cache line bouncing",
        "fix": "Pad per-thread statistics to cache line boundaries (64 bytes), "
               "or use __attribute__((aligned(64))) in C/C++",
    },
    {
        "title": "Memory Growing 1MB/Hour",
        "symptoms": ["RSS increases steadily", "No obvious OOM but concerning trend",
                      "1MB/hour = 24MB/day = 720MB/month"],
        "investigation": [
            "Track /proc/<pid>/status VmRSS over time",
            "pmap -x <pid>: which mappings are growing?",
            "If heap: instrument allocator (jemalloc stats / tcmalloc profiler)",
            "Check for unbounded caches or maps (connection pool, order history?)",
            "Check if entries are ever evicted/freed",
        ],
        "root_cause": "Order history map never evicts completed orders, "
                      "growing by ~1000 orders/hour × 1KB each",
        "fix": "Add LRU eviction policy or time-based expiry to order history, "
               "archive completed orders to disk",
    },
    {
        "title": "Periodic 100us Spikes Every 10 Seconds",
        "symptoms": ["Latency is usually 3us", "Every ~10 seconds, a spike to 100us",
                      "Extremely regular periodicity"],
        "investigation": [
            "Correlate with /proc/interrupts: timer IRQ on this core?",
            "Check nohz_full status: is tick still running?",
            "ftrace: what kernel functions run during the spike?",
            "Check for jitter sources: RCU callbacks, workqueue, kcompactd",
            "cyclictest to measure OS-level jitter independently",
        ],
        "root_cause": "Scheduler tick not fully disabled on isolated core "
                      "(nohz_full not set, or RCU callback still scheduled)",
        "fix": "Add core to nohz_full and rcu_nocbs boot parameters, "
               "verify with /sys/kernel/debug/tracing",
    },
    {
        "title": "Feed Handler Throughput Drop After Kernel Upgrade",
        "symptoms": ["Throughput dropped 20% after kernel 5.10 → 6.1 upgrade",
                      "No application code changes"],
        "investigation": [
            "Check if DPDK driver changed (driver version mismatch?)",
            "Compare sysctl settings (some defaults change between versions)",
            "perf stat: compare IPC (instructions per cycle) before/after",
            "Check if CPU frequency scaling policy changed (schedutil vs performance)",
            "Check for new security mitigations (Spectre/Meltdown variants)",
        ],
        "root_cause": "New kernel enabled additional Spectre mitigations by default "
                      "(IBRS, STIBP), adding overhead to syscalls and context switches",
        "fix": "If acceptable risk: mitigations=off for isolated trading cores. "
               "Otherwise: reduce syscalls in hot path (io_uring, DPDK)",
    },
    {
        "title": "Strategy Signals Correct But Orders Arrive Late",
        "symptoms": ["Signal generation timestamp is on time",
                      "Exchange reports order arrival 50us later than expected"],
        "investigation": [
            "Timestamp at each pipeline stage to find the bottleneck",
            "Check order serialization: is FIX string formatting slow?",
            "Check TCP send path: is the kernel batching? Check tcp_notsent_lowat",
            "Check NIC TX: ethtool -S tx_queue_* for TX ring congestion",
            "Network: measure RTT to exchange (ping or TCP timestamp)",
        ],
        "root_cause": "FIX message serialization doing string concatenation "
                      "in a loop instead of pre-formatted templates",
        "fix": "Pre-allocate FIX message buffers with template fields, "
               "only fill in variable values at send time",
    },
    {
        "title": "Process Performance Degrades After 6 Hours",
        "symptoms": ["Latency gradually increases over 6 hours",
                      "Restaring the process fixes it temporarily"],
        "investigation": [
            "Track RSS: memory leak?",
            "Check THP: /proc/vmstat compact_stall increasing?",
            "Application data structures: hash table load factor growing?",
            "Log files: disk I/O increasing as logs grow?",
            "Python-specific: GC pause times increasing with object count?",
        ],
        "root_cause": "Python garbage collector runs more frequently as "
                      "long-lived object count grows, causing periodic pauses",
        "fix": "Disable GC for latency-critical threads (gc.disable()), "
               "use object pools to reduce allocation, or switch critical "
               "path to C extension",
    },
    {
        "title": "UDP Receive Buffer Overflow Under Load",
        "symptoms": ["netstat -su shows increasing 'receive buffer errors'",
                      "Application sees sequence gaps during high-volume periods"],
        "investigation": [
            "Check SO_RCVBUF: setsockopt value vs net.core.rmem_max cap",
            "Check consumer processing time: can it keep up at peak rate?",
            "Is consumer doing any blocking I/O (logging, disk write)?",
            "Check if multiple sockets compete for same core",
            "Measure time between recvfrom() calls",
        ],
        "root_cause": "SO_RCVBUF capped at 212992 bytes (kernel default rmem_max), "
                      "not enough for 500K msg/sec bursts. Consumer also doing "
                      "synchronous log writes between reads",
        "fix": "Increase net.core.rmem_max to 16MB, set SO_RCVBUF to 8MB, "
               "move logging to a separate thread with a ring buffer",
    },
]


class SymptomAnalyzer:
    """Recommend debugging tools based on symptoms."""

    TOOL_MAP = {
        "latency": [
            ("perf record -g -p <pid>", "CPU profile → flamegraph for hot functions"),
            ("perf sched record", "Check if thread is being preempted"),
            ("cyclictest", "Measure OS-level scheduling jitter"),
            ("ftrace", "Detailed kernel function timing"),
            ("perf c2c", "Detect false sharing between cores"),
        ],
        "packet_loss": [
            ("ethtool -S <iface>", "NIC-level drop counters"),
            ("ss -s", "Socket-level statistics and buffer usage"),
            ("/proc/net/snmp", "Kernel UDP/TCP drop counters"),
            ("tcpdump", "Verify packets arriving at NIC"),
            ("Check SO_RCVBUF", "Socket receive buffer size"),
        ],
        "cpu": [
            ("top -H -p <pid>", "Per-thread CPU usage, user vs kernel"),
            ("perf top -p <pid>", "Live hottest functions"),
            ("perf record → flamegraph", "Detailed CPU profile"),
            ("strace -c -p <pid>", "Syscall overhead breakdown"),
            ("perf stat cache-misses", "Cache miss rate"),
        ],
        "memory": [
            ("/proc/<pid>/status VmRSS", "Current resident memory size"),
            ("pmap -x <pid>", "Per-mapping memory breakdown"),
            ("numastat <pid>", "NUMA node distribution"),
            ("jemalloc/tcmalloc profiler", "Allocation site tracking"),
            ("valgrind --tool=massif", "Heap profiling with stacks"),
        ],
        "jitter": [
            ("cyclictest --mlockall -p80", "Measure OS scheduling jitter"),
            ("/proc/interrupts", "Check IRQ distribution per core"),
            ("ftrace function_graph", "Kernel function timing"),
            ("Check nohz_full, rcu_nocbs", "Verify tick offloading"),
            ("perf sched", "Scheduling events and preemptions"),
        ],
    }

    @classmethod
    def analyze(cls, symptom_category):
        tools = cls.TOOL_MAP.get(symptom_category, [])
        return tools

    @classmethod
    def classify_symptoms(cls, description):
        description_lower = description.lower()
        scores = {}
        keywords = {
            "latency": ["latency", "slow", "delay", "p99", "spike", "us ", "microsecond"],
            "packet_loss": ["packet", "loss", "drop", "gap", "missing", "sequence"],
            "cpu": ["cpu", "100%", "utilization", "throughput", "pegged"],
            "memory": ["memory", "leak", "rss", "growing", "oom", "allocation"],
            "jitter": ["jitter", "periodic", "every.*second", "spike.*regular"],
        }
        for category, words in keywords.items():
            scores[category] = sum(1 for w in words if w in description_lower)
        best = max(scores, key=scores.get) if any(scores.values()) else "latency"
        return best


def demo_symptom_analysis():
    print("=" * 70)
    print("DEMO 1: Symptom Analysis and Tool Recommendations")
    print("=" * 70)

    test_descriptions = [
        "p99 latency spiked from 5us to 50us at market open",
        "Losing 0.1% of market data packets during peak hours",
        "Thread CPU at 100% but message throughput is very low",
        "RSS memory growing by 1MB per hour steadily",
        "Periodic 100us latency spikes every 10 seconds exactly",
    ]

    for desc in test_descriptions:
        category = SymptomAnalyzer.classify_symptoms(desc)
        tools = SymptomAnalyzer.analyze(category)
        print(f"\n  Symptom: \"{desc}\"")
        print(f"  Category: {category.upper()}")
        print(f"  Recommended tool sequence:")
        for i, (tool, reason) in enumerate(tools, 1):
            print(f"    {i}. {tool}")
            print(f"       → {reason}")
    print()


def demo_scenario_walkthrough():
    print("=" * 70)
    print("DEMO 2: Debugging Scenario Walkthroughs")
    print("=" * 70)

    for i, scenario in enumerate(DEBUGGING_SCENARIOS[:5], 1):
        print(f"\n  ── Scenario {i}: {scenario['title']} ──")
        print(f"  Symptoms:")
        for s in scenario["symptoms"]:
            print(f"    • {s}")
        print(f"  Investigation steps:")
        for j, step in enumerate(scenario["investigation"], 1):
            print(f"    {j}. {step}")
        print(f"  Root cause: {scenario['root_cause']}")
        print(f"  Fix: {scenario['fix']}")
    print()


def demo_binary_search_debugging():
    print("=" * 70)
    print("DEMO 3: Binary Search Debugging Methodology")
    print("=" * 70)

    pipeline = [
        ("NIC RX", 1.5, False),
        ("Parser", 1.0, False),
        ("Book Update", 0.8, False),
        ("Signal Calc", 15.0, True),
        ("Risk Check", 0.5, False),
        ("Order TX", 1.2, False),
    ]

    print("\n  Problem: End-to-end latency is 20us, expected 6us")
    print("  Binary search through the pipeline stages:\n")

    print("  Step 1: Measure halfway point")
    mid = len(pipeline) // 2
    first_half = sum(t for _, t, _ in pipeline[:mid])
    second_half = sum(t for _, t, _ in pipeline[mid:])
    print(f"    First half  (stages 1-{mid}): {first_half:.1f}us")
    print(f"    Second half (stages {mid + 1}-{len(pipeline)}): {second_half:.1f}us")
    slow_half = "first" if first_half > second_half else "second"
    print(f"    → {slow_half.upper()} half is slow, investigate there\n")

    print("  Step 2: Narrow within the slow half")
    if slow_half == "second":
        start, end = mid, len(pipeline)
    else:
        start, end = 0, mid

    for i in range(start, end):
        name, latency, is_bug = pipeline[i]
        marker = " ← ANOMALY!" if is_bug else ""
        print(f"    Stage {i + 1} ({name}): {latency:.1f}us"
              f" (expected ~1us){marker}")

    print(f"\n  Root cause found: Signal Calc taking 15us instead of ~2us")
    print(f"  Next: perf record on signal calc function to find hot spot\n")


if __name__ == "__main__":
    print("=" * 70)
    print("  STRUCTURED DEBUGGING PLAYBOOK FOR HFT SYSTEMS")
    print("=" * 70)
    print()
    demo_symptom_analysis()
    demo_scenario_walkthrough()
    demo_binary_search_debugging()

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
  1. CATEGORIZE first: latency, packet loss, CPU, memory, or jitter
  2. Follow the TOOL HIERARCHY for each category (don't jump to strace)
  3. BINARY SEARCH the problem space: bisect in time, then in space
  4. Always correlate with CHANGES: deployments, configs, kernel updates
  5. Know your NUMBERS: expected latency per component, normal cache miss
     rates, typical NIC drop rates under load
  6. For interviews: walk through your methodology step by step,
     explain WHY each tool before jumping to the next one
""")
