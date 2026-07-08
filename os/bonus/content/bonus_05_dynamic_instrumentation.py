"""
Bonus 05: Dynamic Instrumentation (kprobes, uprobes, ftrace)
=============================================================

Topics Covered:
    1. kprobes -- attach to any kernel function dynamically
    2. uprobes -- attach to any userspace function without recompiling
    3. ftrace  -- Linux's built-in function tracer
    4. Tracepoints vs kprobes -- static vs dynamic instrumentation
    5. /sys/kernel/debug/tracing interface
    6. BPF/eBPF -- modern safe production tracing
    7. HFT application -- non-intrusive latency debugging

=============================================================================
SECTION 1: kprobes -- DYNAMIC KERNEL FUNCTION PROBES
=============================================================================

kprobes let you attach a handler to almost any kernel function at runtime,
without recompiling or rebooting. This is the most powerful debugging tool
for production latency investigations.

How kprobes work at the instruction level:

    ORIGINAL KERNEL CODE                 AFTER kprobe ATTACHED
    ====================                 =====================

    0xffff8800:  push rbp        -->     0xffff8800:  int3 (0xCC)
    0xffff8801:  mov rbp, rsp             0xffff8801:  mov rbp, rsp
    0xffff8804:  sub rsp, 0x20            0xffff8804:  sub rsp, 0x20
    ...                                   ...

    Step 1: Save original first byte (0x55 = push rbp)
    Step 2: Replace with INT3 breakpoint (0xCC)
    Step 3: When CPU hits INT3 -> trap -> run pre_handler()
    Step 4: Single-step original instruction (push rbp)
    Step 5: Run post_handler()
    Step 6: Resume normal execution

    ┌─────────────────────────────────────────────────────────┐
    │                  kprobe Execution Flow                   │
    │                                                         │
    │  Normal execution                                       │
    │       |                                                 │
    │       v                                                 │
    │  ┌─────────┐   INT3    ┌──────────────┐                │
    │  │ Probed  │ --------> │  pre_handler │                │
    │  │  insn   │           │ (your code)  │                │
    │  └─────────┘           └──────┬───────┘                │
    │                               |                         │
    │                               v                         │
    │                        ┌──────────────┐                │
    │                        │ Single-step  │                │
    │                        │ original insn│                │
    │                        └──────┬───────┘                │
    │                               |                         │
    │                               v                         │
    │                        ┌──────────────┐                │
    │                        │ post_handler │                │
    │                        │ (your code)  │                │
    │                        └──────┬───────┘                │
    │                               |                         │
    │                               v                         │
    │                        Resume normal execution          │
    └─────────────────────────────────────────────────────────┘

    Key properties:
    - Can probe ~90% of kernel functions (some are blacklisted)
    - Overhead: ~100-300 ns per probe hit (INT3 + single-step)
    - No kernel recompilation needed
    - Can read function arguments via pt_regs

=============================================================================
SECTION 2: uprobes -- USERSPACE FUNCTION PROBES
=============================================================================

uprobes are the userspace equivalent of kprobes. They let you attach a
handler to any function in a userspace binary without recompiling it.

    ┌─────────────────────────────────────────────────────────┐
    │                  uprobe Mechanism                        │
    │                                                         │
    │  USERSPACE BINARY (e.g., trading_engine)                │
    │  ┌──────────────────────────────────────┐               │
    │  │  0x400100:  push rbp                 │               │
    │  │  0x400101:  mov rbp, rsp  <-- probe  │               │
    │  │  ...                                 │               │
    │  └──────────────────────────────────────┘               │
    │                                                         │
    │  When uprobe attached:                                  │
    │  1. Kernel modifies the TEXT page (copy-on-write)       │
    │  2. Replaces target instruction with INT3               │
    │  3. On trap: kernel runs uprobe handler                 │
    │  4. Single-steps original instruction                   │
    │  5. Returns to userspace                                │
    │                                                         │
    │  Key difference from kprobes:                           │
    │  - Trap goes from user->kernel->handler->user           │
    │  - Higher overhead (~1-2 us) due to extra transitions   │
    │  - Works on any ELF binary with debug symbols           │
    │  - Does NOT require source code or recompilation        │
    └─────────────────────────────────────────────────────────┘

=============================================================================
SECTION 3: ftrace -- FUNCTION TRACER
=============================================================================

ftrace is Linux's built-in tracing framework. Unlike kprobes (which use
INT3 breakpoints), ftrace uses compiler instrumentation.

    How ftrace works:
    ┌─────────────────────────────────────────────────────────┐
    │                                                         │
    │  COMPILATION TIME (-pg flag / -mfentry):                │
    │  Every function gets a call to __fentry__ or mcount     │
    │  at its entry point.                                    │
    │                                                         │
    │  BEFORE ftrace enabled:                                 │
    │  schedule():                                            │
    │      0xffff0000:  call __fentry__  --> NOP (5 bytes)    │
    │      0xffff0005:  push rbp                              │
    │      ...                                                │
    │                                                         │
    │  WHEN ftrace enabled for schedule():                    │
    │  schedule():                                            │
    │      0xffff0000:  call ftrace_caller  <-- patched!      │
    │      0xffff0005:  push rbp                              │
    │      ...                                                │
    │                                                         │
    │  ftrace_caller records: timestamp, caller, callee       │
    │  Then jumps to the real function body.                  │
    │                                                         │
    │  Result: near-zero overhead when disabled (just NOPs)   │
    │  When enabled: ~10-20 ns per function call overhead     │
    └─────────────────────────────────────────────────────────┘

    /sys/kernel/debug/tracing/ interface:
    ┌──────────────────────────────────────────────────────────┐
    │  available_filter_functions -- list of traceable funcs   │
    │  set_ftrace_filter         -- which functions to trace  │
    │  current_tracer            -- nop/function/function_graph│
    │  tracing_on                -- 1 = enabled, 0 = disabled │
    │  trace                     -- read the trace buffer     │
    │  trace_pipe                -- streaming trace output    │
    │  trace_marker              -- userspace can write marks │
    └──────────────────────────────────────────────────────────┘

    Tracer types:
    - nop:            no tracing (default)
    - function:       log every function entry
    - function_graph: log entry AND exit with call depth + duration

=============================================================================
SECTION 4: TRACEPOINTS vs KPROBES -- STATIC vs DYNAMIC
=============================================================================

    ┌─────────────────────────────────────────────────────────┐
    │              OVERHEAD COMPARISON                         │
    │                                                         │
    │  Mechanism      Overhead       Stability     Flexibility│
    │  ──────────     ──────────     ─────────     ──────────│
    │  Tracepoints    ~1-5 ns       Stable ABI    Fixed sites│
    │  ftrace         ~10-20 ns     Stable        Any func   │
    │  kprobes        ~100-300 ns   Fragile*      Any insn   │
    │  uprobes        ~1-2 us       Fragile*      Any insn   │
    │  eBPF+kprobe    ~100-300 ns   Fragile*      Any func   │
    │  eBPF+tracepoint ~5-10 ns     Stable ABI    Fixed sites│
    │                                                         │
    │  * "Fragile" = depends on internal kernel/binary layout │
    │    that can change between versions.                    │
    │                                                         │
    │  Tracepoints are pre-defined hook points in kernel code │
    │  (e.g., sched:sched_switch, syscalls:sys_enter_read).   │
    │  They are stable across kernel versions because they    │
    │  are part of the kernel ABI. Overhead is minimal        │
    │  because they compile to a static-key (NOP when off).   │
    └─────────────────────────────────────────────────────────┘

=============================================================================
SECTION 5: BPF/eBPF -- MODERN PRODUCTION TRACING
=============================================================================

eBPF (extended Berkeley Packet Filter) is the modern way to do safe,
JIT-compiled tracing in production:

    ┌─────────────────────────────────────────────────────────┐
    │                 eBPF Tracing Pipeline                    │
    │                                                         │
    │  User writes    BPF         JIT        Attached to      │
    │  BPF program -> Verifier -> Compiler -> Hook Point      │
    │                                                         │
    │  ┌──────────┐   ┌──────┐   ┌──────┐   ┌────────────┐  │
    │  │ C / BCC  │-->│Verify│-->│ JIT  │-->│ kprobe     │  │
    │  │ program  │   │(safe)│   │(fast)│   │ tracepoint │  │
    │  └──────────┘   └──────┘   └──────┘   │ uprobe     │  │
    │                                        │ perf_event │  │
    │  Safety guarantees:                    └────────────┘  │
    │  - No loops (must terminate)                           │
    │  - Bounded memory access                               │
    │  - No arbitrary kernel memory writes                   │
    │  - Stack depth limited                                 │
    │  - Verified before loading                             │
    └─────────────────────────────────────────────────────────┘

=============================================================================
HFT RELEVANCE
=============================================================================

Dynamic instrumentation is critical for HFT because:

1. PRODUCTION DEBUGGING: You cannot restart a trading engine during market
   hours. kprobes/eBPF let you attach diagnostics to a live system.

2. LATENCY SPIKE ANALYSIS: When a trade takes 50 us instead of the usual
   5 us, ftrace function_graph reveals exactly which kernel function
   introduced the extra 45 us (e.g., page fault, TLB shootdown, lock
   contention in the network stack).

3. SYSCALL OVERHEAD MEASUREMENT: Use tracepoints to measure exact time
   spent in each syscall on the critical path.

4. SCHEDULER ANALYSIS: Trace sched:sched_switch events to detect
   unexpected context switches on isolated cores.

5. NIC/DRIVER DEBUGGING: kprobe the driver's NAPI poll function to
   measure interrupt coalescing behavior and batch sizes.

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "How do you debug a latency spike in production without restarting?"
A1: "Use ftrace with function_graph tracer filtered to the suspected
    code path. Enable tracing, wait for the spike, then read the trace
    buffer. function_graph shows each function's entry/exit with wall-clock
    duration, so you can see exactly which function took anomalously long.
    For more targeted analysis, attach a kprobe or eBPF program to the
    specific function, capture arguments and return values, and log them
    to a perf ring buffer. The key advantage is zero downtime -- you
    attach and detach probes at runtime."

Q2: "What is the overhead of different tracing mechanisms?"
A2: "Tracepoints are the cheapest at ~1-5 ns because they compile to
    static keys (NOPs when disabled). ftrace adds ~10-20 ns because it
    patches function entry points with calls to the tracer. kprobes cost
    ~100-300 ns due to the INT3 trap, single-step, and two handler
    invocations. uprobes are the most expensive at ~1-2 us because they
    require a user-to-kernel transition. eBPF programs attached to
    tracepoints approach tracepoint overhead; attached to kprobes they
    inherit kprobe overhead. The rule of thumb: prefer tracepoints for
    production monitoring, kprobes for ad-hoc debugging."

Q3: "How do kprobes work at the instruction level?"
A3: "kprobes save the first byte of the target instruction and replace
    it with INT3 (0xCC). When the CPU executes INT3, it traps to the
    kernel's debug handler, which calls the pre_handler callback. Then
    it single-steps the original instruction (restored temporarily on
    a separate CPU or with single-step flag). After single-stepping,
    the post_handler runs. Finally, execution resumes at the next
    instruction. For return probes (kretprobes), the return address on
    the stack is replaced with a trampoline that captures the return
    value before jumping back to the real caller."

Q4: "When would you use tracepoints vs kprobes vs uprobes?"
A4: "Use tracepoints when one exists for your purpose -- they are stable
    across kernel versions and have the lowest overhead. Use kprobes when
    you need to probe a kernel function that has no tracepoint, such as
    a specific driver function or an internal scheduler helper. Use
    uprobes to instrument a userspace binary (like your trading engine)
    without recompiling it. In practice for HFT: tracepoints for
    ongoing monitoring (sched_switch, network events), kprobes for
    ad-hoc kernel debugging, and uprobes or eBPF USDT for userspace
    latency breakdowns."
"""

