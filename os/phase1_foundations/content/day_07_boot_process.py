#!/usr/bin/env python3
"""
Day 7: Boot Process & Init
===========================

Topics Covered:
    - BIOS/UEFI firmware initialization
    - Bootloader (GRUB/GRUB2) operation
    - Kernel decompression and early initialization
    - Kernel command line parameters (especially HFT-relevant ones)
    - initramfs / initrd and root filesystem mounting
    - Kernel module loading, init systems (SysVinit -> systemd)

Prerequisites: Day 6 (Interrupts & Traps)

=============================================================================
SECTION 1: THE COMPLETE BOOT SEQUENCE
=============================================================================

    POWER ON
        |
        v
    +------------------+
    |  CPU RESET       |  CPU starts in Real Mode (16-bit)
    |  Vector -> 0xFFFF|  Instruction pointer set to reset vector
    +--------+---------+
             |
             v
    +------------------+
    |  FIRMWARE        |  BIOS (legacy) or UEFI (modern)
    |  POST & Init     |  Power-On Self-Test, hardware enumeration
    +--------+---------+
             |
             v
    +------------------+
    |  BOOTLOADER      |  GRUB2, systemd-boot, rEFInd
    |  Stage 1 + 2     |  Loads kernel + initramfs into memory
    +--------+---------+
             |
             v
    +------------------+
    |  KERNEL DECOMP.  |  Compressed bzImage/vmlinuz self-extracts
    |  + start_kernel()|  Scheduler, memory, IRQs, drivers, VFS
    +--------+---------+
             |
             v
    +------------------+
    |  PID 1 (INIT)    |  systemd / SysVinit / launchd (macOS)
    |  Ring 3           |  Starts services, reaches default target
    +--------+---------+
             |
             v
    +------------------+
    |  USER LOGIN      |  getty -> login -> shell
    +------------------+

=============================================================================
SECTION 2: FIRMWARE — BIOS vs UEFI
=============================================================================

BIOS (legacy): 16-bit Real Mode, reads MBR (512 bytes: 446 bootloader +
64 partition table + 2 signature 0x55AA), hands off to bootloader.

UEFI (modern): 32/64-bit from start, GPT partitions, EFI System Partition
(FAT32), loads EFI executables directly, Secure Boot verification chain.

    UEFI phases: SEC -> PEI (RAM init) -> DXE (drivers) -> BDS (find OS
    loader) -> TSL (bootloader runs) -> RT (ExitBootServices(), OS takes over)

    HFT note: Secure Boot adds ~200ms.  Firms disable it on dedicated
    servers to shave boot time for fast power-failure recovery.

=============================================================================
SECTION 3: KERNEL INITIALIZATION — start_kernel()
=============================================================================

    start_kernel()
        +-- setup_arch()         # x86 tables, E820 memory map, ACPI
        +-- mm_init()            # Page allocator, slab, vmalloc
        +-- sched_init()         # CFS, RT scheduling classes
        +-- init_IRQ()           # Interrupt descriptor table
        +-- time_init()          # Clocksource (TSC, HPET)
        +-- vfs_caches_init()    # Virtual filesystem layer
        +-- rest_init()
             +-- kernel_init()   # -> do_initcalls() -> prepare_namespace()
                                 #    mount initramfs, switch_root
                                 # -> run_init_process("/sbin/init") = PID 1

=============================================================================
SECTION 4: HFT-CRITICAL KERNEL BOOT PARAMETERS
=============================================================================

    Parameter               | Purpose
    ------------------------+----------------------------------------------
    isolcpus=1-7            | Remove CPUs from scheduler; only pinned tasks
    nohz_full=1-7           | Suppress timer ticks (eliminates ~1ms jitter)
    rcu_nocbs=1-7           | Offload RCU callbacks to CPU 0
    intel_pstate=disable    | Allow userspace governor, fixed frequency
    processor.max_cstate=0  | Lock to C0 (no deep sleep wake-up latency)
    idle=poll               | Busy-spin in idle loop; zero wake-up cost
                            |   (CAUTION: maxes power on ALL cores -> heat;
                            |    can cause thermal throttling that WORSENS
                            |    jitter. See caveat below.)
    nosoftlockup            | Disable lockup detector (false alarms)
    transparent_hugepage=   | Disable THP compaction (multi-ms stalls)
      never                 |
    skew_tick=1             | Randomize tick offsets across CPUs
    tsc=reliable            | Trust TSC, avoid fallback to HPET

    Typical HFT command line:
    isolcpus=1-23 nohz_full=1-23 rcu_nocbs=1-23 intel_pstate=disable
    processor.max_cstate=0 idle=poll nosoftlockup transparent_hugepage=never
    skew_tick=1 tsc=reliable hugepagesz=1G hugepages=4

    CAVEAT on idle=poll: it holds every core at 100% / max power even when
    idle. On many boxes that raises package temperature enough to trigger
    thermal throttling -- which ADDS jitter, defeating the purpose. Safer
    modern default: cap the wake latency instead, e.g. processor.max_cstate=1
    (or intel_idle.max_cstate=1), or per-core PM-QoS via
    /dev/cpu_dma_latency. Reach for idle=poll only after measuring that your
    thermals/power delivery can sustain it. (Interviewers like this nuance.)

=============================================================================
SECTION 5: INITRAMFS AND MODULE LOADING
=============================================================================

initramfs: cpio archive (gzip/xz/lz4/zstd compressed) loaded by bootloader.
Contains drivers needed to mount the REAL root filesystem (RAID, LVM, crypto).
HFT systems compile critical drivers into kernel and skip initramfs entirely
to save 0.5-2 seconds of boot time.

    Module load order:
    1. Built-in (compiled into vmlinuz)
    2. initramfs modules (loaded by init scripts for root mount)
    3. Post-boot modules (loaded by udev/systemd)

=============================================================================
SECTION 6: INIT SYSTEMS
=============================================================================

SysVinit: Sequential /etc/init.d/ scripts, runlevels 0-6.  Simple but slow.
systemd:  Parallel, dependency-based, socket activation, cgroup integration.
          Unit files (.service, .socket, .timer, .mount, .target).
launchd:  macOS PID 1.  Predates systemd, inspired some of its design.

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: Walk through power-on to shell.  What can fail at each stage?
A1: CPU reset -> firmware POST (fail: beep codes, bad RAM) -> bootloader
    from MBR/ESP (fail: corrupt MBR, Secure Boot violation) -> kernel +
    initramfs loaded (fail: wrong root=, missing initrd) -> start_kernel()
    (fail: kernel panic) -> initramfs mounts root (fail: missing driver) ->
    PID 1 starts services (fail: circular deps) -> getty/login.  Each stage
    has a different recovery: beep codes, GRUB rescue, kernel panic, or
    systemd emergency shell.

Q2: Why does isolcpus matter for HFT, and what are its limitations?
A2: Removes CPUs from scheduler load balancing so only explicitly pinned
    tasks run on them — eliminates jitter from random processes.
    Limitations: boot-time only (reboot to change), per-CPU kworkers and
    RCU still run there unless rcu_nocbs is also set, modern alternative
    is cgroup cpusets for runtime flexibility.

Q3: What is initramfs and why not compile all drivers into the kernel?
A3: Temporary RAM filesystem with minimal drivers to mount the real root.
    Compiling everything in would make kernel 100+ MB with unused drivers.
    initramfs lets one kernel binary work on many hardware configs.
    HFT twist: custom kernels compile essential drivers in and skip
    initramfs entirely for faster boot.

Q4: How would you optimize boot time for a trading server?
A4: Firmware: UEFI fast boot, disable unused hardware.  Bootloader: GRUB
    timeout=0.  Kernel: compile drivers in, no initramfs, quiet loglevel=0.
    systemd: disable unnecessary services, use systemd-analyze blame.
    Application: systemd unit with After=network-online.target.  Hardware:
    NVMe.  Goal: sub-10-second boot to app ready.

=============================================================================
SECTION 7: macOS BOOT (for demo compatibility)
=============================================================================

    Power On -> iBoot (Apple Silicon) / EFI (Intel) -> XNU kernel
    (Mach + BSD hybrid) -> launchd (PID 1) -> LoginWindow
    No /proc (use sysctl), no isolcpus/cgroups.  macOS is NOT used for
    production HFT — Linux is standard due to its tuning knobs.
"""

