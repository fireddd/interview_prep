#!/usr/bin/env python3
"""
==============================================================================
DAY 47 - io_uring: THE FUTURE OF ASYNC I/O FOR HIGH-FREQUENCY TRADING
==============================================================================

io_uring is a Linux kernel interface (5.1+) for asynchronous I/O that
fundamentally changes how userspace interacts with the kernel for I/O
operations. It replaces the traditional model of "one syscall per I/O
operation" with a shared-memory ring buffer design that can eliminate
syscalls entirely on the fast path.

==============================================================================
CORE ARCHITECTURE: TWO RING BUFFERS IN SHARED MEMORY
==============================================================================

    USERSPACE (your HFT application)         KERNEL
    ================================         ==============================

    +---------------------------+            +---------------------------+
    | Submission Queue (SQ)     |            |                           |
    |                           |   mmap     |   Kernel reads SQEs       |
    |  tail -->  [SQE][SQE]... | ---------> |   from shared memory      |
    |            ^^^^           |            |   (no copy needed!)       |
    |  User writes SQEs here   |            |                           |
    +---------------------------+            +---------------------------+
                                                       |
                    I/O operations executed             |
                    (read, write, send, recv, etc.)     |
                                                       v
    +---------------------------+            +---------------------------+
    | Completion Queue (CQ)     |            |                           |
    |                           |   mmap     |   Kernel writes CQEs      |
    |  head -->  [CQE][CQE]... | <--------- |   into shared memory      |
    |            ^^^^           |            |   (no copy needed!)       |
    |  User reads results here |            |                           |
    +---------------------------+            +---------------------------+

KEY INSIGHT: Both SQ and CQ are memory-mapped (mmap) between userspace
and kernel. This means NO DATA COPYING for submissions or completions.
The kernel and userspace communicate through shared memory with atomic
pointer updates.

==============================================================================
RING BUFFER MECHANICS IN DETAIL
==============================================================================

Submission Queue (SQ) Ring:
                    tail (userspace advances)
                      |
    +---+---+---+---+---+---+---+---+
    | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |   <-- SQ index array
    +---+---+---+---+---+---+---+---+      (indices into SQE array)
              |
            head (kernel advances after consuming)

    SQE Array (fixed-size, power-of-2):
    +--------+--------+--------+--------+--------+--------+--------+--------+
    | SQE[0] | SQE[1] | SQE[2] | SQE[3] | SQE[4] | SQE[5] | SQE[6] | SQE[7] |
    +--------+--------+--------+--------+--------+--------+--------+--------+
      Each SQE = 64 bytes:
        - opcode:    what operation (READ, WRITE, SEND, RECV, etc.)
        - fd:        file descriptor
        - off:       offset in file
        - addr:      buffer address
        - len:       buffer length
        - flags:     per-operation flags
        - user_data: opaque cookie for correlation (returned in CQE)

Completion Queue (CQ) Ring:
                    head (userspace advances after consuming)
                      |
    +--------+--------+--------+--------+--------+--------+--------+--------+
    | CQE[0] | CQE[1] | CQE[2] | CQE[3] | CQE[4] | CQE[5] | CQE[6] | CQE[7] |
    +--------+--------+--------+--------+--------+--------+--------+--------+
                                   |
                                 tail (kernel advances after posting result)

    Each CQE = 16 bytes:
        - user_data: same value from the SQE (for correlation)
        - res:       result (bytes read/written, or negative errno)
        - flags:     completion flags

==============================================================================
SUBMISSION/COMPLETION FLOW
==============================================================================

    User                    Shared Memory               Kernel
     |                          |                         |
     |-- 1. Fill SQE ---------->|                         |
     |   (write opcode, fd,     |                         |
     |    buffer, offset)       |                         |
     |                          |                         |
     |-- 2. Advance SQ tail --->|                         |
     |   (memory barrier)       |                         |
     |                          |                         |
     |-- 3. io_uring_enter() -->|--------- 4. ----------->|
     |   (optional with SQPOLL) |   Kernel sees new SQE   |
     |                          |   Executes the I/O      |
     |                          |                         |
     |                          |<-------- 5. ------------|
     |                          |   Kernel writes CQE     |
     |                          |   Advances CQ tail      |
     |                          |                         |
     |<-- 6. Read CQE ---------|                         |
     |   (check result,         |                         |
     |    match user_data)      |                         |
     |                          |                         |
     |-- 7. Advance CQ head --->|                         |
     |   (marks CQE consumed)   |                         |

==============================================================================
KEY FEATURES FOR HFT
==============================================================================

1. BATCHED SUBMISSIONS
   - Fill multiple SQEs, then ONE io_uring_enter() call
   - Traditional: N reads = N read() syscalls
   - io_uring:    N reads = N SQEs + 1 io_uring_enter()

2. SQPOLL MODE (Zero-Syscall Fast Path)
   - Kernel spawns a polling thread that continuously checks SQ
   - Userspace just writes SQEs and advances tail -- NO SYSCALL AT ALL
   - The kernel thread picks up new SQEs within microseconds
   - Trade CPU for latency: the kernel thread burns a core

3. FIXED BUFFERS (Pre-registered)
   - io_uring_register() maps buffers once at setup
   - Each I/O references a buffer by INDEX, not pointer
   - Avoids per-I/O DMA map/unmap (huge for NVMe, network)

4. FIXED FILES (Pre-registered File Descriptors)
   - Register fds once, reference by index
   - Avoids per-I/O fd lookup and refcount overhead

5. LINKED OPERATIONS
   - Chain SQEs: "read this, THEN write that"
   - Kernel executes them in order without returning to userspace

==============================================================================
COMPARISON WITH OLDER ASYNC I/O
==============================================================================

    +------------------+---------------------------------------------------+
    | Interface        | Characteristics                                   |
    +------------------+---------------------------------------------------+
    | read()/write()   | Synchronous. 1 syscall per operation.             |
    |                  | Blocks until complete. Simple but slow.           |
    +------------------+---------------------------------------------------+
    | epoll            | Event notification only -- tells you fd is READY. |
    |                  | You still need read()/write() syscall after.      |
    |                  | Min 2 syscalls per I/O (epoll_wait + read/write). |
    +------------------+---------------------------------------------------+
    | Linux AIO (aio)  | True async, but O_DIRECT only.                    |
    |                  | No buffered I/O, no networking, no fsync.         |
    |                  | Limited and awkward API.                           |
    +------------------+---------------------------------------------------+
    | io_uring         | True async for ANY operation.                     |
    |                  | Shared-memory rings -- minimal/zero syscalls.     |
    |                  | Supports read, write, send, recv, accept,         |
    |                  | connect, fsync, poll, openat, close, statx...     |
    |                  | Batching, SQPOLL, fixed buffers, linked ops.      |
    +------------------+---------------------------------------------------+

    Syscall count for reading 1000 chunks:
    - Traditional read loop:  1000 read() syscalls
    - epoll + read:           1000 epoll_wait() + 1000 read() = 2000
    - io_uring (batched):     ~10 io_uring_enter() (batch of 100 each)
    - io_uring (SQPOLL):      0 syscalls on the fast path!

==============================================================================
INTERVIEW Q&A (ACTIVE RECALL - COVER ANSWERS BEFORE READING)
==============================================================================

Q1: How does io_uring avoid syscalls?
A1: The Submission Queue (SQ) and Completion Queue (CQ) are in shared memory
    mapped between userspace and kernel via mmap. Userspace writes SQEs
    directly into the SQ and advances the tail pointer. The kernel reads
    them from the same memory. In SQPOLL mode, a dedicated kernel thread
    continuously polls the SQ for new entries, eliminating even the
    io_uring_enter() syscall. Completions appear in the CQ without any
    syscall -- userspace just reads the CQ memory.

Q2: What is the advantage of io_uring over epoll?
A2: epoll only tells you that a file descriptor is ready for I/O -- you
    still need a separate read() or write() syscall to do the actual I/O.
    That means at least 2 syscalls per operation (epoll_wait + read/write).
    io_uring performs the actual I/O operation. You submit a read SQE and
    the kernel does the read, placing the result in the CQ. One submission
    triggers the complete I/O, avoiding the extra syscall round-trip.

Q3: What are fixed buffers and why do they matter for HFT?
A3: Fixed buffers are pre-registered memory regions that the kernel maps
    once during io_uring_register(). Each I/O operation references a
    buffer by index (not pointer), so the kernel skips the per-I/O
    DMA map/unmap cycle. For HFT, this eliminates microseconds of
    overhead on every I/O operation. On NVMe devices doing millions of
    IOPS, the DMA mapping overhead is significant. Fixed buffers make
    the per-I/O cost nearly zero.

Q4: How does io_uring compare to DPDK for networking?
A4: DPDK bypasses the kernel entirely with a poll-mode userspace driver.
    It takes full ownership of the NIC and processes packets in userspace,
    achieving the lowest possible latency (sub-microsecond). io_uring
    still goes through the kernel network stack but minimizes syscall
    overhead with shared-memory rings and SQPOLL. DPDK is faster but
    requires dedicated NICs, core pinning, and gives up kernel networking
    features (firewall, routing, etc.). io_uring is a good middle ground
    when you want kernel integration with low overhead.

Q5: What I/O operations does io_uring support?
A5: Almost everything: read, write, readv, writev, fsync, fdatasync,
    poll_add, poll_remove, accept, connect, send, recv, sendmsg, recvmsg,
    openat, close, statx, fallocate, fadvise, madvise, splice, provide
    buffers, cancel, link_timeout, timeout, and more. This is a massive
    improvement over Linux AIO (aio) which only supported O_DIRECT
    read and write operations.

Q6: What is SQPOLL mode and when would you use it in HFT?
A6: In SQPOLL mode, the kernel creates a dedicated thread that continuously
    polls the Submission Queue for new entries. Userspace never needs to
    call io_uring_enter() -- it just writes SQEs and the kernel thread
    picks them up within microseconds. The trade-off is CPU: the polling
    thread burns an entire core. In HFT, where latency matters more than
    CPU cost, this is an excellent trade-off. You pin the SQPOLL thread
    to a dedicated core and get zero-syscall I/O submission.

Q7: How do you correlate submissions with completions in io_uring?
A7: Each SQE has a user_data field (64-bit opaque value). When the kernel
    completes the operation, it copies user_data into the CQE. Userspace
    reads the CQE and matches user_data to identify which operation
    completed. This is similar to how HFT systems correlate order
    submissions with execution reports using client order IDs.

==============================================================================
"""

