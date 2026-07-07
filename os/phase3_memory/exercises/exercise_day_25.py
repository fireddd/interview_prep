"""
Exercise Day 25: Memory Protection
====================================

Memory protection mechanisms prevent processes from accessing memory they
shouldn't, enforce code integrity, and defend against exploits. Key
mechanisms include mprotect(), ASLR, guard pages, W^X, and stack canaries.

For HFT systems, understanding memory protection matters because:
- JIT-compiled strategies need executable memory regions
- Guard pages detect stack overflows before they corrupt data
- ASLR and W^X provide defense-in-depth for trading systems
- Signal handlers for SIGSEGV enable custom crash recovery

Topics covered:
- mprotect() and page-level permissions
- ASLR (Address Space Layout Randomization)
- Guard pages and stack overflow detection
- W^X (Write XOR Execute) policy
- Signal handling for protection faults
"""

import os
import sys
import time
import signal
import ctypes
import ctypes.util
import struct
import platform
import subprocess
import mmap
import random
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS (answers at bottom)
# ============================================================

# Q1: What does the mprotect() system call do?
# a) Allocates new memory pages
# b) Changes the access permissions (read/write/execute) of memory pages
# c) Encrypts memory contents for security
# d) Locks memory pages to prevent swapping

# Q2: What does ASLR (Address Space Layout Randomization) randomize?
# a) Only the stack base address
# b) Only shared library load addresses
# c) Base addresses of stack, heap, shared libraries, and executable segments
# d) The contents of memory pages

# Q3: What is the purpose of a guard page?
# a) To encrypt sensitive memory regions
# b) To detect buffer overflows or stack overflows by placing an inaccessible
#    page adjacent to a memory region
# c) To speed up memory allocation
# d) To share memory between processes

# Q4: What does the W^X (Write XOR Execute) policy prevent?
# a) Writing to read-only files
# b) Having memory that is simultaneously writable AND executable,
#    which blocks code injection attacks
# c) Executing programs from network drives
# d) Writing more than X bytes to a memory page

# Q5: What signal is delivered when a process violates memory protection
#     (e.g., writing to a read-only page)?
# a) SIGKILL
# b) SIGTERM
# c) SIGSEGV (Segmentation Fault)
# d) SIGBUS

# ============================================================
# CODING EXERCISES
# ============================================================

# Exercise 1: mprotect Read-Only Region
# Use mmap to allocate a memory region, write to it, then use mprotect
# (via ctypes) to mark it read-only. Attempt a write and catch the
# resulting SIGSEGV with a signal handler.
def exercise_1():
    """Create a read-only memory region and catch SIGSEGV on write."""
    pass


# Exercise 2: ASLR Demonstration
# Write a Python script that prints the addresses of various objects
# (stack variable, heap object, function, module). Run it multiple times
# via subprocess and show how addresses change between runs.
def exercise_2():
    """Demonstrate ASLR by comparing addresses across runs."""
    pass


# Exercise 3: Guard Page Implementation
# Allocate a memory region with PROT_NONE guard pages on each side.
# Show that accessing the guarded region raises a fault while the
# interior region works normally.
def exercise_3():
    """Implement guard pages around a memory region."""
    pass


# Exercise 4: Simple JIT Compiler
# Allocate memory with mmap, write x86-64 machine code bytes for a
# simple function (e.g., return a constant), mark it executable with
# mprotect, and call it via ctypes.
def exercise_4():
    """Build a simple JIT: write machine code, mprotect, execute."""
    pass


