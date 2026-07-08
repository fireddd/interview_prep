#!/usr/bin/env python3
"""
Day 25 - Memory Protection
============================

The OS and hardware collaborate to isolate processes, prevent code
injection, and enforce least-privilege access to memory regions.

CORE CONCEPTS
-------------

1. Protection Rings (x86)

   Ring 0 (Kernel):   Full hardware access, all instructions
   Ring 1, 2:         Historically for device drivers (rarely used)
   Ring 3 (User):     Restricted; no I/O ports, no privileged instructions

   +---------------------------------------+
   |  Ring 3: User Applications            |
   |  +-------------------------------+    |
   |  |  Ring 2: (unused on modern OS) |   |
   |  |  +-------------------------+   |   |
   |  |  |  Ring 1: (unused)       |   |   |
   |  |  |  +-------------------+  |   |   |
   |  |  |  |  Ring 0: Kernel   |  |   |   |
   |  |  |  +-------------------+  |   |   |
   |  |  +-------------------------+   |   |
   |  +-------------------------------+    |
   +---------------------------------------+

   Transition from Ring 3 -> Ring 0: syscall/sysenter instruction
   Transition from Ring 0 -> Ring 3: sysret/iret instruction

2. Segmentation (Legacy x86)

   Each memory access goes through a segment descriptor:
   - Base address + Limit (max offset)
   - Privilege level (DPL)
   - Type (code/data, read/write/execute)

   Modern x86-64 uses flat segmentation (base=0, limit=max) and relies
   on paging for protection. Segmentation is effectively disabled.

3. Paging-Based Protection (PTE Permission Bits)

   Each Page Table Entry (PTE) contains permission bits:

   +---+---+----+---+---+------+
   | NX| - | PFN| - |U/S|R/W  |
   +---+---+----+---+---+------+

   R/W (bit 1):  0 = read-only,  1 = read-write
   U/S (bit 2):  0 = supervisor only (Ring 0),  1 = user accessible
   NX  (bit 63): 0 = executable,  1 = not executable (No-Execute)

   On every memory access, the MMU checks these bits.
   Violation -> page fault -> kernel delivers SIGSEGV.

4. Guard Pages

   Unmapped pages placed at stack boundaries:

   +------------------+
   | Stack grows down |
   |        |         |
   |        v         |
   +------------------+
   | GUARD PAGE       |  <-- PROT_NONE, any access = SIGSEGV
   +------------------+
   | Next region      |
   +------------------+

   Purpose: detect stack overflow before it corrupts adjacent memory.
   The kernel places guard pages between thread stacks and at the
   boundary between stack and heap.

5. Stack Canaries

   Compiler-inserted random value between local variables and return addr:

   +------------------+  High address
   | Return address   |
   +------------------+
   | CANARY VALUE     |  <-- random value, checked before return
   +------------------+
   | Local variables  |
   +------------------+  Low address

   On function return, compiler-generated code checks the canary.
   If modified (buffer overflow), program aborts with __stack_chk_fail.
   GCC: -fstack-protector, -fstack-protector-strong, -fstack-protector-all

6. ASLR (Address Space Layout Randomization)

   Randomize base addresses of:
   - Stack
   - Heap (brk)
   - mmap regions (libraries, shared memory)
   - Executable (PIE - Position Independent Executable)

   Each run gets different addresses, making ROP/JOP attacks harder:

   Run 1:  stack=0x7fff12340000  libc=0x7f1234560000  heap=0x556789ab0000
   Run 2:  stack=0x7ffeabcd0000  libc=0x7f9876540000  heap=0x55fedcba0000

   Linux: /proc/sys/kernel/randomize_va_space
     0 = off, 1 = stack+mmap+VDSO, 2 = full (+ heap)

7. W^X (Write XOR Execute)

   A memory page can be Writable OR Executable, NEVER BOTH simultaneously.
   Prevents: attacker writes shellcode to writable buffer, then executes it.

   Writable + Executable = DANGEROUS (disabled by W^X policy)

   JIT compilers must:
   1. mmap with PROT_READ | PROT_WRITE  (write generated code)
   2. mprotect to PROT_READ | PROT_EXEC (make executable, remove write)
   3. Never have RWX simultaneously

8. DEP / NX Bit

   Data Execution Prevention / No-Execute:
   - Hardware: NX bit in PTE (AMD) / XD bit (Intel)
   - Stack and heap pages marked NX by default
   - Attempt to execute code on NX page -> SIGSEGV

9. mprotect() System Call

   mprotect(addr, len, prot):
     Change protection of memory pages at runtime.
     prot: PROT_READ | PROT_WRITE | PROT_EXEC | PROT_NONE
     addr must be page-aligned.

10. SIGSEGV (Signal: Segmentation Violation)

    Delivered when a process accesses memory in a way that violates
    the page protection bits. Causes:
    - Accessing unmapped address (NULL pointer, wild pointer)
    - Writing to read-only page
    - Executing non-executable page
    - Accessing kernel address from user mode


HFT RELEVANCE
--------------
- Guard pages protect thread stacks in multi-threaded trading engines
- ASLR has negligible performance cost but prevents memory-based attacks
- mprotect can create custom guard pages around critical data structures
- W^X matters for JIT-compiled strategy code (rare but exists)
- Stack canaries: tiny overhead (~0.01%), always enabled in production
- Understanding these mechanisms helps debug crashes (SIGSEGV) quickly


INTERVIEW Q&A
-------------

Q: "What is ASLR and how does it improve security?"
A: ASLR randomizes the base addresses of the stack, heap, mmap regions,
   and executable on each run. This makes it much harder for attackers
   to predict where specific code or data resides in memory, breaking
   Return-Oriented Programming (ROP) attacks that depend on known
   addresses. Without ASLR, an attacker can craft a payload that jumps
   to known libc functions (return-to-libc). With ASLR, those addresses
   change every execution. ASLR is complemented by PIE (Position
   Independent Executables) which randomizes the main executable too.

Q: "Explain W^X. Why can't memory be both writable and executable?"
A: W^X means a page is either Writable or eXecutable, never both at
   once. If memory were RWX, an attacker could: (1) exploit a buffer
   overflow to write shellcode into a writable buffer, (2) jump to that
   buffer and execute the shellcode. W^X prevents step 2: writable
   buffers are not executable. JIT compilers work around this by writing
   code with PROT_WRITE, then calling mprotect to switch to PROT_EXEC
   before execution. This two-phase approach maintains security.

Q: "What happens when you access a protected memory region?"
A: The MMU checks PTE permission bits on every access. If the access
   violates permissions (e.g., writing to read-only, executing NX page,
   user accessing supervisor page), the MMU raises a page fault. The
   kernel's page fault handler sees it is a protection violation (not a
   missing page) and delivers SIGSEGV to the process. If the process
   has a SIGSEGV handler, it runs; otherwise the process is killed and
   a core dump may be generated.
"""

