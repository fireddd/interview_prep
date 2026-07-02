"""
Exercise -- Day 7: Boot Process
=================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_07.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Which UEFI feature is MOST critical for reducing boot-to-trade latency
    in an HFT server compared to legacy BIOS?
    A) Secure Boot signature verification
    B) Support for GPT partition tables larger than 2TB
    C) Parallel driver initialization and direct 64-bit kernel handoff
    D) Built-in network stack for PXE booting

Q2: On a Linux HFT server, which kernel boot parameter combination correctly
    isolates CPUs 2-7 from the scheduler, disables timer ticks on those cores,
    and pre-allocates 1GB hugepages?
    A) isolcpus=2-7 nohz_full=2-7 hugepagesz=1G hugepages=4
    B) cpuset=2-7 notick=2-7 hugepages=1G:4
    C) isolcpus=2-7 nohz=2-7 hugepage_size=1G hugepage_count=4
    D) cpu_isolate=2-7 tickless=2-7 hugepagesz=1G hugepages=4

Q3: What is the primary purpose of initramfs during the Linux boot process?
    A) To provide a permanent root filesystem for the running system
    B) To load a temporary root filesystem with drivers needed to mount the
       real root filesystem
    C) To store kernel modules that are compiled into the kernel image
    D) To cache the bootloader configuration for faster subsequent boots

Q4: A trading service specifies After=network-online.target on a system using
    DPDK for kernel-bypass networking. What boot ordering problem can occur?
    A) systemd will refuse to start the service due to circular dependency
    B) network-online.target may be reached before DPDK binds NICs, so the
       trading app starts before its network interfaces are ready
    C) The service will always start before network-online.target
    D) DPDK services cannot be managed by systemd at all

Q5: During GRUB's Stage 1.5, what is loaded and why is this stage necessary?
    A) The kernel image, because Stage 1 cannot access the filesystem
    B) Filesystem drivers from the gap between MBR and first partition,
       allowing Stage 2 to read the boot partition's filesystem
    C) The initramfs image, because it must be loaded before the kernel
    D) UEFI runtime services, because GRUB must switch from real mode

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  Parallel init and 64-bit handoff skip BIOS sequential POST and
        real-to-protected mode transitions, saving seconds on boot.
Q2 = A  isolcpus removes cores from CFS, nohz_full disables timer ticks,
        hugepagesz/hugepages pre-alloc 1G pages. Others use fake params.
Q3 = B  initramfs is an in-memory FS with drivers (RAID, LVM, NVMe) to
        mount the real root, then pivot_root switches to it.
Q4 = B  DPDK is userspace; kernel network-online.target fires while DPDK
        still initializes. A custom DPDK-ready target is needed.
Q5 = B  Stage 1 (446 bytes in MBR) can't hold FS code. Stage 1.5 in the
        post-MBR gap loads FS drivers so Stage 2 can be read properly.
"""

import re
from collections import defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Boot Parameter Parser
# =============================================================================
def exercise_1(cmdline: str) -> dict:
    """Parse a kernel boot command line into a dict.

    Params are either key=value pairs or standalone flags (stored as True).
    Handle quoting: root=UUID="abc-123" -> {"root": "UUID=abc-123"}.
    Duplicates: if a key repeats, store values as a list.

    Example: "ro root=/dev/sda1 quiet isolcpus=2-7"
        -> {"ro": True, "root": "/dev/sda1", "quiet": True, "isolcpus": "2-7"}

    TODO: Implement the parser.
    """
    pass

# =============================================================================
# EXERCISE 2: Kernel Extension / Module Lister
# =============================================================================
SAMPLE_KEXTSTAT = """\
Index Refs Address            Size       Wired      Name (Version)
    1   92 0xffffff8000200000 0xc20000   0xc20000   com.apple.kpi.bsd (22.5.0)
    2   11 0xffffff8000e20000 0x30e0     0x30e0     com.apple.kpi.dsep (22.5.0)
    3    2 0xffffff8003a00000 0x8000     0x8000     com.apple.iokit.IOACPIFamily (1.4)
    4    7 0xffffff8003b00000 0x41000    0x41000    com.apple.iokit.IOPCIFamily (2.9)
    5    1 0xffffff8003c00000 0x9000     0x9000     com.apple.driver.AppleACPIPlatform (6.1)
    6    3 0xffffff8003d00000 0x1e000    0x1e000    com.apple.iokit.IONetworkingFamily (3.4)
    7    0 0xffffff8003e00000 0x5000     0x5000     com.apple.driver.AppleIntelE1000e (3.8.5)
"""

