"""
Exercise Day 70: eBPF (Extended Berkeley Packet Filter)
========================================================

eBPF allows sandboxed programs to run inside the Linux kernel without modifying
kernel source or loading kernel modules. Programs are verified for safety before
execution and JIT-compiled for near-native performance.

For HFT, eBPF enables ultra-low-latency packet processing (XDP), custom
network statistics, and system observability without the overhead of context
switches to userspace. Understanding eBPF internals is essential for building
kernel-bypass-grade monitoring in production trading systems.

Topics covered:
- BPF verifier and safety guarantees
- XDP (eXpress Data Path) packet processing
- BPF map types and data structures
- eBPF program lifecycle and attachment points
- JIT compilation for eBPF programs
"""

import os
import sys
import time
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

# Q1: What is the primary purpose of the BPF verifier?
# a) To optimize BPF programs for maximum throughput
# b) To prove that a BPF program is safe to run in kernel context
#    (terminates, no invalid memory access, no dangerous operations)
# c) To compile BPF bytecode into native machine code
# d) To schedule BPF programs across multiple CPU cores

# Q2: What is the key difference between XDP and tc eBPF programs?
# a) XDP runs at the driver level before sk_buff allocation; tc runs
#    after the networking stack creates sk_buff structures
# b) XDP can only drop packets, tc can modify them
# c) XDP runs in userspace, tc runs in the kernel
# d) XDP is interpreted, tc is JIT-compiled

# Q3: Which BPF map type provides the best lookup performance for
#     a fixed set of keys?
# a) BPF_MAP_TYPE_ARRAY - O(1) indexed access for integer keys
# b) BPF_MAP_TYPE_HASH - always faster than arrays
# c) BPF_MAP_TYPE_QUEUE - FIFO provides constant-time access
# d) BPF_MAP_TYPE_BLOOM_FILTER - probabilistic O(1) lookup

# Q4: What happens to an eBPF program after the loading process
#     that created it closes its file descriptor?
# a) The program continues running if it is attached to a hook point
# b) The program is immediately unloaded from the kernel
# c) The program enters a zombie state until the system reboots
# d) The kernel saves the program to disk for later reloading

# Q5: What is the primary benefit of JIT compilation for eBPF?
# a) It allows eBPF programs to call arbitrary kernel functions
# b) It translates BPF bytecode into native machine instructions,
#    eliminating the interpreter overhead for near-native speed
# c) It enables eBPF programs to run on GPUs
# d) It removes the need for the BPF verifier

# ============================================================
# CODING EXERCISES
# ============================================================

# Exercise 1: BPF Program Parser
# Parse a simulated BPF program represented as a list of bytecode
# instructions. Each instruction is (opcode, dst_reg, src_reg, offset, imm).
# Decode opcodes into human-readable mnemonics (MOV, ADD, JMP, LD, ST,
# CALL, EXIT). Display the disassembled program.
def exercise_1():
    """Parse and disassemble a simulated BPF program."""
    pass


# Exercise 2: Simplified BPF Verifier
# Implement a simplified verifier that checks a BPF program for:
#   - No backward jumps (no loops allowed in classic BPF model)
#   - All register accesses are within bounds (R0-R10)
#   - Program has a reachable EXIT instruction
#   - No out-of-bounds memory access patterns
#   - Instruction count is within limits
# Return whether the program is safe to execute.
def exercise_2():
    """Implement a simplified BPF verifier."""
    pass


# Exercise 3: XDP Packet Processing Simulator
# Simulate XDP processing for network packets. Each packet has
# headers (src_ip, dst_ip, protocol, port). Implement a rule engine
# that returns XDP_PASS, XDP_DROP, XDP_TX (bounce), or XDP_REDIRECT.
# Measure processing throughput (packets per second).
def exercise_3():
    """Simulate XDP packet processing decisions."""
    pass


# Exercise 4: BPF Map Simulator
# Implement a BPF map simulator supporting three map types:
#   - HASH: key-value store with lookup, update, delete
#   - ARRAY: indexed access with fixed size
#   - LRU_HASH: hash map with LRU eviction when full
# Each operation should track access count and measure performance.
def exercise_4():
    """Build a BPF map simulator with multiple map types."""
    pass