import sys
import os
import time
import threading
import functools


# =============================================================================
# HELPERS
# =============================================================================

def banner(title):
    """Print a section banner."""
    print("=" * 60)
    print(f"  {title}")
    print("=" * 60)


# =============================================================================
# DEMO 1: ftrace Overview
# =============================================================================

def demo_1_ftrace_overview():
    """Show ftrace concepts and the /sys/kernel/debug/tracing interface."""
    banner("DEMO 1: ftrace Overview")

    is_linux = sys.platform.startswith("linux")
    tracing_dir = "/sys/kernel/debug/tracing"

    print("""
  ftrace is Linux's built-in function tracer. It works by patching
  function entry points at runtime using compiler-inserted NOPs.

  Key files in /sys/kernel/debug/tracing/:
    available_filter_functions  -- functions that can be traced
    set_ftrace_filter           -- select which functions to trace
    current_tracer              -- active tracer (nop/function/function_graph)
    tracing_on                  -- enable/disable (1/0)
    trace                       -- read trace buffer
    trace_pipe                  -- streaming output
    trace_marker                -- userspace timestamp injection
""")

    if is_linux and os.path.isdir(tracing_dir):
        print("  [Linux detected -- reading live ftrace info]\n")

        # Show current tracer
        try:
            with open(os.path.join(tracing_dir, "current_tracer"), "r") as f:
                tracer = f.read().strip()
            print(f"  Current tracer: {tracer}")
        except (PermissionError, OSError) as e:
            print(f"  Cannot read current_tracer: {e}")
            print("  (Requires root or tracefs access)")

        # Count available functions
        try:
            with open(os.path.join(tracing_dir, "available_filter_functions"), "r") as f:
                count = sum(1 for _ in f)
            print(f"  Available traceable functions: {count:,}")
        except (PermissionError, OSError) as e:
            print(f"  Cannot read available_filter_functions: {e}")

        # Show available tracers
        try:
            with open(os.path.join(tracing_dir, "available_tracers"), "r") as f:
                tracers = f.read().strip()
            print(f"  Available tracers: {tracers}")
        except (PermissionError, OSError) as e:
            print(f"  Cannot read available_tracers: {e}")

        # Check if tracing is on
        try:
            with open(os.path.join(tracing_dir, "tracing_on"), "r") as f:
                on = f.read().strip()
            print(f"  Tracing enabled: {'yes' if on == '1' else 'no'}")
        except (PermissionError, OSError) as e:
            print(f"  Cannot read tracing_on: {e}")
    else:
        print("  [Non-Linux platform -- simulating ftrace output]\n")

        # Simulate what ftrace output looks like
        simulated_functions = [
            "schedule", "do_sys_open", "vfs_read", "vfs_write",
            "tcp_sendmsg", "tcp_recvmsg", "__alloc_pages", "page_fault",
            "do_page_fault", "handle_mm_fault", "copy_process", "wake_up_process",
            "try_to_wake_up", "select_task_rq_fair", "enqueue_task_fair",
        ]
        print(f"  Simulated available_filter_functions: {len(simulated_functions)}")
        print(f"  (Real Linux kernels have 50,000+ traceable functions)\n")
        for fn in simulated_functions[:10]:
            print(f"    {fn}")
        print("    ...")

        # Simulated function_graph output
        print("\n  Simulated function_graph trace output:")
        print("  (Shows call depth, duration, and function hierarchy)\n")
        graph_output = [
            "   0)               |  do_sys_open() {",
            "   0)               |    getname() {",
            "   0)   1.205 us    |      kmem_cache_alloc();",
            "   0)   2.341 us    |    }",
            "   0)               |    do_filp_open() {",
            "   0)               |      path_openat() {",
            "   0)               |        link_path_walk() {",
            "   0)   0.892 us    |          inode_permission();",
            "   0)   1.456 us    |        }",
            "   0)   3.210 us    |      }",
            "   0)   4.001 us    |    }",
            "   0)   7.892 us    |  }",
        ]
        for line in graph_output:
            print(f"  {line}")

    # Show how to use ftrace in practice
    print("\n  Common ftrace workflow for HFT latency debugging:")
    print("  -------------------------------------------------")
    steps = [
        "echo function_graph > /sys/kernel/debug/tracing/current_tracer",
        "echo tcp_sendmsg > /sys/kernel/debug/tracing/set_ftrace_filter",
        "echo 1 > /sys/kernel/debug/tracing/tracing_on",
        "# ... reproduce the latency spike ...",
        "echo 0 > /sys/kernel/debug/tracing/tracing_on",
        "cat /sys/kernel/debug/tracing/trace  # analyze the results",
    ]
    for i, step in enumerate(steps, 1):
        print(f"  {i}. {step}")
    print()


