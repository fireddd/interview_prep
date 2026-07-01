"""
Exercise Day 69: Virtualization
================================

Virtualization abstracts physical hardware to run multiple isolated operating
systems on a single machine. For HFT, virtualization introduces measurable
overhead: VM exits, extended page table walks, and I/O indirection all add
latency. Understanding these costs is critical when deciding between bare-metal
and virtualized deployments for latency-sensitive trading systems.

Topics covered:
- Type-1 vs Type-2 hypervisors
- VM exits and their performance impact
- Extended Page Tables (EPT) overhead
- SR-IOV for network device virtualization
- VT-x/VMX hardware-assisted virtualization
"""

import os
import sys
import time
import platform
import subprocess
import struct
import collections
import json
import threading
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS (answers at bottom)
# ============================================================

# Q1: What is the key difference between a Type-1 and Type-2 hypervisor?
# a) Type-1 runs on ARM, Type-2 runs on x86
# b) Type-1 runs directly on bare metal, Type-2 runs on top of a host OS
# c) Type-1 supports only Linux guests, Type-2 supports any OS
# d) Type-1 is software-only, Type-2 requires hardware support

# Q2: What happens during a VM exit?
# a) The virtual machine is terminated and its memory freed
# b) Control transfers from the guest to the hypervisor for privileged ops
# c) The guest OS checkpoints its state to disk
# d) The VM is migrated to another physical host

# Q3: What is the purpose of Extended Page Tables (EPT / NPT)?
# a) To encrypt guest memory pages for security isolation
# b) To eliminate the need for shadow page tables by providing
#    hardware-assisted guest-physical to host-physical translation
# c) To increase the maximum page size from 4KB to 1GB
# d) To enable memory deduplication between VMs

# Q4: What does SR-IOV provide?
# a) Software-based network packet encryption
# b) Hardware-level partitioning of a PCIe device into multiple
#    virtual functions that can be assigned directly to VMs
# c) A redundant I/O path for failover between NICs
# d) Shared memory between VMs on the same host

# Q5: What is the purpose of Intel VT-x (VMX)?
# a) To provide hardware acceleration for video transcoding in VMs
# b) To add CPU instruction set extensions that allow efficient
#    trap-and-emulate virtualization without binary translation
# c) To enable VMs to access the host filesystem directly
# d) To compress memory pages for higher VM density

# ============================================================
# CODING EXERCISES
# ============================================================

# Exercise 1: VM Detection
# Write a function that checks multiple indicators to determine if
# the current system is running inside a virtual machine.
# Check: CPUID hypervisor bit, DMI strings, MAC address OUI prefixes,
# presence of VM-specific devices/files, and environment variables.
# Return a dict with each check's result and an overall verdict.
def exercise_1():
    """Detect if the current system is running inside a virtual machine."""
    pass


# Exercise 2: EPT Overhead Calculator
# Simulate the overhead of Extended Page Tables by modeling a two-level
# page walk. In EPT, a guest page walk at each level triggers a full
# host page walk, leading to up to 24 memory accesses for a TLB miss
# (4 guest levels x 4 host levels + final accesses). Compare this to
# native page walk cost and compute the overhead ratio.
def exercise_2():
    """Calculate EPT overhead for nested page table walks."""
    pass


# Exercise 3: VM Exit Cost Modeler
# Model the cost of VM exits for different operation types.
# Categories: I/O port access, MSR read/write, CPUID, EPT violation,
# interrupt injection, and CR register access.
# Given a workload profile (count of each operation type per second),
# calculate total VM exit overhead and its impact on available CPU cycles.
def exercise_3():
    """Model VM exit costs for different operations."""
    pass


# Exercise 4: SR-IOV VF Allocation Simulator
# Simulate SR-IOV Virtual Function allocation across multiple VMs.
# A physical NIC has a limited number of VFs (e.g., 64). Each VM
# can request one or more VFs. Implement allocation with priority
# (HFT VMs get VFs first), track bandwidth assignment, and handle
# oversubscription scenarios.
def exercise_4():
    """Simulate SR-IOV Virtual Function allocation."""
    pass


