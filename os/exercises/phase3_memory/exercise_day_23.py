"""
Exercise Day 23: Memory-Mapped Files (mmap)

Topics: mmap vs read(), MAP_SHARED vs MAP_PRIVATE, copy-on-write semantics,
msync, zero-copy IPC, and practical uses of mmap in HFT systems (shared memory
ring buffers, market data distribution, configuration hot-reload).
"""

import mmap
import os
import sys
import time
import struct
import tempfile
import platform
import multiprocessing
import hashlib
import signal
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS (answers at bottom)
# ============================================================

# Q1: What is the key difference between MAP_SHARED and MAP_PRIVATE for writes?
# a) MAP_SHARED is faster; MAP_PRIVATE is slower
# b) MAP_SHARED writes are visible to other processes mapping the same file
#    and are written back to the file; MAP_PRIVATE writes are process-local
#    via copy-on-write and never affect the underlying file
# c) MAP_SHARED works only with anonymous mappings; MAP_PRIVATE works with files
# d) There is no difference; they behave identically for writes

# Q2: When should you prefer mmap over read()/write() for file access?
# a) Always -- mmap is universally faster
# b) For large files accessed randomly or repeatedly, where mmap avoids extra
#    copies (kernel buffer -> user buffer) and leverages the page cache directly
# c) Only for files smaller than 4KB
# d) Only on Linux; read() is faster on all other platforms

# Q3: What does msync() do?
# a) It synchronizes the in-memory mapping with the underlying file on disk,
#    flushing modified pages. MS_SYNC blocks until complete; MS_ASYNC
#    schedules the flush and returns immediately
# b) It locks the memory mapping to prevent concurrent access
# c) It merges two memory mappings into one
# d) It synchronizes clocks between processes using shared memory

# Q4: What happens when you write to a MAP_PRIVATE file-backed mapping?
# a) The write goes directly to the file
# b) The kernel creates a private copy of the affected page(s) on first write
#    (copy-on-write). The original file is not modified. Other processes
#    mapping the same file do not see the changes
# c) The process receives a SIGSEGV
# d) The write is buffered and applied to the file on munmap

# Q5: How does mmap enable zero-copy IPC between processes?
# a) It uses network sockets internally
# b) Multiple processes map the same file or anonymous shared region into their
#    address spaces. The kernel maps the same physical pages into each process,
#    so data written by one process is immediately visible to others without
#    any copy between kernel and user space
# c) It compresses data before sharing
# d) It uses pipes under the hood


# ============================================================
# CODING EXERCISES
# ============================================================

# Exercise 1: mmap vs read() File Reader Comparison
# ---------------------------------------------------
# Create a temp file with random data. Read it entirely using:
#   a) Standard read() in chunks
#   b) mmap (access bytes directly from the mapping)
# Compare wall-clock time and verify both produce the same content hash.

def exercise_1():
    """Compare file reading with read() vs mmap."""
    pass


# Exercise 2: Shared Memory IPC with mmap
# -----------------------------------------
# Use multiprocessing to demonstrate IPC via a shared mmap region:
#   - Parent creates a temp file and mmaps it with MAP_SHARED.
#   - Parent writes a message into the shared region.
#   - Child process mmaps the same file and reads the message.
#   - Child writes a reply. Parent reads the reply.
# Use a simple protocol: first 4 bytes = message length, then message bytes.

def exercise_2():
    """Two processes communicate via a shared mmap'd file."""
    pass


# Exercise 3: Memory-Mapped Key-Value Store
# -------------------------------------------
# Implement a simple KV store backed by a memory-mapped file.
# Fixed-size records: 32-byte key + 256-byte value + 1-byte status flag.
# Operations: put(key, value), get(key) -> value, delete(key), list_keys().
# The store survives process restarts (data persists in the file).

def exercise_3():
    """Implement a file-backed mmap key-value store."""
    pass