# =============================================================================
# DEMO 2: kprobe Mechanism
# =============================================================================

def demo_2_kprobe_mechanism():
    """Demonstrate the kprobe mechanism conceptually."""
    banner("DEMO 2: kprobe Mechanism (Conceptual)")

    print("""
  kprobes dynamically modify kernel code to insert breakpoints.
  This demo simulates the mechanism at a conceptual level.
""")

    # Simulate the instruction replacement mechanism
    class SimulatedInstruction:
        """Represents a CPU instruction in memory."""
        def __init__(self, address, opcode, mnemonic):
            self.address = address
            self.opcode = opcode
            self.mnemonic = mnemonic
            self.original_opcode = opcode

    class SimulatedKprobe:
        """Simulates how a kprobe modifies and restores instructions."""
        INT3_OPCODE = 0xCC

        def __init__(self, target_insn, pre_handler, post_handler):
            self.target = target_insn
            self.saved_opcode = target_insn.opcode
            self.pre_handler = pre_handler
            self.post_handler = post_handler
            self.hit_count = 0

        def register(self):
            """Replace first byte with INT3."""
            print(f"  [kprobe] Saving original opcode: 0x{self.saved_opcode:02X} "
                  f"({self.target.mnemonic})")
            print(f"  [kprobe] Patching 0x{self.target.address:08X}: "
                  f"0x{self.saved_opcode:02X} -> 0x{self.INT3_OPCODE:02X} (INT3)")
            self.target.opcode = self.INT3_OPCODE

        def unregister(self):
            """Restore original instruction."""
            print(f"  [kprobe] Restoring 0x{self.target.address:08X}: "
                  f"0x{self.INT3_OPCODE:02X} -> 0x{self.saved_opcode:02X}")
            self.target.opcode = self.saved_opcode

        def handle_trap(self):
            """Called when INT3 is hit."""
            self.hit_count += 1
            print(f"\n  --- INT3 trap at 0x{self.target.address:08X} "
                  f"(hit #{self.hit_count}) ---")

            # Step 1: pre_handler
            print(f"  Step 1: Running pre_handler...")
            self.pre_handler(self.target)

            # Step 2: single-step original instruction
            print(f"  Step 2: Single-stepping original instruction "
                  f"(0x{self.saved_opcode:02X} = {self.target.mnemonic})")

            # Step 3: post_handler
            print(f"  Step 3: Running post_handler...")
            self.post_handler(self.target)

            print(f"  Step 4: Resuming normal execution")

    # Create simulated function with instructions
    instructions = [
        SimulatedInstruction(0xFFFF8800, 0x55, "push rbp"),
        SimulatedInstruction(0xFFFF8801, 0x48, "mov rbp, rsp"),
        SimulatedInstruction(0xFFFF8804, 0x48, "sub rsp, 0x20"),
        SimulatedInstruction(0xFFFF8808, 0x89, "mov [rbp-4], edi"),
    ]

    print("  Original function (e.g., tcp_sendmsg):")
    print("  Address      Opcode  Instruction")
    print("  " + "-" * 42)
    for insn in instructions:
        print(f"  0x{insn.address:08X}  0x{insn.opcode:02X}    {insn.mnemonic}")

    # Define handlers
    def my_pre_handler(insn):
        print(f"    pre_handler: probed function entered at 0x{insn.address:08X}")
        print(f"    pre_handler: would read pt_regs for arguments here")

    def my_post_handler(insn):
        print(f"    post_handler: instruction completed, can read side effects")

    # Register kprobe on first instruction
    print(f"\n  Registering kprobe on tcp_sendmsg entry:")
    kp = SimulatedKprobe(instructions[0], my_pre_handler, my_post_handler)
    kp.register()

    print(f"\n  Modified function:")
    print("  Address      Opcode  Instruction")
    print("  " + "-" * 42)
    for insn in instructions:
        marker = " <-- INT3 (kprobe)" if insn.opcode == 0xCC else ""
        name = "INT3 (breakpoint)" if insn.opcode == 0xCC else insn.mnemonic
        print(f"  0x{insn.address:08X}  0x{insn.opcode:02X}    {name}{marker}")

    # Simulate hitting the probe
    print(f"\n  Simulating CPU executing tcp_sendmsg()...")
    kp.handle_trap()

    # Unregister
    print(f"\n  Unregistering kprobe:")
    kp.unregister()
    print(f"  Total hits: {kp.hit_count}")

    # kretprobe explanation
    print("""
  KRETPROBES (return probes):
  ---------------------------
  kretprobes capture function return values:
  1. On entry, save the real return address from the stack
  2. Replace it with a trampoline address
  3. When function returns, it jumps to the trampoline
  4. Trampoline calls the return handler (captures retval)
  5. Trampoline jumps to the real caller

  This is how tools like 'funccount' and 'funclatency' from
  bcc/bpftrace measure function execution time.
""")