import time
import threading
import collections
import struct
import platform
import os
import sys
from typing import List, Tuple, Optional, NamedTuple


# =============================================================================
# PLATFORM CHECK
# =============================================================================
IS_LINUX = platform.system() == "Linux"
IS_MACOS = platform.system() == "Darwin"


def platform_note():
    """Print a note about platform compatibility."""
    if not IS_LINUX:
        print(f"  [NOTE] Running on {platform.system()}. io_uring is Linux-only (kernel 5.1+).")
        print(f"         These demos SIMULATE io_uring concepts in pure Python.")
        print(f"         On Linux, you would use liburing or ctypes with io_uring syscalls.")
    else:
        print(f"  [INFO] Running on Linux. io_uring may be available (kernel 5.1+).")
        try:
            uname = os.uname()
            major, minor = uname.release.split(".")[:2]
            if int(major) >= 5 and int(minor) >= 1:
                print(f"         Kernel {uname.release} -- io_uring should be supported.")
            else:
                print(f"         Kernel {uname.release} -- io_uring requires 5.1+.")
        except Exception:
            pass
    print()


# =============================================================================
# DEMO 1: ARCHITECTURE WALKTHROUGH - DETAILED ASCII DIAGRAM
# =============================================================================
def demo_architecture_walkthrough():
    """
    Walk through the io_uring architecture step by step, printing
    detailed ASCII diagrams and explanations of SQ/CQ ring mechanics.
    """
    print("=" * 78)
    print("DEMO 1: io_uring Architecture Walkthrough")
    print("=" * 78)
    platform_note()

    print("""
STEP 1: SETUP (io_uring_setup syscall)
=======================================
The application calls io_uring_setup(entries, params) which:
  1. Allocates SQ ring, CQ ring, and SQE array in kernel memory
  2. Returns file descriptor for the io_uring instance
  3. Returns offsets for mmap-ing the rings into userspace

    Kernel allocates:
    +----------------------------------------------------------+
    |  SQ Ring (indices)  |  SQE Array (entries)  |  CQ Ring   |
    |  head, tail, mask   |  64 bytes each        |  head,tail |
    |  flags, entries[]   |  opcode,fd,buf,off    |  CQEs[]    |
    +----------------------------------------------------------+

    Userspace calls mmap() 3 times to map these into its address space.

STEP 2: PREPARING A SUBMISSION (filling an SQE)
================================================
    SQE Layout (64 bytes):
    +----------+------+-------+-------+--------+--------+-----------+
    | opcode   | flags| ioprio|  fd   | off/   | addr/  | len       |
    | (1 byte) | (1B) | (2B)  | (4B)  | addr2  | splice | (4 bytes) |
    |          |      |       |       | (8B)   | (8B)   |           |
    +----------+------+-------+-------+--------+--------+-----------+
    | buf_index/buf_group | personality | splice_fd  | padding     |
    +---------------------+-------------+------------+-------------+
    | user_data (8 bytes) -- opaque token returned in CQE           |
    +---------------------------------------------------------------+

    Common opcodes:
      IORING_OP_READ    = 22    IORING_OP_WRITE   = 23
      IORING_OP_SEND    = 9     IORING_OP_RECV    = 10
      IORING_OP_ACCEPT  = 13    IORING_OP_CONNECT = 14
      IORING_OP_FSYNC   = 3     IORING_OP_POLL    = 6

STEP 3: SUBMITTING (advancing SQ tail)
=======================================
    Before submission:
    SQ Ring: head=2, tail=2 (empty: head == tail)
    +---+---+---+---+---+---+---+---+
    | . | . | H | . | . | . | . | . |   H=head, T=tail (both at 2)
    +---+---+---+---+---+---+---+---+
              ^T

    User fills SQE[5] and SQE[6], writes indices 5,6 into SQ:
    SQ Ring: head=2, tail=4
    +---+---+---+---+---+---+---+---+
    | . | . | 5 | 6 | . | . | . | . |   SQ[2]=5, SQ[3]=6
    +---+---+---+---+---+---+---+---+
              ^H      ^T

    Now: tail - head = 2 entries pending.
    User calls io_uring_enter(fd, to_submit=2, ...) OR
    in SQPOLL mode, the kernel thread sees tail advanced.

STEP 4: KERNEL PROCESSES AND COMPLETES
=======================================
    Kernel reads SQ[head] = 5, processes SQE[5] (e.g., reads 4096 bytes).
    Kernel advances SQ head to 3.
    Kernel writes result into CQE:

    CQE Ring: head=0, tail=0 -> tail=1
    +----------+----------+----------+----------+
    | CQE[0]   |          |          |          |
    | data=42  |          |          |          |
    | res=4096 |          |          |          |
    +----------+----------+----------+----------+
      ^H         ^T

    CQE[0].user_data = 42  (matches what user put in SQE[5].user_data)
    CQE[0].res = 4096      (4096 bytes successfully read)

STEP 5: USER REAPS COMPLETIONS
=======================================
    User checks CQ: tail(1) != head(0) means completions available.
    User reads CQE[0]: user_data=42, res=4096
    User advances CQ head to 1.

    Result: user_data=42 tells us this was our read request.
    res=4096 means 4096 bytes were read successfully.
""")

    # Show a simple timeline
    print("TIMELINE (Traditional vs io_uring):")
    print("-" * 60)
    print()
    print("Traditional (4 reads):")
    print("  User: syscall  [====]  syscall  [====]  syscall  [====]  syscall  [====]")
    print("        read()   wait    read()   wait    read()   wait    read()   wait")
    print("  Time: ---|---------|---------|---------|---------|---------|-->")
    print("  Syscalls: 4")
    print()
    print("io_uring batched (4 reads):")
    print("  User: fill SQEs    enter()    reap CQEs")
    print("        [==][==][==][==] [=]     [=]")
    print("  Kern:                  [====][====][====][====]")
    print("  Time: ---|------------|--------------------------|-->")
    print("  Syscalls: 1 (io_uring_enter)")
    print()
    print("io_uring SQPOLL (4 reads):")
    print("  User: fill SQEs         reap CQEs")
    print("        [==][==][==][==]   [=]")
    print("  Kern: (poll thread)  [====][====][====][====]")
    print("  Time: ---|-----------|--------------------------|-->")
    print("  Syscalls: 0 (kernel thread polls SQ)")
    print()