import subprocess
import platform
import os
import sys
import re
from datetime import datetime, timedelta


# =============================================================================
# DEMO 1: Read Kernel / Boot Parameters
# =============================================================================

def demo_kernel_command_line():
    """Read kernel command line parameters (isolcpus, nohz_full, etc.)."""
    print("=" * 70)
    print("DEMO 1: Kernel / Boot Command Line Parameters")
    print("=" * 70)

    system = platform.system()

    if system == "Linux":
        try:
            with open("/proc/cmdline", "r") as f:
                cmdline = f.read().strip()
            print(f"\n  [/proc/cmdline]\n  {cmdline}")
            hft_keys = [
                "isolcpus", "nohz_full", "rcu_nocbs", "intel_pstate",
                "processor.max_cstate", "idle", "nosoftlockup",
                "transparent_hugepage", "skew_tick", "tsc",
                "hugepages", "hugepagesz", "default_hugepagesz",
            ]
            print(f"\n  Parameters ({len(cmdline.split())} total):")
            for p in cmdline.split():
                is_hft = any(p.startswith(k) for k in hft_keys)
                print(f"    {p}{' *** HFT ***' if is_hft else ''}")
        except FileNotFoundError:
            print("  /proc/cmdline not found")

    elif system == "Darwin":
        print("\n  [macOS Boot Arguments]")
        try:
            result = subprocess.run(
                ["sysctl", "kern.bootargs"],
                capture_output=True, text=True, timeout=5
            )
            print(f"  {result.stdout.strip() or '(empty)'}")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print("  Could not read kern.bootargs")

        boot_keys = [
            "kern.ostype", "kern.osrelease", "kern.version",
            "kern.boottime", "hw.machine", "hw.model",
            "hw.ncpu", "hw.memsize", "machdep.cpu.brand_string",
        ]
        print("\n  Key boot-time kernel info:")
        for key in boot_keys:
            try:
                result = subprocess.run(
                    ["sysctl", "-n", key],
                    capture_output=True, text=True, timeout=5
                )
                val = result.stdout.strip()
                if val:
                    if key == "hw.memsize":
                        val = f"{val} ({int(val) / (1024**3):.1f} GB)"
                    print(f"    {key}: {val}")
            except (subprocess.TimeoutExpired, FileNotFoundError, ValueError):
                pass
    print()