# Exercise 4: MAP_PRIVATE Copy-on-Write Demonstration
# -----------------------------------------------------
# Create a file with known content. Map it with MAP_PRIVATE.
# Modify the mapping in-memory, then verify:
#   a) The in-memory mapping shows the modified data
#   b) The original file on disk is unchanged
# This demonstrates COW: the kernel copies the page on first write.

def exercise_4():
    """Demonstrate MAP_PRIVATE copy-on-write behavior."""
    pass


# Exercise 5: File Change Monitor Using mmap
# --------------------------------------------
# Map a file into memory and periodically check for external modifications.
# Since MAP_SHARED reflects file changes (from other processes), we can
# detect changes by hashing the mapped region periodically.
# Demonstrate: parent monitors, child modifies the file externally.

def exercise_5():
    """Monitor a file for changes using mmap."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Quiz Answers:
# Q1: b) MAP_SHARED writes propagate to the file and are visible to all
#     processes sharing the mapping. MAP_PRIVATE creates copy-on-write
#     copies: writes are local to the process and never touch the file.
#
# Q2: b) mmap shines for large files with random or repeated access. The
#     process accesses the page cache directly (zero-copy from kernel
#     perspective). read() must copy from the page cache into a user-space
#     buffer. For small sequential reads, read() with buffering can be
#     comparable. For HFT, mmap is used for shared memory and config files
#     that are read repeatedly.
#
# Q3: a) msync flushes dirty pages in the mapping to the backing file.
#     MS_SYNC guarantees data is on disk when it returns. MS_ASYNC
#     initiates the writeback but returns immediately. Without msync,
#     dirty pages are written back lazily by the kernel.
#
# Q4: b) Copy-on-write. The kernel marks MAP_PRIVATE pages as read-only
#     initially. On the first write, a page fault occurs, the kernel
#     copies the page to a new physical page owned by the process, and
#     the write proceeds on the copy. The file and other mappings are
#     unaffected.
#
# Q5: b) The kernel maps the same physical pages into each process's
#     virtual address space. A write by process A modifies the physical
#     page directly, and process B sees it immediately (modulo cache
#     coherence). No data is copied between processes or between kernel
#     and user space -- hence "zero-copy."


# --- Exercise 1 Solution ---

def solution_1():
    """Compare file reading performance: read() vs mmap."""
    file_size = 10 * 1024 * 1024  # 10 MB
    chunk_size = 64 * 1024  # 64 KB read chunks

    # Create temp file with random-ish data
    tmp = tempfile.NamedTemporaryFile(delete=False, prefix="mmap_bench_")
    tmp_path = tmp.name
    try:
        # Write data
        data = os.urandom(file_size)
        tmp.write(data)
        tmp.flush()
        tmp.close()

        # --- Method 1: read() in chunks ---
        start = time.perf_counter_ns()
        h1 = hashlib.md5()
        with open(tmp_path, "rb") as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                h1.update(chunk)
        read_ns = time.perf_counter_ns() - start
        hash_read = h1.hexdigest()

        # --- Method 2: mmap ---
        start = time.perf_counter_ns()
        h2 = hashlib.md5()
        with open(tmp_path, "rb") as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                h2.update(mm[:])
        mmap_ns = time.perf_counter_ns() - start
        hash_mmap = h2.hexdigest()

        print(f"  File size: {file_size // (1024*1024)} MB")
        print(f"  read() time:  {read_ns / 1e6:.2f} ms  (hash: {hash_read[:12]}...)")
        print(f"  mmap() time:  {mmap_ns / 1e6:.2f} ms  (hash: {hash_mmap[:12]}...)")
        print(f"  Hashes match: {hash_read == hash_mmap}")

        if mmap_ns < read_ns:
            speedup = read_ns / mmap_ns
            print(f"  mmap was {speedup:.1f}x faster")
        else:
            speedup = mmap_ns / read_ns
            print(f"  read() was {speedup:.1f}x faster (small file, buffering wins)")

    finally:
        os.unlink(tmp_path)


# --- Exercise 2 Solution ---

def _ipc_child(filepath, barrier):
    """Child process: read parent's message, write a reply."""
    barrier.wait()  # wait for parent to write
    with open(filepath, "r+b") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_WRITE) as mm:
            # Read parent's message (offset 0: 4-byte length + message)
            msg_len = struct.unpack("I", mm[0:4])[0]
            parent_msg = mm[4:4 + msg_len].decode("utf-8")

            # Write reply at offset 512
            reply = f"Child received: '{parent_msg}'. Reply: Hello parent! PID={os.getpid()}"
            reply_bytes = reply.encode("utf-8")
            struct.pack_into("I", mm, 512, len(reply_bytes))
            mm[516:516 + len(reply_bytes)] = reply_bytes
            mm.flush()