# Exercise 5: Bare Metal vs VM Overhead Comparison
# Compare syscall-heavy workload performance on bare metal vs VM.
# Simulate N syscalls with bare-metal cost vs VM cost (which adds
# VM exit/entry overhead for privileged operations). Model the
# impact of paravirtualization (hypercalls) vs full virtualization.
def exercise_5():
    """Compare bare metal vs VM overhead for syscall-heavy workloads."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Quiz Answers:
# Q1: b) Type-1 runs directly on bare metal, Type-2 runs on top of a
#     host OS. Type-1 (e.g., KVM, Xen, ESXi) has lower overhead because
#     it avoids the host OS layer. Type-2 (e.g., VirtualBox, VMware
#     Workstation) runs as an application on a host OS.
#
# Q2: b) Control transfers from the guest to the hypervisor for
#     privileged operations. VM exits occur when the guest attempts
#     something the hypervisor must handle (e.g., I/O, certain
#     instructions). Each exit costs ~1-10us, devastating for HFT.
#
# Q3: b) EPT eliminates shadow page tables by providing hardware-
#     assisted two-dimensional page walks. The CPU walks both guest
#     and host page tables in hardware, avoiding costly hypervisor
#     intervention on every page fault. The tradeoff: TLB misses
#     become more expensive (up to 24 memory accesses).
#
# Q4: b) SR-IOV partitions a physical PCIe device into multiple virtual
#     functions (VFs) that VMs access directly, bypassing the hypervisor
#     for data-plane operations. This eliminates VM exits for network
#     I/O, critical for HFT where every microsecond matters.
#
# Q5: b) VT-x adds VMX (Virtual Machine Extensions) instructions that
#     enable efficient hardware-assisted virtualization. The CPU natively
#     supports guest/host mode transitions (VMLAUNCH/VMRESUME/VMEXIT),
#     eliminating the need for costly binary translation or
#     paravirtualization of privileged instructions.


# Exercise 1 Solution:
def solution_1():
    """Detect if the current system is running inside a virtual machine."""
    results = {}

    # Check 1: Known hypervisor-related strings in sysctl/DMI
    if platform.system() == "Darwin":
        try:
            result = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.features"],
                capture_output=True, text=True, timeout=5
            )
            cpu_features = result.stdout.strip().upper()
            results["hypervisor_feature"] = "VMM" in cpu_features
        except Exception:
            results["hypervisor_feature"] = None

        try:
            result = subprocess.run(
                ["sysctl", "-n", "kern.hv_vmm_present"],
                capture_output=True, text=True, timeout=5
            )
            results["hv_vmm_present"] = result.stdout.strip() == "1"
        except Exception:
            results["hv_vmm_present"] = None

    elif platform.system() == "Linux":
        # Check /proc/cpuinfo for hypervisor flag
        try:
            with open("/proc/cpuinfo") as f:
                cpuinfo = f.read()
            results["hypervisor_flag"] = "hypervisor" in cpuinfo.lower()
        except Exception:
            results["hypervisor_flag"] = None

        # Check DMI product name
        dmi_paths = [
            "/sys/class/dmi/id/product_name",
            "/sys/class/dmi/id/sys_vendor",
            "/sys/class/dmi/id/board_vendor",
        ]
        vm_indicators = ["virtualbox", "vmware", "kvm", "qemu",
                         "xen", "hyper-v", "parallels", "bhyve"]
        for dmi_path in dmi_paths:
            try:
                with open(dmi_path) as f:
                    value = f.read().strip().lower()
                key = os.path.basename(dmi_path)
                results[f"dmi_{key}"] = any(v in value for v in vm_indicators)
            except Exception:
                pass

    # Check 2: MAC address OUI prefixes known to be VM-related
    vm_mac_prefixes = [
        "00:0c:29", "00:50:56",  # VMware
        "08:00:27", "0a:00:27",  # VirtualBox
        "52:54:00",               # QEMU/KVM
        "00:15:5d",               # Hyper-V
        "00:1c:42",               # Parallels
    ]
    try:
        if platform.system() == "Linux":
            result = subprocess.run(
                ["ip", "link", "show"],
                capture_output=True, text=True, timeout=5
            )
            output = result.stdout.lower()
        else:
            result = subprocess.run(
                ["ifconfig"],
                capture_output=True, text=True, timeout=5
            )
            output = result.stdout.lower()
        results["vm_mac_detected"] = any(
            prefix in output for prefix in vm_mac_prefixes
        )
    except Exception:
        results["vm_mac_detected"] = None

    # Check 3: VM-specific file/directory indicators
    vm_files = [
        "/dev/vboxguest",
        "/proc/xen",
        "/sys/hypervisor/type",
        "/run/cloud-init",
        "/.dockerenv",
    ]
    detected_files = []
    for vf in vm_files:
        if os.path.exists(vf):
            detected_files.append(vf)
    results["vm_files"] = detected_files if detected_files else None

    # Check 4: Environment variables
    vm_env_vars = ["VIRTUAL_ENV_TYPE", "container", "KUBERNETES_SERVICE_HOST"]
    for var in vm_env_vars:
        val = os.environ.get(var)
        if val:
            results[f"env_{var}"] = val

    # Overall verdict
    positive_signals = sum(
        1 for v in results.values()
        if v is True or (isinstance(v, list) and len(v) > 0)
    )
    results["verdict"] = "VIRTUAL" if positive_signals >= 1 else "LIKELY_PHYSICAL"

    print("VM Detection Results:")
    for key, value in results.items():
        print(f"  {key}: {value}")
    return results


# Exercise 2 Solution:
def solution_2():
    """Calculate EPT overhead for nested page table walks."""
    NATIVE_LEVELS = 4          # PML4 -> PDPT -> PD -> PT
    MEM_ACCESS_NS = 5          # ~5ns per memory access (L3/DRAM)

    # Native page walk: 4 memory accesses + 1 final data access
    native_accesses = NATIVE_LEVELS + 1
    native_cost_ns = native_accesses * MEM_ACCESS_NS

    # EPT page walk: at each guest level, we must walk the full host
    # page table to translate the guest-physical address of that level's
    # page table entry. Total = guest_levels * host_levels + guest_levels + 1
    guest_levels = 4
    host_levels = 4

    # Each guest PT level: host walks host_levels to get the GPA->HPA mapping
    # Plus the guest-level access itself is folded into the host walk
    # Total memory accesses = guest_levels * (host_levels + 1) + 1
    # Some sources model it as guest_levels * host_levels + guest_levels
    ept_accesses = guest_levels * host_levels + guest_levels
    # Final data access also requires host walk
    ept_accesses += host_levels
    ept_cost_ns = ept_accesses * MEM_ACCESS_NS

    # With large pages (2MB), fewer levels needed
    guest_levels_2mb = 3
    ept_2mb_accesses = guest_levels_2mb * host_levels + guest_levels_2mb
    ept_2mb_accesses += host_levels
    ept_2mb_cost_ns = ept_2mb_accesses * MEM_ACCESS_NS

    # With 1GB pages
    guest_levels_1gb = 2
    ept_1gb_accesses = guest_levels_1gb * host_levels + guest_levels_1gb
    ept_1gb_accesses += host_levels
    ept_1gb_cost_ns = ept_1gb_accesses * MEM_ACCESS_NS

    print("EPT Page Walk Overhead Analysis")
    print(f"Memory access latency assumed: {MEM_ACCESS_NS}ns per access")
    print()
    print(f"Native 4KB page walk:")
    print(f"  Levels: {NATIVE_LEVELS}, Total accesses: {native_accesses}")
    print(f"  Cost: {native_cost_ns}ns")
    print()
    print(f"EPT 4KB page walk (4-level guest + 4-level host):")
    print(f"  Total memory accesses: {ept_accesses}")
    print(f"  Cost: {ept_cost_ns}ns")
    print(f"  Overhead ratio: {ept_cost_ns / native_cost_ns:.1f}x native")
    print()
    print(f"EPT 2MB large page walk (3-level guest + 4-level host):")
    print(f"  Total memory accesses: {ept_2mb_accesses}")
    print(f"  Cost: {ept_2mb_cost_ns}ns")
    print(f"  Overhead ratio: {ept_2mb_cost_ns / native_cost_ns:.1f}x native")
    print()
    print(f"EPT 1GB huge page walk (2-level guest + 4-level host):")
    print(f"  Total memory accesses: {ept_1gb_accesses}")
    print(f"  Cost: {ept_1gb_cost_ns}ns")
    print(f"  Overhead ratio: {ept_1gb_cost_ns / native_cost_ns:.1f}x native")
    print()

    # Simulate TLB miss rates and their impact
    tlb_miss_rates = [0.001, 0.01, 0.05, 0.10]
    accesses_per_sec = 100_000_000  # 100M memory accesses/sec
    print("Impact of TLB miss rate on EPT overhead (4KB pages):")
    print(f"  {'Miss Rate':>10s} {'Native(us/s)':>14s} {'EPT(us/s)':>14s} {'Delta(us/s)':>14s}")
    for miss_rate in tlb_miss_rates:
        misses = int(accesses_per_sec * miss_rate)
        native_overhead_us = (misses * native_cost_ns) / 1000
        ept_overhead_us = (misses * ept_cost_ns) / 1000
        delta = ept_overhead_us - native_overhead_us
        print(f"  {miss_rate:>10.3f} {native_overhead_us:>12.0f} "
              f"{ept_overhead_us:>12.0f} {delta:>12.0f}")


# Exercise 3 Solution:
def solution_3():
    """Model VM exit costs for different operations."""
    # VM exit costs in nanoseconds (approximate, varies by CPU generation)
    EXIT_COSTS = {
        "io_port":        2500,    # IN/OUT instruction
        "msr_access":     1500,    # RDMSR/WRMSR
        "cpuid":          1200,    # CPUID instruction
        "ept_violation":  3000,    # EPT miss / page fault
        "interrupt":      1800,    # External interrupt injection
        "cr_access":       800,    # Control register access
        "hlt":            1000,    # HLT instruction
    }

    # Define workload profiles: operations per second for each type
    workloads = {
        "HFT_Market_Data": {
            "io_port": 50000,        # NIC I/O (if not SR-IOV)
            "msr_access": 1000,      # Timestamp reads
            "cpuid": 10,             # Rare
            "ept_violation": 500,    # Occasional page faults
            "interrupt": 80000,      # Network interrupts
            "cr_access": 100,        # Context switches
            "hlt": 0,                # Never idle
        },
        "Database_Server": {
            "io_port": 10000,
            "msr_access": 500,
            "cpuid": 100,
            "ept_violation": 2000,
            "interrupt": 20000,
            "cr_access": 5000,
            "hlt": 500,
        },
        "Idle_VM": {
            "io_port": 10,
            "msr_access": 50,
            "cpuid": 5,
            "ept_violation": 20,
            "interrupt": 100,
            "cr_access": 10,
            "hlt": 1000,
        },
    }

    CPU_FREQ_GHZ = 3.5
    cycles_per_sec = CPU_FREQ_GHZ * 1e9

    print("VM Exit Cost Model")
    print(f"CPU frequency: {CPU_FREQ_GHZ} GHz ({cycles_per_sec/1e9:.1f}B cycles/sec)")
    print()

    print("Exit costs per operation:")
    for op, cost_ns in EXIT_COSTS.items():
        cycles = int(cost_ns * CPU_FREQ_GHZ)
        print(f"  {op:20s}: {cost_ns:>6d}ns ({cycles:>6d} cycles)")
    print()

    for workload_name, ops in workloads.items():
        total_exits = sum(ops.values())
        total_overhead_ns = sum(
            count * EXIT_COSTS[op] for op, count in ops.items()
        )
        total_overhead_us = total_overhead_ns / 1000
        total_overhead_ms = total_overhead_us / 1000
        overhead_cycles = total_overhead_ns * CPU_FREQ_GHZ
        cpu_pct = (overhead_cycles / cycles_per_sec) * 100

        print(f"Workload: {workload_name}")
        print(f"  Total VM exits/sec: {total_exits:,}")
        print(f"  Total overhead: {total_overhead_us:,.0f}us/sec "
              f"({total_overhead_ms:,.1f}ms/sec)")
        print(f"  CPU overhead: {cpu_pct:.2f}%")

        # Top contributors
        sorted_ops = sorted(ops.items(),
                            key=lambda x: x[1] * EXIT_COSTS[x[0]],
                            reverse=True)
        print(f"  Top overhead sources:")
        for op, count in sorted_ops[:3]:
            cost = count * EXIT_COSTS[op]
            print(f"    {op}: {count:,} exits x {EXIT_COSTS[op]}ns = "
                  f"{cost/1000:,.0f}us")
        print()


# Exercise 4 Solution:
def solution_4():
    """Simulate SR-IOV Virtual Function allocation."""
    class SRIOVAllocator:
        def __init__(self, total_vfs, total_bandwidth_gbps):
            self.total_vfs = total_vfs
            self.total_bw = total_bandwidth_gbps
            self.allocated = {}  # vm_name -> list of VF dicts
            self.free_vfs = list(range(total_vfs))
            self.bw_per_vf = total_bandwidth_gbps / total_vfs

        def allocate(self, vm_name, num_vfs, priority, min_bw_gbps=0):
            """Allocate VFs to a VM. Higher priority = allocated first."""
            if num_vfs > len(self.free_vfs):
                return None, f"Requested {num_vfs} VFs but only {len(self.free_vfs)} free"

            assigned = []
            for _ in range(num_vfs):
                vf_id = self.free_vfs.pop(0)
                assigned.append({
                    "vf_id": vf_id,
                    "bandwidth_gbps": self.bw_per_vf,
                    "priority": priority,
                })
            self.allocated[vm_name] = assigned
            return assigned, "OK"

        def deallocate(self, vm_name):
            """Return VFs from a VM to the free pool."""
            if vm_name not in self.allocated:
                return False
            for vf in self.allocated[vm_name]:
                self.free_vfs.append(vf["vf_id"])
            self.free_vfs.sort()
            del self.allocated[vm_name]
            return True

        def report(self):
            total_allocated = sum(
                len(vfs) for vfs in self.allocated.values()
            )
            print(f"\nSR-IOV Allocation Report")
            print(f"  Total VFs: {self.total_vfs}, "
                  f"Allocated: {total_allocated}, "
                  f"Free: {len(self.free_vfs)}")
            print(f"  Total bandwidth: {self.total_bw} Gbps, "
                  f"BW per VF: {self.bw_per_vf:.2f} Gbps")
            for vm, vfs in sorted(self.allocated.items()):
                vf_ids = [v["vf_id"] for v in vfs]
                total_bw = sum(v["bandwidth_gbps"] for v in vfs)
                prio = vfs[0]["priority"] if vfs else 0
                print(f"  {vm}: VFs={vf_ids}, BW={total_bw:.1f}Gbps, "
                      f"priority={prio}")

    # Simulate: 100Gbps NIC with 64 VFs
    allocator = SRIOVAllocator(total_vfs=64, total_bandwidth_gbps=100)

    # VM requests sorted by priority (HFT first)
    vm_requests = [
        ("hft_matching_engine", 8, 10, 20.0),
        ("hft_market_data",     4, 10, 10.0),
        ("hft_order_router",    4,  9,  8.0),
        ("risk_engine",         2,  7,  4.0),
        ("backtest_vm_1",       2,  3,  2.0),
        ("backtest_vm_2",       2,  3,  2.0),
        ("monitoring",          1,  2,  0.5),
        ("logging",             1,  1,  0.5),
    ]

    # Sort by priority (highest first) before allocating
    vm_requests.sort(key=lambda x: x[2], reverse=True)

    print("SR-IOV Virtual Function Allocation")
    print(f"NIC: 100Gbps, 64 VFs available\n")

    for vm_name, num_vfs, priority, min_bw in vm_requests:
        vfs, status = allocator.allocate(vm_name, num_vfs, priority, min_bw)
        if vfs:
            vf_ids = [v["vf_id"] for v in vfs]
            print(f"  Allocated {vm_name}: {num_vfs} VFs {vf_ids} "
                  f"(priority={priority})")
        else:
            print(f"  FAILED {vm_name}: {status}")

    allocator.report()

    # Demonstrate oversubscription
    print("\n--- Oversubscription scenario ---")
    big_request = allocator.total_vfs - len(allocator.free_vfs) + 10
    _, status = allocator.allocate("oversubscribed_vm", big_request, 0)
    print(f"  Request for {big_request} VFs: {status}")

    # Demonstrate deallocation and reallocation
    print("\n--- Deallocation and reallocation ---")
    allocator.deallocate("backtest_vm_1")
    print(f"  Deallocated backtest_vm_1, free VFs: {len(allocator.free_vfs)}")
    vfs, status = allocator.allocate("new_hft_vm", 2, 10)
    if vfs:
        print(f"  Reallocated to new_hft_vm: VFs={[v['vf_id'] for v in vfs]}")


# Exercise 5 Solution:
def solution_5():
    """Compare bare metal vs VM overhead for syscall-heavy workloads."""
    # Cost model (nanoseconds)
    BARE_METAL_SYSCALL_NS = 200        # Direct syscall cost
    VM_EXIT_ENTRY_NS = 1500            # VM exit + re-entry overhead
    HYPERCALL_NS = 500                 # Paravirtualized hypercall cost
    VMEXIT_FRACTION = 0.15             # Fraction of syscalls causing VM exits

    syscall_rates = [1000, 10000, 50000, 100000, 500000]

    print("Bare Metal vs VM Syscall Overhead Comparison")
    print(f"Bare metal syscall cost: {BARE_METAL_SYSCALL_NS}ns")
    print(f"VM exit+entry cost: {VM_EXIT_ENTRY_NS}ns")
    print(f"Paravirt hypercall cost: {HYPERCALL_NS}ns")
    print(f"Fraction of syscalls causing VM exit: {VMEXIT_FRACTION:.0%}")
    print()

    header = (f"{'Syscalls/s':>12s} {'Bare Metal':>12s} {'Full Virt':>12s} "
              f"{'Paravirt':>12s} {'Virt Ovhd':>10s} {'PV Ovhd':>10s}")
    print(header)
    print("-" * len(header))

    for rate in syscall_rates:
        # Bare metal: all syscalls at native cost
        bare_metal_us = (rate * BARE_METAL_SYSCALL_NS) / 1000

        # Full virtualization: native cost + VM exit fraction
        vm_base = rate * BARE_METAL_SYSCALL_NS
        vm_exits = rate * VMEXIT_FRACTION * VM_EXIT_ENTRY_NS
        full_virt_us = (vm_base + vm_exits) / 1000

        # Paravirtualization: hypercall instead of trap
        pv_base = rate * BARE_METAL_SYSCALL_NS
        pv_hypercalls = rate * VMEXIT_FRACTION * HYPERCALL_NS
        paravirt_us = (pv_base + pv_hypercalls) / 1000

        virt_overhead = ((full_virt_us / bare_metal_us) - 1) * 100
        pv_overhead = ((paravirt_us / bare_metal_us) - 1) * 100

        print(f"{rate:>12,d} {bare_metal_us:>10.0f}us {full_virt_us:>10.0f}us "
              f"{paravirt_us:>10.0f}us {virt_overhead:>8.1f}% {pv_overhead:>8.1f}%")

    print()

    # Measure actual syscall cost on this system
    print("Actual syscall measurement on this system:")
    iterations = 50000
    start = time.perf_counter()
    for _ in range(iterations):
        os.getpid()
    elapsed = time.perf_counter() - start
    avg_ns = (elapsed / iterations) * 1e9

    print(f"  os.getpid() x {iterations}: avg = {avg_ns:.0f}ns")
    print(f"  Total time: {elapsed*1000:.1f}ms")

    # Extrapolate VM overhead for this system
    estimated_vm_ns = avg_ns + (VMEXIT_FRACTION * VM_EXIT_ENTRY_NS)
    print(f"  Estimated VM equivalent: {estimated_vm_ns:.0f}ns "
          f"({estimated_vm_ns/avg_ns:.2f}x overhead)")

    # HFT impact analysis
    print("\nHFT Impact Analysis:")
    trades_per_sec = 100000
    syscalls_per_trade = 5
    total_syscalls = trades_per_sec * syscalls_per_trade
    bm_latency_per_trade = (syscalls_per_trade * BARE_METAL_SYSCALL_NS)
    vm_latency_per_trade = (syscalls_per_trade * BARE_METAL_SYSCALL_NS +
                            syscalls_per_trade * VMEXIT_FRACTION * VM_EXIT_ENTRY_NS)
    delta = vm_latency_per_trade - bm_latency_per_trade
    print(f"  {trades_per_sec:,} trades/sec, {syscalls_per_trade} syscalls/trade")
    print(f"  Bare metal per-trade syscall cost: {bm_latency_per_trade}ns")
    print(f"  VM per-trade syscall cost: {vm_latency_per_trade:.0f}ns")
    print(f"  Additional latency per trade: {delta:.0f}ns")
    print(f"  Verdict: {'Acceptable' if delta < 500 else 'Significant'} "
          f"overhead for latency-sensitive trading")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 69: Virtualization")
    print("=" * 60)
    print("\n--- Solution 1: VM Detection ---")
    solution_1()
    print("\n--- Solution 2: EPT Overhead Calculator ---")
    solution_2()
    print("\n--- Solution 3: VM Exit Cost Model ---")
    solution_3()
    print("\n--- Solution 4: SR-IOV VF Allocation ---")
    solution_4()
    print("\n--- Solution 5: Bare Metal vs VM Overhead ---")
    solution_5()
