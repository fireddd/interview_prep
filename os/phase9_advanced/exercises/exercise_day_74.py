"""
Exercise -- Day 74: Containers & Isolation
=============================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_74.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Which of the following is NOT a Linux namespace type?
    A) PID namespace (isolates process IDs)
    B) NET namespace (isolates network stack)
    C) CPU namespace (isolates CPU scheduling)
    D) MNT namespace (isolates mount points)

Q2: seccomp BPF filters operate by:
    A) Encrypting system call arguments before passing them to the kernel
    B) Attaching a BPF program that inspects each system call number
       (and optionally arguments) and returns an action: allow, kill,
       trap, or errno
    C) Replacing the system call table with a filtered version
    D) Running all system calls in a separate virtual machine

Q3: Linux capabilities split root's privileges into ~40 distinct units.
    What advantage does this provide for containers?
    A) A container can run as UID 0 but with only the specific
       capabilities it needs (e.g., CAP_NET_BIND_SERVICE to bind
       port 80) rather than full root privileges
    B) Capabilities allow containers to access hardware directly
    C) Capabilities replace the need for user namespaces entirely
    D) Capabilities make containers immune to kernel vulnerabilities

Q4: In an overlay filesystem (used by Docker), what happens when a
    container modifies a file from the lower (image) layer?
    A) The lower layer file is modified in place
    B) The file is copied to the upper (writable) layer before
       modification (copy-on-write), leaving the lower layer unchanged
    C) The modification is stored in memory and lost on restart
    D) The container is killed because lower layers are immutable

Q5: Containers provide weaker isolation than VMs because:
    A) Containers cannot limit CPU or memory usage
    B) All containers share the host kernel -- a kernel vulnerability
       in one container can potentially compromise the host and all
       other containers
    C) Containers cannot have their own network interfaces
    D) Container images are always larger than VM images

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  There is no "CPU namespace" in Linux. The kernel provides:
        PID, NET, MNT, UTS, IPC, USER, CGROUP, and TIME namespaces.
        CPU scheduling isolation is achieved through cgroups (cpu
        controller), not namespaces. Each namespace type isolates a
        specific global resource.

Q2 = B  seccomp-BPF loads a BPF (Berkeley Packet Filter) program into
        the kernel that runs on every system call entry. The program
        inspects the syscall number and arguments (via struct
        seccomp_data) and returns one of: SECCOMP_RET_ALLOW,
        SECCOMP_RET_KILL_THREAD, SECCOMP_RET_TRAP, SECCOMP_RET_ERRNO,
        or SECCOMP_RET_LOG. Docker's default profile blocks ~44 of
        ~300+ syscalls.

Q3 = A  Instead of giving a container full root (all ~40 capabilities),
        you grant only what it needs. A web server might only need
        CAP_NET_BIND_SERVICE (bind ports < 1024) and CAP_CHOWN. If
        compromised, the attacker cannot load kernel modules
        (CAP_SYS_MODULE), mount filesystems (CAP_SYS_ADMIN), or
        trace processes (CAP_SYS_PTRACE). This is defense in depth.

Q4 = B  OverlayFS implements copy-on-write at the file level. When a
        container writes to a file from a lower layer, the entire file
        is first copied up to the upper (container-specific) writable
        layer. Subsequent writes go to the upper copy. The lower layer
        is never modified, allowing it to be shared across many
        containers from the same image. Deletes create "whiteout"
        files in the upper layer.

Q5 = B  VMs run their own kernel on virtualized hardware -- a guest
        kernel bug only affects that VM. Containers share the host
        kernel, so a kernel exploit (e.g., via a syscall vulnerability)
        can escape the container boundary. This is why hardening
        (seccomp, capabilities, user namespaces, AppArmor/SELinux) is
        critical for container security. gVisor and Kata Containers
        add kernel-level isolation to containers.
"""

import os
import sys
import time
import platform
import collections
import json
import threading
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Explore Process Namespaces
# =============================================================================
def exercise_1():
    """
    TODO: Explore the current process's namespaces.

    On Linux:
    1. List all entries in /proc/self/ns/
    2. For each namespace, read the symlink target (e.g., "mnt:[4026531840]")
    3. Parse the namespace type and inode number
    4. Compare with PID 1's namespaces (/proc/1/ns/) to determine if
       we're in a container (different namespace inodes = containerized)

    On macOS (or if /proc not available):
    1. Simulate namespace data with realistic values
    2. Show what each namespace type isolates
    3. Demonstrate the container detection logic with sample data

    Return a dict mapping namespace types to their inode numbers,
    plus a "containerized" boolean.
    """
    pass