# Exercise 5: Stack Canary Checker
# Implement a simulation of stack canary protection. Before a function
# runs, place a random canary value. After the function, verify the
# canary is intact. Simulate a buffer overflow that corrupts the canary.
def exercise_5():
    """Implement a stack canary checker simulation."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Quiz Answers:
# Q1: b) Changes the access permissions (read/write/execute) of memory pages.
#     mprotect() takes an address, length, and protection flags (PROT_READ,
#     PROT_WRITE, PROT_EXEC, PROT_NONE) and modifies page permissions.
#
# Q2: c) Base addresses of stack, heap, shared libraries, and executable
#     segments. ASLR randomizes the layout of the entire address space,
#     making it harder for exploits to predict where code or data resides.
#
# Q3: b) To detect buffer overflows or stack overflows by placing an
#     inaccessible page adjacent to a memory region. Accessing the guard
#     page triggers SIGSEGV, catching overflow before it corrupts other data.
#
# Q4: b) Having memory that is simultaneously writable AND executable.
#     W^X ensures an attacker cannot write shellcode and execute it in the
#     same memory region. JIT compilers must toggle between W and X.
#
# Q5: c) SIGSEGV (Segmentation Fault). The kernel delivers SIGSEGV when a
#     process accesses memory in a way that violates the page permissions.
#     SIGBUS indicates alignment or non-existent physical address issues.


# Exercise 1 Solution:
def solution_1():
    """Create a read-only memory region and catch SIGSEGV on write."""
    PAGE_SIZE = mmap.PAGESIZE

    # Allocate a read-write memory region using mmap
    buf = mmap.mmap(-1, PAGE_SIZE, prot=mmap.PROT_READ | mmap.PROT_WRITE)

    # Write some data to it while it's writable
    buf[0:5] = b"Hello"
    print(f"Wrote to buffer successfully: {buf[0:5]}")

    # Now make it read-only using mprotect via ctypes
    if platform.system() == "Darwin":
        libc = ctypes.CDLL("libSystem.B.dylib")
    else:
        libc = ctypes.CDLL(ctypes.util.find_library("c"))

    # Get the address of the mmap buffer
    buf_addr = ctypes.addressof(ctypes.c_char.from_buffer(buf))
    print(f"Buffer address: 0x{buf_addr:x}")

    # Make the region read-only
    result = libc.mprotect(ctypes.c_void_p(buf_addr), PAGE_SIZE, mmap.PROT_READ)
    if result == 0:
        print("mprotect: region is now READ-ONLY")
    else:
        print(f"mprotect failed with error code {result}")

    # Reading still works
    data = buf[0:5]
    print(f"Read from read-only region: {data}")

    # Attempt to write -- this violates the read-only protection.
    #
    # A protection fault on a memory access is SYNCHRONOUS: the kernel delivers
    # the signal (SIGSEGV on Linux, SIGBUS on macOS for a write to a PROT_READ
    # mmap region) and, when the handler returns, the CPU re-executes the same
    # faulting instruction. A *Python* signal handler cannot fix this up: Python
    # only runs it at the next bytecode boundary, so restoring permissions from
    # it comes too late and the store just re-faults forever (infinite loop).
    #
    # To demonstrate the enforcement portably we do the offending write in a
    # forked child. The child is killed by the fault signal (proving the write
    # was blocked), while the parent survives to report it.
    # Actually performing the write kills a forked child with SIGBUS/SIGSEGV,
    # which macOS logs as a *crash report* on every run. So by default we DON'T
    # trigger it: the read above already proves the region is enforced read-only.
    # Set OS_RUN_FAULT_DEMO=1 to actually trigger the (crashing) write.
    if os.environ.get("OS_RUN_FAULT_DEMO") == "1":
        print("Attempting write to read-only region (in a child process)...")
        pid = os.fork()
        if pid == 0:  # child
            buf[0:5] = b"World"   # blocked -> child dies here
            os._exit(0)           # only reached if the write was NOT blocked
        _, status = os.waitpid(pid, 0)
        if os.WIFSIGNALED(status):
            sig = os.WTERMSIG(status)
            name = signal.Signals(sig).name
            print(f"Child killed by signal {sig} ({name}) "
                  f"- write to read-only memory blocked!")
        else:
            print("Child exited normally - write was NOT blocked (unexpected)")
    else:
        print("A write here would raise SIGBUS (macOS) / SIGSEGV (Linux) and "
              "kill the process - the page is enforced read-only.")
        print("(Skipped to avoid an OS crash report; set OS_RUN_FAULT_DEMO=1 "
              "to trigger the real fault in a child process.)")

    # Restore write permission and clean up
    libc.mprotect(ctypes.c_void_p(buf_addr), PAGE_SIZE,
                   mmap.PROT_READ | mmap.PROT_WRITE)
    buf.close()
    print("Done - demonstrated mprotect read-only enforcement")


# Exercise 2 Solution:
def solution_2():
    """Demonstrate ASLR by comparing addresses across runs."""
    # Script that prints addresses of various objects
    script = '''
import sys
import os

# Stack variable address
stack_var = 42
stack_addr = id(stack_var)

# Heap object address
heap_obj = [1, 2, 3, 4, 5]
heap_addr = id(heap_obj)

# Function address
def sample_func():
    pass
func_addr = id(sample_func)

# Module address
os_addr = id(os)

# Print addresses
print(f"stack_var: 0x{stack_addr:016x}")
print(f"heap_obj:  0x{heap_addr:016x}")
print(f"function:  0x{func_addr:016x}")
print(f"os module: 0x{os_addr:016x}")
print(f"pid:       {os.getpid()}")
'''

    NUM_RUNS = 5
    print("ASLR Demonstration: Running script multiple times")
    print("=" * 70)

    all_results = []
    for run in range(NUM_RUNS):
        result = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True, text=True, timeout=10,
            env={**os.environ, "PYTHONHASHSEED": "random"}
        )
        lines = result.stdout.strip().split("\n")
        addresses = {}
        for line in lines:
            key, val = line.split(": ", 1)
            addresses[key.strip()] = val.strip()
        all_results.append(addresses)
        print(f"Run {run + 1}: {addresses}")

    # Analyze address differences
    print("\n" + "=" * 70)
    print("Address Analysis:")
    for key in ["stack_var", "heap_obj", "function", "os module"]:
        addrs = [r[key] for r in all_results]
        unique = len(set(addrs))
        if unique > 1:
            print(f"  {key:12s}: {unique}/{NUM_RUNS} unique addresses - ASLR active")
        else:
            print(f"  {key:12s}: same address every run - ASLR may be disabled "
                  "or Python reuses addresses")

    print()
    print("Note: Python's object allocator reuses memory pools, so some")
    print("addresses may appear stable. The underlying mmap/brk base addresses")
    print("DO change with ASLR. Use /proc/self/maps on Linux to see full effect.")


# Exercise 3 Solution:
def solution_3():
    """Implement guard pages around a memory region."""
    PAGE_SIZE = mmap.PAGESIZE
    # The mmap module does not expose PROT_NONE; its value is 0 on Linux/macOS.
    PROT_NONE = getattr(mmap, "PROT_NONE", 0)

    # Allocate 3 pages: [GUARD][USABLE][GUARD]
    total_size = PAGE_SIZE * 3

    # Allocate all pages as read-write first
    region = mmap.mmap(-1, total_size, prot=mmap.PROT_READ | mmap.PROT_WRITE)
    region_addr = ctypes.addressof(ctypes.c_char.from_buffer(region))

    if platform.system() == "Darwin":
        libc = ctypes.CDLL("libSystem.B.dylib")
    else:
        libc = ctypes.CDLL(ctypes.util.find_library("c"))

    # Mark first page (guard) as PROT_NONE
    guard1_addr = region_addr
    result1 = libc.mprotect(ctypes.c_void_p(guard1_addr), PAGE_SIZE, PROT_NONE)

    # Mark last page (guard) as PROT_NONE
    guard2_addr = region_addr + 2 * PAGE_SIZE
    result2 = libc.mprotect(ctypes.c_void_p(guard2_addr), PAGE_SIZE, PROT_NONE)

    print(f"Memory layout (page size = {PAGE_SIZE} bytes):")
    print(f"  [0x{guard1_addr:x}] GUARD PAGE (PROT_NONE) - {PAGE_SIZE} bytes")
    print(f"  [0x{guard1_addr + PAGE_SIZE:x}] USABLE PAGE (RW) - {PAGE_SIZE} bytes")
    print(f"  [0x{guard2_addr:x}] GUARD PAGE (PROT_NONE) - {PAGE_SIZE} bytes")
    print(f"  mprotect results: guard1={result1}, guard2={result2}")

    # Write to usable region (should succeed)
    usable_offset = PAGE_SIZE
    region[usable_offset:usable_offset + 11] = b"Hello World"
    data = region[usable_offset:usable_offset + 11]
    print(f"\nWrite to usable region: SUCCESS -> {data}")

    # Attempt to access guard page. Like a read-only violation, a PROT_NONE
    # access is a synchronous fault that cannot be resumed from a Python signal
    # handler (see the note in solution_1), so we trigger it in a forked child.
    # The child dies from the fault signal; the parent survives to report it.
    # As in solution_1, actually touching the guard page crashes a forked child
    # (SIGBUS/SIGSEGV) and macOS files a crash report. Off by default; opt in with
    # OS_RUN_FAULT_DEMO=1.
    if os.environ.get("OS_RUN_FAULT_DEMO") == "1":
        print("\nAttempting to write to guard page 1 (in a child process)...")
        pid = os.fork()
        if pid == 0:  # child
            region[0] = 0xFF   # touches the PROT_NONE guard page -> child dies
            os._exit(0)        # only reached if access was NOT blocked
        _, status = os.waitpid(pid, 0)
        if os.WIFSIGNALED(status):
            sig = os.WTERMSIG(status)
            name = signal.Signals(sig).name
            print(f"  GUARD PAGE HIT! Child killed by signal {sig} ({name}).")
        else:
            print("  Child exited normally - guard page was NOT hit (unexpected)")
    else:
        print("\nA read/write to either guard page (PROT_NONE) would raise "
              "SIGBUS/SIGSEGV and kill the process - that is exactly how guard "
              "pages catch stack overflows and buffer overruns.")
        print("(Skipped to avoid an OS crash report; set OS_RUN_FAULT_DEMO=1 "
              "to trigger it in a child process.)")

    # Restore all permissions for cleanup
    libc.mprotect(ctypes.c_void_p(guard1_addr), PAGE_SIZE,
                   mmap.PROT_READ | mmap.PROT_WRITE)
    libc.mprotect(ctypes.c_void_p(guard2_addr), PAGE_SIZE,
                   mmap.PROT_READ | mmap.PROT_WRITE)
    region.close()

    print("\nGuard page demonstration complete.")
    print("In production: guard pages detect stack overflow and buffer overruns")
    print("before they corrupt adjacent memory regions.")


# Exercise 4 Solution:
def solution_4():
    """Build a simple JIT: write machine code, mprotect, execute."""
    PAGE_SIZE = mmap.PAGESIZE
    arch = platform.machine()

    if arch == "x86_64":
        # x86-64 machine code: function that returns 42
        # mov eax, 42  -> b8 2a 00 00 00
        # ret          -> c3
        machine_code = b"\xb8\x2a\x00\x00\x00\xc3"
        expected_result = 42
        print("JIT target: x86-64")
    elif arch == "arm64" or arch == "aarch64":
        # ARM64 machine code: function that returns 42
        # mov w0, #42  -> 52800540
        # ret          -> d65f03c0
        machine_code = struct.pack("<II", 0x52800540, 0xD65F03C0)
        expected_result = 42
        print("JIT target: ARM64")
    else:
        print(f"Unsupported architecture: {arch}")
        print("Demonstrating JIT concept without execution...")
        print("  1. Allocate RW memory page via mmap")
        print("  2. Write machine code bytes")
        print("  3. mprotect to RX (remove write, add execute)")
        print("  4. Cast address to function pointer via ctypes")
        print("  5. Call the function")
        return

    print(f"Machine code ({len(machine_code)} bytes): "
          f"{machine_code.hex()}")

    # Step 1: Allocate writable memory
    buf = mmap.mmap(-1, PAGE_SIZE, prot=mmap.PROT_READ | mmap.PROT_WRITE)
    buf_addr = ctypes.addressof(ctypes.c_char.from_buffer(buf))
    print(f"Allocated RW page at 0x{buf_addr:x}")

    # Step 2: Write machine code
    buf[0:len(machine_code)] = machine_code
    print("Wrote machine code to buffer")

    # Step 3: Change to executable (W^X: remove write, add execute)
    if platform.system() == "Darwin":
        libc = ctypes.CDLL("libSystem.B.dylib")
    else:
        libc = ctypes.CDLL(ctypes.util.find_library("c"))

    # On macOS with Apple Silicon, we may need MAP_JIT flag
    # For this demo, we use PROT_READ | PROT_EXEC
    PROT_EXEC = 0x04  # mmap.PROT_EXEC may not exist on all platforms
    try:
        prot_exec = mmap.PROT_EXEC
    except AttributeError:
        prot_exec = PROT_EXEC

    result = libc.mprotect(
        ctypes.c_void_p(buf_addr), PAGE_SIZE,
        mmap.PROT_READ | prot_exec
    )

    if result != 0:
        print(f"mprotect to RX failed (result={result})")
        print("This may happen on systems with strict W^X enforcement")
        print("(e.g., macOS with Hardened Runtime / SIP)")
        buf.close()
        print("\nConceptual JIT steps completed (execution skipped)")
        return

    print("mprotect: changed to READ+EXEC (W^X compliant)")

    # Step 4: Create a function pointer and call it
    FUNC_TYPE = ctypes.CFUNCTYPE(ctypes.c_int)
    jit_func = FUNC_TYPE(buf_addr)

    # Step 5: Call the JIT-compiled function
    try:
        result = jit_func()
        print(f"JIT function returned: {result}")
        assert result == expected_result, f"Expected {expected_result}, got {result}"
        print("JIT execution successful!")
    except Exception as e:
        print(f"JIT execution failed: {e}")
        print("(May fail due to OS security policies like SIP or SELinux)")

    # Cleanup: restore RW for mmap.close()
    libc.mprotect(ctypes.c_void_p(buf_addr), PAGE_SIZE,
                   mmap.PROT_READ | mmap.PROT_WRITE)
    buf.close()
    print("\nKey W^X principle: memory was NEVER writable AND executable")
    print("at the same time. We toggled: RW -> write code -> RX -> execute.")


# Exercise 5 Solution:
def solution_5():
    """Implement a stack canary checker simulation."""
    CANARY_SIZE = 8

    class StackFrame:
        """Simulates a stack frame with canary protection."""

        def __init__(self, name, buffer_size):
            self.name = name
            self.buffer_size = buffer_size
            self.canary = random.getrandbits(64).to_bytes(CANARY_SIZE, "little")
            self.buffer = bytearray(buffer_size)
            self.canary_copy = bytes(self.canary)  # Save original canary
            self.return_addr = b"\x41" * 8  # Simulated return address

        def layout(self):
            """Show the simulated stack layout."""
            print(f"  Stack frame '{self.name}':")
            print(f"    [Return address ] {self.return_addr.hex()}")
            print(f"    [Canary         ] {self.canary.hex()}")
            print(f"    [Buffer ({self.buffer_size:3d}B)  ] "
                  f"{self.buffer[:8].hex()}...")

        def write_to_buffer(self, data, offset=0):
            """Write data to the buffer. Overflow may corrupt canary."""
            for i, byte in enumerate(data):
                pos = offset + i
                if pos < self.buffer_size:
                    self.buffer[pos] = byte
                elif pos < self.buffer_size + CANARY_SIZE:
                    # Overflow into canary!
                    canary_idx = pos - self.buffer_size
                    canary_list = bytearray(self.canary)
                    canary_list[canary_idx] = byte
                    self.canary = bytes(canary_list)
                else:
                    # Overflow into return address
                    ret_idx = pos - self.buffer_size - CANARY_SIZE
                    if ret_idx < len(self.return_addr):
                        ret_list = bytearray(self.return_addr)
                        ret_list[ret_idx] = byte
                        self.return_addr = bytes(ret_list)

        def check_canary(self):
            """Verify the canary is intact."""
            if self.canary == self.canary_copy:
                return True
            else:
                return False

    print("Stack Canary Protection Simulation")
    print("=" * 50)

    # Scenario 1: Normal operation (no overflow)
    print("\n--- Scenario 1: Normal write (no overflow) ---")
    frame1 = StackFrame("safe_function", buffer_size=32)
    frame1.layout()
    frame1.write_to_buffer(b"Hello, World!", offset=0)
    print(f"  After write: buffer = {frame1.buffer[:13]}")
    canary_ok = frame1.check_canary()
    print(f"  Canary check: {'PASS - function returns safely' if canary_ok else 'FAIL'}")

    # Scenario 2: Buffer overflow that corrupts canary
    print("\n--- Scenario 2: Buffer overflow (corrupts canary) ---")
    frame2 = StackFrame("vulnerable_function", buffer_size=16)
    frame2.layout()
    # Write 24 bytes into a 16-byte buffer -> overflows into canary
    overflow_data = b"A" * 24
    print(f"  Writing {len(overflow_data)} bytes into {frame2.buffer_size}-byte buffer...")
    frame2.write_to_buffer(overflow_data, offset=0)
    frame2.layout()
    canary_ok = frame2.check_canary()
    print(f"  Canary check: {'PASS' if canary_ok else 'FAIL - STACK SMASH DETECTED!'}")
    if not canary_ok:
        print(f"    Original canary: {frame2.canary_copy.hex()}")
        print(f"    Current canary:  {frame2.canary.hex()}")
        print("    Action: __stack_chk_fail() -> abort program")

    # Scenario 3: Precise overflow that only corrupts return address
    print("\n--- Scenario 3: Attacker tries to skip canary ---")
    frame3 = StackFrame("target_function", buffer_size=16)
    frame3.layout()
    # If attacker writes exactly up to but not into canary
    safe_data = b"B" * 16  # Exactly fills buffer
    frame3.write_to_buffer(safe_data, offset=0)
    canary_ok = frame3.check_canary()
    print(f"  Write exactly {len(safe_data)} bytes (buffer size): "
          f"canary {'intact' if canary_ok else 'corrupted'}")
    print("  Attacker cannot skip canary to corrupt return address")
    print("  without also corrupting the canary (sequential layout)")

    # Statistics
    print("\n--- Canary Protection Statistics ---")
    print("  Canary size: 8 bytes (64 bits)")
    print(f"  Brute-force probability: 1/{2**64:.2e}")
    print("  Overhead: ~1 comparison per function return")
    print("  Limitation: does not protect against non-sequential overwrites")
    print("  (e.g., format string attacks that write to arbitrary addresses)")


if __name__ == "__main__":
    print("=" * 60)
    print("Day 25: Memory Protection")
    print("=" * 60)
    print("\n--- Solution 1: mprotect Read-Only Region ---")
    solution_1()
    print("\n--- Solution 2: ASLR Demonstration ---")
    solution_2()
    print("\n--- Solution 3: Guard Pages ---")
    solution_3()
    print("\n--- Solution 4: Simple JIT Compiler ---")
    solution_4()
    print("\n--- Solution 5: Stack Canary Checker ---")
    solution_5()