import os
import sys
import mmap
import ctypes
import signal
import struct
import subprocess
import multiprocessing
import time


def demo_mprotect_permissions():
    """Demo 1: Use mprotect to change page permissions at runtime."""
    print("=" * 70)
    print("DEMO 1: mprotect() - Changing Page Permissions at Runtime")
    print("=" * 70)

    page_size = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    print(f"  Page size: {page_size} bytes")

    # Allocate a page-aligned region using mmap
    # Start with read-write access
    mm = mmap.mmap(-1, page_size, access=mmap.ACCESS_WRITE)

    # Write some data
    test_data = b"Hello, protected memory!"
    mm[:len(test_data)] = test_data
    print(f"\n  [1] Allocated {page_size} bytes with READ|WRITE")
    print(f"      Written: {test_data}")
    print(f"      Read back: {mm[:len(test_data)]}")

    is_linux = sys.platform.startswith("linux")
    is_macos = sys.platform == "darwin"

    if is_linux or is_macos:
        # Use ctypes to call mprotect
        libc = ctypes.CDLL(None)

        # Get the address of the mmap region
        # Python's mmap doesn't expose the pointer directly in a portable way,
        # so we demonstrate the concept using ctypes.mmap
        print(f"\n  [2] Demonstrating permission concepts:")

        # Create a new mapping with ctypes for direct mprotect control
        if is_linux:
            PROT_READ = 0x1
            PROT_WRITE = 0x2
            PROT_NONE = 0x0
            MAP_PRIVATE = 0x02
            MAP_ANONYMOUS = 0x20
        else:  # macOS
            PROT_READ = 0x1
            PROT_WRITE = 0x2
            PROT_NONE = 0x0
            MAP_PRIVATE = 0x02
            MAP_ANONYMOUS = 0x1000  # MAP_ANON on macOS

        # mmap via ctypes
        libc.mmap.restype = ctypes.c_void_p
        libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_long]

        addr = libc.mmap(None, page_size, PROT_READ | PROT_WRITE,
                         MAP_PRIVATE | MAP_ANONYMOUS, -1, 0)

        if addr == ctypes.c_void_p(-1).value:
            print("      mmap failed")
            mm.close()
            return

        print(f"      Mapped anonymous page at: 0x{addr:x}")

        # Write data to the region
        ctypes.memmove(addr, test_data, len(test_data))
        result = ctypes.string_at(addr, len(test_data))
        print(f"      Written and read (RW): {result}")

        # Change to read-only
        libc.mprotect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
        libc.mprotect.restype = ctypes.c_int

        ret = libc.mprotect(addr, page_size, PROT_READ)
        if ret == 0:
            print(f"\n  [3] Changed to PROT_READ only")
            result = ctypes.string_at(addr, len(test_data))
            print(f"      Read succeeds: {result}")
            print(f"      Writing would trigger SIGSEGV (demonstrated in Demo 2)")

        # Change to no access
        ret = libc.mprotect(addr, page_size, PROT_NONE)
        if ret == 0:
            print(f"\n  [4] Changed to PROT_NONE (no access)")
            print(f"      Any read or write would trigger SIGSEGV")

        # Restore read-write for cleanup
        libc.mprotect(addr, page_size, PROT_READ | PROT_WRITE)

        # Unmap
        libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        libc.munmap.restype = ctypes.c_int
        libc.munmap(addr, page_size)
        print(f"\n  [5] Unmapped page")

        print(f"""
  Permission transitions demonstrated:
    PROT_READ | PROT_WRITE  ->  PROT_READ  ->  PROT_NONE  ->  unmapped

  Common uses:
    PROT_NONE:   guard pages (stack overflow detection)
    PROT_READ:   read-only shared data, copy-on-write pages
    PROT_READ|PROT_WRITE: normal heap/stack pages
    PROT_READ|PROT_EXEC:  executable code (after JIT compilation)
        """)
    else:
        print(f"  Direct mprotect demo not available on {sys.platform}")

    mm.close()