# =============================================================================
# DEMO 2: SIMULATED RING BUFFER MECHANICS
# =============================================================================

class SQE(NamedTuple):
    """Simulated Submission Queue Entry."""
    opcode: str          # e.g., "READ", "WRITE", "SEND"
    fd: int              # file descriptor
    offset: int          # offset in file
    buf_addr: int        # buffer address (simulated)
    length: int          # buffer length
    user_data: int       # opaque correlation ID
    flags: int = 0       # per-operation flags


class CQE(NamedTuple):
    """Simulated Completion Queue Entry."""
    user_data: int       # correlation ID from SQE
    res: int             # result (bytes transferred, or -errno)
    flags: int = 0       # completion flags


class SimulatedRingBuffer:
    """
    Simulate a io_uring-style ring buffer.

    This demonstrates the core producer/consumer mechanics:
    - SQ: userspace produces (writes SQEs), kernel consumes
    - CQ: kernel produces (writes CQEs), userspace consumes

    Ring index math: index = raw_index & mask (where mask = size - 1).
    This allows the raw counters to wrap naturally with integer overflow.
    """

    def __init__(self, size: int = 8):
        assert size > 0 and (size & (size - 1)) == 0, "Size must be power of 2"
        self.size = size
        self.mask = size - 1

        # Submission Queue
        self.sq_entries: List[Optional[SQE]] = [None] * size
        self.sq_head = 0   # kernel advances (consumer)
        self.sq_tail = 0   # userspace advances (producer)

        # Completion Queue (typically 2x SQ size)
        self.cq_entries: List[Optional[CQE]] = [None] * (size * 2)
        self.cq_head = 0   # userspace advances (consumer)
        self.cq_tail = 0   # kernel advances (producer)
        self.cq_mask = (size * 2) - 1

        # SQE array (separate from SQ index ring in real io_uring)
        self.sqe_array: List[Optional[SQE]] = [None] * size
        self.sqe_alloc_idx = 0  # next free SQE slot

    def sq_space_left(self) -> int:
        """Available slots in SQ."""
        return self.size - (self.sq_tail - self.sq_head)

    def cq_ready(self) -> int:
        """Number of CQEs ready to be consumed."""
        return self.cq_tail - self.cq_head

    def submit_sqe(self, sqe: SQE) -> bool:
        """Userspace: write an SQE and advance SQ tail."""
        if self.sq_space_left() == 0:
            return False  # SQ is full

        # Allocate SQE slot
        sqe_idx = self.sqe_alloc_idx
        self.sqe_alloc_idx = (self.sqe_alloc_idx + 1) & self.mask
        self.sqe_array[sqe_idx] = sqe

        # Write index into SQ ring
        sq_idx = self.sq_tail & self.mask
        self.sq_entries[sq_idx] = sqe_idx

        # Advance tail (with memory barrier in real code)
        self.sq_tail += 1
        return True

    def kernel_consume_sq(self) -> Optional[SQE]:
        """Kernel side: read next SQE from SQ."""
        if self.sq_head == self.sq_tail:
            return None  # SQ empty

        sq_idx = self.sq_head & self.mask
        sqe_array_idx = self.sq_entries[sq_idx]
        sqe = self.sqe_array[sqe_array_idx]

        self.sq_head += 1
        return sqe

    def kernel_post_cqe(self, cqe: CQE) -> bool:
        """Kernel side: write a CQE and advance CQ tail."""
        cq_space = (self.size * 2) - (self.cq_tail - self.cq_head)
        if cq_space == 0:
            return False  # CQ full (overflow!)

        cq_idx = self.cq_tail & self.cq_mask
        self.cq_entries[cq_idx] = cqe
        self.cq_tail += 1
        return True

    def reap_cqe(self) -> Optional[CQE]:
        """Userspace: read next CQE from CQ."""
        if self.cq_head == self.cq_tail:
            return None  # No completions

        cq_idx = self.cq_head & self.cq_mask
        cqe = self.cq_entries[cq_idx]
        self.cq_head += 1
        return cqe

    def print_state(self, label: str = ""):
        """Print current ring state."""
        sq_pending = self.sq_tail - self.sq_head
        cq_pending = self.cq_tail - self.cq_head
        print(f"  {label}")
        print(f"    SQ: head={self.sq_head}, tail={self.sq_tail}, "
              f"pending={sq_pending}, space={self.sq_space_left()}")
        print(f"    CQ: head={self.cq_head}, tail={self.cq_tail}, "
              f"pending={cq_pending}, ready={self.cq_ready()}")