# =============================================================================
# EXERCISE 2: Container Resource Tracker
# =============================================================================
def exercise_2():
    """
    TODO: Build a container resource tracker that monitors simulated containers.

    Implement a ContainerTracker class:
    1. Track N containers, each with:
       - container_id (short hex string)
       - name
       - cpu_limit_millicores (e.g., 2000 = 2 cores)
       - memory_limit_mb
       - current cpu_usage_millicores (simulated)
       - current memory_usage_mb (simulated)
       - network_rx_bytes, network_tx_bytes
       - pids_count
       - status: "running", "throttled", "oom_killed"

    2. simulate_tick(): For each container:
       - Randomize CPU usage (0 to 1.5x limit)
       - If CPU > limit, set status to "throttled" and cap usage
       - Randomize memory usage (0 to 1.2x limit)
       - If memory > limit, set status to "oom_killed" and reset usage to 0
       - Accumulate network bytes

    3. get_summary() -> formatted table of all containers
    4. get_alerts() -> list of containers that are throttled or OOM-killed

    Create 5 containers with varying limits. Run 10 ticks.
    Return the final state and all alerts generated.
    """
    pass


# =============================================================================
# EXERCISE 3: Capability-Based Permission System
# =============================================================================
def exercise_3():
    """
    TODO: Simulate a Linux capability-based permission system.

    Define these capabilities (subset of real Linux capabilities):
        CAP_CHOWN, CAP_NET_BIND_SERVICE, CAP_NET_RAW, CAP_SYS_ADMIN,
        CAP_SYS_MODULE, CAP_SYS_PTRACE, CAP_SYS_TIME, CAP_DAC_OVERRIDE,
        CAP_SETUID, CAP_SETGID, CAP_KILL, CAP_NET_ADMIN

    Implement:
    1. A CapabilitySet class that tracks effective, permitted, and
       inheritable capability sets (each is a set of capability names)
    2. Predefined profiles:
       - "full_root": all capabilities
       - "docker_default": common Docker set (drop SYS_ADMIN, SYS_MODULE,
         SYS_PTRACE, SYS_TIME, NET_RAW)
       - "web_server": only NET_BIND_SERVICE, CHOWN, SETUID, SETGID
       - "minimal": empty set
    3. check_permission(operation) -> (allowed: bool, required_cap: str)
       Operations to check:
       - "bind_port_80" requires CAP_NET_BIND_SERVICE
       - "load_module" requires CAP_SYS_MODULE
       - "mount_fs" requires CAP_SYS_ADMIN
       - "kill_process" requires CAP_KILL
       - "change_time" requires CAP_SYS_TIME
       - "raw_socket" requires CAP_NET_RAW
       - "ptrace" requires CAP_SYS_PTRACE
    4. Compare attack surface: count how many dangerous operations each
       profile allows vs blocks

    Return a comparison table of profiles and their security posture.
    """
    pass


# =============================================================================
# EXERCISE 4: Layered Filesystem Simulator (Overlay-style)
# =============================================================================
def exercise_4():
    """
    TODO: Implement a layered filesystem simulator mimicking OverlayFS.

    Implement a LayeredFS class with:
    1. Multiple read-only lower layers (representing image layers)
    2. One writable upper layer (representing container changes)
    3. Operations:
       - read(path) -> content or FileNotFoundError
         (search upper first, then lower layers top-to-bottom)
       - write(path, content) -> copies-up from lower if needed, writes to upper
       - delete(path) -> creates a "whiteout" marker in upper layer
       - list_dir(path) -> merge directory listings from all layers,
         excluding whiteout entries
       - get_layer_info() -> show which files are in which layers

    Set up layers:
    Layer 0 (base OS):  /etc/passwd, /etc/hostname, /bin/sh, /lib/libc.so
    Layer 1 (app):      /app/server.py, /app/config.json, /etc/hostname (override)
    Layer 2 (upper/rw): initially empty

    Then perform:
    - read("/etc/hostname")  -> should get Layer 1's version
    - write("/app/config.json", '{"port": 9090}')  -> copy-up + modify
    - write("/app/newfile.txt", "hello")  -> new file in upper
    - delete("/etc/passwd")  -> whiteout
    - list_dir("/app")  -> merged listing
    - list_dir("/etc")  -> should not show passwd (whiteout)

    Return the final state of all layers and operation results.
    """
    pass