def demo_sigsegv_catch():
    """Demo 2: Trigger and catch SIGSEGV from accessing protected memory."""
    print("=" * 70)
    print("DEMO 2: SIGSEGV - Catching Memory Protection Violations")
    print("=" * 70)

    def segfault_child(pipe_w):
        """Child process that triggers and catches SIGSEGV."""
        import signal
        import os

        segv_caught = False
        fault_addr_info = ""

        def sigsegv_handler(signum, frame):
            nonlocal segv_caught, fault_addr_info
            segv_caught = True
            fault_addr_info = f"SIGSEGV caught! Signal={signum}"
            # Write result to pipe and exit
            os.write(pipe_w, fault_addr_info.encode())
            os._exit(0)

        # Install SIGSEGV handler
        signal.signal(signal.SIGSEGV, sigsegv_handler)

        # Method: access a NULL-like address via ctypes
        try:
            ptr = ctypes.cast(0x42, ctypes.POINTER(ctypes.c_char))
            _ = ptr[0]  # This triggers SIGSEGV
        except Exception as e:
            os.write(pipe_w, f"Exception instead of SIGSEGV: {e}".encode())
            os._exit(1)

        os.write(pipe_w, b"No fault occurred (unexpected)")
        os._exit(0)

    # Use a pipe to get result from child
    r, w = os.pipe()

    p = multiprocessing.Process(target=segfault_child, args=(w,))
    p.start()
    os.close(w)

    # Read result from child
    result = b""
    while True:
        chunk = os.read(r, 1024)
        if not chunk:
            break
        result += chunk
    os.close(r)
    p.join()

    print(f"  Child process result: {result.decode()}")
    print(f"  Child exit code: {p.exitcode}")

    print(f"""
  How SIGSEGV works:
    1. Process accesses memory at address 0x42
    2. MMU looks up PTE -> no valid mapping
    3. CPU raises page fault exception
    4. Kernel page fault handler runs
    5. Kernel sees: invalid access (not a lazy allocation or COW)
    6. Kernel delivers SIGSEGV to the process
    7. Process signal handler runs (or process is killed)

  Common SIGSEGV causes:
    - NULL pointer dereference (address near 0x0)
    - Use-after-free (dangling pointer)
    - Buffer overflow past mapped region
    - Writing to read-only memory (mprotect PROT_READ)
    - Stack overflow past guard page
    """)