def demo_ring_buffer_mechanics():
    """
    Simulate the SQ/CQ ring buffer mechanics that form the core of io_uring.
    Shows producer/consumer interaction between userspace and kernel.
    """
    print("=" * 78)
    print("DEMO 2: Simulated Ring Buffer Mechanics (SQ/CQ)")
    print("=" * 78)
    platform_note()

    ring = SimulatedRingBuffer(size=4)
    ring.print_state("Initial state (empty rings)")

    # --- Userspace submits 3 read operations ---
    print("\n--- Userspace: Submitting 3 read SQEs ---")
    for i in range(3):
        sqe = SQE(
            opcode="READ",
            fd=10 + i,         # fd=10, 11, 12
            offset=i * 4096,
            buf_addr=0xBF00 + i,   # fake buffer addresses: 0xBF00, 0xBF01, 0xBF02
            length=4096,
            user_data=100 + i  # correlation IDs: 100, 101, 102
        )
        ok = ring.submit_sqe(sqe)
        print(f"  Submitted SQE: opcode={sqe.opcode}, fd={sqe.fd}, "
              f"user_data={sqe.user_data} -> {'OK' if ok else 'FULL'}")

    ring.print_state("After 3 submissions")

    # --- Kernel processes SQEs and posts CQEs ---
    print("\n--- Kernel: Processing SQEs and posting CQEs ---")
    completed = 0
    while True:
        sqe = ring.kernel_consume_sq()
        if sqe is None:
            break
        # Simulate I/O completion
        result = sqe.length  # pretend we read full buffer
        cqe = CQE(user_data=sqe.user_data, res=result)
        ring.kernel_post_cqe(cqe)
        print(f"  Kernel processed: opcode={sqe.opcode}, fd={sqe.fd} "
              f"-> result={result} bytes, user_data={cqe.user_data}")
        completed += 1

    print(f"  Kernel completed {completed} operations.")
    ring.print_state("After kernel processing")

    # --- Userspace reaps completions ---
    print("\n--- Userspace: Reaping CQEs ---")
    reaped = 0
    while True:
        cqe = ring.reap_cqe()
        if cqe is None:
            break
        print(f"  Reaped CQE: user_data={cqe.user_data}, "
              f"res={cqe.res} bytes (correlated to request {cqe.user_data})")
        reaped += 1

    print(f"  Reaped {reaped} completions.")
    ring.print_state("After reaping (all done)")

    # --- Show ring wrapping ---
    print("\n--- Demonstrating ring index wrapping ---")
    print("  Submitting 6 more operations (ring size=4, will wrap)...")
    for i in range(6):
        sqe = SQE(opcode="WRITE", fd=20, offset=i * 512,
                   buf_addr=0xA000 + i, length=512, user_data=200 + i)
        ok = ring.submit_sqe(sqe)
        if ok:
            # Immediately consume to free space
            consumed = ring.kernel_consume_sq()
            if consumed:
                ring.kernel_post_cqe(CQE(user_data=consumed.user_data, res=512))
            print(f"  [{i}] Submit + process: user_data={sqe.user_data}, "
                  f"SQ tail raw={ring.sq_tail}, "
                  f"SQ idx={ring.sq_tail & ring.mask}")
        else:
            print(f"  [{i}] SQ full! (shouldn't happen with immediate consume)")

    ring.print_state("After wrapping operations")
    print(f"\n  Key insight: raw head/tail counters keep incrementing.")
    print(f"  Actual ring index = counter & mask = counter & {ring.mask}")
    print(f"  This avoids the 'is ring full or empty?' ambiguity of naive wrapping.")
    print()