# =============================================================================
# EXERCISE 5: Seccomp Filter Simulator
# =============================================================================
def exercise_5():
    """
    TODO: Model seccomp BPF filter decisions.

    Implement a SeccompFilter class:
    1. Support two modes:
       - Whitelist (default deny): only explicitly allowed syscalls pass
       - Blacklist (default allow): only explicitly blocked syscalls are denied
    2. Actions for each rule: ALLOW, KILL, ERRNO(n), LOG, TRAP
    3. Rules can match on:
       - Syscall number
       - Syscall name (mapped from a table)
       - Argument values (simplified: arg0 comparison)

    Implement:
    - add_rule(syscall, action, arg_filter=None)
    - evaluate(syscall, args=None) -> action taken
    - get_stats() -> counts of allow/deny/log per syscall

    Create two profiles:
    1. Docker-default-like: blacklist ~15 dangerous syscalls
       (mount, umount2, reboot, swapon, swapoff, init_module,
        delete_module, acct, settimeofday, sethostname, pivot_root,
        keyctl, bpf, userfaultfd, perf_event_open)
    2. Ultra-restrictive (for a pure compute job): whitelist only
       read, write, open, close, mmap, munmap, brk, exit_group,
       rt_sigaction, rt_sigprocmask, clock_gettime, fstat

    Simulate 30 syscalls and report what each profile would do.

    Return stats for both profiles.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Explore process namespaces."""
    NAMESPACE_DESCRIPTIONS = {
        "cgroup": "Isolates cgroup root directory view",
        "ipc":    "Isolates System V IPC and POSIX message queues",
        "mnt":    "Isolates mount points (filesystem tree)",
        "net":    "Isolates network stack (interfaces, routing, ports)",
        "pid":    "Isolates process ID number space",
        "pid_for_children": "PID namespace for future children",
        "time":   "Isolates CLOCK_MONOTONIC and CLOCK_BOOTTIME",
        "user":   "Isolates UID/GID mappings and capabilities",
        "uts":    "Isolates hostname and NIS domain name",
    }

    namespaces = {}
    containerized = False

    system = platform.system()

    if system == "Linux" and os.path.isdir("/proc/self/ns"):
        ns_dir = "/proc/self/ns"
        entries = os.listdir(ns_dir)

        for entry in sorted(entries):
            try:
                target = os.readlink(os.path.join(ns_dir, entry))
                # Parse "mnt:[4026531840]" -> type=mnt, inode=4026531840
                ns_type = target.split(":")[0]
                inode = int(target.split("[")[1].rstrip("]"))
                namespaces[entry] = {
                    "type": ns_type,
                    "inode": inode,
                    "description": NAMESPACE_DESCRIPTIONS.get(entry, "Unknown"),
                }
            except (OSError, ValueError, IndexError):
                namespaces[entry] = {"type": entry, "inode": 0,
                                     "description": "Could not read"}

        # Compare with PID 1 to detect containerization
        try:
            pid1_ns = {}
            for entry in entries:
                target = os.readlink(f"/proc/1/ns/{entry}")
                inode = int(target.split("[")[1].rstrip("]"))
                pid1_ns[entry] = inode

            for entry, info in namespaces.items():
                if entry in pid1_ns and info["inode"] != pid1_ns[entry]:
                    containerized = True
                    info["differs_from_pid1"] = True
                else:
                    info["differs_from_pid1"] = False
        except (OSError, PermissionError):
            pass  # Cannot read PID 1 namespaces (normal for non-root)
    else:
        # Simulate for macOS or systems without /proc
        simulated_host = {
            "cgroup": 4026531835, "ipc": 4026531839, "mnt": 4026531840,
            "net": 4026531992, "pid": 4026531836, "user": 4026531837,
            "uts": 4026531838,
        }
        simulated_container = {
            "cgroup": 4026532456, "ipc": 4026532390, "mnt": 4026532388,
            "net": 4026532193, "pid": 4026532391, "user": 4026531837,
            "uts": 4026532389,
        }

        for ns_type in sorted(NAMESPACE_DESCRIPTIONS.keys()):
            if ns_type == "pid_for_children" or ns_type == "time":
                continue
            host_inode = simulated_host.get(ns_type, 0)
            cont_inode = simulated_container.get(ns_type, 0)
            differs = host_inode != cont_inode
            namespaces[ns_type] = {
                "type": ns_type,
                "inode": cont_inode,
                "host_inode": host_inode,
                "differs_from_pid1": differs,
                "description": NAMESPACE_DESCRIPTIONS[ns_type],
            }
            if differs:
                containerized = True

    # Display
    print("  Process Namespaces:")
    if system != "Linux":
        print("  (Simulated -- not running on Linux)\n")
    print(f"    {'Namespace':<12} {'Inode':>12} {'Isolated':>10} Description")
    print(f"    {'-'*12} {'-'*12} {'-'*10} {'-'*40}")
    for ns, info in sorted(namespaces.items()):
        isolated = "YES" if info.get("differs_from_pid1") else "no"
        print(f"    {ns:<12} {info['inode']:>12} {isolated:>10} "
              f"{info.get('description', '')}")

    print(f"\n    Container detected: {'YES' if containerized else 'no (host)'}")
    if containerized:
        diff_ns = [ns for ns, i in namespaces.items()
                   if i.get("differs_from_pid1")]
        print(f"    Isolated namespaces: {', '.join(diff_ns)}")

    result = {ns: info["inode"] for ns, info in namespaces.items()}
    result["containerized"] = containerized
    return result