def demo_aslr_randomization():
    """Demo 3: Show ASLR - run multiple times and compare addresses."""
    print("=" * 70)
    print("DEMO 3: ASLR - Address Space Layout Randomization")
    print("=" * 70)

    # Run a small program multiple times and collect addresses
    python_script = """
import ctypes, sys, os
# Get addresses of various memory regions
stack_var = 42
heap_obj = [1, 2, 3]
libc = ctypes.CDLL(None)

print(f"stack:  0x{id(stack_var):016x}")
print(f"heap:   0x{id(heap_obj):016x}")
print(f"libc:   0x{ctypes.cast(libc._handle, ctypes.c_void_p).value:016x}")
print(f"python: 0x{id(os):016x}")
"""

    print("  Running Python subprocess 5 times to show address randomization:\n")

    addresses = {"stack": [], "heap": [], "libc": [], "python": []}

    for i in range(5):
        try:
            result = subprocess.run(
                [sys.executable, "-c", python_script],
                capture_output=True, text=True, timeout=5,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            )
            if result.returncode == 0:
                print(f"  Run {i+1}:")
                for line in result.stdout.strip().split("\n"):
                    parts = line.split()
                    if len(parts) >= 2:
                        region = parts[0].rstrip(":")
                        addr = parts[1]
                        print(f"    {region:8s} = {addr}")
                        if region in addresses:
                            addresses[region].append(int(addr, 16))
                print()
        except (subprocess.TimeoutExpired, OSError) as e:
            print(f"  Run {i+1}: failed ({e})")

    # Analyze randomization
    print("  Randomization analysis:")
    for region, addrs in addresses.items():
        if len(addrs) >= 2:
            unique = len(set(addrs))
            spread = max(addrs) - min(addrs)
            print(f"    {region:8s}: {unique}/{len(addrs)} unique addresses, "
                  f"spread = 0x{spread:x} ({spread // 4096} pages)")

    is_linux = sys.platform.startswith("linux")
    if is_linux:
        aslr_path = "/proc/sys/kernel/randomize_va_space"
        if os.path.exists(aslr_path):
            with open(aslr_path) as f:
                level = f.read().strip()
            levels = {"0": "disabled", "1": "stack+mmap+VDSO", "2": "full (+ heap)"}
            print(f"\n  ASLR level: {level} ({levels.get(level, 'unknown')})")
    else:
        print(f"\n  macOS: ASLR is always enabled (no tunable)")
        print(f"  PIE (Position Independent Executable) is default for all binaries")

    print(f"""
  ASLR entropy (typical Linux x86-64):
    Stack:  28 bits of randomness (256K possible positions)
    mmap:   28 bits
    Heap:   13 bits (brk randomization)
    PIE:    28 bits (executable base)

  Without ASLR: attacker knows exact addresses of libc functions,
  stack buffers, and return addresses -> trivial exploitation.
  With ASLR: attacker must guess or leak addresses first.
    """)