def exercise_2() -> list[dict]:
    """Parse SAMPLE_KEXTSTAT into a list of dicts with keys:
    index, refs, address, size (int from hex), wired, name, version.
    Return sorted by size descending.

    TODO: Implement the parser and sorter.
    """
    pass

# =============================================================================
# EXERCISE 3: Boot Timeline Analyzer
# =============================================================================
SAMPLE_BOOT_LOG = [
    "[    0.000] firmware: POST started",
    "[    1.200] firmware: hardware enumeration complete",
    "[    1.200] bootloader: GRUB Stage 1 loaded",
    "[    1.800] bootloader: kernel image loaded",
    "[    1.800] kernel: decompressing kernel image",
    "[    2.100] kernel: initializing memory subsystem",
    "[    3.500] kernel: PCI bus enumeration complete",
    "[    3.500] initramfs: loading initial ramdisk",
    "[    4.000] initramfs: mounting root filesystem",
    "[    4.000] systemd: systemd PID 1 running",
    "[    5.200] systemd: network-online.target reached",
    "[    6.800] systemd: trading-gateway.service started",
    "[    7.100] systemd: multi-user.target reached",
]

def exercise_3(log_lines: list[str]) -> dict:
    """Analyze boot log to build timeline and find bottlenecks.

    Log format: "[  SECONDS] stage_name: message"

    Return: {"stages": [{"name", "start", "end", "duration"}...],
             "total_time": float, "bottleneck": str (longest stage name)}

    TODO: Parse the log lines and compute the timeline.
    """
    pass

# =============================================================================
# EXERCISE 4: HFT Boot Configuration Generator
# =============================================================================
def exercise_4(isolated_cpus, hugepage_size_gb, hugepage_count, extra_params=None):
    """Generate an optimized Linux kernel cmdline string for HFT.

    Parameters to include: isolcpus, nohz_full, rcu_nocbs (all use cpu_list),
    hugepagesz=<size>G, hugepages=<count>, transparent_hugepage=never,
    skew_tick=1, tsc=reliable, idle=poll, nosoftlockup, nmi_watchdog=0.
    Append extra_params as key=value (or bare key if value is True).

    Validate: CPU 0 must NOT be in isolated_cpus (housekeeping core).
    Raise ValueError if it is.

    TODO: Implement the generator with validation.
    """
    pass