def solution_2():
    """Build a container resource tracker."""
    import random
    random.seed(42)

    class Container:
        def __init__(self, cid, name, cpu_limit, mem_limit):
            self.cid = cid
            self.name = name
            self.cpu_limit_mc = cpu_limit
            self.mem_limit_mb = mem_limit
            self.cpu_usage_mc = 0
            self.mem_usage_mb = 0
            self.net_rx = 0
            self.net_tx = 0
            self.pids = random.randint(1, 20)
            self.status = "running"

    class ContainerTracker:
        def __init__(self):
            self.containers = []
            self.alerts = []

        def add(self, container):
            self.containers.append(container)

        def simulate_tick(self, tick_num):
            for c in self.containers:
                if c.status == "oom_killed":
                    # Restart after OOM
                    c.status = "running"
                    c.mem_usage_mb = 0

                # Simulate CPU
                desired_cpu = random.randint(0, int(c.cpu_limit_mc * 1.5))
                if desired_cpu > c.cpu_limit_mc:
                    c.cpu_usage_mc = c.cpu_limit_mc
                    c.status = "throttled"
                    self.alerts.append({
                        "tick": tick_num, "container": c.name,
                        "type": "cpu_throttled",
                        "detail": f"wanted {desired_cpu}mc, capped at {c.cpu_limit_mc}mc"
                    })
                else:
                    c.cpu_usage_mc = desired_cpu
                    if c.status == "throttled":
                        c.status = "running"

                # Simulate memory
                delta_mem = random.randint(-50, 100)
                c.mem_usage_mb = max(10, c.mem_usage_mb + delta_mem)
                if c.mem_usage_mb > c.mem_limit_mb:
                    self.alerts.append({
                        "tick": tick_num, "container": c.name,
                        "type": "oom_killed",
                        "detail": f"using {c.mem_usage_mb}MB > limit {c.mem_limit_mb}MB"
                    })
                    c.status = "oom_killed"
                    c.mem_usage_mb = 0

                # Network
                c.net_rx += random.randint(1000, 50000)
                c.net_tx += random.randint(500, 30000)
                c.pids = max(1, c.pids + random.randint(-2, 3))

        def get_summary(self):
            lines = []
            header = (f"    {'ID':<14} {'Name':<12} {'CPU':>10} {'MEM':>10} "
                      f"{'NET RX':>10} {'PIDs':>5} {'Status':<12}")
            lines.append(header)
            lines.append(f"    {'-'*14} {'-'*12} {'-'*10} {'-'*10} "
                         f"{'-'*10} {'-'*5} {'-'*12}")
            for c in self.containers:
                cpu_str = f"{c.cpu_usage_mc}/{c.cpu_limit_mc}mc"
                mem_str = f"{c.mem_usage_mb}/{c.mem_limit_mb}MB"
                net_str = f"{c.net_rx // 1024}KB"
                lines.append(
                    f"    {c.cid:<14} {c.name:<12} {cpu_str:>10} "
                    f"{mem_str:>10} {net_str:>10} {c.pids:>5} {c.status:<12}"
                )
            return "\n".join(lines)

    tracker = ContainerTracker()
    containers_config = [
        ("a1b2c3d4e5f6", "nginx",    1000, 256),
        ("f6e5d4c3b2a1", "postgres", 2000, 1024),
        ("1234abcd5678", "redis",    500,  128),
        ("abcdef123456", "app-api",  2000, 512),
        ("987654fedcba", "worker",   4000, 2048),
    ]
    for cid, name, cpu, mem in containers_config:
        tracker.add(Container(cid, name, cpu, mem))

    print("  Container Resource Tracker:")
    for tick in range(10):
        tracker.simulate_tick(tick)

    print(tracker.get_summary())

    if tracker.alerts:
        print(f"\n  Alerts ({len(tracker.alerts)} total):")
        for a in tracker.alerts[-10:]:  # Show last 10
            print(f"    [tick {a['tick']}] {a['container']}: "
                  f"{a['type']} -- {a['detail']}")
        if len(tracker.alerts) > 10:
            print(f"    ... and {len(tracker.alerts) - 10} earlier alerts")

    oom_count = sum(1 for a in tracker.alerts if a["type"] == "oom_killed")
    throttle_count = sum(1 for a in tracker.alerts if a["type"] == "cpu_throttled")
    print(f"\n  Summary: {oom_count} OOM kills, {throttle_count} CPU throttle events")

    return {
        "containers": {c.name: c.status for c in tracker.containers},
        "alerts": tracker.alerts,
        "oom_kills": oom_count,
        "throttle_events": throttle_count,
    }