def demo_guard_page():
    """Demo 4: Guard page demonstration - detect stack overflow."""
    print("=" * 70)
    print("DEMO 4: Guard Pages - Stack Overflow Detection")
    print("=" * 70)

    page_size = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    is_linux = sys.platform.startswith("linux")
    is_macos = sys.platform == "darwin"

    if not (is_linux or is_macos):
        print(f"  Skipping guard page demo on {sys.platform}")
        return

    libc = ctypes.CDLL(None)

    # Constants
    PROT_NONE = 0x0
    PROT_READ = 0x1
    PROT_WRITE = 0x2

    if is_linux:
        MAP_PRIVATE = 0x02
        MAP_ANONYMOUS = 0x20
    else:
        MAP_PRIVATE = 0x02
        MAP_ANONYMOUS = 0x1000

    # Allocate 3 pages: [guard][usable][guard]
    total_size = page_size * 3

    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                          ctypes.c_int, ctypes.c_int, ctypes.c_long]
    libc.mprotect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    libc.mprotect.restype = ctypes.c_int
    libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    libc.munmap.restype = ctypes.c_int

    base = libc.mmap(None, total_size, PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANONYMOUS, -1, 0)

    if base == ctypes.c_void_p(-1).value:
        print("  mmap failed")
        return

    guard_bottom = base
    usable = base + page_size
    guard_top = base + 2 * page_size

    print(f"  Allocated 3 pages:")
    print(f"    Guard page (bottom): 0x{guard_bottom:x}  [PROT_NONE]")
    print(f"    Usable page:         0x{usable:x}  [PROT_READ|PROT_WRITE]")
    print(f"    Guard page (top):    0x{guard_top:x}  [PROT_NONE]")

    # Set guard pages to PROT_NONE
    libc.mprotect(guard_bottom, page_size, PROT_NONE)
    libc.mprotect(guard_top, page_size, PROT_NONE)

    # Write to usable page - should work
    test_addr = usable + page_size // 2
    ctypes.c_char.from_address(test_addr).value = b"A"
    val = ctypes.c_char.from_address(test_addr).value
    print(f"\n  Write to usable page at 0x{test_addr:x}: OK (read back: {val})")

    # Attempting to access guard page would SIGSEGV
    # We demonstrate this in a child process for safety
    def try_guard_access(addr, pipe_w):
        import signal

        def handler(signum, frame):
            os.write(pipe_w, b"SIGSEGV caught - guard page works!")
            os._exit(0)

        signal.signal(signal.SIGSEGV, handler)

        # Try to write to guard page
        ctypes.c_char.from_address(addr).value = b"X"
        os.write(pipe_w, b"No fault (unexpected)")
        os._exit(1)

    r, w = os.pipe()
    p = multiprocessing.Process(target=try_guard_access, args=(guard_bottom + 10, w))
    p.start()
    os.close(w)
    result = os.read(r, 1024)
    os.close(r)
    p.join()

    print(f"  Access guard page (bottom): {result.decode()}")

    # Clean up
    libc.mprotect(guard_bottom, page_size, PROT_READ | PROT_WRITE)
    libc.mprotect(guard_top, page_size, PROT_READ | PROT_WRITE)
    libc.munmap(base, total_size)

    print(f"""
  How guard pages protect the stack:

    +------------------+  High address
    | Thread 1 stack   |
    | (grows downward) |
    |       |          |
    |       v          |
    +------------------+
    | GUARD PAGE       |  <- PROT_NONE
    +------------------+      Any access here = SIGSEGV
    | Thread 2 stack   |      Prevents stack overflow from
    | or heap          |      corrupting adjacent memory
    +------------------+

  The kernel automatically places guard pages:
    - Between thread stacks
    - At the bottom of the main thread stack
    - pthread_attr_setguardsize() to configure guard size

  Default guard size is typically 1 page (4KB) or 1 huge page.
    """)


