"""
Exercise -- Day 56: DPDK Concepts
===================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_56.py
    4. Solutions are at the bottom -- try before peeking!

Note: DPDK is a C/C++ framework for kernel-bypass networking. Since we
cannot use the actual DPDK library from Python, all exercises here are
conceptual simulations that illustrate the core data structures and
design patterns DPDK uses internally.

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why does DPDK use huge pages (2MB or 1GB) for its packet buffers?
    A) Huge pages are faster to allocate from the kernel
    B) Huge pages eliminate TLB misses for DMA buffers -- a single TLB
       entry covers 2MB/1GB instead of 4KB, so the NIC DMA and CPU
       access never stall on page table walks
    C) Huge pages allow DPDK to bypass filesystem permissions
    D) Huge pages compress data more efficiently for network transfer

Q2: What does a Poll Mode Driver (PMD) do in DPDK?
    A) It sleeps until the NIC raises an interrupt, then processes packets
    B) It continuously polls the NIC receive queue in a tight loop,
       checking for new packets without any interrupts or kernel involvement
    C) It schedules polling across multiple applications using time slicing
    D) It polls the kernel for available network interfaces

Q3: Why are DPDK ring buffers lock-free?
    A) They use a global mutex that is rarely contended
    B) They rely on the kernel to synchronize access
    C) They use compare-and-swap (CAS) atomic operations with cache-line
       aligned head and tail pointers to avoid locks entirely
    D) They copy data to avoid shared state

Q4: What is the typical latency difference between kernel networking
    and DPDK for packet processing?
    A) Kernel: ~10ms, DPDK: ~1ms
    B) Kernel: ~1us, DPDK: ~100ns (roughly 10x improvement)
    C) They perform the same, DPDK just uses less CPU
    D) Kernel: ~100us, DPDK: ~50us

Q5: Why does DPDK dedicate full CPU cores to packet processing?
    A) Modern CPUs have too many cores to use otherwise
    B) The polling loop runs continuously at 100% CPU -- no context
       switching, no interrupt overhead, no scheduler jitter. Dedicating
       cores eliminates the biggest source of latency variance.
    C) DPDK cannot share cores due to memory protection
    D) Dedicated cores allow DPDK to overclock them

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Each TLB entry for a 4KB page covers only 4KB. With millions of
        packet buffers, a 4KB-page setup causes constant TLB misses.
        A 2MB huge page covers 512x more memory per TLB entry, and a 1GB
        huge page covers 262144x more. For DMA regions that the NIC
        writes into, TLB misses on the CPU side mean stalls when the
        application reads the packet. In HFT, a single TLB miss costs
        ~10-100ns depending on page table depth.

Q2 = B  PMDs bypass the kernel entirely. The NIC is unbound from the
        kernel driver (via vfio-pci or igb_uio) and DPDK maps the NIC
        registers and descriptor rings directly into userspace. The PMD
        then spins in a tight loop checking the rx descriptor ring for
        new packets. No interrupts, no syscalls, no kernel scheduling.

Q3 = C  DPDK rte_ring uses CAS (compare-and-swap) for multi-producer
        and multi-consumer scenarios. Head and tail pointers are on
        separate cache lines to avoid false sharing. For SPSC (single
        producer, single consumer), even CAS is unnecessary -- simple
        load/store with memory ordering suffices.

Q4 = B  Kernel networking involves syscalls (~100ns each), interrupt
        handling (~1-5us), sk_buff allocation, protocol stack traversal,
        and context switches. Total: ~1-5us per packet. DPDK eliminates
        all of this: packets go from NIC DMA directly to userspace
        memory, processed in ~100-200ns including parsing.

Q5 = B  DPDK's lcore (logical core) model pins each worker thread to a
        specific CPU core using CPU affinity. The polling thread never
        yields the CPU. This eliminates: context switch overhead (~1-5us),
        cache cold starts after preemption, interrupt jitter from other
        tasks. The tradeoff is 100% CPU usage even when idle, but for
        HFT the latency consistency is worth it.
"""