def solution_3():
    """Simulate capability-based permission system."""

    ALL_CAPS = {
        "CAP_CHOWN", "CAP_NET_BIND_SERVICE", "CAP_NET_RAW",
        "CAP_SYS_ADMIN", "CAP_SYS_MODULE", "CAP_SYS_PTRACE",
        "CAP_SYS_TIME", "CAP_DAC_OVERRIDE", "CAP_SETUID",
        "CAP_SETGID", "CAP_KILL", "CAP_NET_ADMIN",
    }

    OPERATION_MAP = {
        "bind_port_80":  "CAP_NET_BIND_SERVICE",
        "load_module":   "CAP_SYS_MODULE",
        "mount_fs":      "CAP_SYS_ADMIN",
        "kill_process":  "CAP_KILL",
        "change_time":   "CAP_SYS_TIME",
        "raw_socket":    "CAP_NET_RAW",
        "ptrace":        "CAP_SYS_PTRACE",
        "change_owner":  "CAP_CHOWN",
        "override_dac":  "CAP_DAC_OVERRIDE",
        "set_uid":       "CAP_SETUID",
        "net_config":    "CAP_NET_ADMIN",
    }

    DANGEROUS_OPS = {"load_module", "mount_fs", "ptrace", "change_time",
                     "raw_socket", "override_dac", "net_config"}

    class CapabilitySet:
        def __init__(self, name, effective=None):
            self.name = name
            self.effective = effective or set()

        def check_permission(self, operation):
            required = OPERATION_MAP.get(operation)
            if required is None:
                return True, None  # Unknown operation, allow
            allowed = required in self.effective
            return allowed, required

    profiles = {
        "full_root": CapabilitySet("full_root", ALL_CAPS.copy()),
        "docker_default": CapabilitySet("docker_default",
            ALL_CAPS - {"CAP_SYS_ADMIN", "CAP_SYS_MODULE",
                        "CAP_SYS_PTRACE", "CAP_SYS_TIME", "CAP_NET_RAW"}),
        "web_server": CapabilitySet("web_server",
            {"CAP_NET_BIND_SERVICE", "CAP_CHOWN", "CAP_SETUID", "CAP_SETGID"}),
        "minimal": CapabilitySet("minimal", set()),
    }

    # Display profiles
    print("  Capability-Based Permission System:")
    print(f"\n    {'Profile':<18} {'Capabilities':>5} Description")
    print(f"    {'-'*18} {'-'*5} {'-'*40}")
    for name, profile in profiles.items():
        print(f"    {name:<18} {len(profile.effective):>5} "
              f"{', '.join(sorted(profile.effective)) or '(none)'}")

    # Test operations against all profiles
    print(f"\n    Operation Permissions:")
    print(f"    {'Operation':<16} {'Required Cap':<24} ", end="")
    for pname in profiles:
        print(f"{pname[:8]:>10}", end="")
    print()
    print(f"    {'-'*16} {'-'*24} ", end="")
    for _ in profiles:
        print(f"{'-'*10}", end="")
    print()

    results = {pname: {"allowed": 0, "denied": 0, "dangerous_allowed": 0}
               for pname in profiles}

    for op, cap in sorted(OPERATION_MAP.items()):
        dangerous = op in DANGEROUS_OPS
        danger_marker = " *" if dangerous else "  "
        print(f"    {op:<16} {cap:<24}", end="")
        for pname, profile in profiles.items():
            allowed, _ = profile.check_permission(op)
            symbol = "ALLOW" if allowed else "DENY"
            if allowed:
                results[pname]["allowed"] += 1
                if dangerous:
                    results[pname]["dangerous_allowed"] += 1
            else:
                results[pname]["denied"] += 1
            print(f"{symbol:>10}", end="")
        print(danger_marker)

    print(f"\n    * = dangerous operation")
    print(f"\n    Security Posture Summary:")
    print(f"    {'Profile':<18} {'Allowed':>8} {'Denied':>8} {'Dangerous':>10} "
          f"{'Attack Surface':>15}")
    print(f"    {'-'*18} {'-'*8} {'-'*8} {'-'*10} {'-'*15}")
    for pname, stats in results.items():
        total = stats["allowed"] + stats["denied"]
        surface = f"{stats['allowed']}/{total} ops"
        print(f"    {pname:<18} {stats['allowed']:>8} {stats['denied']:>8} "
              f"{stats['dangerous_allowed']:>10} {surface:>15}")

    return results