# =============================================================================
# DEMO 3: SIMULATED BATCHED I/O SUBMISSIONS
# =============================================================================

class BatchedIOSimulator:
    """
    Simulate how io_uring batches multiple I/O operations into a single
    submission, compared to the traditional one-syscall-per-operation model.
    """

    def __init__(self):
        self.syscall_count = 0
        self.operations_completed = 0
        self.ring = SimulatedRingBuffer(size=16)

    def traditional_read(self, fd: int, offset: int, length: int) -> int:
        """Simulate a traditional read() syscall."""
        self.syscall_count += 1
        self.operations_completed += 1
        time.sleep(0.0001)  # Simulate syscall overhead
        return length  # Pretend full read

    def io_uring_batch_submit(self, operations: List[Tuple[str, int, int, int]]) -> List[CQE]:
        """
        Submit a batch of operations through io_uring simulation.
        operations: list of (opcode, fd, offset, length)
        Returns list of CQEs.
        """
        # Fill all SQEs (no syscall yet)
        for i, (opcode, fd, offset, length) in enumerate(operations):
            sqe = SQE(opcode=opcode, fd=fd, offset=offset,
                       buf_addr=0x1000 + i, length=length,
                       user_data=i)
            self.ring.submit_sqe(sqe)

        # ONE io_uring_enter() syscall to submit all
        self.syscall_count += 1

        # Kernel processes all
        results = []
        while True:
            sqe = self.ring.kernel_consume_sq()
            if sqe is None:
                break
            cqe = CQE(user_data=sqe.user_data, res=sqe.length)
            self.ring.kernel_post_cqe(cqe)
            self.operations_completed += 1

        # Reap all (no syscall -- just reading shared memory)
        while True:
            cqe = self.ring.reap_cqe()
            if cqe is None:
                break
            results.append(cqe)

        return results


def demo_batched_submissions():
    """
    Compare traditional per-operation syscalls with io_uring batched submission.
    Shows the syscall count difference clearly.
    """
    print("=" * 78)
    print("DEMO 3: Batched I/O Submissions -- Syscall Count Comparison")
    print("=" * 78)
    platform_note()

    num_operations = 100
    chunk_size = 4096

    # --- Traditional approach ---
    print(f"Scenario: Read {num_operations} x {chunk_size}-byte chunks from a file\n")

    sim = BatchedIOSimulator()

    print("--- Traditional read() loop ---")
    t0 = time.perf_counter_ns()
    for i in range(num_operations):
        sim.traditional_read(fd=3, offset=i * chunk_size, length=chunk_size)
    t1 = time.perf_counter_ns()
    trad_syscalls = sim.syscall_count
    trad_time = (t1 - t0) / 1_000_000
    print(f"  Operations completed: {sim.operations_completed}")
    print(f"  Syscalls made:        {trad_syscalls}")
    print(f"  Simulated time:       {trad_time:.2f} ms")

    # --- io_uring batched approach ---
    sim2 = BatchedIOSimulator()
    batch_size = 16  # Submit 16 at a time

    print(f"\n--- io_uring batched (batch_size={batch_size}) ---")
    t0 = time.perf_counter_ns()
    for batch_start in range(0, num_operations, batch_size):
        batch_end = min(batch_start + batch_size, num_operations)
        ops = [("READ", 3, i * chunk_size, chunk_size)
               for i in range(batch_start, batch_end)]
        sim2.io_uring_batch_submit(ops)
    t1 = time.perf_counter_ns()
    uring_syscalls = sim2.syscall_count
    uring_time = (t1 - t0) / 1_000_000
    print(f"  Operations completed: {sim2.operations_completed}")
    print(f"  Syscalls made:        {uring_syscalls}")
    print(f"  Simulated time:       {uring_time:.2f} ms")

    # --- Summary ---
    reduction = ((trad_syscalls - uring_syscalls) / trad_syscalls) * 100
    print(f"\n--- Summary ---")
    print(f"  Traditional:  {trad_syscalls:>5} syscalls")
    print(f"  io_uring:     {uring_syscalls:>5} syscalls  "
          f"({reduction:.0f}% reduction)")
    print(f"  SQPOLL mode:  {'0':>5} syscalls  (100% reduction)")
    print()

    print("  Visual comparison (each '|' = 10 syscalls):")
    print(f"  Traditional: {'|' * (trad_syscalls // 10)}"
          f"  ({trad_syscalls})")
    print(f"  io_uring:    {'|' * max(1, uring_syscalls // 10)}"
          f"  ({uring_syscalls})")
    print(f"  SQPOLL:      .  (0)")
    print()

    # Diagram showing batch mechanics
    print("  Batch submission flow:")
    print("  +------+------+------+------+")
    print("  |SQE[0]|SQE[1]|SQE[2]|SQE[3]|  ... fill all SQEs (no syscall)")
    print("  +------+------+------+------+")
    print("         |")
    print("         v")
    print("  io_uring_enter(to_submit=4)     <-- ONE syscall for 4 operations")
    print("         |")
    print("         v")
    print("  +------+------+------+------+")
    print("  |CQE[0]|CQE[1]|CQE[2]|CQE[3]|  ... results appear (no syscall)")
    print("  +------+------+------+------+")
    print()