def solution_2():
    """Demonstrate shared memory IPC via mmap."""
    region_size = 4096  # 1 page

    tmp = tempfile.NamedTemporaryFile(delete=False, prefix="mmap_ipc_")
    tmp_path = tmp.name
    tmp.write(b'\x00' * region_size)
    tmp.flush()
    tmp.close()

    try:
        barrier = multiprocessing.Barrier(2)

        child = multiprocessing.Process(target=_ipc_child, args=(tmp_path, barrier))
        child.start()

        # Parent: write message
        with open(tmp_path, "r+b") as f:
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_WRITE) as mm:
                msg = f"Hello from parent! PID={os.getpid()}"
                msg_bytes = msg.encode("utf-8")
                struct.pack_into("I", mm, 0, len(msg_bytes))
                mm[4:4 + len(msg_bytes)] = msg_bytes
                mm.flush()

                barrier.wait()  # signal child that message is ready

                child.join(timeout=5)

                # Read child's reply from offset 512
                reply_len = struct.unpack("I", mm[512:516])[0]
                if reply_len > 0:
                    reply = mm[516:516 + reply_len].decode("utf-8")
                    print(f"  Parent sent: '{msg}'")
                    print(f"  Child replied: '{reply}'")
                else:
                    print("  No reply received from child")

    finally:
        os.unlink(tmp_path)


# --- Exercise 3 Solution ---

class MmapKeyValueStore:
    """
    Simple key-value store backed by a memory-mapped file.
    Record layout: [status: 1 byte] [key: 32 bytes] [value: 256 bytes]
    Status: 0 = empty, 1 = occupied, 2 = deleted (tombstone)
    """
    RECORD_SIZE = 1 + 32 + 256  # 289 bytes per record
    STATUS_EMPTY = 0
    STATUS_OCCUPIED = 1
    STATUS_DELETED = 2
    KEY_SIZE = 32
    VALUE_SIZE = 256

    def __init__(self, filepath, max_records=64):
        self.filepath = filepath
        self.max_records = max_records
        self.file_size = self.RECORD_SIZE * max_records

        # Create or open the file
        if not os.path.exists(filepath):
            with open(filepath, "wb") as f:
                f.write(b'\x00' * self.file_size)

        self.f = open(filepath, "r+b")
        self.mm = mmap.mmap(self.f.fileno(), self.file_size, access=mmap.ACCESS_WRITE)

    def _record_offset(self, index):
        return index * self.RECORD_SIZE

    def _read_record(self, index):
        off = self._record_offset(index)
        status = self.mm[off]
        key = self.mm[off + 1:off + 1 + self.KEY_SIZE].rstrip(b'\x00').decode("utf-8")
        value = self.mm[off + 1 + self.KEY_SIZE:off + self.RECORD_SIZE].rstrip(b'\x00').decode("utf-8")
        return status, key, value

    def _write_record(self, index, status, key, value):
        off = self._record_offset(index)
        self.mm[off] = status
        key_bytes = key.encode("utf-8")[:self.KEY_SIZE].ljust(self.KEY_SIZE, b'\x00')
        val_bytes = value.encode("utf-8")[:self.VALUE_SIZE].ljust(self.VALUE_SIZE, b'\x00')
        self.mm[off + 1:off + 1 + self.KEY_SIZE] = key_bytes
        self.mm[off + 1 + self.KEY_SIZE:off + self.RECORD_SIZE] = val_bytes

    def _find_key(self, key):
        """Find the index of a key. Returns index or -1."""
        for i in range(self.max_records):
            status, k, _ = self._read_record(i)
            if status == self.STATUS_OCCUPIED and k == key:
                return i
        return -1

    def _find_empty_slot(self):
        """Find first empty or deleted slot."""
        for i in range(self.max_records):
            status = self.mm[self._record_offset(i)]
            if status in (self.STATUS_EMPTY, self.STATUS_DELETED):
                return i
        return -1

    def put(self, key, value):
        """Insert or update a key-value pair."""
        idx = self._find_key(key)
        if idx >= 0:
            self._write_record(idx, self.STATUS_OCCUPIED, key, value)
            return
        idx = self._find_empty_slot()
        if idx < 0:
            raise RuntimeError("KV store is full")
        self._write_record(idx, self.STATUS_OCCUPIED, key, value)

    def get(self, key):
        """Get value by key. Returns None if not found."""
        idx = self._find_key(key)
        if idx < 0:
            return None
        _, _, value = self._read_record(idx)
        return value

    def delete(self, key):
        """Delete a key. Returns True if found and deleted."""
        idx = self._find_key(key)
        if idx < 0:
            return False
        off = self._record_offset(idx)
        self.mm[off] = self.STATUS_DELETED
        return True

    def list_keys(self):
        """Return all active keys."""
        keys = []
        for i in range(self.max_records):
            status, key, _ = self._read_record(i)
            if status == self.STATUS_OCCUPIED:
                keys.append(key)
        return keys

    def close(self):
        self.mm.flush()
        self.mm.close()
        self.f.close()