import os
import sys
import time
import struct
import threading
from collections import deque
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Memory-Mapped IPC Ring Buffer
# =============================================================================
def exercise_1():
    """TODO: Implement a ring buffer using mmap/shared memory for
    inter-process communication (IPC).

    MINI-QUIZ (answer mentally before implementing):

    Q1: Why is mmap used for IPC instead of pipes or sockets?
        Answer: mmap provides zero-copy shared memory -- both processes
        access the same physical pages directly, with no kernel copies.
        Pipes/sockets require the kernel to copy data from sender's
        buffer into kernel space and then into receiver's buffer (two
        copies). For high-throughput data like market data feeds, this
        2x copy overhead and syscall cost is unacceptable. mmap-based
        IPC achieves sub-microsecond latency.

    Q2: What is the role of memory barriers in shared-memory IPC?
        Answer: When two processes share memory via mmap, the CPU may
        reorder stores/loads. A producer must use a store-release barrier
        after writing data and before updating the write index, so the
        consumer (using load-acquire on the write index) sees the data.
        Without barriers, the consumer may see the updated index but
        stale data (torn read). On x86 (TSO), stores are ordered, but
        compiler barriers are still required.

    Q3: How does multiprocessing.shared_memory differ from mmap?
        Answer: shared_memory (Python 3.8+) is a higher-level wrapper
        that creates a named POSIX shared memory segment (shm_open +
        mmap internally). It handles cleanup and naming. Raw mmap gives
        more control (anonymous mmap for fork-based sharing, file-backed
        mmap for persistence). Both map the same physical pages into
        multiple process address spaces.

    Q4: What happens if a process crashes while holding the write index
        in an inconsistent state?
        Answer: The shared memory region persists (it's backed by the OS,
        not the process). The consumer may see a partially written entry.
        Production systems use checksums/sequence numbers per entry to
        detect corruption, and the ring buffer can be recovered by
        scanning for the last valid entry.

    Requirements:
    - Use multiprocessing.shared_memory to create a shared memory region.
    - Implement a ring buffer in the shared region with:
        - Header: write_idx (4 bytes), read_idx (4 bytes), capacity (4 bytes)
        - Data area: capacity * entry_size bytes
    - MmapRingBuffer class with:
        - put(data: bytes) -> bool: write entry, return False if full
        - get() -> bytes or None: read entry, return None if empty
        - Support fixed-size entries (e.g., 64 bytes each)
    - Test with multiprocessing: one Process writes 10,000 entries,
      another Process reads them. Verify all arrive in order.
    - Measure throughput (entries/sec) and compare with a
      multiprocessing.Queue baseline.
    """
    pass


# =============================================================================
# EXERCISE 2: DPDK Mempool with Per-Core Cache
# =============================================================================
def exercise_2():
    """TODO: Simulate a DPDK-style memory pool with per-core local caches.

    Requirements:
    - Pre-allocate a pool of N objects (e.g., 4096 packet buffers).
    - Global pool: a shared ring buffer holding all free objects.
    - Per-core cache: each "core" (simulated with thread ID) has a local
      cache of up to C objects (e.g., 256).
    - alloc(core_id): try local cache first, if empty refill from global
      pool (take a batch of C/2 objects to amortize ring access).
    - free(core_id, obj): return to local cache, if cache full flush
      C/2 objects back to global pool.
    - Track: allocations, frees, cache hits, cache misses, global ring
      accesses.
    - Demonstrate: single-core alloc/free is fast (cache hits), cross-core
      free causes more global pool traffic.
    """
    pass


# =============================================================================
# EXERCISE 3: DPDK mbuf-Style Packet Buffer
# =============================================================================
def exercise_3():
    """TODO: Simulate the DPDK rte_mbuf packet buffer structure with
    headroom and tailroom operations.

    Requirements:
    - MBuf class with a fixed-size backing buffer (e.g., 2048 bytes).
    - Headroom: reserved space at the start (default 128 bytes) for
      prepending headers (like encapsulation).
    - Tailroom: space after data_len for appending (like adding FCS).
    - data_off: offset where actual packet data starts.
    - data_len: length of packet data.
    - Operations:
        - prepend(n): move data_off backward by n bytes (add header)
        - append(n): increase data_len by n bytes (add trailer)
        - adj(n): advance data_off forward by n (strip header)
        - trim(n): reduce data_len by n (strip trailer)
        - write_data(offset, data): write bytes at data_off + offset
        - read_data(offset, length): read bytes from data_off + offset
    - Simulate building an Ethernet frame:
        1. Start with payload (e.g., 64 bytes of market data)
        2. Prepend UDP header (8 bytes)
        3. Prepend IP header (20 bytes)
        4. Prepend Ethernet header (14 bytes)
        5. Append FCS (4 bytes)
    - Print buffer layout at each step showing headroom/data/tailroom.
    """
    pass


# =============================================================================
# EXERCISE 4: Huge Page TLB Simulation
# =============================================================================
def exercise_4():
    """TODO: Simulate TLB behavior for regular pages (4KB) vs huge pages
    (2MB) when accessing a large packet buffer region.

    Requirements:
    - Simulate a TLB as a fixed-size cache of page mappings (e.g., 64 entries
      for a typical L1 dTLB, 1024 for L2 TLB).
    - PageTable: maps virtual page number to physical frame number.
    - TLB: caches recent page table entries, LRU eviction.
    - Simulate accessing N packet buffers (e.g., 2048 buffers of 2KB each
      = 4MB total region).
    - With 4KB pages: 4MB / 4KB = 1024 pages, far more than L1 TLB (64).
    - With 2MB huge pages: 4MB / 2MB = 2 pages, easily fits in TLB.
    - Count: TLB hits, TLB misses, page table walks.
    - Show the dramatic difference in miss rate.
    """
    pass