# Exercise 5: eBPF vs Kernel Module Overhead Model
# Compare the overhead of eBPF programs vs traditional kernel modules
# for common operations: packet filtering, tracing, and syscall
# monitoring. Model verifier cost (one-time), JIT compilation cost,
# and per-invocation runtime overhead. Show when eBPF is preferred.
def exercise_5():
    """Model eBPF overhead vs kernel module approach."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Quiz Answers:
# Q1: b) The BPF verifier statically analyzes programs to prove they
#     are safe: they must terminate (DAG - no loops), access only valid
#     memory (stack, maps, context), use only allowed helpers, and stay
#     within instruction limits (~1M instructions). This is what makes
#     running untrusted code in kernel context safe.
#
# Q2: a) XDP (eXpress Data Path) runs at the earliest point in the
#     network stack, at the driver level before the kernel allocates
#     sk_buff structures. This makes XDP extremely fast for packet
#     filtering (up to 24Mpps per core). tc eBPF runs after sk_buff
#     creation, giving access to higher-level networking metadata.
#
# Q3: a) BPF_MAP_TYPE_ARRAY provides O(1) indexed access for integer
#     keys (0 to max_entries-1). It is the fastest map type when keys
#     are dense integers. Hash maps are better for sparse or non-integer
#     keys but have hash computation overhead.
#
# Q4: a) An eBPF program continues running as long as it is attached
#     to a hook point (kprobe, tracepoint, XDP, etc.), even after the
#     loading process exits. The kernel holds a reference via the
#     attachment. The program is only unloaded when detached and all
#     references are released. BPF pin paths can also keep them alive.
#
# Q5: b) JIT compilation translates BPF bytecode into native machine
#     instructions (x86_64, ARM64, etc.), eliminating the per-instruction
#     dispatch overhead of the BPF interpreter. This achieves near-native
#     execution speed, critical for high-frequency hooks like XDP packet
#     processing on HFT network paths.


# Exercise 1 Solution:
def solution_1():
    """Parse and disassemble a simulated BPF program."""
    # BPF instruction classes (simplified)
    BPF_LD   = 0x00
    BPF_ST   = 0x02
    BPF_ALU  = 0x04
    BPF_JMP  = 0x05
    BPF_ALU64 = 0x07

    # ALU operations
    BPF_ADD  = 0x00
    BPF_SUB  = 0x10
    BPF_MOV  = 0xB0

    # JMP operations
    BPF_JEQ  = 0x10
    BPF_JGT  = 0x20
    BPF_JA   = 0x00
    BPF_CALL = 0x80
    BPF_EXIT = 0x90

    # Source modifier
    BPF_K = 0x00  # Immediate
    BPF_X = 0x08  # Register

    # Opcode -> mnemonic mapping
    OPCODES = {
        (BPF_ALU64, BPF_MOV, BPF_K): "MOV64_IMM",
        (BPF_ALU64, BPF_MOV, BPF_X): "MOV64_REG",
        (BPF_ALU64, BPF_ADD, BPF_K): "ADD64_IMM",
        (BPF_ALU64, BPF_ADD, BPF_X): "ADD64_REG",
        (BPF_ALU64, BPF_SUB, BPF_K): "SUB64_IMM",
        (BPF_ALU, BPF_MOV, BPF_K):   "MOV32_IMM",
        (BPF_ALU, BPF_ADD, BPF_K):   "ADD32_IMM",
        (BPF_JMP, BPF_JA, BPF_K):    "JA",
        (BPF_JMP, BPF_JEQ, BPF_K):   "JEQ_IMM",
        (BPF_JMP, BPF_JGT, BPF_K):   "JGT_IMM",
        (BPF_JMP, BPF_CALL, BPF_K):  "CALL",
        (BPF_JMP, BPF_EXIT, BPF_K):  "EXIT",
    }

    def decode_opcode(opcode):
        cls = opcode & 0x07
        op = opcode & 0xF0
        src = opcode & 0x08
        return cls, op, src

    def disassemble(instruction):
        opcode, dst, src, off, imm = instruction
        cls, op, src_mod = decode_opcode(opcode)
        key = (cls, op, src_mod)
        mnemonic = OPCODES.get(key, f"UNKNOWN(0x{opcode:02x})")

        if mnemonic == "EXIT":
            return "EXIT"
        elif mnemonic == "CALL":
            helper_names = {1: "map_lookup", 2: "map_update", 3: "map_delete",
                            6: "trace_printk", 14: "get_current_pid_tgid"}
            name = helper_names.get(imm, f"helper#{imm}")
            return f"CALL {name}"
        elif "JA" in mnemonic:
            return f"JA +{off}"
        elif "JEQ" in mnemonic:
            return f"JEQ r{dst}, {imm}, +{off}"
        elif "JGT" in mnemonic:
            return f"JGT r{dst}, {imm}, +{off}"
        elif "MOV" in mnemonic and "REG" in mnemonic:
            return f"MOV r{dst}, r{src}"
        elif "MOV" in mnemonic:
            return f"MOV r{dst}, {imm}"
        elif "ADD" in mnemonic and "REG" in mnemonic:
            return f"ADD r{dst}, r{src}"
        elif "ADD" in mnemonic:
            return f"ADD r{dst}, {imm}"
        elif "SUB" in mnemonic:
            return f"SUB r{dst}, {imm}"
        else:
            return f"{mnemonic} r{dst}, r{src}, off={off}, imm={imm}"

    # Sample BPF program: read packet size, compare, drop if too small
    # (opcode, dst_reg, src_reg, offset, immediate)
    program = [
        (0xB7, 1, 0, 0, 0),       # MOV r1, 0       (initialize counter)
        (0xB7, 2, 0, 0, 64),      # MOV r2, 64      (min packet size)
        (0xB7, 3, 0, 0, 128),     # MOV r3, 128     (actual packet size)
        (0x07, 1, 0, 0, 1),       # ADD r1, 1       (increment counter)
        (0x25, 3, 0, 2, 63),      # JGT r3, 63, +2  (if pkt > 63, skip drop)
        (0xB7, 0, 0, 0, 1),       # MOV r0, 1       (XDP_DROP)
        (0x95, 0, 0, 0, 0),       # EXIT
        (0xB7, 0, 0, 0, 2),       # MOV r0, 2       (XDP_PASS)
        (0x85, 0, 0, 0, 6),       # CALL trace_printk
        (0x95, 0, 0, 0, 0),       # EXIT
    ]

    print("BPF Program Disassembly")
    print(f"Instructions: {len(program)}")
    print()
    for i, insn in enumerate(program):
        decoded = disassemble(insn)
        raw = " ".join(f"{b:02x}" for b in insn)
        print(f"  {i:3d}: {raw:30s} {decoded}")

    print()
    print("Program analysis:")
    exit_count = sum(1 for insn in program if (insn[0] & 0xF0) == 0x90)
    call_count = sum(1 for insn in program if (insn[0] & 0xF0) == 0x80)
    jump_count = sum(1 for insn in program
                     if (insn[0] & 0x07) == 0x05 and
                     (insn[0] & 0xF0) not in (0x80, 0x90))
    print(f"  EXIT instructions: {exit_count}")
    print(f"  CALL instructions: {call_count}")
    print(f"  Jump instructions: {jump_count}")


# Exercise 2 Solution:
def solution_2():
    """Implement a simplified BPF verifier."""
    MAX_INSTRUCTIONS = 4096
    MAX_REGISTERS = 11  # R0-R10

    class VerifierState:
        def __init__(self):
            self.errors = []
            self.warnings = []
            self.reachable = set()
            self.reg_initialized = set()

    def verify_program(program):
        state = VerifierState()

        # Check 1: Instruction count limit
        if len(program) > MAX_INSTRUCTIONS:
            state.errors.append(
                f"Program too large: {len(program)} > {MAX_INSTRUCTIONS} instructions"
            )
            return state

        if not program:
            state.errors.append("Empty program")
            return state

        # Check 2: Must end with EXIT (last reachable instruction)
        has_exit = any(
            (insn[0] & 0x07) == 0x05 and (insn[0] & 0xF0) == 0x90
            for insn in program
        )
        if not has_exit:
            state.errors.append("Program has no EXIT instruction")

        # Check 3: No backward jumps (no loops)
        for i, insn in enumerate(program):
            opcode = insn[0]
            cls = opcode & 0x07
            op = opcode & 0xF0

            if cls == 0x05:  # JMP class
                if op in (0x10, 0x20, 0x30, 0x40):  # Conditional jumps
                    offset = insn[3]
                    target = i + 1 + offset
                    if offset < 0:
                        state.errors.append(
                            f"Backward jump at insn {i}: offset {offset} "
                            f"(loops not allowed)"
                        )
                    if target < 0 or target >= len(program):
                        state.errors.append(
                            f"Jump out of bounds at insn {i}: target {target}"
                        )
                elif op == 0x00 and (opcode & 0xF0) == 0x00:  # JA
                    offset = insn[3]
                    target = i + 1 + offset
                    if offset < 0:
                        state.errors.append(
                            f"Backward jump at insn {i}: offset {offset}"
                        )

        # Check 4: Register bounds
        for i, insn in enumerate(program):
            _, dst, src, _, _ = insn
            if dst >= MAX_REGISTERS:
                state.errors.append(
                    f"Invalid dst register R{dst} at insn {i} (max R10)"
                )
            if src >= MAX_REGISTERS:
                state.errors.append(
                    f"Invalid src register R{src} at insn {i} (max R10)"
                )

        # Check 5: Reachability analysis (simple BFS)
        visited = set()
        queue = [0]
        while queue:
            pc = queue.pop(0)
            if pc in visited or pc < 0 or pc >= len(program):
                continue
            visited.add(pc)
            insn = program[pc]
            opcode = insn[0]
            cls = opcode & 0x07
            op = opcode & 0xF0

            if cls == 0x05 and op == 0x90:  # EXIT
                continue
            elif cls == 0x05 and op in (0x10, 0x20, 0x30, 0x40):
                # Conditional: fall-through and jump target
                queue.append(pc + 1)
                queue.append(pc + 1 + insn[3])
            elif cls == 0x05 and op == 0x00:  # JA
                queue.append(pc + 1 + insn[3])
            else:
                queue.append(pc + 1)

        state.reachable = visited
        unreachable = set(range(len(program))) - visited
        if unreachable:
            state.warnings.append(
                f"Unreachable instructions: {sorted(unreachable)}"
            )

        return state

    # Test programs
    test_cases = [
        (
            "Valid simple program",
            [
                (0xB7, 0, 0, 0, 0),   # MOV r0, 0
                (0x07, 0, 0, 0, 1),   # ADD r0, 1
                (0x95, 0, 0, 0, 0),   # EXIT
            ]
        ),
        (
            "Missing EXIT",
            [
                (0xB7, 0, 0, 0, 0),   # MOV r0, 0
                (0x07, 0, 0, 0, 1),   # ADD r0, 1
            ]
        ),
        (
            "Backward jump (loop)",
            [
                (0xB7, 0, 0, 0, 0),   # MOV r0, 0
                (0x07, 0, 0, 0, 1),   # ADD r0, 1
                (0x15, 0, 0, -2, 10), # JEQ r0, 10, -2 (backward!)
                (0x95, 0, 0, 0, 0),   # EXIT
            ]
        ),
        (
            "Invalid register",
            [
                (0xB7, 15, 0, 0, 0),  # MOV r15, 0 (invalid!)
                (0x95, 0, 0, 0, 0),   # EXIT
            ]
        ),
        (
            "Valid with conditional jump",
            [
                (0xB7, 1, 0, 0, 42),  # MOV r1, 42
                (0x15, 1, 0, 1, 42),  # JEQ r1, 42, +1
                (0xB7, 0, 0, 0, 0),   # MOV r0, 0
                (0xB7, 0, 0, 0, 1),   # MOV r0, 1
                (0x95, 0, 0, 0, 0),   # EXIT
            ]
        ),
    ]

    print("BPF Verifier Simulation")
    print()
    for name, program in test_cases:
        state = verify_program(program)
        status = "ACCEPT" if not state.errors else "REJECT"
        print(f"  Program: {name}")
        print(f"  Instructions: {len(program)}, Reachable: {len(state.reachable)}")
        print(f"  Verdict: {status}")
        for err in state.errors:
            print(f"    ERROR: {err}")
        for warn in state.warnings:
            print(f"    WARN: {warn}")
        print()


# Exercise 3 Solution:
def solution_3():
    """Simulate XDP packet processing decisions."""
    XDP_ABORTED  = 0
    XDP_DROP     = 1
    XDP_PASS     = 2
    XDP_TX       = 3
    XDP_REDIRECT = 4

    ACTION_NAMES = {
        XDP_ABORTED: "XDP_ABORTED", XDP_DROP: "XDP_DROP",
        XDP_PASS: "XDP_PASS", XDP_TX: "XDP_TX",
        XDP_REDIRECT: "XDP_REDIRECT",
    }

    class XDPProcessor:
        def __init__(self):
            self.rules = []
            self.stats = collections.Counter()
            self.processed = 0

        def add_rule(self, name, match_fn, action):
            """Add a processing rule. First matching rule wins."""
            self.rules.append((name, match_fn, action))

        def process_packet(self, packet):
            """Process a single packet through the rule chain."""
            self.processed += 1
            for name, match_fn, action in self.rules:
                if match_fn(packet):
                    self.stats[action] += 1
                    return action, name
            # Default: pass
            self.stats[XDP_PASS] += 1
            return XDP_PASS, "default"

    # Create processor with HFT-relevant rules
    xdp = XDPProcessor()

    # Rule 1: Drop malformed packets (size < 64)
    xdp.add_rule(
        "drop_runt",
        lambda p: p.get("size", 0) < 64,
        XDP_DROP
    )

    # Rule 2: Drop packets from blocked IPs
    blocked_ips = {"10.0.0.99", "192.168.1.200", "172.16.0.50"}
    xdp.add_rule(
        "drop_blocked_ip",
        lambda p: p.get("src_ip") in blocked_ips,
        XDP_DROP
    )

    # Rule 3: Redirect market data multicast to specific interface
    xdp.add_rule(
        "redirect_market_data",
        lambda p: p.get("dst_port") in (5000, 5001, 5002) and
                  p.get("protocol") == "UDP",
        XDP_REDIRECT
    )

    # Rule 4: TX (bounce) ARP packets back
    xdp.add_rule(
        "tx_arp",
        lambda p: p.get("protocol") == "ARP",
        XDP_TX
    )

    # Rule 5: Pass everything else
    xdp.add_rule(
        "pass_all",
        lambda p: True,
        XDP_PASS
    )

    # Generate test packets
    import random
    random.seed(42)
    protocols = ["TCP", "UDP", "ARP", "ICMP"]
    test_packets = []
    for i in range(10000):
        pkt = {
            "src_ip": f"10.0.0.{random.randint(1, 255)}",
            "dst_ip": f"10.0.1.{random.randint(1, 255)}",
            "protocol": random.choice(protocols),
            "src_port": random.randint(1024, 65535),
            "dst_port": random.choice([80, 443, 5000, 5001, 5002,
                                        8080, 22, 53]),
            "size": random.choice([32, 64, 128, 256, 512, 1500]),
        }
        test_packets.append(pkt)

    # Process packets and measure throughput
    print("XDP Packet Processing Simulation")
    print(f"Rules: {len(xdp.rules)}, Packets: {len(test_packets)}")
    print()

    # Show first 10 packet decisions
    print("Sample decisions (first 10 packets):")
    for pkt in test_packets[:10]:
        action, rule = xdp.process_packet(pkt)
        print(f"  {pkt['src_ip']:>15s} -> {pkt['dst_ip']:>15s} "
              f"{pkt['protocol']:>4s} port={pkt['dst_port']:>5d} "
              f"size={pkt['size']:>4d} => {ACTION_NAMES[action]} ({rule})")
    print()

    # Process remaining
    start = time.perf_counter()
    for pkt in test_packets[10:]:
        xdp.process_packet(pkt)
    elapsed = time.perf_counter() - start

    pps = (len(test_packets) - 10) / elapsed if elapsed > 0 else 0
    print("Results:")
    print(f"  Processed: {xdp.processed} packets in {elapsed*1000:.1f}ms")
    print(f"  Throughput: {pps:,.0f} packets/sec (simulated)")
    print(f"  Action distribution:")
    for action, count in sorted(xdp.stats.items()):
        pct = count / xdp.processed * 100
        print(f"    {ACTION_NAMES[action]:>15s}: {count:>6d} ({pct:.1f}%)")

    # Compare to real XDP performance expectations
    print()
    print("Real-world XDP performance reference:")
    print("  XDP_DROP at driver: ~24M pps per core (10Gbps line rate)")
    print("  XDP_PASS: ~14M pps per core")
    print("  XDP_REDIRECT: ~6M pps per core")
    print("  tc/iptables drop: ~2M pps per core")


# Exercise 4 Solution:
def solution_4():
    """Build a BPF map simulator with multiple map types."""

    class BPFHashMap:
        """BPF_MAP_TYPE_HASH: general-purpose key-value hash map."""
        def __init__(self, name, max_entries, key_size, value_size):
            self.name = name
            self.max_entries = max_entries
            self.key_size = key_size
            self.value_size = value_size
            self.data = {}
            self.ops = collections.Counter()

        def lookup(self, key):
            self.ops["lookup"] += 1
            return self.data.get(key)

        def update(self, key, value, flags=0):
            self.ops["update"] += 1
            if len(self.data) >= self.max_entries and key not in self.data:
                return -1  # E2BIG
            self.data[key] = value
            return 0

        def delete(self, key):
            self.ops["delete"] += 1
            if key in self.data:
                del self.data[key]
                return 0
            return -1  # ENOENT

        def stats(self):
            return {
                "type": "HASH", "name": self.name,
                "entries": len(self.data), "max": self.max_entries,
                "ops": dict(self.ops),
            }

    class BPFArrayMap:
        """BPF_MAP_TYPE_ARRAY: fixed-size indexed array."""
        def __init__(self, name, max_entries, value_size):
            self.name = name
            self.max_entries = max_entries
            self.value_size = value_size
            self.data = [0] * max_entries
            self.ops = collections.Counter()

        def lookup(self, index):
            self.ops["lookup"] += 1
            if 0 <= index < self.max_entries:
                return self.data[index]
            return None

        def update(self, index, value, flags=0):
            self.ops["update"] += 1
            if 0 <= index < self.max_entries:
                self.data[index] = value
                return 0
            return -1  # EINVAL

        def delete(self, index):
            """Array maps don't support delete; reset to 0 instead."""
            self.ops["delete"] += 1
            if 0 <= index < self.max_entries:
                self.data[index] = 0
                return 0
            return -1

        def stats(self):
            non_zero = sum(1 for v in self.data if v != 0)
            return {
                "type": "ARRAY", "name": self.name,
                "entries": non_zero, "max": self.max_entries,
                "ops": dict(self.ops),
            }

    class BPFLRUHashMap:
        """BPF_MAP_TYPE_LRU_HASH: hash map with LRU eviction."""
        def __init__(self, name, max_entries, key_size, value_size):
            self.name = name
            self.max_entries = max_entries
            self.key_size = key_size
            self.value_size = value_size
            self.data = collections.OrderedDict()
            self.ops = collections.Counter()
            self.evictions = 0

        def lookup(self, key):
            self.ops["lookup"] += 1
            if key in self.data:
                self.data.move_to_end(key)
                return self.data[key]
            return None

        def update(self, key, value, flags=0):
            self.ops["update"] += 1
            if key in self.data:
                self.data.move_to_end(key)
                self.data[key] = value
                return 0
            if len(self.data) >= self.max_entries:
                self.data.popitem(last=False)  # Evict LRU
                self.evictions += 1
            self.data[key] = value
            return 0

        def delete(self, key):
            self.ops["delete"] += 1
            if key in self.data:
                del self.data[key]
                return 0
            return -1

        def stats(self):
            return {
                "type": "LRU_HASH", "name": self.name,
                "entries": len(self.data), "max": self.max_entries,
                "evictions": self.evictions,
                "ops": dict(self.ops),
            }

    # Demonstrate all three map types
    print("BPF Map Simulator")
    print()

    # Hash map: track per-IP packet counts
    ip_map = BPFHashMap("ip_counter", max_entries=1024, key_size=4, value_size=8)
    print("--- HASH Map: IP packet counter ---")
    test_ips = ["10.0.0.1", "10.0.0.2", "10.0.0.3", "10.0.0.1", "10.0.0.2",
                "10.0.0.1", "10.0.0.4", "10.0.0.1"]
    for ip in test_ips:
        current = ip_map.lookup(ip) or 0
        ip_map.update(ip, current + 1)

    for ip in sorted(set(test_ips)):
        print(f"  {ip}: {ip_map.lookup(ip)} packets")
    print(f"  Stats: {ip_map.stats()}")
    print()

    # Array map: per-CPU counters (indexed by CPU id)
    cpu_map = BPFArrayMap("cpu_stats", max_entries=8, value_size=8)
    print("--- ARRAY Map: Per-CPU counters ---")
    import random
    random.seed(42)
    for _ in range(1000):
        cpu = random.randint(0, 7)
        current = cpu_map.lookup(cpu)
        cpu_map.update(cpu, current + 1)
    for i in range(8):
        val = cpu_map.lookup(i)
        bar = "#" * (val // 10)
        print(f"  CPU {i}: {val:>4d} {bar}")
    print(f"  Stats: {cpu_map.stats()}")
    print()

    # LRU hash map: connection tracker with eviction
    conn_map = BPFLRUHashMap("conntrack", max_entries=16,
                             key_size=16, value_size=8)
    print("--- LRU_HASH Map: Connection tracker (max 16 entries) ---")
    for i in range(30):
        key = f"conn_{i}"
        conn_map.update(key, {"state": "ESTABLISHED", "packets": i * 10})
        # Lookup some connections to keep them "hot"
        if i % 3 == 0 and i > 0:
            conn_map.lookup(f"conn_{i-1}")

    print(f"  Total updates: 30, Map size: {len(conn_map.data)}")
    print(f"  Evictions: {conn_map.evictions}")
    print(f"  Surviving keys: {list(conn_map.data.keys())}")
    print(f"  Stats: {conn_map.stats()}")

    # Performance comparison
    print("\n--- Performance comparison ---")
    N = 100000
    maps = [
        ("HASH", BPFHashMap("perf_hash", 100000, 8, 8)),
        ("ARRAY", BPFArrayMap("perf_array", 100000, 8)),
        ("LRU_HASH", BPFLRUHashMap("perf_lru", 1000, 8, 8)),
    ]
    for map_name, bpf_map in maps:
        start = time.perf_counter()
        for i in range(N):
            if isinstance(bpf_map, BPFArrayMap):
                bpf_map.update(i % bpf_map.max_entries, i)
                bpf_map.lookup(i % bpf_map.max_entries)
            else:
                bpf_map.update(f"key_{i}", i)
                bpf_map.lookup(f"key_{i}")
        elapsed = time.perf_counter() - start
        ops_sec = (N * 2) / elapsed
        print(f"  {map_name:>10s}: {N*2} ops in {elapsed*1000:.1f}ms "
              f"({ops_sec/1e6:.2f}M ops/sec)")


# Exercise 5 Solution:
def solution_5():
    """Model eBPF overhead vs kernel module approach."""
    # Cost model (microseconds unless noted)
    MODEL = {
        "ebpf": {
            "load_time_us": 500,           # Verifier + load
            "jit_compile_us": 200,         # JIT compilation
            "per_invocation_ns": 50,       # JIT-compiled execution
            "safety": "verified",          # Cannot crash kernel
            "hot_reload": True,            # Can update without reboot
            "max_instructions": 1_000_000,
        },
        "kernel_module": {
            "load_time_us": 10000,         # insmod / modprobe
            "compile_time_us": 5_000_000,  # Compile .ko file
            "per_invocation_ns": 30,       # Native code, slightly faster
            "safety": "unverified",        # Can crash kernel
            "hot_reload": False,           # Risky module reload
            "max_instructions": None,      # No limit
        },
    }

    print("eBPF vs Kernel Module Overhead Comparison")
    print()

    # One-time costs
    print("One-time costs:")
    print(f"  {'':25s} {'eBPF':>15s} {'Kernel Module':>15s}")
    print(f"  {'Load time':25s} "
          f"{MODEL['ebpf']['load_time_us']:>12d} us "
          f"{MODEL['kernel_module']['load_time_us']:>12d} us")
    print(f"  {'Compile/JIT time':25s} "
          f"{MODEL['ebpf']['jit_compile_us']:>12d} us "
          f"{MODEL['kernel_module']['compile_time_us']:>12,d} us")
    print(f"  {'Safety':25s} "
          f"{'verified':>15s} {'unverified':>15s}")
    print(f"  {'Hot reload':25s} "
          f"{'Yes':>15s} {'Risky':>15s}")
    print()

    # Per-invocation costs at various rates
    invocation_rates = [1000, 10000, 100000, 1_000_000, 10_000_000]
    print("Per-second runtime overhead:")
    print(f"  {'Invocations/s':>15s} {'eBPF (us)':>12s} {'KMod (us)':>12s} "
          f"{'Ratio':>8s}")
    print("  " + "-" * 50)

    for rate in invocation_rates:
        ebpf_us = (rate * MODEL["ebpf"]["per_invocation_ns"]) / 1000
        kmod_us = (rate * MODEL["kernel_module"]["per_invocation_ns"]) / 1000
        ratio = ebpf_us / kmod_us if kmod_us > 0 else 0
        print(f"  {rate:>15,d} {ebpf_us:>10.0f} {kmod_us:>10.0f} "
              f"{ratio:>7.2f}x")
    print()

    # Use case analysis
    use_cases = {
        "Packet filtering (XDP)": {
            "rate": 10_000_000,
            "ebpf_extra_ns": 0,     # XDP is eBPF's sweet spot
            "kmod_extra_ns": 100,   # Module has more overhead for pkt path
            "development_days": (1, 14),  # eBPF vs kmod
        },
        "Syscall tracing": {
            "rate": 100_000,
            "ebpf_extra_ns": 20,
            "kmod_extra_ns": 10,
            "development_days": (0.5, 5),
        },
        "Network statistics": {
            "rate": 50_000,
            "ebpf_extra_ns": 30,
            "kmod_extra_ns": 15,
            "development_days": (0.5, 7),
        },
        "Custom scheduler": {
            "rate": 1_000_000,
            "ebpf_extra_ns": 40,
            "kmod_extra_ns": 5,
            "development_days": (3, 21),
        },
    }

    print("Use case analysis:")
    for use_case, params in use_cases.items():
        rate = params["rate"]
        ebpf_ns = MODEL["ebpf"]["per_invocation_ns"] + params["ebpf_extra_ns"]
        kmod_ns = MODEL["kernel_module"]["per_invocation_ns"] + params["kmod_extra_ns"]
        ebpf_total_us = (rate * ebpf_ns) / 1000
        kmod_total_us = (rate * kmod_ns) / 1000
        ebpf_dev, kmod_dev = params["development_days"]

        winner = "eBPF" if ebpf_total_us * 1.5 < kmod_total_us or ebpf_dev < kmod_dev / 3 else "Kernel Module"
        if abs(ebpf_total_us - kmod_total_us) / max(ebpf_total_us, kmod_total_us) < 0.3:
            winner = "eBPF (safety wins)"

        print(f"\n  {use_case}:")
        print(f"    Rate: {rate:,}/sec")
        print(f"    eBPF:   {ebpf_ns}ns/call, {ebpf_total_us:,.0f}us/sec total, "
              f"~{ebpf_dev} days dev")
        print(f"    KMod:   {kmod_ns}ns/call, {kmod_total_us:,.0f}us/sec total, "
              f"~{kmod_dev} days dev")
        print(f"    Recommendation: {winner}")

    print("\n\nSummary:")
    print("  eBPF wins for: safety-critical, rapid iteration, observability,")
    print("    packet filtering, and any case where kernel crash risk matters.")
    print("  Kernel modules win for: complex logic exceeding BPF limits,")
    print("    absolute minimum latency, and custom scheduler/driver work.")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 70: eBPF (Extended Berkeley Packet Filter)")
    print("=" * 60)
    print("\n--- Solution 1: BPF Program Parser ---")
    solution_1()
    print("\n--- Solution 2: Simplified BPF Verifier ---")
    solution_2()
    print("\n--- Solution 3: XDP Packet Processing ---")
    solution_3()
    print("\n--- Solution 4: BPF Map Simulator ---")
    solution_4()
    print("\n--- Solution 5: eBPF vs Kernel Module Overhead ---")
    solution_5()