# =============================================================================
# DEMO 4: SYSCALL COUNTING -- TRADITIONAL vs io_uring vs SQPOLL
# =============================================================================

class SyscallCounter:
    """Track and compare syscall overhead across I/O models."""

    def __init__(self):
        self.models = {}

    def simulate_traditional(self, n_ops: int, label: str = "read() loop"):
        """Traditional: 1 syscall per I/O operation."""
        setup_syscalls = 1  # open()
        io_syscalls = n_ops  # one read() per operation
        teardown_syscalls = 1  # close()
        total = setup_syscalls + io_syscalls + teardown_syscalls
        self.models[label] = {
            "setup": setup_syscalls,
            "io": io_syscalls,
            "teardown": teardown_syscalls,
            "total": total,
        }

    def simulate_epoll(self, n_ops: int, label: str = "epoll + read"):
        """epoll: epoll_wait tells you fd is ready, then you read."""
        setup_syscalls = 3  # open() + epoll_create + epoll_ctl
        # Each I/O: epoll_wait returns ready, then read()
        io_syscalls = n_ops * 2  # epoll_wait + read per operation
        teardown_syscalls = 2  # close fd + close epoll
        total = setup_syscalls + io_syscalls + teardown_syscalls
        self.models[label] = {
            "setup": setup_syscalls,
            "io": io_syscalls,
            "teardown": teardown_syscalls,
            "total": total,
        }

    def simulate_io_uring_batched(self, n_ops: int, batch_size: int = 32,
                                   label: str = "io_uring (batched)"):
        """io_uring batched: one io_uring_enter per batch."""
        setup_syscalls = 3  # open() + io_uring_setup + mmap x3 (counted as 1)
        n_batches = (n_ops + batch_size - 1) // batch_size
        io_syscalls = n_batches  # one io_uring_enter per batch
        teardown_syscalls = 2  # close fd + close io_uring
        total = setup_syscalls + io_syscalls + teardown_syscalls
        self.models[label] = {
            "setup": setup_syscalls,
            "io": io_syscalls,
            "teardown": teardown_syscalls,
            "total": total,
        }

    def simulate_io_uring_sqpoll(self, n_ops: int,
                                  label: str = "io_uring (SQPOLL)"):
        """io_uring SQPOLL: zero syscalls on the fast path."""
        setup_syscalls = 4  # open + io_uring_setup + mmap + register
        io_syscalls = 0  # ZERO -- kernel thread polls SQ
        teardown_syscalls = 2  # close fd + close io_uring
        total = setup_syscalls + io_syscalls + teardown_syscalls
        self.models[label] = {
            "setup": setup_syscalls,
            "io": io_syscalls,
            "teardown": teardown_syscalls,
            "total": total,
        }

    def print_comparison(self):
        """Print a formatted comparison table."""
        print(f"  {'Model':<25} {'Setup':>6} {'I/O':>8} {'Teardown':>9} {'Total':>8}")
        print(f"  {'-'*25} {'-'*6} {'-'*8} {'-'*9} {'-'*8}")
        for label, counts in self.models.items():
            print(f"  {label:<25} {counts['setup']:>6} {counts['io']:>8} "
                  f"{counts['teardown']:>9} {counts['total']:>8}")


def demo_syscall_count_comparison():
    """
    Compare syscall counts across different I/O models for varying
    numbers of operations. Shows why io_uring matters for HFT.
    """
    print("=" * 78)
    print("DEMO 4: Syscall Count Comparison Across I/O Models")
    print("=" * 78)
    platform_note()

    for n_ops in [10, 100, 1000, 10000]:
        print(f"\n--- {n_ops} I/O operations ---")
        counter = SyscallCounter()
        counter.simulate_traditional(n_ops)
        counter.simulate_epoll(n_ops)
        counter.simulate_io_uring_batched(n_ops, batch_size=32)
        counter.simulate_io_uring_sqpoll(n_ops)
        counter.print_comparison()

    print(f"""
HFT IMPACT ANALYSIS:
====================
For a typical HFT system processing 10,000 I/O ops per second:

  Traditional read():     10,000 syscalls/sec
  epoll + read:           20,000 syscalls/sec (WORSE -- 2 per I/O!)
  io_uring (batch=32):       319 syscalls/sec (96.8% reduction)
  io_uring (SQPOLL):           0 syscalls/sec on fast path (100%)

Each syscall costs ~100-300ns (context switch + security checks).
  Traditional:  10,000 x 200ns = 2,000,000 ns = 2.0 ms overhead/sec
  io_uring:        319 x 200ns =    63,800 ns = 0.064 ms overhead/sec
  SQPOLL:            0 x 200ns =         0 ns = 0 overhead

For sub-microsecond HFT latency targets, even 200ns per syscall matters.
SQPOLL trades one CPU core for zero syscall overhead.
""")

    # Fixed buffers analysis
    print("FIXED BUFFERS ANALYSIS:")
    print("=" * 50)
    print("""
  Without fixed buffers (per-I/O DMA mapping):
    Each I/O: pin pages -> map DMA -> I/O -> unmap DMA -> unpin pages
    Cost: ~1-5 us per I/O for DMA setup/teardown

  With fixed buffers (pre-registered):
    Setup: pin pages -> map DMA (ONCE)
    Each I/O: reference buffer by index -> I/O (no map/unmap)
    Cost: ~0 us per I/O for DMA (already mapped)

    +----------+----------+-------------------+-------------------+
    | I/O ops  | DMA cost | Without fixed buf | With fixed buf    |
    +----------+----------+-------------------+-------------------+
    | 1,000    | 2 us     | 2,000 us = 2.0 ms | ~0 us             |
    | 10,000   | 2 us     | 20,000 us = 20 ms | ~0 us             |
    | 100,000  | 2 us     | 200 ms            | ~0 us             |
    +----------+----------+-------------------+-------------------+
""")