# =============================================================================
# EXERCISE 5: DPDK-Style Packet Processing Pipeline
# =============================================================================
def exercise_5():
    """TODO: Build a DPDK-style multi-stage packet processing pipeline.

    Requirements:
    - Pipeline stages: RX -> Parse -> Classify -> Process -> TX
    - RX stage: dequeue burst of packets from a simulated NIC ring.
    - Parse stage: extract headers (simulate by reading first N bytes
      of each packet to determine protocol/port).
    - Classify stage: categorize packets (e.g., market data, orders,
      heartbeats) based on parsed fields. Use a flow table (hash map).
    - Process stage: apply per-category logic (market data gets forwarded,
      orders get logged, heartbeats get ACKed).
    - TX stage: enqueue processed packets to a TX ring for sending.
    - Run the pipeline with 10,000 simulated packets.
    - Measure per-stage timing and total pipeline throughput.
    - Show RSS-style distribution: hash packets across 4 "cores" by
      flow (src_port) and show per-core packet counts for balance.
    """
    pass


# =====================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# =====================================================================

# ── C/C++ Reference Numbers ──────────────────────────────────────
# Python multiprocessing.shared_memory: ~1-10us per operation
# C mmap + atomic: ~50-200ns per operation
# ─────────────────────────────────────────────────────────────────