# =============================================================================
# DEMO 3: uprobe Concept (simulated with sys.settrace)
# =============================================================================

def demo_3_uprobe_concept():
    """Show uprobe concept -- attaching to userspace functions via sys.settrace."""
    banner("DEMO 3: uprobe Concept (via sys.settrace)")

    print("""
  uprobes attach to userspace functions without recompilation.
  We simulate this concept using Python's sys.settrace(), which
  provides a similar "hook any function" capability.

  Real uprobes:  kernel patches userspace binary text segment
  Our simulation: Python trace function intercepts calls/returns
""")

    # Simulated "trading engine" functions
    def validate_order(order_id, price, quantity):
        """Simulated order validation."""
        time.sleep(0.0001)  # simulate validation work
        return price > 0 and quantity > 0

    def check_risk_limits(order_id, notional):
        """Simulated risk check."""
        time.sleep(0.0002)  # simulate risk check
        max_notional = 1_000_000
        return notional <= max_notional

    def send_to_exchange(order_id, price, quantity):
        """Simulated exchange send."""
        time.sleep(0.0003)  # simulate network send
        return True

    # Trace data collector
    trace_log = []
    call_stack_depth = 0
    target_functions = {"validate_order", "check_risk_limits", "send_to_exchange"}

    def uprobe_trace_function(frame, event, arg):
        """Simulates uprobe: intercepts function entry and return."""
        nonlocal call_stack_depth
        func_name = frame.f_code.co_name

        if func_name not in target_functions:
            return uprobe_trace_function

        if event == "call":
            entry_time = time.perf_counter_ns()
            # Store entry time in frame locals tracking
            frame.f_locals["__uprobe_entry_ns"] = entry_time
            call_stack_depth += 1
            indent = "  " * call_stack_depth
            args_info = {k: v for k, v in frame.f_locals.items()
                         if not k.startswith("_")}
            trace_log.append({
                "event": "entry",
                "function": func_name,
                "depth": call_stack_depth,
                "timestamp_ns": entry_time,
                "args": args_info,
            })
            print(f"  {indent}[uprobe ENTRY] {func_name}({args_info})")
            return uprobe_trace_function

        elif event == "return":
            exit_time = time.perf_counter_ns()
            # Find the matching entry
            for entry in reversed(trace_log):
                if (entry["function"] == func_name
                        and entry["event"] == "entry"
                        and "duration_us" not in entry):
                    duration_ns = exit_time - entry["timestamp_ns"]
                    entry["duration_us"] = duration_ns / 1000
                    break
            else:
                duration_ns = 0

            indent = "  " * call_stack_depth
            print(f"  {indent}[uprobe EXIT]  {func_name} -> {arg} "
                  f"({duration_ns / 1000:.1f} us)")
            call_stack_depth = max(0, call_stack_depth - 1)
            trace_log.append({
                "event": "return",
                "function": func_name,
                "depth": call_stack_depth,
                "timestamp_ns": exit_time,
                "retval": str(arg),
            })

        return uprobe_trace_function

    # Attach "uprobes" (set trace function)
    print("  Attaching simulated uprobes to trading functions...\n")
    old_trace = sys.gettrace()
    sys.settrace(uprobe_trace_function)

    # Run the "trading path"
    order_id = "ORD-12345"
    price = 150.25
    quantity = 100

    valid = validate_order(order_id, price, quantity)
    if valid:
        notional = price * quantity
        within_limits = check_risk_limits(order_id, notional)
        if within_limits:
            send_to_exchange(order_id, price, quantity)

    # Detach
    sys.settrace(old_trace)

    # Summary
    entries = [e for e in trace_log if e["event"] == "entry"]
    print(f"\n  Uprobe Summary:")
    print(f"  {'Function':<25} {'Duration (us)':>15}")
    print(f"  {'-'*25} {'-'*15}")
    for entry in entries:
        dur = entry.get("duration_us", 0)
        print(f"  {entry['function']:<25} {dur:>15.1f}")

    print("""
  Real-world uprobe usage (Linux perf):
    perf probe -x ./trading_engine 'send_order price quantity'
    perf record -e probe_trading_engine:send_order -a sleep 10
    perf script  # shows every call with arguments and timestamps

  Or with bpftrace:
    bpftrace -e 'uprobe:./trading_engine:send_order {
        printf("order at %llu ns, price=%d\\n", nsecs, arg1);
    }'
""")