# =============================================================================
# EXERCISE 5: Service Dependency Resolver (Topological Sort)
# =============================================================================
def exercise_5(services: dict[str, list[str]]) -> list[str]:
    """Determine correct boot order using Kahn's algorithm (BFS topo sort).

    Args: services maps service_name -> [dependency_names].
    Return: list in valid boot order (dependencies first).
    Raise ValueError (with "circular" in message) if cycle detected.

    TODO: Implement the topological sort.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(cmdline: str) -> dict:
    """Parse kernel boot parameters from a command line string."""
    result = {}
    tokens, current, in_quote = [], [], False
    for ch in cmdline:
        if ch == '"':
            in_quote = not in_quote
        elif ch == ' ' and not in_quote:
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        tokens.append("".join(current))
    for token in tokens:
        if "=" in token:
            key, value = token.split("=", 1)
            if key in result:
                existing = result[key]
                if isinstance(existing, list):
                    existing.append(value)
                else:
                    result[key] = [existing, value]
            else:
                result[key] = value
        else:
            result[token] = True
    return result


def solution_2() -> list[dict]:
    """Parse kextstat output into sorted list of dicts."""
    lines = SAMPLE_KEXTSTAT.strip().split("\n")[1:]
    modules = []
    for line in lines:
        parts = line.split()
        if len(parts) < 6:
            continue
        version = parts[6].strip("()") if len(parts) > 6 else "unknown"
        modules.append({
            "index": int(parts[0]), "refs": int(parts[1]),
            "address": parts[2], "size": int(parts[3], 16),
            "wired": int(parts[4], 16), "name": parts[5], "version": version,
        })
    modules.sort(key=lambda m: m["size"], reverse=True)
    return modules


def solution_3(log_lines: list[str]) -> dict:
    """Analyze boot log to build timeline and identify bottleneck."""
    pattern = re.compile(r"\[\s*([\d.]+)\]\s+(\w+):\s+(.*)")
    events = []
    for line in log_lines:
        m = pattern.match(line)
        if m:
            events.append((float(m.group(1)), m.group(2), m.group(3)))
    stages, i = [], 0
    while i < len(events):
        stage_name, start = events[i][1], events[i][0]
        while i < len(events) and events[i][1] == stage_name:
            i += 1
        actual_end = events[i][0] if i < len(events) else events[i - 1][0]
        stages.append({"name": stage_name, "start": start,
                        "end": actual_end, "duration": round(actual_end - start, 3)})
    total_time = events[-1][0] - events[0][0] if events else 0.0
    bottleneck = max(stages, key=lambda s: s["duration"])["name"]
    return {"stages": stages, "total_time": total_time, "bottleneck": bottleneck}


def solution_4(isolated_cpus, hugepage_size_gb, hugepage_count, extra_params=None):
    """Generate optimized HFT kernel boot parameters."""
    if 0 in isolated_cpus:
        raise ValueError("CPU 0 must not be isolated; it handles housekeeping")
    cpu_list = ",".join(str(c) for c in sorted(isolated_cpus))
    params = [
        f"isolcpus={cpu_list}", f"nohz_full={cpu_list}", f"rcu_nocbs={cpu_list}",
        f"hugepagesz={hugepage_size_gb}G", f"hugepages={hugepage_count}",
        "transparent_hugepage=never", "skew_tick=1", "tsc=reliable",
        "idle=poll", "nosoftlockup", "nmi_watchdog=0",
    ]
    if extra_params:
        for k, v in extra_params.items():
            params.append(f"{k}={v}" if v is not True else k)
    return " ".join(params)


def solution_5(services: dict[str, list[str]]) -> list[str]:
    """Topological sort using Kahn's algorithm."""
    in_degree, graph, all_nodes = defaultdict(int), defaultdict(list), set()
    for svc, deps in services.items():
        all_nodes.add(svc)
        for dep in deps:
            all_nodes.add(dep)
            graph[dep].append(svc)
            in_degree[svc] += 1
    for node in all_nodes:
        in_degree.setdefault(node, 0)
    queue = sorted(n for n in all_nodes if in_degree[n] == 0)
    order = []
    while queue:
        node = queue.pop(0)
        order.append(node)
        for neighbor in sorted(graph[node]):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)
        queue.sort()
    if len(order) != len(all_nodes):
        raise ValueError("circular dependency detected in service graph")
    return order


# =====================================================================
# MAIN
# =====================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 7: BOOT PROCESS")
    print("=" * 60)

    print("\n--- Exercise 1: Boot Parameter Parser ---")
    parsed = solution_1("ro root=/dev/sda1 quiet isolcpus=2-7 hugepagesz=1G hugepages=4 quiet")
    for k, v in parsed.items():
        print(f"  {k} = {v}")

    print("\n--- Exercise 2: Kernel Extension Lister ---")
    for m in solution_2()[:5]:
        print(f"  {m['name']:<45} size={m['size']}")

    print("\n--- Exercise 3: Boot Timeline Analyzer ---")
    timeline = solution_3(SAMPLE_BOOT_LOG)
    for s in timeline["stages"]:
        print(f"  {s['name']:<12} {s['duration']:>6.3f}s  {'#' * int(s['duration'] * 10)}")
    print(f"  Total: {timeline['total_time']:.3f}s | Bottleneck: {timeline['bottleneck']}")

    print("\n--- Exercise 4: HFT Boot Config Generator ---")
    print(f"  {solution_4([2, 3, 4, 5, 6, 7], 1, 8, {'intel_pstate': 'disable'})}")
    try:
        solution_4([0, 1, 2], 1, 4)
    except ValueError as e:
        print(f"  Validation caught: {e}")

    print("\n--- Exercise 5: Service Dependency Resolver ---")
    hft_services = {
        "trading-engine": ["market-data", "clock-sync"],
        "market-data": ["network", "kernel-modules"],
        "clock-sync": ["network", "ptp-daemon"],
        "ptp-daemon": ["network"],
        "network": ["kernel-modules"],
        "kernel-modules": [],
        "risk-monitor": ["trading-engine", "market-data"],
    }
    for i, svc in enumerate(solution_5(hft_services), 1):
        print(f"  {i}. {svc}")
    try:
        solution_5({"a": ["b"], "b": ["c"], "c": ["a"]})
    except ValueError as e:
        print(f"  Circular dependency caught: {e}")

    print("\n" + "=" * 60)
    print("  ALL DEMOS COMPLETE")
    print("=" * 60 + "\n")