def solution_1():
    """Memory-mapped IPC ring buffer using shared memory."""

    import multiprocessing
    from multiprocessing import shared_memory, Process, Queue

    # Header layout in shared memory:
    #   [0:4]   write_idx  (uint32)
    #   [4:8]   read_idx   (uint32)
    #   [8:12]  capacity   (uint32)
    #   [12:16] reserved   (padding for alignment)
    #   [16:]   data area  (capacity * entry_size bytes)

    HEADER_SIZE = 16
    ENTRY_SIZE = 64  # fixed-size entries (e.g., market data message)

    class MmapRingBuffer:
        """Ring buffer backed by shared memory for IPC.

        Both producer and consumer processes map the same shared memory
        region. The producer writes entries and advances write_idx; the
        consumer reads entries and advances read_idx. No locks are needed
        because there is exactly one producer and one consumer (SPSC).

        In production C/C++ systems:
            - The shared memory region is created with shm_open + mmap
            - write_idx and read_idx are cache-line aligned (64B apart)
            - Stores to data use release semantics; loads use acquire
            - This is the standard pattern for IPC in HFT: the market
              data feed handler writes to shared memory, and the
              strategy process reads from it -- zero-copy, zero-syscall
        """

        def __init__(self, shm_name, capacity, create=False):
            self.capacity = capacity
            self.entry_size = ENTRY_SIZE
            total_size = HEADER_SIZE + capacity * ENTRY_SIZE

            if create:
                self.shm = shared_memory.SharedMemory(
                    name=shm_name, create=True, size=total_size
                )
                # Initialize header
                struct.pack_into('III', self.shm.buf, 0, 0, 0, capacity)
            else:
                self.shm = shared_memory.SharedMemory(
                    name=shm_name, create=False
                )

            self.buf = self.shm.buf

        def _read_write_idx(self):
            return struct.unpack_from('I', self.buf, 0)[0]

        def _read_read_idx(self):
            return struct.unpack_from('I', self.buf, 4)[0]

        def _write_write_idx(self, val):
            struct.pack_into('I', self.buf, 0, val)

        def _write_read_idx(self, val):
            struct.pack_into('I', self.buf, 4, val)

        def _slot_offset(self, idx):
            return HEADER_SIZE + (idx % self.capacity) * self.entry_size

        def put(self, data):
            """Write a fixed-size entry. Returns False if full."""
            w = self._read_write_idx()
            r = self._read_read_idx()

            # Full when next write slot equals read index
            if ((w + 1) % self.capacity) == r:
                return False

            # Pad or truncate data to entry_size
            entry = data[:self.entry_size].ljust(self.entry_size, b'\x00')
            offset = self._slot_offset(w)
            self.buf[offset:offset + self.entry_size] = entry

            # store-release: data visible before index advance
            self._write_write_idx((w + 1) % self.capacity)
            return True

        def get(self):
            """Read a fixed-size entry. Returns None if empty."""
            w = self._read_write_idx()
            r = self._read_read_idx()

            if r == w:
                return None  # empty

            offset = self._slot_offset(r)
            data = bytes(self.buf[offset:offset + self.entry_size])

            # store-release: slot consumed before index advance
            self._write_read_idx((r + 1) % self.capacity)
            return data

        def close(self):
            self.shm.close()

        def unlink(self):
            self.shm.unlink()

    # -- Test: producer and consumer in separate processes --
    CAPACITY = 1024
    NUM_ITEMS = 10000
    SHM_NAME = f"ipc_ring_{os.getpid()}"

    def producer_process(shm_name, capacity, num_items, done_queue):
        """Runs in a child process. Writes entries to shared ring buffer."""
        rb = MmapRingBuffer(shm_name, capacity, create=False)
        produced = 0
        for i in range(num_items):
            # Pack sequence number into the entry
            entry = struct.pack('!I', i) + b'\xDA' * (ENTRY_SIZE - 4)
            while not rb.put(entry):
                time.sleep(0.000001)  # backpressure
            produced += 1
        done_queue.put(produced)
        rb.close()

    def consumer_process(shm_name, capacity, num_items, result_queue):
        """Runs in a child process. Reads entries from shared ring buffer."""
        rb = MmapRingBuffer(shm_name, capacity, create=False)
        consumed = []
        while len(consumed) < num_items:
            data = rb.get()
            if data is not None:
                seq = struct.unpack('!I', data[:4])[0]
                consumed.append(seq)
            else:
                time.sleep(0.000001)  # wait for data
        result_queue.put(consumed)
        rb.close()

    # Create the shared ring buffer in the parent process
    rb_owner = MmapRingBuffer(SHM_NAME, CAPACITY, create=True)

    done_q = Queue()
    result_q = Queue()

    prod = Process(target=producer_process,
                   args=(SHM_NAME, CAPACITY, NUM_ITEMS, done_q))
    cons = Process(target=consumer_process,
                   args=(SHM_NAME, CAPACITY, NUM_ITEMS, result_q))

    start = time.perf_counter()
    prod.start()
    cons.start()
    prod.join(timeout=30)
    cons.join(timeout=30)
    elapsed = time.perf_counter() - start

    produced = done_q.get() if not done_q.empty() else 0
    consumed = result_q.get() if not result_q.empty() else []

    in_order = consumed == list(range(NUM_ITEMS))
    throughput = len(consumed) / elapsed if elapsed > 0 else 0

    # -- Baseline comparison with multiprocessing.Queue --
    def mp_queue_producer(q, n):
        for i in range(n):
            q.put(i)

    def mp_queue_consumer(q, n, result_q2):
        items = []
        for _ in range(n):
            items.append(q.get())
        result_q2.put(items)

    mp_q = Queue()
    result_q2 = Queue()

    baseline_start = time.perf_counter()
    bp = Process(target=mp_queue_producer, args=(mp_q, NUM_ITEMS))
    bc = Process(target=mp_queue_consumer, args=(mp_q, NUM_ITEMS, result_q2))
    bp.start()
    bc.start()
    bp.join(timeout=30)
    bc.join(timeout=30)
    baseline_elapsed = time.perf_counter() - baseline_start

    baseline_throughput = NUM_ITEMS / baseline_elapsed if baseline_elapsed > 0 else 0

    # Cleanup shared memory
    rb_owner.close()
    rb_owner.unlink()

    print(f"  Memory-Mapped IPC Ring Buffer")
    print(f"  Shared memory segment: {SHM_NAME}")
    print(f"  Capacity:          {CAPACITY} entries x {ENTRY_SIZE}B = "
          f"{CAPACITY * ENTRY_SIZE // 1024}KB")
    print(f"  Items produced:    {produced:,}")
    print(f"  Items consumed:    {len(consumed):,}")
    print(f"  In-order delivery: {in_order}")
    print(f"  Elapsed:           {elapsed * 1000:.2f} ms")
    print(f"  Throughput:        {throughput:,.0f} items/sec")
    print(f"\n  Baseline (multiprocessing.Queue):")
    print(f"    Elapsed:         {baseline_elapsed * 1000:.2f} ms")
    print(f"    Throughput:      {baseline_throughput:,.0f} items/sec")
    speedup = baseline_elapsed / elapsed if elapsed > 0 else 0
    print(f"    Speedup:         {speedup:.2f}x")
    print(f"\n  Why mmap IPC is faster:")
    print(f"    - Zero copy: both processes access the same physical pages")
    print(f"    - No syscalls on data path (once mapped)")
    print(f"    - No serialization/deserialization overhead")
    print(f"    - multiprocessing.Queue uses pipes + pickle (kernel copy + CPU)")
    print(f"    - In HFT: feed handler -> strategy communication via shared")
    print(f"      memory achieves <100ns latency in C/C++")