def demo_write_xor_execute():
    """Demo 5: W^X - Write XOR Execute (JIT-style code generation)."""
    print("=" * 70)
    print("DEMO 5: W^X (Write XOR Execute) - JIT Code Generation")
    print("=" * 70)

    is_linux = sys.platform.startswith("linux")
    is_macos = sys.platform == "darwin"

    if not (is_linux or is_macos):
        print(f"  Skipping W^X demo on {sys.platform}")
        return

    page_size = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
    libc = ctypes.CDLL(None)

    PROT_READ = 0x1
    PROT_WRITE = 0x2
    PROT_EXEC = 0x4

    if is_linux:
        MAP_PRIVATE = 0x02
        MAP_ANONYMOUS = 0x20
    else:
        MAP_PRIVATE = 0x02
        MAP_ANONYMOUS = 0x1000

    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                          ctypes.c_int, ctypes.c_int, ctypes.c_long]
    libc.mprotect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
    libc.mprotect.restype = ctypes.c_int
    libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    libc.munmap.restype = ctypes.c_int

    # Detect architecture
    import platform
    arch = platform.machine()

    if arch in ("x86_64", "AMD64"):
        # x86-64 machine code for: return 42
        # mov eax, 42; ret
        machine_code = bytes([
            0xB8, 0x2A, 0x00, 0x00, 0x00,  # mov eax, 42
            0xC3                             # ret
        ])
        expected_result = 42
        arch_name = "x86-64"
    elif arch == "arm64" or arch == "aarch64":
        # ARM64 machine code for: return 42
        # mov w0, #42; ret
        machine_code = bytes([
            0x40, 0x05, 0x80, 0x52,  # mov w0, #42
            0xC0, 0x03, 0x5F, 0xD6   # ret
        ])
        expected_result = 42
        arch_name = "ARM64"
    else:
        print(f"  Architecture {arch} not supported for JIT demo")
        print(f"  Demonstrating W^X concepts without execution:\n")

        print(f"  W^X enforcement sequence:")
        print(f"  Phase 1: mmap(PROT_READ | PROT_WRITE) -> write code")
        print(f"  Phase 2: mprotect(PROT_READ | PROT_EXEC) -> execute code")
        print(f"  Phase 3: mprotect(PROT_READ | PROT_WRITE) -> modify code")
        print(f"  NEVER:   PROT_WRITE | PROT_EXEC simultaneously")
        return

    print(f"  Architecture: {arch_name}")
    print(f"  Machine code: {machine_code.hex()}")
    print(f"  Instruction: return {expected_result}")

    # Phase 1: Allocate WRITABLE memory (not executable)
    print(f"\n  Phase 1: Allocate with PROT_READ | PROT_WRITE")
    addr = libc.mmap(None, page_size, PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANONYMOUS, -1, 0)

    if addr == ctypes.c_void_p(-1).value:
        print("  mmap failed")
        return

    print(f"    Mapped at: 0x{addr:x}")

    # Write machine code
    ctypes.memmove(addr, machine_code, len(machine_code))
    print(f"    Wrote {len(machine_code)} bytes of machine code")
    print(f"    Page is WRITABLE but NOT EXECUTABLE")

    # Phase 2: Switch to EXECUTABLE (remove write)
    print(f"\n  Phase 2: mprotect to PROT_READ | PROT_EXEC (W^X transition)")
    ret = libc.mprotect(addr, page_size, PROT_READ | PROT_EXEC)
    if ret != 0:
        print(f"    mprotect failed (return {ret})")
        # On macOS with hardened runtime, this may fail
        if is_macos:
            print(f"    macOS hardened runtime may block PROT_EXEC on anonymous pages")
            print(f"    Use MAP_JIT flag for JIT memory on macOS")
        libc.munmap(addr, page_size)
        print(f"\n  Conceptual demo (cannot execute on this platform):")
        print(f"    Step 1: mmap(RW) -> write code bytes")
        print(f"    Step 2: mprotect(RX) -> make executable, remove write")
        print(f"    Step 3: call function pointer -> CPU executes our code")
        print(f"    Step 4: mprotect(RW) -> make writable again to patch")
        print(f"    NEVER: have RWX simultaneously (violates W^X)")
        print()
        return

    print(f"    Page is now EXECUTABLE but NOT WRITABLE")

    # Phase 3: Execute the code
    print(f"\n  Phase 3: Execute generated code")
    func_type = ctypes.CFUNCTYPE(ctypes.c_int)
    func = func_type(addr)

    try:
        result = func()
        print(f"    Function returned: {result}")
        print(f"    Expected: {expected_result}")
        print(f"    JIT execution {'SUCCEEDED' if result == expected_result else 'FAILED'}!")
    except Exception as e:
        print(f"    Execution failed: {e}")

    # Phase 4: Switch back to writable (remove executable)
    print(f"\n  Phase 4: mprotect back to PROT_READ | PROT_WRITE")
    libc.mprotect(addr, page_size, PROT_READ | PROT_WRITE)
    print(f"    Page is now WRITABLE but NOT EXECUTABLE (safe to modify)")

    libc.munmap(addr, page_size)

    print(f"""
  W^X LIFECYCLE:
    +---+---+---+          +---+---+---+          +---+---+---+
    | R | W | - |  write   | R | - | X |  execute | R | W | - |  modify
    +---+---+---+ -------> +---+---+---+ -------> +---+---+---+ ------->
      Phase 1                Phase 2                Phase 3

  At NO point is the page simultaneously W and X.
  This prevents code injection attacks where an attacker writes
  shellcode to a buffer and then executes it.

  macOS hardened runtime and Apple Silicon enforce W^X strictly.
  On macOS, use MAP_JIT for JIT memory (pthread_jit_write_protect_np).
    """)