def solution_4():
    """Implement a layered filesystem simulator."""

    class LayeredFS:
        WHITEOUT = object()  # Sentinel for deleted files

        def __init__(self):
            self.layers = []  # Index 0 = lowest (base), last = upper (writable)

        def add_lower_layer(self, files):
            """Add a read-only lower layer. files: {path: content}"""
            self.layers.append({"files": dict(files), "writable": False})

        def add_upper_layer(self):
            """Add the writable upper layer."""
            self.layers.append({"files": {}, "writable": True})

        def _upper(self):
            return self.layers[-1]

        def read(self, path):
            # Search from top (upper) to bottom (base)
            for layer in reversed(self.layers):
                if path in layer["files"]:
                    content = layer["files"][path]
                    if content is self.WHITEOUT:
                        raise FileNotFoundError(f"File deleted: {path}")
                    return content
            raise FileNotFoundError(f"No such file: {path}")

        def write(self, path, content):
            upper = self._upper()
            # Copy-up check: if file exists in lower but not upper
            if path not in upper["files"]:
                for layer in reversed(self.layers[:-1]):
                    if path in layer["files"]:
                        # Copy-up (we just write to upper; original stays)
                        break
            upper["files"][path] = content

        def delete(self, path):
            # Check file exists somewhere
            found = False
            for layer in reversed(self.layers):
                if path in layer["files"]:
                    if layer["files"][path] is not self.WHITEOUT:
                        found = True
                    break
            if not found:
                raise FileNotFoundError(f"No such file: {path}")
            # Create whiteout in upper
            self._upper()["files"][path] = self.WHITEOUT

        def list_dir(self, dir_path):
            if not dir_path.endswith("/"):
                dir_path += "/"
            entries = set()
            whiteouts = set()

            for layer in reversed(self.layers):
                for path, content in layer["files"].items():
                    if path.startswith(dir_path):
                        name = path[len(dir_path):].split("/")[0]
                        if content is self.WHITEOUT:
                            whiteouts.add(name)
                        elif name not in whiteouts:
                            entries.add(name)
            return sorted(entries)

        def get_layer_info(self):
            info = []
            for i, layer in enumerate(self.layers):
                label = "upper (rw)" if layer["writable"] else f"lower-{i}"
                files = {}
                for path, content in layer["files"].items():
                    if content is self.WHITEOUT:
                        files[path] = "<whiteout>"
                    else:
                        files[path] = content[:40] + "..." if len(str(content)) > 40 else content
                info.append({"layer": label, "files": files})
            return info

    # Build filesystem
    fs = LayeredFS()

    fs.add_lower_layer({
        "/etc/passwd":   "root:x:0:0::/root:/bin/bash",
        "/etc/hostname": "base-image",
        "/bin/sh":       "#!/bin/sh (ELF binary placeholder)",
        "/lib/libc.so":  "(shared library placeholder)",
    })

    fs.add_lower_layer({
        "/app/server.py":    "from flask import Flask\napp = Flask(__name__)",
        "/app/config.json":  '{"port": 8080, "debug": false}',
        "/etc/hostname":     "app-container",  # Override base
    })

    fs.add_upper_layer()

    # Operations
    results = []
    print("  Layered Filesystem (OverlayFS) Simulator:")

    # Read /etc/hostname -- should get layer 1's version
    val = fs.read("/etc/hostname")
    print(f"\n    read('/etc/hostname') = '{val}'")
    print(f"      -> From Layer 1 (app), overrides Layer 0 (base)")
    results.append(("read /etc/hostname", val))

    # Write to /app/config.json -- copy-up
    fs.write("/app/config.json", '{"port": 9090, "debug": true}')
    val = fs.read("/app/config.json")
    print(f"\n    write('/app/config.json', ...) -> copy-up to upper layer")
    print(f"    read('/app/config.json') = '{val}'")
    results.append(("write config.json", val))

    # New file
    fs.write("/app/newfile.txt", "hello from container")
    val = fs.read("/app/newfile.txt")
    print(f"\n    write('/app/newfile.txt', 'hello from container') -> new in upper")
    print(f"    read('/app/newfile.txt') = '{val}'")
    results.append(("write newfile.txt", val))

    # Delete
    fs.delete("/etc/passwd")
    print(f"\n    delete('/etc/passwd') -> whiteout in upper layer")
    try:
        fs.read("/etc/passwd")
    except FileNotFoundError as e:
        print(f"    read('/etc/passwd') -> {e}")
    results.append(("delete passwd", "whiteout"))

    # List dirs
    app_listing = fs.list_dir("/app")
    etc_listing = fs.list_dir("/etc")
    print(f"\n    list_dir('/app') = {app_listing}")
    print(f"    list_dir('/etc') = {etc_listing}  (passwd hidden by whiteout)")

    # Show layer state
    print(f"\n  Layer state:")
    for info in fs.get_layer_info():
        print(f"    {info['layer']}:")
        for path, content in sorted(info["files"].items()):
            print(f"      {path}: {content}")

    return {"operations": results, "layers": fs.get_layer_info()}