def solution_2():
    """DPDK-style mempool with per-core local caches."""

    class Mempool:
        """Simulates DPDK rte_mempool: a global pool backed by a ring buffer,
        with per-core caches to reduce contention on the shared ring."""

        def __init__(self, pool_size, cache_size):
            self.pool_size = pool_size
            self.cache_size = cache_size
            self.refill_count = cache_size // 2

            # Global pool (all objects start here)
            self.global_pool = deque(range(pool_size))
            self.global_lock = threading.Lock()

            # Per-core caches: core_id -> list of objects
            self.caches = {}

            # Stats
            self.stats = {
                "alloc_total": 0,
                "free_total": 0,
                "cache_hits": 0,
                "cache_misses": 0,
                "global_gets": 0,
                "global_puts": 0,
            }
            self.stats_lock = threading.Lock()

        def _get_cache(self, core_id):
            if core_id not in self.caches:
                self.caches[core_id] = []
            return self.caches[core_id]

        def alloc(self, core_id):
            cache = self._get_cache(core_id)

            with self.stats_lock:
                self.stats["alloc_total"] += 1

            if cache:
                with self.stats_lock:
                    self.stats["cache_hits"] += 1
                return cache.pop()

            # Cache miss -- refill from global pool
            with self.stats_lock:
                self.stats["cache_misses"] += 1

            with self.global_lock:
                self.stats["global_gets"] += 1
                batch_size = min(self.refill_count, len(self.global_pool))
                for _ in range(batch_size):
                    cache.append(self.global_pool.popleft())

            if cache:
                return cache.pop()
            return None  # pool exhausted

        def free(self, core_id, obj):
            cache = self._get_cache(core_id)

            with self.stats_lock:
                self.stats["free_total"] += 1

            cache.append(obj)

            # If cache is full, flush half back to global pool
            if len(cache) > self.cache_size:
                flush_count = self.refill_count
                with self.global_lock:
                    self.stats["global_puts"] += 1
                    for _ in range(flush_count):
                        self.global_pool.append(cache.pop(0))

    pool = Mempool(pool_size=4096, cache_size=256)

    # -- Scenario 1: Single-core alloc/free (should be mostly cache hits) --
    print("  --- Scenario 1: Single-core (mostly cache hits) ---")
    allocated = []
    for i in range(1000):
        obj = pool.alloc(core_id=0)
        if obj is not None:
            allocated.append(obj)

    for obj in allocated:
        pool.free(0, obj)
    allocated.clear()

    print(f"    Allocs:        {pool.stats['alloc_total']}")
    print(f"    Cache hits:    {pool.stats['cache_hits']}")
    print(f"    Cache misses:  {pool.stats['cache_misses']}")
    print(f"    Global gets:   {pool.stats['global_gets']}")
    print(f"    Global puts:   {pool.stats['global_puts']}")
    hit_rate = (pool.stats['cache_hits'] / pool.stats['alloc_total'] * 100
                if pool.stats['alloc_total'] else 0)
    print(f"    Hit rate:      {hit_rate:.1f}%")

    # -- Scenario 2: Cross-core alloc on core 0, free on core 1 --
    # Reset stats
    for k in pool.stats:
        pool.stats[k] = 0

    print("\n  --- Scenario 2: Cross-core (alloc core 0, free core 1) ---")
    for i in range(1000):
        obj = pool.alloc(core_id=0)
        if obj is not None:
            pool.free(1, obj)  # free on different core

    print(f"    Allocs:        {pool.stats['alloc_total']}")
    print(f"    Cache hits:    {pool.stats['cache_hits']}")
    print(f"    Cache misses:  {pool.stats['cache_misses']}")
    print(f"    Global gets:   {pool.stats['global_gets']}")
    print(f"    Global puts:   {pool.stats['global_puts']}")
    hit_rate = (pool.stats['cache_hits'] / pool.stats['alloc_total'] * 100
                if pool.stats['alloc_total'] else 0)
    print(f"    Hit rate:      {hit_rate:.1f}%")
    print(f"    Cross-core frees cause objects to accumulate in core 1's")
    print(f"    cache and flush to global pool, while core 0 keeps refilling")
    print(f"    from global pool -- more global ring traffic.")