# =============================================================================
# DEMO 5: SQPOLL SIMULATION -- POLLING vs INTERRUPT-DRIVEN
# =============================================================================

class SQPollSimulator:
    """
    Simulate the SQPOLL concept: a kernel thread continuously polls the
    SQ for new entries vs the traditional interrupt-driven model where
    userspace must call io_uring_enter() to notify the kernel.
    """

    def __init__(self, ring_size: int = 16):
        self.ring = SimulatedRingBuffer(size=ring_size)
        self.poll_thread_running = False
        self.poll_count = 0
        self.completions = []
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.user_syscalls = 0
        self.submit_latencies_ns = []

    def _poll_thread_func(self):
        """Kernel SQPOLL thread: continuously poll SQ for new entries."""
        while not self.stop_event.is_set():
            with self.lock:
                sqe = self.ring.kernel_consume_sq()
                if sqe is not None:
                    # Process the I/O (simulated)
                    cqe = CQE(user_data=sqe.user_data, res=sqe.length)
                    self.ring.kernel_post_cqe(cqe)
                    self.completions.append((time.perf_counter_ns(), cqe))
                self.poll_count += 1
            time.sleep(0.00001)  # 10us poll interval (simulated)

    def start_sqpoll(self):
        """Start the SQPOLL kernel thread."""
        self.poll_thread_running = True
        self.stop_event.clear()
        self.poll_thread = threading.Thread(target=self._poll_thread_func,
                                            daemon=True)
        self.poll_thread.start()

    def stop_sqpoll(self):
        """Stop the SQPOLL kernel thread."""
        self.stop_event.set()
        self.poll_thread.join(timeout=1)
        self.poll_thread_running = False

    def submit_no_sqpoll(self, sqe: SQE) -> float:
        """Submit without SQPOLL: requires io_uring_enter() syscall."""
        t0 = time.perf_counter_ns()
        with self.lock:
            self.ring.submit_sqe(sqe)
        # Simulate io_uring_enter() syscall
        self.user_syscalls += 1
        time.sleep(0.0001)  # 100us simulated syscall overhead
        # Kernel processes after syscall
        with self.lock:
            consumed = self.ring.kernel_consume_sq()
            if consumed:
                cqe = CQE(user_data=consumed.user_data, res=consumed.length)
                self.ring.kernel_post_cqe(cqe)
                self.completions.append((time.perf_counter_ns(), cqe))
        t1 = time.perf_counter_ns()
        return t1 - t0

    def submit_with_sqpoll(self, sqe: SQE) -> float:
        """Submit with SQPOLL: just write SQE, no syscall needed."""
        t0 = time.perf_counter_ns()
        with self.lock:
            self.ring.submit_sqe(sqe)
        # NO syscall! The poll thread will pick it up.
        # We don't increment user_syscalls.
        t1 = time.perf_counter_ns()
        return t1 - t0