def solution_5():
    """Model seccomp filter decisions."""
    import random
    random.seed(99)

    # Simplified syscall table (name -> number)
    SYSCALL_TABLE = {
        "read": 0, "write": 1, "open": 2, "close": 3, "fstat": 5,
        "mmap": 9, "munmap": 11, "brk": 12, "rt_sigaction": 13,
        "rt_sigprocmask": 14, "ioctl": 16, "access": 21,
        "pipe": 22, "select": 23, "socket": 41, "connect": 42,
        "accept": 43, "sendto": 44, "recvfrom": 45,
        "clone": 56, "fork": 57, "execve": 59, "exit_group": 231,
        "mount": 165, "umount2": 166, "reboot": 169,
        "swapon": 167, "swapoff": 168, "init_module": 175,
        "delete_module": 176, "acct": 163, "settimeofday": 164,
        "sethostname": 170, "pivot_root": 155, "keyctl": 250,
        "bpf": 321, "userfaultfd": 323, "perf_event_open": 298,
        "clock_gettime": 228, "getpid": 39, "getuid": 102,
    }

    REVERSE_TABLE = {v: k for k, v in SYSCALL_TABLE.items()}

    class SeccompFilter:
        def __init__(self, name, default_action="ALLOW"):
            self.name = name
            self.default_action = default_action
            self.rules = {}  # syscall_name -> action
            self.stats = collections.defaultdict(
                lambda: {"allow": 0, "deny": 0, "log": 0}
            )

        def add_rule(self, syscall_name, action):
            self.rules[syscall_name] = action

        def evaluate(self, syscall_name):
            if syscall_name in self.rules:
                action = self.rules[syscall_name]
            else:
                action = self.default_action

            if action in ("ALLOW",):
                self.stats[syscall_name]["allow"] += 1
            elif action in ("KILL", "ERRNO"):
                self.stats[syscall_name]["deny"] += 1
            elif action == "LOG":
                self.stats[syscall_name]["log"] += 1
                self.stats[syscall_name]["allow"] += 1  # LOG still allows

            return action

    # Profile 1: Docker-default-like (blacklist)
    docker_filter = SeccompFilter("docker_default", default_action="ALLOW")
    docker_blocked = [
        "mount", "umount2", "reboot", "swapon", "swapoff",
        "init_module", "delete_module", "acct", "settimeofday",
        "sethostname", "pivot_root", "keyctl", "bpf",
        "userfaultfd", "perf_event_open",
    ]
    for sc in docker_blocked:
        docker_filter.add_rule(sc, "ERRNO")

    # Profile 2: Ultra-restrictive (whitelist)
    strict_filter = SeccompFilter("strict_compute", default_action="KILL")
    strict_allowed = [
        "read", "write", "open", "close", "mmap", "munmap", "brk",
        "exit_group", "rt_sigaction", "rt_sigprocmask",
        "clock_gettime", "fstat",
    ]
    for sc in strict_allowed:
        strict_filter.add_rule(sc, "ALLOW")

    # Simulate syscalls
    all_syscalls = list(SYSCALL_TABLE.keys())
    test_sequence = [random.choice(all_syscalls) for _ in range(30)]

    print("  Seccomp Filter Simulator:")
    print(f"\n    Docker-default profile: {len(docker_blocked)} blocked syscalls")
    print(f"    Strict-compute profile: {len(strict_allowed)} allowed syscalls")

    print(f"\n    {'#':>3} {'Syscall':<20} {'Docker':>10} {'Strict':>10}")
    print(f"    {'-'*3} {'-'*20} {'-'*10} {'-'*10}")

    for i, sc in enumerate(test_sequence):
        docker_result = docker_filter.evaluate(sc)
        strict_result = strict_filter.evaluate(sc)
        docker_mark = "  " if docker_result == "ALLOW" else " !"
        strict_mark = "  " if strict_result == "ALLOW" else " !"
        print(f"    {i+1:>3} {sc:<20} {docker_result:>10}{docker_mark} "
              f"{strict_result:>10}{strict_mark}")

    # Summary
    print(f"\n    Summary:")
    for filt in [docker_filter, strict_filter]:
        total_allow = sum(s["allow"] for s in filt.stats.values())
        total_deny = sum(s["deny"] for s in filt.stats.values())
        total = total_allow + total_deny
        print(f"\n    {filt.name}:")
        print(f"      Allowed: {total_allow}/{total} ({total_allow/total*100:.0f}%)")
        print(f"      Denied:  {total_deny}/{total} ({total_deny/total*100:.0f}%)")
        denied_names = [sc for sc, s in filt.stats.items() if s["deny"] > 0]
        if denied_names:
            print(f"      Blocked syscalls hit: {', '.join(sorted(denied_names))}")

    # Attack surface comparison
    print(f"\n    Attack Surface:")
    print(f"      full (no seccomp):   {len(all_syscalls)} syscalls reachable")
    print(f"      docker_default:      {len(all_syscalls) - len(docker_blocked)} "
          f"syscalls reachable")
    print(f"      strict_compute:      {len(strict_allowed)} syscalls reachable")
    reduction = ((len(all_syscalls) - len(strict_allowed)) / len(all_syscalls)) * 100
    print(f"      Strict reduction:    {reduction:.0f}% of syscall surface removed")

    return {
        "docker": {
            "total_rules": len(docker_blocked),
            "stats": dict(docker_filter.stats),
        },
        "strict": {
            "total_rules": len(strict_allowed),
            "stats": dict(strict_filter.stats),
        },
    }


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 74: CONTAINERS & ISOLATION")
    print("=" * 60)

    print("\n--- Solution 1: Process Namespaces ---")
    solution_1()

    print("\n--- Solution 2: Container Resource Tracker ---")
    solution_2()

    print("\n--- Solution 3: Capability-Based Permissions ---")
    solution_3()

    print("\n--- Solution 4: Layered Filesystem (OverlayFS) ---")
    solution_4()

    print("\n--- Solution 5: Seccomp Filter Simulator ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