def solution_3():
    """DPDK mbuf-style packet buffer with headroom/tailroom."""

    class MBuf:
        """Simulates DPDK rte_mbuf structure.

        Layout: [headroom | data | tailroom]
        data_off points to start of data within the buffer.
        data_len is the length of valid data.
        """

        def __init__(self, buf_size=2048, headroom=128):
            self.buf = bytearray(buf_size)
            self.buf_size = buf_size
            self.data_off = headroom
            self.data_len = 0

        @property
        def headroom_size(self):
            return self.data_off

        @property
        def tailroom_size(self):
            return self.buf_size - self.data_off - self.data_len

        def prepend(self, n):
            """Move data_off backward to add a header."""
            if n > self.data_off:
                raise ValueError(f"Not enough headroom: need {n}, have {self.data_off}")
            self.data_off -= n
            self.data_len += n
            return self.data_off

        def append(self, n):
            """Increase data_len to add a trailer."""
            if n > self.tailroom_size:
                raise ValueError(f"Not enough tailroom: need {n}, have {self.tailroom_size}")
            self.data_len += n
            return self.data_off + self.data_len - n

        def adj(self, n):
            """Advance data_off forward (strip a header)."""
            if n > self.data_len:
                raise ValueError(f"Cannot adj by {n}, data_len is {self.data_len}")
            self.data_off += n
            self.data_len -= n

        def trim(self, n):
            """Reduce data_len (strip a trailer)."""
            if n > self.data_len:
                raise ValueError(f"Cannot trim by {n}, data_len is {self.data_len}")
            self.data_len -= n

        def write_data(self, offset, data):
            """Write bytes at data_off + offset."""
            start = self.data_off + offset
            end = start + len(data)
            if end > self.data_off + self.data_len:
                raise ValueError("Write would exceed data region")
            self.buf[start:end] = data

        def read_data(self, offset, length):
            """Read bytes from data_off + offset."""
            start = self.data_off + offset
            return bytes(self.buf[start:start + length])

        def layout_str(self):
            return (f"    [headroom={self.headroom_size:4d}B | "
                    f"data={self.data_len:4d}B @ off={self.data_off:4d} | "
                    f"tailroom={self.tailroom_size:4d}B]  "
                    f"total={self.buf_size}")

    # -- Build an Ethernet frame step by step --
    mbuf = MBuf(buf_size=2048, headroom=128)

    # Step 1: Write 64 bytes of payload (market data)
    payload = bytes([0xDA] * 64)  # simulated market data
    mbuf.data_len = len(payload)
    mbuf.write_data(0, payload)
    print("  Step 1: Payload (64B market data)")
    print(mbuf.layout_str())

    # Step 2: Prepend UDP header (8 bytes)
    udp_header = struct.pack('!HHHH', 12345, 4739, 64 + 8, 0)  # src, dst, len, checksum
    offset = mbuf.prepend(8)
    mbuf.write_data(0, udp_header)
    print("  Step 2: + UDP header (8B)")
    print(mbuf.layout_str())

    # Step 3: Prepend IP header (20 bytes)
    ip_header = struct.pack('!BBHHHBBHII',
                            0x45, 0x00,           # version/IHL, DSCP
                            20 + 8 + 64,          # total length
                            0, 0,                 # ID, flags/offset
                            64, 17,               # TTL, protocol (UDP)
                            0,                    # checksum
                            0x0A000001,           # src IP 10.0.0.1
                            0x0A000002)           # dst IP 10.0.0.2
    offset = mbuf.prepend(20)
    mbuf.write_data(0, ip_header)
    print("  Step 3: + IP header (20B)")
    print(mbuf.layout_str())

    # Step 4: Prepend Ethernet header (14 bytes)
    eth_header = struct.pack('!6s6sH',
                             b'\xff\xff\xff\xff\xff\xff',  # dst MAC
                             b'\x00\x11\x22\x33\x44\x55',  # src MAC
                             0x0800)                        # EtherType (IPv4)
    offset = mbuf.prepend(14)
    mbuf.write_data(0, eth_header)
    print("  Step 4: + Ethernet header (14B)")
    print(mbuf.layout_str())

    # Step 5: Append FCS (4 bytes)
    fcs = struct.pack('!I', 0xDEADBEEF)  # fake FCS
    offset = mbuf.append(4)
    mbuf.write_data(mbuf.data_len - 4, fcs)
    print("  Step 5: + FCS trailer (4B)")
    print(mbuf.layout_str())

    total = 14 + 20 + 8 + 64 + 4
    print(f"\n  Final frame: {total} bytes "
          f"(ETH=14 + IP=20 + UDP=8 + payload=64 + FCS=4)")
    print(f"  Headroom remaining: {mbuf.headroom_size}B "
          f"(enough for VLAN tag, tunneling headers, etc.)")

    # Now strip headers (simulate receiving side)
    print("\n  --- Stripping headers (RX path) ---")
    mbuf.adj(14)   # strip Ethernet
    print("  Strip Ethernet (14B):")
    print(mbuf.layout_str())
    mbuf.adj(20)   # strip IP
    print("  Strip IP (20B):")
    print(mbuf.layout_str())
    mbuf.adj(8)    # strip UDP
    print("  Strip UDP (8B):")
    print(mbuf.layout_str())
    mbuf.trim(4)   # strip FCS
    print("  Strip FCS (4B):")
    print(mbuf.layout_str())

    recovered = mbuf.read_data(0, mbuf.data_len)
    assert recovered == payload, "Payload mismatch after header strip!"
    print(f"\n  Payload intact after stripping: {recovered == payload}")