# =============================================================================
# DEMO 4: Tracing Overhead Measurement
# =============================================================================

def demo_4_tracing_overhead():
    """Measure overhead of different tracing/profiling approaches in Python."""
    banner("DEMO 4: Tracing Overhead Comparison")

    print("""
  Measuring the cost of different instrumentation techniques.
  Python's tracing mechanisms are analogous to kernel ones:

    sys.settrace   ~ kprobes  (dynamic, per-function, high overhead)
    sys.setprofile ~ ftrace   (function entry/exit, moderate overhead)
    decorator      ~ tracepoint (explicit, low overhead, static sites)
    no tracing     ~ baseline
""")

    iterations = 50_000

    def target_function(x):
        """Simple function to measure tracing overhead on."""
        return x * x + 1

    # 1. Baseline: no tracing
    print("  Measuring baseline (no tracing)...")
    start = time.perf_counter_ns()
    for i in range(iterations):
        target_function(i)
    baseline_ns = time.perf_counter_ns() - start
    baseline_per_call = baseline_ns / iterations

    # 2. sys.settrace (like kprobes -- most overhead)
    trace_count = 0

    def trace_handler(frame, event, arg):
        nonlocal trace_count
        trace_count += 1
        return trace_handler

    print("  Measuring sys.settrace overhead (like kprobes)...")
    old_trace = sys.gettrace()
    sys.settrace(trace_handler)
    start = time.perf_counter_ns()
    for i in range(iterations):
        target_function(i)
    settrace_ns = time.perf_counter_ns() - start
    sys.settrace(old_trace)
    settrace_per_call = settrace_ns / iterations

    # 3. sys.setprofile (like ftrace -- function entry/exit only)
    profile_count = 0

    def profile_handler(frame, event, arg):
        nonlocal profile_count
        profile_count += 1

    print("  Measuring sys.setprofile overhead (like ftrace)...")
    old_profile = sys.getprofile()
    sys.setprofile(profile_handler)
    start = time.perf_counter_ns()
    for i in range(iterations):
        target_function(i)
    setprofile_ns = time.perf_counter_ns() - start
    sys.setprofile(old_profile)
    setprofile_per_call = setprofile_ns / iterations

    # 4. Decorator-based tracing (like tracepoints -- explicit, static)
    decorator_count = 0

    def traced(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            nonlocal decorator_count
            decorator_count += 1
            return func(*args, **kwargs)
        return wrapper

    @traced
    def traced_target(x):
        return x * x + 1

    print("  Measuring decorator overhead (like tracepoints)...")
    start = time.perf_counter_ns()
    for i in range(iterations):
        traced_target(i)
    decorator_ns = time.perf_counter_ns() - start
    decorator_per_call = decorator_ns / iterations

    # Results
    print(f"\n  Results ({iterations:,} iterations each):")
    print(f"  {'Mechanism':<30} {'Per-call (ns)':>15} {'Overhead':>12} {'Kernel Analog':<20}")
    print(f"  {'-'*30} {'-'*15} {'-'*12} {'-'*20}")

    results = [
        ("No tracing (baseline)", baseline_per_call, 1.0, "(none)"),
        ("Decorator (static)", decorator_per_call,
         decorator_per_call / max(baseline_per_call, 1), "tracepoints"),
        ("sys.setprofile", setprofile_per_call,
         setprofile_per_call / max(baseline_per_call, 1), "ftrace"),
        ("sys.settrace", settrace_per_call,
         settrace_per_call / max(baseline_per_call, 1), "kprobes"),
    ]

    for name, per_call, overhead, analog in results:
        print(f"  {name:<30} {per_call:>12.1f} ns {overhead:>10.1f}x  {analog:<20}")

    print(f"""
  Observations:
  - Decorator overhead is minimal (~1 extra function call)
  - sys.setprofile fires on call/return only -> moderate overhead
  - sys.settrace fires on EVERY opcode -> highest overhead

  This mirrors the kernel world:
  - Tracepoints (static): ~1-5 ns overhead (compiled-in NOP/jump)
  - ftrace (function): ~10-20 ns (patched call at entry)
  - kprobes (dynamic): ~100-300 ns (INT3 + single-step)

  Trace events recorded: settrace={trace_count}, setprofile={profile_count}, decorator={decorator_count}
""")


# =============================================================================
# DEMO 5: HFT Latency Debugging Scenario
# =============================================================================

def demo_5_hft_latency_debug():
    """Trace a latency spike in a simulated HFT trading path."""
    banner("DEMO 5: HFT Latency Spike Debugging")

    print("""
  Scenario: Your trading engine normally processes orders in 5 us,
  but occasionally you see spikes of 50+ us. You cannot restart
  the engine -- the market is open.

  Strategy: Use dynamic instrumentation to trace the hot path
  and identify which function introduces the spike.
""")

    # Simulated trading path with an intermittent latency spike
    spike_counter = {"count": 0}

    def parse_market_data(raw_data):
        """Parse incoming market data (fast path)."""
        time.sleep(0.000002)  # 2 us
        return {"symbol": "AAPL", "price": raw_data.get("price", 150.0),
                "size": raw_data.get("size", 100)}

    def check_signal(parsed_data):
        """Check trading signal (fast path)."""
        time.sleep(0.000001)  # 1 us
        return parsed_data["price"] > 149.0

    def validate_risk(order):
        """Validate risk limits -- INTERMITTENT SPIKE SOURCE."""
        spike_counter["count"] += 1
        if spike_counter["count"] % 5 == 0:
            # Every 5th call: simulate a lock contention or page fault
            time.sleep(0.00005)  # 50 us spike!
        else:
            time.sleep(0.000001)  # 1 us normal
        return True

    def send_order(order):
        """Send order to exchange (fast path)."""
        time.sleep(0.000001)  # 1 us
        return {"status": "sent", "order_id": "ORD-" + str(id(order))[-6:]}

    # Build the instrumented pipeline
    trace_data = []
    functions_to_trace = [parse_market_data, check_signal, validate_risk, send_order]

    def make_instrumented(func):
        """Wrap a function with entry/exit timing (like attaching kprobes)."""
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            t_start = time.perf_counter_ns()
            result = func(*args, **kwargs)
            t_end = time.perf_counter_ns()
            duration_ns = t_end - t_start
            trace_data.append({
                "function": func.__name__,
                "duration_ns": duration_ns,
                "duration_us": duration_ns / 1000,
                "iteration": len(trace_data),
            })
            return result
        return wrapper

    # Attach "kprobes" to each function
    print("  Attaching probes to trading path functions:")
    instrumented = {}
    for func in functions_to_trace:
        instrumented[func.__name__] = make_instrumented(func)
        print(f"    [probe] {func.__name__} @ {hex(id(func))}")

    # Run 10 trading iterations
    print(f"\n  Running 10 order cycles with probes attached...\n")
    total_latencies = []

    for i in range(10):
        trace_data_start_idx = len(trace_data)
        cycle_start = time.perf_counter_ns()

        raw = {"price": 150.0 + (i * 0.1), "size": 100}
        parsed = instrumented["parse_market_data"](raw)
        if instrumented["check_signal"](parsed):
            order = {"symbol": parsed["symbol"], "price": parsed["price"],
                     "qty": parsed["size"]}
            instrumented["validate_risk"](order)
            instrumented["send_order"](order)

        cycle_end = time.perf_counter_ns()
        total_us = (cycle_end - cycle_start) / 1000

        # Check for spike
        is_spike = total_us > 30
        marker = " *** SPIKE ***" if is_spike else ""
        print(f"  Cycle {i+1:2d}: total = {total_us:8.1f} us{marker}")

        if is_spike:
            # Show per-function breakdown for spike cycles
            cycle_traces = trace_data[trace_data_start_idx:]
            print(f"           Breakdown:")
            for t in cycle_traces:
                flag = " <-- CULPRIT" if t["duration_us"] > 20 else ""
                print(f"             {t['function']:<25} {t['duration_us']:>8.1f} us{flag}")

        total_latencies.append(total_us)

    # Analyze results
    print(f"\n  {'='*55}")
    print(f"  TRACE ANALYSIS (like reading ftrace function_graph)")
    print(f"  {'='*55}")

    normal = [l for l in total_latencies if l < 30]
    spikes = [l for l in total_latencies if l >= 30]

    if normal:
        print(f"\n  Normal cycles:  {len(normal)} "
              f"(avg = {sum(normal)/len(normal):.1f} us)")
    if spikes:
        print(f"  Spike cycles:   {len(spikes)} "
              f"(avg = {sum(spikes)/len(spikes):.1f} us)")

    # Per-function analysis
    func_stats = {}
    for t in trace_data:
        name = t["function"]
        if name not in func_stats:
            func_stats[name] = {"times": [], "max": 0}
        func_stats[name]["times"].append(t["duration_us"])
        func_stats[name]["max"] = max(func_stats[name]["max"], t["duration_us"])

    print(f"\n  Per-function statistics:")
    print(f"  {'Function':<25} {'Avg (us)':>10} {'Max (us)':>10} {'Suspect?':>10}")
    print(f"  {'-'*25} {'-'*10} {'-'*10} {'-'*10}")

    for name, stats in func_stats.items():
        times = stats["times"]
        avg = sum(times) / len(times)
        mx = stats["max"]
        suspect = "YES" if mx > 10 * avg and mx > 20 else ""
        print(f"  {name:<25} {avg:>10.1f} {mx:>10.1f} {suspect:>10}")

    print("""
  ROOT CAUSE IDENTIFIED: validate_risk()
  The function shows intermittent latency spikes of ~50 us vs
  normal ~1 us. In a real system, this pattern indicates:
  - Lock contention (mutex held by another thread)
  - Page fault (memory not in TLB, triggers kernel page walk)
  - TLB shootdown from another core
  - Timer interrupt landing on the isolated core

  NEXT STEPS in production:
  1. Attach kprobe to kernel functions called BY validate_risk:
     kprobe on mutex_lock, do_page_fault, __schedule
  2. Use ftrace function_graph to see full kernel call chain
  3. Check for TLB shootdowns: perf stat -e tlb:*
  4. Check for interrupts: cat /proc/interrupts before and after
""")


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================

def print_takeaways():
    """Print the key takeaways for dynamic instrumentation."""
    banner("KEY TAKEAWAYS")
    takeaways = [
        "kprobes replace a kernel instruction with INT3, run your handler on\n"
        "    the trap, single-step the original instruction, then resume.\n"
        "    Overhead: ~100-300 ns. Can probe almost any kernel function.",

        "uprobes use the same INT3 mechanism but on userspace binaries.\n"
        "    Higher overhead (~1-2 us) due to user/kernel transitions.\n"
        "    Invaluable for instrumenting production binaries without recompilation.",

        "ftrace leverages compiler-inserted NOPs at every function entry.\n"
        "    When enabled, these NOPs are patched to call the tracer.\n"
        "    Near-zero cost when disabled. function_graph shows call trees with\n"
        "    per-function durations -- the go-to tool for latency analysis.",

        "Tracepoints are static, stable hooks compiled into the kernel source.\n"
        "    Lowest overhead (~1-5 ns) and stable ABI across kernel versions.\n"
        "    Prefer tracepoints for production monitoring; kprobes for ad-hoc debug.",

        "eBPF programs are JIT-compiled, verified for safety, and can attach\n"
        "    to kprobes, tracepoints, uprobes, and perf events. They are the\n"
        "    modern standard for safe production tracing in Linux.",

        "For HFT latency debugging: use ftrace function_graph to identify which\n"
        "    kernel function introduces a spike. Attach kprobes to capture\n"
        "    arguments. Use eBPF for ongoing production monitoring.\n"
        "    Never restart the engine -- all these tools attach at runtime.",

        "The tracing hierarchy by overhead: tracepoints < ftrace < kprobes\n"
        "    < uprobes. Choose the lightest tool that answers your question.\n"
        "    In HFT, every nanosecond of probe overhead is a nanosecond of\n"
        "    added latency on the critical path.",
    ]

    for i, t in enumerate(takeaways, 1):
        print(f"\n  {i}. {t}")
    print()


# =============================================================================
# MAIN
# =============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  BONUS 05: DYNAMIC INSTRUMENTATION")
    print("  kprobes, uprobes, ftrace, eBPF")
    print("  Targeting: HRT, Jane Street, Jump Trading Interviews")
    print("=" * 60 + "\n")

    demo_1_ftrace_overview()
    demo_2_kprobe_mechanism()
    demo_3_uprobe_concept()
    demo_4_tracing_overhead()
    demo_5_hft_latency_debug()

    print_takeaways()

    print("=" * 60)
    print("  Dynamic instrumentation complete.")
    print("=" * 60 + "\n")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Linux kernel docs, "Kernel Probes (Kprobes)" — INT3 breakpoint patching,
#   pre/post handlers, and kretprobes —
#   https://docs.kernel.org/trace/kprobes.html
# - Linux kernel docs, "Kprobe-based Event Tracing" — kprobe_events syntax
#   over the /sys/kernel/tracing interface —
#   https://docs.kernel.org/trace/kprobetrace.html
# - Brendan Gregg, "Linux uprobe: User-Level Dynamic Tracing" — tracing
#   userspace functions via ftrace uprobes —
#   https://www.brendangregg.com/blog/2015-06-28/linux-ftrace-uprobe.html
# - bpftrace Reference Guide — kprobe/uprobe/tracepoint probe syntax for
#   production eBPF tracing —
#   https://github.com/bpftrace/bpftrace/blob/master/docs/reference_guide.md
# =============================================================================