def demo_sqpoll_simulation():
    """
    Demonstrate the SQPOLL concept by comparing:
    1. Traditional model: userspace calls io_uring_enter() per submission
    2. SQPOLL model: kernel thread polls, userspace just writes to SQ
    """
    print("=" * 78)
    print("DEMO 5: SQPOLL Mode Simulation -- Polling vs Interrupt-Driven")
    print("=" * 78)
    platform_note()

    num_ops = 50

    # --- Without SQPOLL ---
    print(f"--- Mode 1: WITHOUT SQPOLL (io_uring_enter per submission) ---")
    sim1 = SQPollSimulator(ring_size=64)
    latencies_no_sqpoll = []

    t0 = time.perf_counter_ns()
    for i in range(num_ops):
        sqe = SQE(opcode="READ", fd=3, offset=i * 4096,
                   buf_addr=0x1000, length=4096, user_data=i)
        lat = sim1.submit_no_sqpoll(sqe)
        latencies_no_sqpoll.append(lat)
    t1 = time.perf_counter_ns()

    total_no_sqpoll = (t1 - t0) / 1_000_000
    avg_no_sqpoll = sum(latencies_no_sqpoll) / len(latencies_no_sqpoll) / 1000
    print(f"  Operations:    {num_ops}")
    print(f"  Syscalls:      {sim1.user_syscalls}")
    print(f"  Total time:    {total_no_sqpoll:.2f} ms")
    print(f"  Avg submit:    {avg_no_sqpoll:.1f} us (includes syscall overhead)")

    # --- With SQPOLL ---
    print(f"\n--- Mode 2: WITH SQPOLL (kernel thread polls SQ) ---")
    sim2 = SQPollSimulator(ring_size=64)
    sim2.start_sqpoll()
    latencies_sqpoll = []

    t0 = time.perf_counter_ns()
    for i in range(num_ops):
        sqe = SQE(opcode="READ", fd=3, offset=i * 4096,
                   buf_addr=0x1000, length=4096, user_data=i)
        lat = sim2.submit_with_sqpoll(sqe)
        latencies_sqpoll.append(lat)
    t1 = time.perf_counter_ns()

    # Wait briefly for poll thread to process
    time.sleep(0.01)
    sim2.stop_sqpoll()

    total_sqpoll = (t1 - t0) / 1_000_000
    avg_sqpoll = sum(latencies_sqpoll) / len(latencies_sqpoll) / 1000
    print(f"  Operations:    {num_ops}")
    print(f"  Syscalls:      {sim2.user_syscalls}  (ZERO!)")
    print(f"  Total time:    {total_sqpoll:.2f} ms")
    print(f"  Avg submit:    {avg_sqpoll:.1f} us (no syscall, just memory write)")
    print(f"  Poll thread iterations: {sim2.poll_count}")
    print(f"  Completions processed:  {len(sim2.completions)}")

    # --- Comparison ---
    if avg_no_sqpoll > 0:
        speedup = avg_no_sqpoll / max(avg_sqpoll, 0.001)
    else:
        speedup = 1.0
    print(f"\n--- SQPOLL Comparison ---")
    print(f"  Submit latency reduction: {avg_no_sqpoll:.1f} us -> {avg_sqpoll:.1f} us "
          f"({speedup:.1f}x faster)")
    print(f"  Syscall reduction:        {sim1.user_syscalls} -> {sim2.user_syscalls}")

    print(f"""
  SQPOLL Architecture:

    +------------------+          +------------------+
    | Userspace Thread |          | Kernel SQPOLL    |
    |                  |          | Thread           |
    |  1. Fill SQE     |          |                  |
    |  2. Advance tail |--SQ----->|  Polls SQ tail   |
    |     (NO syscall) |  shared  |  every ~N us     |
    |                  |  memory  |  Processes SQEs  |
    |  4. Read CQE     |<--CQ----|  Posts CQEs      |
    |  5. Advance head |          |                  |
    +------------------+          +------------------+

    Trade-off:
    + Zero syscall overhead on submission (no io_uring_enter needed)
    + Lowest possible submission latency
    - Burns one CPU core for polling (the kernel thread is always running)
    - Requires CAP_SYS_NICE or root for SQPOLL setup

    HFT verdict: ABSOLUTELY WORTH IT. One core for zero-syscall I/O.
    Pin the SQPOLL thread to a dedicated core with CPU isolation (isolcpus).
""")


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
def print_key_takeaways():
    """Print the key takeaways for quick revision."""
    print("=" * 78)
    print("KEY TAKEAWAYS -- io_uring for HFT Interviews")
    print("=" * 78)
    print("""
1. SHARED MEMORY RINGS
   io_uring uses two mmap-ed ring buffers (SQ and CQ) shared between
   userspace and kernel. This eliminates data copying for I/O submission
   and completion. Userspace writes SQEs, kernel reads them -- no copy.

2. BATCHED SUBMISSIONS
   Fill N SQEs, then ONE io_uring_enter() syscall. Traditional model
   requires N separate syscalls. For 10,000 ops with batch size 32:
   Traditional = 10,000 syscalls, io_uring = 313 syscalls (96.9% less).

3. SQPOLL MODE (THE HFT SWEET SPOT)
   Kernel thread polls SQ continuously. Userspace NEVER calls
   io_uring_enter(). Zero syscalls on the fast path. Trade-off: burns
   one CPU core. For HFT, this is the optimal trade.

4. FIXED BUFFERS / FIXED FILES
   Pre-register buffers and file descriptors once. Each I/O references
   them by index. Eliminates per-I/O DMA mapping and fd lookup overhead.
   Critical for NVMe and network I/O at scale.

5. UNIVERSAL ASYNC I/O
   Unlike Linux AIO (O_DIRECT only), io_uring supports ALL operations:
   read, write, send, recv, accept, connect, fsync, poll, openat,
   close, statx, splice, and more. One interface for everything.

6. COMPARISON HIERARCHY (fastest to slowest for HFT)
   DPDK > io_uring SQPOLL > io_uring batched > epoll > blocking I/O

   DPDK: kernel bypass, poll-mode NIC driver, sub-us latency
   io_uring SQPOLL: zero syscalls, kernel still in path
   io_uring batched: few syscalls, kernel still in path
   epoll: 2 syscalls per I/O (epoll_wait + read/write)
   blocking: 1 syscall per I/O, thread blocked during I/O

7. INTERVIEW SIGNAL
   Mentioning io_uring in an HFT interview shows you understand modern
   Linux I/O. Key talking points: shared-memory rings, SQPOLL, fixed
   buffers, batching. Compare with DPDK for full marks.
""")


# =============================================================================
# MAIN
# =============================================================================
def main():
    demos = [
        ("Demo 1: Architecture Walkthrough", demo_architecture_walkthrough),
        ("Demo 2: Ring Buffer Mechanics", demo_ring_buffer_mechanics),
        ("Demo 3: Batched I/O Submissions", demo_batched_submissions),
        ("Demo 4: Syscall Count Comparison", demo_syscall_count_comparison),
        ("Demo 5: SQPOLL Simulation", demo_sqpoll_simulation),
    ]

    print("\n" + "=" * 78)
    print("  DAY 47: io_uring -- THE FUTURE OF ASYNC I/O FOR HFT")
    print("=" * 78)
    print(f"\n  Platform: {platform.system()} {platform.release()}")
    print(f"  Python:   {sys.version.split()[0]}")
    if IS_LINUX:
        print(f"  io_uring: Potentially available (check kernel version)")
    else:
        print(f"  io_uring: Not available (Linux-only). Demos run as simulations.")
    print()

    for i, (name, func) in enumerate(demos):
        try:
            func()
        except Exception as e:
            print(f"  [ERROR] {name}: {e}")
            import traceback
            traceback.print_exc()
        if i < len(demos) - 1:
            print()

    print()
    print_key_takeaways()


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Jens Axboe, "Efficient IO with io_uring" (2019) — the design doc for the
#   SQ/CQ ring interface and how it eliminates per-I/O syscalls.
#   https://kernel.dk/io_uring.pdf
# - LWN, "Ringing in a new asynchronous I/O API" — Corbet's walkthrough of
#   the submission/completion rings and io_uring_enter.
#   https://lwn.net/Articles/776703/
# - io_uring(7) and io_uring_setup(2) — the async I/O ring interface and its
#   setup flags (SQPOLL, IOPOLL).
#   https://man7.org/linux/man-pages/man7/io_uring.7.html
#   https://man7.org/linux/man-pages/man2/io_uring_setup.2.html
# =============================================================================