def solution_4():
    """Simulate TLB behavior for regular vs huge pages."""

    class TLB:
        """Simulates a TLB (Translation Lookaside Buffer) with LRU eviction."""

        def __init__(self, num_entries):
            self.num_entries = num_entries
            self.entries = {}       # vpn -> (ppn, access_order)
            self.access_counter = 0
            self.hits = 0
            self.misses = 0

        def lookup(self, vpn):
            self.access_counter += 1
            if vpn in self.entries:
                self.entries[vpn] = (self.entries[vpn][0], self.access_counter)
                self.hits += 1
                return self.entries[vpn][0]
            else:
                self.misses += 1
                return None

        def insert(self, vpn, ppn):
            if len(self.entries) >= self.num_entries:
                # Evict LRU
                lru_vpn = min(self.entries, key=lambda k: self.entries[k][1])
                del self.entries[lru_vpn]
            self.entries[vpn] = (ppn, self.access_counter)

        def reset(self):
            self.entries.clear()
            self.access_counter = 0
            self.hits = 0
            self.misses = 0

    class PageTable:
        """Simple page table: maps virtual page number to physical frame."""

        def __init__(self):
            self.mappings = {}
            self.next_frame = 0

        def map_page(self, vpn):
            if vpn not in self.mappings:
                self.mappings[vpn] = self.next_frame
                self.next_frame += 1
            return self.mappings[vpn]

        def translate(self, vpn):
            return self.mappings.get(vpn)

    # --- Parameters ---
    num_buffers = 2048
    buf_size = 2048  # 2KB each
    total_memory = num_buffers * buf_size  # 4MB
    l1_tlb_size = 64
    l2_tlb_size = 1024

    page_configs = [
        ("4KB regular pages", 4096),
        ("2MB huge pages", 2 * 1024 * 1024),
        ("1GB huge pages", 1024 * 1024 * 1024),
    ]

    print(f"  Simulating access to {num_buffers} packet buffers "
          f"({buf_size}B each = {total_memory / 1024 / 1024:.0f}MB total)")
    print(f"  L1 dTLB: {l1_tlb_size} entries, L2 TLB: {l2_tlb_size} entries")
    print()

    for page_label, page_size in page_configs:
        num_pages = (total_memory + page_size - 1) // page_size

        l1_tlb = TLB(l1_tlb_size)
        l2_tlb = TLB(l2_tlb_size)
        pt = PageTable()

        # Pre-populate page table
        for vpn in range(num_pages):
            pt.map_page(vpn)

        # Simulate accessing each buffer sequentially (like processing
        # a burst of packets from the mempool)
        page_walks = 0
        for i in range(num_buffers):
            addr = i * buf_size
            vpn = addr // page_size

            # Try L1 TLB
            ppn = l1_tlb.lookup(vpn)
            if ppn is None:
                # L1 miss -> try L2 TLB
                ppn = l2_tlb.lookup(vpn)
                if ppn is None:
                    # L2 miss -> page table walk
                    ppn = pt.translate(vpn)
                    page_walks += 1
                    l2_tlb.insert(vpn, ppn)
                l1_tlb.insert(vpn, ppn)

        total_accesses = num_buffers
        l1_hit_rate = l1_tlb.hits / total_accesses * 100
        l2_hit_rate = l2_tlb.hits / total_accesses * 100

        print(f"  {page_label}:")
        print(f"    Pages needed:     {num_pages}")
        print(f"    L1 TLB hits:      {l1_tlb.hits:>5d} / {total_accesses} "
              f"({l1_hit_rate:.1f}%)")
        print(f"    L2 TLB hits:      {l2_tlb.hits:>5d} / {total_accesses} "
              f"({l2_hit_rate:.1f}%)")
        print(f"    Page walks:       {page_walks:>5d} "
              f"(~{page_walks * 50}ns penalty at ~50ns/walk)")
        print()

    print("  Key takeaway: 4KB pages cause hundreds of TLB misses for a 4MB")
    print("  buffer region. 2MB huge pages need only 2 TLB entries, fitting")
    print("  easily in L1 dTLB. This is why DPDK mandates huge pages --")
    print("  every TLB miss costs ~10-100ns, devastating for HFT latency.")