def solution_3():
    """Demonstrate MmapKeyValueStore."""
    tmp_path = tempfile.mktemp(prefix="mmap_kv_", suffix=".db")
    try:
        kv = MmapKeyValueStore(tmp_path, max_records=16)

        # Insert some entries
        kv.put("AAPL", "price=189.50,qty=1000")
        kv.put("GOOG", "price=141.20,qty=500")
        kv.put("MSFT", "price=378.90,qty=750")
        kv.put("TSLA", "price=248.10,qty=200")
        print(f"  Inserted 4 entries")
        print(f"  Keys: {kv.list_keys()}")

        # Read
        val = kv.get("AAPL")
        print(f"  get('AAPL') = '{val}'")

        # Update
        kv.put("AAPL", "price=190.00,qty=1200")
        val = kv.get("AAPL")
        print(f"  After update, get('AAPL') = '{val}'")

        # Delete
        kv.delete("TSLA")
        print(f"  After deleting TSLA, keys: {kv.list_keys()}")

        # Demonstrate persistence: close and reopen
        kv.close()
        kv2 = MmapKeyValueStore(tmp_path, max_records=16)
        print(f"  After reopen, keys: {kv2.list_keys()}")
        print(f"  get('GOOG') = '{kv2.get('GOOG')}'")
        kv2.close()

    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


# --- Exercise 4 Solution ---

def solution_4():
    """Demonstrate MAP_PRIVATE copy-on-write behavior."""
    # Create a file with known content
    original_content = b"ORIGINAL DATA -- THIS SHOULD NOT CHANGE ON DISK" + b'\x00' * 4048
    file_size = len(original_content)

    tmp = tempfile.NamedTemporaryFile(delete=False, prefix="mmap_cow_")
    tmp_path = tmp.name
    tmp.write(original_content)
    tmp.flush()
    tmp.close()

    try:
        # Map with MAP_PRIVATE (ACCESS_COPY in Python's mmap)
        with open(tmp_path, "r+b") as f:
            with mmap.mmap(f.fileno(), file_size, access=mmap.ACCESS_COPY) as mm:
                # Verify initial content
                initial = mm[:48]
                print(f"  Initial mapping: {initial.decode('utf-8', errors='replace')}")

                # Write to the private mapping (triggers COW)
                modified = b"MODIFIED DATA -- PRIVATE COPY-ON-WRITE"
                mm[0:len(modified)] = modified
                print(f"  After write (in-memory): {mm[:38].decode('utf-8')}")

                # Read the file directly to verify it is unchanged
                with open(tmp_path, "rb") as f2:
                    disk_content = f2.read(48)
                print(f"  File on disk (unchanged): {disk_content.decode('utf-8', errors='replace')}")

                # Verify
                mapping_changed = mm[:38] == modified
                disk_unchanged = disk_content[:48] == original_content[:48]
                print(f"  Mapping shows modified data: {mapping_changed}")
                print(f"  Disk file is unchanged:      {disk_unchanged}")
                print()
                print("  This demonstrates copy-on-write: the kernel copied the page")
                print("  on first write, so modifications are process-local and the")
                print("  original file is never modified.")

    finally:
        os.unlink(tmp_path)