# ─────────────────────────────────────────────────────────────
# KEY TAKEAWAYS
# ─────────────────────────────────────────────────────────────
KEY_TAKEAWAYS = """
KEY TAKEAWAYS - Memory Protection
===================================

1. Protection rings separate kernel (Ring 0) from userspace (Ring 3).
   System calls are the controlled transition mechanism.

2. Paging-based protection uses PTE bits (R/W, U/S, NX) checked by
   the MMU on every memory access. Violations trigger SIGSEGV.

3. Guard pages (PROT_NONE) detect stack overflow by placing unmapped
   pages at stack boundaries. Any access = instant fault.

4. ASLR randomizes memory layout on each run, making address-dependent
   attacks probabilistic rather than deterministic.

5. W^X ensures memory is never both writable and executable, preventing
   code injection. JIT compilers use a write-then-execute-then-write
   lifecycle managed by mprotect().

6. Stack canaries detect buffer overflows at function return time.
   Negligible performance cost (~0.01%), always enable in production.

7. mprotect() is the runtime tool for changing page permissions.
   Used for guard pages, JIT compilation, and custom memory protection
   schemes.

8. For HFT: These protections have minimal performance cost but are
   essential for system stability. Understanding them helps debug
   crashes (SIGSEGV analysis) quickly during production incidents.
"""

# =============================================================================
# FURTHER READING
# =============================================================================
# - mprotect(2) -- change PROT_READ/WRITE/EXEC per page region; the
#   syscall behind guard pages and W^X JIT lifecycles.
#   https://man7.org/linux/man-pages/man2/mprotect.2.html
# - proc(5) sysctl kernel, randomize_va_space -- the ASLR policy knob and
#   exactly what values 0/1/2 randomize.
#   https://man7.org/linux/man-pages/man5/proc_sys_kernel.5.html
# - personality(2) -- ADDR_NO_RANDOMIZE and READ_IMPLIES_EXEC that turn
#   off ASLR / relax W^X per process.
#   https://man7.org/linux/man-pages/man2/personality.2.html
# =============================================================================

if __name__ == "__main__":
    print(__doc__)
    demo_mprotect_permissions()
    demo_aslr_randomization()
    demo_write_xor_execute()
    # demo_sigsegv_catch() and demo_guard_page() deliberately dereference a bad
    # address in a child process. That child is killed by SIGSEGV, which macOS
    # logs as a *crash report* on every run. They're skipped by default; opt in
    # with OS_RUN_FAULT_DEMO=1 to actually trigger (and crash-report) them.
    if os.environ.get("OS_RUN_FAULT_DEMO") == "1":
        demo_sigsegv_catch()
        demo_guard_page()
    else:
        print("\n[Skipped demo_sigsegv_catch + demo_guard_page: they crash a "
              "child on purpose (SIGSEGV) and macOS files a crash report each "
              "time. Set OS_RUN_FAULT_DEMO=1 to run them.]")
    print(KEY_TAKEAWAYS)