def solution_5():
    """DPDK-style packet processing pipeline with RSS simulation."""

    class Packet:
        """Simulated network packet."""
        __slots__ = ['src_ip', 'dst_ip', 'src_port', 'dst_port',
                     'protocol', 'payload', 'category', 'result']

        def __init__(self, src_ip, dst_ip, src_port, dst_port,
                     protocol, payload):
            self.src_ip = src_ip
            self.dst_ip = dst_ip
            self.src_port = src_port
            self.dst_port = dst_port
            self.protocol = protocol
            self.payload = payload
            self.category = None
            self.result = None

    class PipelineStage:
        """Base class for a pipeline stage."""

        def __init__(self, name):
            self.name = name
            self.processed = 0
            self.total_time_ns = 0

        def process_burst(self, packets):
            start = time.perf_counter_ns()
            result = self._process(packets)
            self.total_time_ns += time.perf_counter_ns() - start
            self.processed += len(result) if result else 0
            return result

        def _process(self, packets):
            raise NotImplementedError

    class RXStage(PipelineStage):
        """Receive stage: dequeue packets from NIC ring."""

        def __init__(self, nic_ring):
            super().__init__("RX")
            self.nic_ring = nic_ring

        def _process(self, _):
            # Dequeue a burst from the NIC ring
            burst = []
            while self.nic_ring and len(burst) < 32:
                burst.append(self.nic_ring.popleft())
            return burst

    class ParseStage(PipelineStage):
        """Parse stage: extract header fields."""

        def __init__(self):
            super().__init__("Parse")

        def _process(self, packets):
            # Headers are already structured in our simulation
            # In real DPDK, this would parse raw bytes
            return packets

    class ClassifyStage(PipelineStage):
        """Classify packets by type using a flow table."""

        def __init__(self):
            super().__init__("Classify")
            # Flow table: port -> category
            self.flow_table = {
                4739: "market_data",    # common market data port
                9000: "order",          # order entry
                9001: "order",
                8080: "heartbeat",
            }

        def _process(self, packets):
            for pkt in packets:
                pkt.category = self.flow_table.get(
                    pkt.dst_port, "unknown")
            return packets

    class ProcessStage(PipelineStage):
        """Apply per-category logic."""

        def __init__(self):
            super().__init__("Process")
            self.category_counts = {}

        def _process(self, packets):
            for pkt in packets:
                cat = pkt.category
                self.category_counts[cat] = self.category_counts.get(cat, 0) + 1

                if cat == "market_data":
                    pkt.result = "forward"
                elif cat == "order":
                    pkt.result = "log_and_forward"
                elif cat == "heartbeat":
                    pkt.result = "ack"
                else:
                    pkt.result = "drop"
            return packets

    class TXStage(PipelineStage):
        """Transmit stage: enqueue to TX ring."""

        def __init__(self):
            super().__init__("TX")
            self.tx_ring = deque()

        def _process(self, packets):
            for pkt in packets:
                if pkt.result != "drop":
                    self.tx_ring.append(pkt)
            return packets

    # --- Generate 10,000 simulated packets ---
    import random
    random.seed(42)

    num_packets = 10000
    dst_ports = [4739, 4739, 4739, 9000, 9001, 8080, 8080, 7777]
    # Weighted toward market data (realistic)

    nic_ring = deque()
    for i in range(num_packets):
        pkt = Packet(
            src_ip=f"10.0.{(i >> 8) & 0xFF}.{i & 0xFF}",
            dst_ip="10.0.0.1",
            src_port=10000 + (i % 256),  # 256 unique source ports
            dst_port=random.choice(dst_ports),
            protocol="UDP",
            payload=f"data_{i}",
        )
        nic_ring.append(pkt)

    # --- Build pipeline ---
    rx = RXStage(nic_ring)
    parse = ParseStage()
    classify = ClassifyStage()
    process = ProcessStage()
    tx = TXStage()

    stages = [rx, parse, classify, process, tx]

    # --- Run pipeline ---
    start = time.perf_counter()
    total_processed = 0

    while nic_ring:
        burst = rx.process_burst(None)
        if not burst:
            break
        burst = parse.process_burst(burst)
        burst = classify.process_burst(burst)
        burst = process.process_burst(burst)
        burst = tx.process_burst(burst)
        total_processed += len(burst)

    elapsed = time.perf_counter() - start

    print(f"  Pipeline processed {total_processed:,} packets "
          f"in {elapsed * 1000:.2f} ms")
    print(f"  Throughput: {total_processed / elapsed:,.0f} packets/sec")
    print()

    # Per-stage stats
    print(f"  {'Stage':<12s} | {'Packets':>8s} | {'Time (us)':>10s} | {'ns/pkt':>8s}")
    print(f"  {'-' * 46}")
    for stage in stages:
        ns_per_pkt = stage.total_time_ns / stage.processed if stage.processed else 0
        print(f"  {stage.name:<12s} | {stage.processed:>8,d} | "
              f"{stage.total_time_ns / 1000:>10.1f} | {ns_per_pkt:>8.1f}")

    # Category breakdown
    print(f"\n  Category breakdown:")
    for cat, count in sorted(process.category_counts.items()):
        pct = count / total_processed * 100
        print(f"    {cat:<16s}: {count:>6,d} ({pct:.1f}%)")

    # --- RSS simulation: distribute packets across 4 cores ---
    print(f"\n  RSS (Receive Side Scaling) across 4 cores:")
    core_counts = [0, 0, 0, 0]
    num_cores = 4

    # RSS uses a hash of the flow tuple to pick a core.
    # Simplified: hash(src_port) % num_cores
    for i in range(num_packets):
        src_port = 10000 + (i % 256)
        core = hash(src_port) % num_cores
        core_counts[core] += 1

    for c in range(num_cores):
        bar = "#" * (core_counts[c] * 40 // max(core_counts))
        print(f"    Core {c}: {core_counts[c]:>5,d} packets  {bar}")

    total_check = sum(core_counts)
    imbalance = (max(core_counts) - min(core_counts)) / (total_check / num_cores) * 100
    print(f"    Imbalance: {imbalance:.1f}% "
          f"(ideal = 0%, acceptable < 20%)")


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 56: DPDK CONCEPTS")
    print("=" * 60)

    print("\n--- Solution 1: Memory-Mapped IPC Ring Buffer ---")
    solution_1()

    print("\n--- Solution 2: Mempool with Per-Core Cache ---")
    solution_2()

    print("\n--- Solution 3: mbuf Packet Buffer Operations ---")
    solution_3()

    print("\n--- Solution 4: Huge Page TLB Simulation ---")
    solution_4()

    print("\n--- Solution 5: Packet Processing Pipeline ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