# --- Exercise 5 Solution ---

def _file_modifier(filepath, barrier, num_modifications):
    """Child process that modifies a file periodically."""
    barrier.wait()  # synchronize start
    for i in range(num_modifications):
        time.sleep(0.1)
        with open(filepath, "r+b") as f:
            data = f"modification-{i:04d}".encode("utf-8").ljust(64, b'\x00')
            f.seek(0)
            f.write(data)
            f.flush()


def solution_5():
    """Monitor file changes using mmap with MAP_SHARED."""
    file_size = 4096
    num_modifications = 5

    tmp = tempfile.NamedTemporaryFile(delete=False, prefix="mmap_monitor_")
    tmp_path = tmp.name
    initial_data = b"initial-content".ljust(64, b'\x00') + b'\x00' * (file_size - 64)
    tmp.write(initial_data)
    tmp.flush()
    tmp.close()

    try:
        barrier = multiprocessing.Barrier(2)

        modifier = multiprocessing.Process(
            target=_file_modifier,
            args=(tmp_path, barrier, num_modifications),
        )
        modifier.start()

        # Parent: monitor via mmap
        with open(tmp_path, "r+b") as f:
            with mmap.mmap(f.fileno(), file_size, access=mmap.ACCESS_READ) as mm:
                last_hash = hashlib.md5(mm[:64]).hexdigest()
                last_content = mm[:64].rstrip(b'\x00').decode("utf-8", errors="replace")
                print(f"  Initial content: '{last_content}'")
                print(f"  Initial hash:    {last_hash[:16]}...")

                barrier.wait()  # let modifier start

                changes_detected = 0
                checks = 0
                max_checks = 100

                while changes_detected < num_modifications and checks < max_checks:
                    time.sleep(0.05)
                    checks += 1

                    # Re-read from the mmap -- on most systems MAP_SHARED
                    # reflects external writes (page cache coherence).
                    # We may need to invalidate on some systems.
                    mm.seek(0)
                    current_data = mm.read(64)
                    current_hash = hashlib.md5(current_data).hexdigest()

                    if current_hash != last_hash:
                        changes_detected += 1
                        content = current_data.rstrip(b'\x00').decode("utf-8", errors="replace")
                        print(f"  Change #{changes_detected} detected: "
                              f"'{content}' (hash: {current_hash[:16]}...)")
                        last_hash = current_hash

                modifier.join(timeout=5)

                print(f"  Total changes detected: {changes_detected}/{num_modifications}")
                print(f"  Total checks performed: {checks}")
                if changes_detected < num_modifications:
                    print("  Note: some changes may have been missed due to timing/caching.")
                    print("  On Linux with MAP_SHARED, coherence is typically immediate.")

    finally:
        os.unlink(tmp_path)


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 23: Memory-Mapped Files (mmap)")
    print("=" * 60)

    print("\n--- Exercise 1: mmap vs read() Performance ---")
    solution_1()

    print("\n--- Exercise 2: Shared Memory IPC ---")
    solution_2()

    print("\n--- Exercise 3: Memory-Mapped Key-Value Store ---")
    solution_3()

    print("\n--- Exercise 4: MAP_PRIVATE Copy-on-Write ---")
    solution_4()

    print("\n--- Exercise 5: File Change Monitor ---")
    solution_5()