# =============================================================================
# DEMO 2: List Loaded Kernel Modules / Extensions
# =============================================================================

def demo_kernel_modules():
    """Show currently loaded kernel modules (lsmod / kmutil showloaded)."""
    print("=" * 70)
    print("DEMO 2: Loaded Kernel Modules / Extensions")
    print("=" * 70)

    system = platform.system()

    if system == "Linux":
        try:
            with open("/proc/modules", "r") as f:
                modules = f.readlines()
            print(f"\n  Loaded modules: {len(modules)}")
            print(f"  {'Module':<28} {'Size':>8} {'Used':>5}")
            print(f"  {'-'*28} {'-'*8} {'-'*5}")
            hft_mods = {
                "ixgbe", "i40e", "ice", "mlx5_core", "mlx4_core", "igb",
                "e1000e", "bnxt_en", "vfio", "uio", "igb_uio",
            }
            for line in sorted(modules)[:25]:
                parts = line.split()
                name, size, used = parts[0], parts[1], parts[2]
                mark = " ***" if name in hft_mods else ""
                print(f"  {name:<28} {size:>8} {used:>5}{mark}")
            if len(modules) > 25:
                print(f"  ... and {len(modules) - 25} more")
        except FileNotFoundError:
            print("  /proc/modules not found")

    elif system == "Darwin":
        print("\n  [macOS Kernel Extensions]")
        try:
            result = subprocess.run(
                ["kmutil", "showloaded", "--list-only"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0 and result.stdout.strip():
                lines = result.stdout.strip().split("\n")
                print(f"  Loaded kexts/extensions: {len(lines) - 1}")
                for line in lines[:20]:
                    print(f"    {line}")
                if len(lines) > 20:
                    print(f"    ... and {len(lines) - 20} more")
            else:
                # Fallback to kextstat
                result = subprocess.run(
                    ["kextstat"], capture_output=True, text=True, timeout=10
                )
                if result.returncode == 0:
                    lines = result.stdout.strip().split("\n")
                    print(f"  Loaded kexts: {len(lines) - 1}")
                    for line in lines[:20]:
                        print(f"    {line}")
                    if len(lines) > 20:
                        print(f"    ... and {len(lines) - 20} more")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("  Could not list kernel extensions")
    print()


# =============================================================================
# DEMO 3: Explore HFT-Relevant Kernel Boot Parameters
# =============================================================================

def demo_hft_boot_params():
    """Check for HFT-relevant kernel tuning on the current system."""
    print("=" * 70)
    print("DEMO 3: HFT-Relevant Kernel / System Parameters")
    print("=" * 70)

    system = platform.system()
    print(f"\n  [CPU Topology]")
    print(f"    Available CPUs: {os.cpu_count()}")

    if system == "Linux":
        linux_checks = [
            ("/sys/devices/system/cpu/isolated", "Isolated CPUs (isolcpus)"),
            ("/sys/devices/system/cpu/nohz_full", "nohz_full CPUs"),
            ("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor", "CPU governor"),
            ("/sys/kernel/mm/transparent_hugepage/enabled", "Transparent Hugepages"),
            ("/proc/sys/kernel/sched_rt_runtime_us", "RT sched runtime (us)"),
            ("/proc/sys/kernel/watchdog", "Watchdog"),
            ("/proc/sys/vm/swappiness", "Swappiness"),
            ("/proc/sys/net/core/busy_poll", "Net busy poll (us)"),
            ("/proc/sys/net/core/busy_read", "Net busy read (us)"),
        ]
        print(f"\n  [Kernel Tunables]")
        for path, label in linux_checks:
            try:
                with open(path, "r") as f:
                    val = f.read().strip()
                print(f"    {label}: {val}")
            except (FileNotFoundError, PermissionError):
                print(f"    {label}: (not available)")

    elif system == "Darwin":
        darwin_params = [
            ("hw.physicalcpu", "Physical cores"),
            ("hw.logicalcpu", "Logical CPUs"),
            ("hw.l1dcachesize", "L1D cache"),
            ("hw.l2cachesize", "L2 cache"),
            ("hw.l3cachesize", "L3 cache"),
            ("hw.cachelinesize", "Cache line (bytes)"),
            ("hw.pagesize", "Page size (bytes)"),
            ("net.inet.tcp.delayed_ack", "TCP delayed ACK"),
            ("net.inet.tcp.sendspace", "TCP send buffer"),
            ("net.inet.tcp.recvspace", "TCP recv buffer"),
        ]
        print(f"\n  [System Parameters]")
        for key, label in darwin_params:
            try:
                result = subprocess.run(
                    ["sysctl", "-n", key],
                    capture_output=True, text=True, timeout=5
                )
                val = result.stdout.strip()
                if val and result.returncode == 0:
                    if "cachesize" in key:
                        try:
                            n = int(val)
                            suffix = f" ({n // 1024} KB)" if n >= 1024 else ""
                            if n >= 1024 * 1024:
                                suffix = f" ({n // (1024*1024)} MB)"
                            val += suffix
                        except ValueError:
                            pass
                    print(f"    {label} ({key}): {val}")
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass

        print(f"\n  [Note] macOS lacks isolcpus, nohz_full, cgroups.")
        print(f"    Linux is standard for production HFT systems.")
    print()


# =============================================================================
# DEMO 4: System Boot Timeline and Uptime
# =============================================================================

def demo_boot_timeline():
    """Show boot time, uptime, and (Linux) systemd-analyze blame."""
    print("=" * 70)
    print("DEMO 4: System Boot Timeline & Uptime")
    print("=" * 70)

    system = platform.system()
    print(f"\n  [System Uptime]")

    if system == "Linux":
        try:
            with open("/proc/uptime", "r") as f:
                up_secs = float(f.read().split()[0])
            d, rem = divmod(int(up_secs), 86400)
            h, rem = divmod(rem, 3600)
            m, s = divmod(rem, 60)
            boot_t = datetime.now() - timedelta(seconds=up_secs)
            print(f"    Boot time: {boot_t.strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"    Uptime:    {d}d {h}h {m}m {s}s ({up_secs:.0f}s)")
        except FileNotFoundError:
            pass

        # systemd-analyze
        for cmd_label, cmd in [
            ("Boot Time", ["systemd-analyze"]),
            ("Slowest Units", ["systemd-analyze", "blame"]),
        ]:
            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=10
                )
                if result.returncode == 0:
                    lines = result.stdout.strip().split("\n")
                    print(f"\n  [{cmd_label}]")
                    for line in lines[:12]:
                        print(f"    {line}")
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass

    elif system == "Darwin":
        try:
            result = subprocess.run(
                ["sysctl", "-n", "kern.boottime"],
                capture_output=True, text=True, timeout=5
            )
            match = re.search(r'sec\s*=\s*(\d+)', result.stdout)
            if match:
                boot_dt = datetime.fromtimestamp(int(match.group(1)))
                uptime = datetime.now() - boot_dt
                d = uptime.days
                h = uptime.seconds // 3600
                m = (uptime.seconds % 3600) // 60
                s = uptime.seconds % 60
                print(f"    Boot time: {boot_dt.strftime('%Y-%m-%d %H:%M:%S')}")
                print(f"    Uptime:    {d}d {h}h {m}m {s}s")
                print(f"    Total:     {uptime.total_seconds():.0f}s")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print("    Could not determine boot time")
    print()


# =============================================================================
# DEMO 5: Firmware and Hardware Information
# =============================================================================

def demo_firmware_hardware_info():
    """Explore firmware/hardware info: CPU features, caches, NUMA, BIOS."""
    print("=" * 70)
    print("DEMO 5: Firmware & Hardware Information")
    print("=" * 70)

    system = platform.system()
    print(f"\n  [CPU Information]")

    if system == "Linux":
        try:
            with open("/proc/cpuinfo", "r") as f:
                cpuinfo = f.read()
            targets = {
                "model name": "Model", "cpu MHz": "Frequency (MHz)",
                "cache size": "Cache", "cpu cores": "Cores",
                "microcode": "Microcode",
            }
            for line in cpuinfo.split("\n"):
                for key, label in list(targets.items()):
                    if line.strip().startswith(key):
                        print(f"    {label}: {line.split(':', 1)[1].strip()}")
                        del targets[key]
                        break

            # HFT-relevant CPU flags
            for line in cpuinfo.split("\n"):
                if line.startswith("flags"):
                    flags = line.split(":", 1)[1].split()
                    hft_flags = [
                        f for f in flags if f in {
                            "tsc", "rdtscp", "constant_tsc", "nonstop_tsc",
                            "avx", "avx2", "avx512f", "sse4_1", "sse4_2",
                            "popcnt", "bmi1", "bmi2", "rdrand",
                        }
                    ]
                    print(f"    CPU flags: {len(flags)} total")
                    print(f"    HFT-relevant: {' '.join(hft_flags)}")
                    break
        except FileNotFoundError:
            pass

        # BIOS/firmware
        print(f"\n  [BIOS/UEFI Firmware]")
        dmi = {
            "/sys/class/dmi/id/bios_vendor": "Vendor",
            "/sys/class/dmi/id/bios_version": "Version",
            "/sys/class/dmi/id/bios_date": "Date",
            "/sys/class/dmi/id/product_name": "Product",
        }
        for path, label in dmi.items():
            try:
                with open(path, "r") as f:
                    print(f"    {label}: {f.read().strip()}")
            except (FileNotFoundError, PermissionError):
                pass

    elif system == "Darwin":
        hw_keys = [
            ("machdep.cpu.brand_string", "CPU Model"),
            ("hw.physicalcpu", "Physical Cores"),
            ("hw.logicalcpu", "Logical CPUs"),
            ("hw.cpufrequency_max", "Max CPU Freq"),
            ("hw.memsize", "Total Memory"),
            ("hw.l1icachesize", "L1I Cache"),
            ("hw.l1dcachesize", "L1D Cache"),
            ("hw.l2cachesize", "L2 Cache"),
            ("hw.l3cachesize", "L3 Cache"),
            ("hw.cachelinesize", "Cache Line"),
            ("hw.pagesize", "Page Size"),
            ("hw.packages", "CPU Packages"),
        ]
        for key, label in hw_keys:
            try:
                result = subprocess.run(
                    ["sysctl", "-n", key],
                    capture_output=True, text=True, timeout=5
                )
                val = result.stdout.strip()
                if val and result.returncode == 0:
                    try:
                        n = int(val)
                        if n >= 1024 ** 3:
                            val = f"{n:,} ({n / 1024**3:.1f} GB)"
                        elif n >= 1024 ** 2:
                            val = f"{n:,} ({n // (1024**2)} MB)"
                        elif n >= 1024 and "cache" in key.lower():
                            val = f"{n:,} ({n // 1024} KB)"
                        elif key == "hw.cpufrequency_max":
                            val = f"{n:,} ({n / 1e9:.2f} GHz)"
                    except ValueError:
                        pass
                    print(f"    {label}: {val}")
            except (subprocess.TimeoutExpired, FileNotFoundError):
                pass

        # CPU features (x86 only — Apple Silicon won't have these)
        try:
            result = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.features"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0 and result.stdout.strip():
                features = result.stdout.strip().split()
                hft = [f for f in features if f in {
                    "TSC", "RDTSCP", "AVX1.0", "AVX2", "SSE4.1",
                    "SSE4.2", "AES", "RDRAND", "POPCNT", "FMA",
                }]
                print(f"    CPU features: {len(features)} total")
                if hft:
                    print(f"    HFT-relevant: {' '.join(hft)}")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

        # Hardware model via system_profiler
        print(f"\n  [Hardware Model]")
        try:
            result = subprocess.run(
                ["system_profiler", "SPHardwareDataType"],
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                for line in result.stdout.strip().split("\n"):
                    line = line.strip()
                    if line and ":" in line and not line.startswith("Hardware"):
                        print(f"    {line}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass

        # Rosetta check
        try:
            result = subprocess.run(
                ["sysctl", "-n", "sysctl.proc_translated"],
                capture_output=True, text=True, timeout=5
            )
            if result.stdout.strip() == "1":
                print(f"\n    NOTE: Running under Rosetta 2 (x86 on ARM)")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print()
    print("*" * 70)
    print("*  Day 7: Boot Process & Init                                       *")
    print("*  Operating Systems — HFT Interview Preparation                    *")
    print("*" * 70)
    print(f"\n  Platform: {platform.system()} {platform.release()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print(f"  Machine:  {platform.machine()}\n")

    demos = [
        ("1", "Kernel Command Line Parameters", demo_kernel_command_line),
        ("2", "Loaded Kernel Modules",          demo_kernel_modules),
        ("3", "HFT-Relevant Boot Parameters",   demo_hft_boot_params),
        ("4", "System Boot Timeline & Uptime",  demo_boot_timeline),
        ("5", "Firmware & Hardware Information", demo_firmware_hardware_info),
    ]

    for num, title, func in demos:
        try:
            func()
        except Exception as e:
            print(f"  [Demo {num} error: {e}]\n")

    print("=" * 70)
    print("KEY TAKEAWAYS")
    print("=" * 70)
    print("""
    1. BOOT CHAIN = TRUST CHAIN: firmware -> bootloader -> kernel -> init.
       Each stage verifies/loads the next.  Know the failure modes at each.

    2. KERNEL COMMAND LINE = FIRST TUNING LAYER: isolcpus, nohz_full,
       rcu_nocbs, idle=poll are set at boot and cannot be changed at
       runtime.  They are the foundation of HFT system tuning.

    3. INITRAMFS BRIDGES THE GAP: Kernel needs drivers to mount root,
       but drivers may be on root.  HFT systems compile drivers in
       and skip initramfs for faster boot.

    4. SYSTEMD CONTROLS POST-KERNEL BOOT: Use systemd-analyze blame
       to find slow services.  Every second matters for power-failure
       recovery during trading hours.

    5. KNOW YOUR HARDWARE FROM THE OS: CPU features (TSC, AVX), caches,
       NUMA topology, NIC model — all queryable and all inform tuning.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "The kernel's command-line parameters" — every boot
#   parameter, including HFT-relevant isolcpus/nohz_full/rcu_nocbs.
#   https://docs.kernel.org/admin-guide/kernel-parameters.html
# - Kernel docs, "ramfs, rootfs and initramfs" — how the early root
#   filesystem is built and mounted during boot.
#   https://docs.kernel.org/filesystems/ramfs-rootfs-initramfs.html
# - bootup(7) — the systemd boot sequence from initramfs to targets.
#   https://man7.org/linux/man-pages/man7/bootup.7.html
# =============================================================================
