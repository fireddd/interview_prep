"""
Exercise -- Day 43: File Descriptors & VFS
=============================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_43.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: A process opens "/tmp/data.txt" twice with open(). Both calls succeed
    and return fd 3 and fd 4. How do their file offsets behave?
    A) They share the same offset -- a read on fd 3 advances fd 4's position
    B) They have independent offsets -- each tracks its own position
    C) Only the first fd is valid; the second silently aliases fd 3
    D) The kernel merges them into a single file description automatically

Q2: A process calls dup(3), which returns fd 5. The process then calls
    lseek(5, 100, SEEK_SET). What is the offset seen by fd 3?
    A) 0 -- dup creates an independent copy of the file description
    B) 100 -- dup'd fds share the same open file description and offset
    C) Undefined -- the kernel does not track offsets for dup'd fds
    D) An error -- you cannot lseek on a dup'd file descriptor

Q3: After fork(), the child process inherits the parent's file descriptors.
    If the child writes 50 bytes to fd 3, what happens to the parent's
    offset on fd 3?
    A) It stays unchanged -- fork creates independent file descriptions
    B) It advances by 50 -- parent and child share the open file description
    C) It is reset to 0 in the child but unchanged in the parent
    D) The write fails because two processes cannot hold the same fd number

Q4: On Linux, when a process opens a new file, how is the fd number chosen?
    A) The kernel assigns a random number between 0 and RLIMIT_NOFILE
    B) The lowest available non-negative integer not currently in use
    C) The next sequential integer after the highest open fd
    D) A hash of the inode number modulo the fd table size

Q5: What is the primary purpose of the Virtual File System (VFS) layer?
    A) To encrypt all filesystem data before writing to disk
    B) To provide a uniform interface so system calls work identically
       across ext4, XFS, NFS, procfs, and other filesystem types
    C) To compress files transparently to save disk space
    D) To cache all file data in memory so disk reads are never needed

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Each open() call creates a separate entry in the system-wide open
        file table (a separate "file description"), each with its own
        offset, mode, and flags. They both point to the same inode, but
        their offsets are independent.

Q2 = B  dup() creates a new fd that points to the SAME open file
        description as the original. Since both fd 3 and fd 5 reference
        the same entry in the open file table, they share the offset.
        Seeking on one is visible to the other.

Q3 = B  fork() duplicates the fd table but the entries still point to the
        same open file descriptions in the system-wide table. Parent and
        child share offsets, so the child's write advances the shared
        offset by 50 bytes. This is by design -- it allows coordinated
        output (e.g., both writing to the same log without overwriting).

Q4 = B  The POSIX spec and Linux kernel both guarantee that open(), dup(),
        socket(), pipe(), etc. return the lowest available non-negative
        integer. This is why closing fd 0 (stdin) and then opening a file
        makes that file fd 0 -- a classic security pitfall.

Q5 = B  The VFS defines a common set of operations (open, read, write,
        readdir, stat, etc.) via function pointer tables (file_operations,
        inode_operations, super_operations). Each filesystem provides its
        own implementations. User-space code uses the same system calls
        regardless of whether the underlying fs is ext4, NFS, or procfs.
"""

import os
import sys
import stat
import resource
import platform
import subprocess
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Read System FD Limits
# =============================================================================
def exercise_1():
    """
    TODO: Read and display file descriptor limits from the system.

    Gather three levels of fd limits:
      1. Per-process soft limit (what the process can currently use)
         Use: resource.getrlimit(resource.RLIMIT_NOFILE) -> (soft, hard)
      2. Per-process hard limit (max the soft limit can be raised to)
         Same call as above, second element of the tuple.
      3. System-wide limit (total fds the kernel can allocate)
         On Linux: read /proc/sys/fs/file-max
         On macOS: subprocess call to "sysctl kern.maxfiles"

    Also read the current system-wide fd usage if available:
         On Linux: read /proc/sys/fs/file-nr (three numbers: allocated,
                   free, max)
         On macOS: subprocess call to "sysctl kern.num_files"

    Return a dict with keys:
        "soft_limit": int,
        "hard_limit": int,
        "system_max": int (0 if unavailable),
        "system_used": int (0 if unavailable)

    Print all values with labels.
    """
    pass


# =============================================================================
# EXERCISE 2: FD Allocation and Reuse
# =============================================================================
def exercise_2():
    """
    TODO: Demonstrate that fd numbers are allocated as the lowest available
    integer, and that closing an fd makes its number available for reuse.

    Steps:
      1. Open 5 temporary files (use os.open with os.O_RDWR | os.O_CREAT
         and a temp path like "/tmp/fd_test_0" through "/tmp/fd_test_4").
         Record each fd number in a list.
      2. Print the 5 fd numbers -- they should be consecutive.
      3. Close the fd at index 1 and the fd at index 3 (the 2nd and 4th).
      4. Open 2 new temporary files. Record their fd numbers.
      5. Verify and print that the new fds reused the closed numbers
         (should be the same as the ones closed in step 3).
      6. Clean up: close all remaining fds and remove temp files.

    Return a dict with:
        "initial_fds": list of 5 ints (step 1),
        "closed_fds": list of 2 ints (step 3),
        "reused_fds": list of 2 ints (step 4),
        "reuse_confirmed": bool (True if reused_fds == sorted closed_fds)
    """
    pass


# =============================================================================
# EXERCISE 3: dup() vs Independent Open -- Shared vs Independent Offsets
# =============================================================================
def exercise_3():
    """
    TODO: Demonstrate the difference between dup(fd) and opening the same
    file twice, focusing on whether the file offset is shared.

    Part A -- dup() creates shared offset:
      1. Create and open a temp file "/tmp/dup_test.txt", write "ABCDEFGHIJ"
         (10 bytes), then seek to offset 0.
      2. Call os.dup(fd) to get fd2.
      3. Read 3 bytes from fd -> should be "ABC", offset is now 3.
      4. Read 3 bytes from fd2 -> should be "DEF" (offset 3->6, shared).
      5. Print both reads and confirm the offset advanced across both fds.

    Part B -- Two independent opens have independent offsets:
      1. Open the same file "/tmp/dup_test.txt" twice with os.open().
      2. Read 3 bytes from fd_a -> should be "ABC".
      3. Read 3 bytes from fd_b -> should also be "ABC" (independent).
      4. Print both reads and confirm independent offsets.

    Clean up all fds and the temp file.

    Return a dict with:
        "dup_read_1": bytes (e.g., b"ABC"),
        "dup_read_2": bytes (e.g., b"DEF"),
        "independent_read_1": bytes (e.g., b"ABC"),
        "independent_read_2": bytes (e.g., b"ABC"),
        "dup_shares_offset": bool,
        "independent_shares_offset": bool
    """
    pass


# =============================================================================
# EXERCISE 4: FD Type Inspector
# =============================================================================
def exercise_4():
    """
    TODO: Given various file descriptors, determine their type using
    os.fstat() and the stat module.

    Create several fd types:
      1. Regular file:  os.open("/tmp/fd_type_test.txt", os.O_RDWR|os.O_CREAT)
      2. Pipe:          os.pipe() -> (read_fd, write_fd)
      3. stdin (fd 0):  Already open, type depends on how script is run.

    For each fd, call os.fstat(fd) and check st_mode using:
      - stat.S_ISREG(mode)  -> regular file
      - stat.S_ISFIFO(mode) -> pipe/FIFO
      - stat.S_ISSOCK(mode) -> socket
      - stat.S_ISDIR(mode)  -> directory
      - stat.S_ISCHR(mode)  -> character device (e.g., /dev/null, terminals)
      - stat.S_ISBLK(mode)  -> block device

    Print each fd number, its detected type, and the raw st_mode.

    Clean up fds and temp files.

    Return a list of dicts, each with:
        {"fd": int, "type": str, "st_mode": int, "description": str}
    """
    pass


# =============================================================================
# EXERCISE 5: FD Leak Detector
# =============================================================================
def exercise_5():
    """
    TODO: Build a simple file descriptor leak detector.

    Implement a context-aware tracker that:
      1. On start, snapshots the set of currently open fds for this process.
         On Linux: list /proc/self/fd/
         On macOS: use os.listdir("/dev/fd/")
         Fallback: try opening fds 0..1023 with os.fstat and record which
                   succeed (do NOT close them -- just probing).
      2. Open several resources intentionally:
         - 2 regular files (os.open)
         - 1 pipe (os.pipe -> 2 fds)
         That is 4 new fds total.
      3. "Forget" to close one file and one end of the pipe (simulate leak).
         Close the rest properly.
      4. Snapshot fds again. Compute the difference: new fds that appeared
         since the first snapshot are potential leaks.
      5. Print a report:
         - Total fds before and after
         - List of leaked fd numbers
         - For each leaked fd, attempt to identify its type (reuse exercise 4
           logic).
      6. Clean up the leaked fds.

    Return a dict with:
        "fds_before": int (count),
        "fds_after": int (count),
        "leaked_fds": list of int,
        "leaked_types": list of str
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Read and display system fd limits."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)

    system_max = 0
    system_used = 0
    system_name = platform.system()

    if system_name == "Linux":
        try:
            with open("/proc/sys/fs/file-max") as f:
                system_max = int(f.read().strip())
        except (OSError, ValueError):
            pass
        try:
            with open("/proc/sys/fs/file-nr") as f:
                parts = f.read().strip().split()
                system_used = int(parts[0]) - int(parts[1])
        except (OSError, ValueError, IndexError):
            pass
    elif system_name == "Darwin":
        try:
            result = subprocess.run(
                ["sysctl", "-n", "kern.maxfiles"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                system_max = int(result.stdout.strip())
        except (subprocess.TimeoutExpired, ValueError, FileNotFoundError):
            pass
        try:
            result = subprocess.run(
                ["sysctl", "-n", "kern.num_files"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                system_used = int(result.stdout.strip())
        except (subprocess.TimeoutExpired, ValueError, FileNotFoundError):
            pass

    info = {
        "soft_limit": soft,
        "hard_limit": hard,
        "system_max": system_max,
        "system_used": system_used,
    }

    print("  File Descriptor Limits:")
    print(f"    Per-process soft limit:  {soft:>10,}")
    print(f"    Per-process hard limit:  {hard:>10,}")
    print(f"    System-wide maximum:     {system_max:>10,}")
    print(f"    System-wide in use:      {system_used:>10,}")
    print()
    print("  The soft limit is what a process gets by default.")
    print("  A process can raise its soft limit up to the hard limit")
    print("  using setrlimit(). Only root can raise the hard limit.")
    print(f"  HFT note: default {soft} may be too low for servers with")
    print("  many connections. Raise via ulimit -n or /etc/security/limits.conf.")
    return info


def solution_2():
    """Demonstrate fd allocation and reuse."""
    tmp_paths = [f"/tmp/fd_alloc_test_{i}" for i in range(7)]

    # Step 1: open 5 files
    initial_fds = []
    for i in range(5):
        fd = os.open(tmp_paths[i], os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o644)
        initial_fds.append(fd)

    print("  FD Allocation and Reuse Demo:")
    print(f"    Step 1 -- Opened 5 files, got fds: {initial_fds}")

    # Step 2: close fds at index 1 and 3
    closed_fds = [initial_fds[1], initial_fds[3]]
    os.close(initial_fds[1])
    os.close(initial_fds[3])
    print(f"    Step 2 -- Closed fds: {closed_fds}")

    # Step 3: open 2 new files, observe reuse
    reused_fds = []
    for i in range(5, 7):
        fd = os.open(tmp_paths[i], os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o644)
        reused_fds.append(fd)
    print(f"    Step 3 -- Opened 2 new files, got fds: {reused_fds}")

    reuse_confirmed = sorted(reused_fds) == sorted(closed_fds)
    print(f"    Step 4 -- Reuse confirmed: {reuse_confirmed}")
    if reuse_confirmed:
        print("             The kernel reused the lowest available fd numbers.")
    else:
        print("             (Unexpected -- another thread may have taken an fd)")

    # Cleanup
    remaining = [initial_fds[0], initial_fds[2], initial_fds[4]] + reused_fds
    for fd in remaining:
        try:
            os.close(fd)
        except OSError:
            pass
    for p in tmp_paths:
        try:
            os.unlink(p)
        except OSError:
            pass

    result = {
        "initial_fds": initial_fds,
        "closed_fds": closed_fds,
        "reused_fds": reused_fds,
        "reuse_confirmed": reuse_confirmed,
    }
    return result


def solution_3():
    """Demonstrate dup() shared offset vs independent open."""
    test_path = "/tmp/dup_vs_open_test.txt"

    # --- Part A: dup() shares offset ---
    fd = os.open(test_path, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o644)
    os.write(fd, b"ABCDEFGHIJ")
    os.lseek(fd, 0, os.SEEK_SET)

    fd2 = os.dup(fd)

    dup_read_1 = os.read(fd, 3)    # reads "ABC", offset -> 3
    dup_read_2 = os.read(fd2, 3)   # reads "DEF", offset -> 6 (shared!)

    print("  Part A: dup() -- shared open file description")
    print(f"    fd={fd}, fd2=dup(fd)={fd2}")
    print(f"    Read 3 bytes from fd:  {dup_read_1}  (expect b'ABC')")
    print(f"    Read 3 bytes from fd2: {dup_read_2}  (expect b'DEF')")
    dup_shares = (dup_read_1 == b"ABC" and dup_read_2 == b"DEF")
    print(f"    Offset shared: {dup_shares}")
    print("    -> dup'd fds point to the SAME open file description.")

    os.close(fd)
    os.close(fd2)

    # --- Part B: Two independent opens ---
    fd_a = os.open(test_path, os.O_RDONLY)
    fd_b = os.open(test_path, os.O_RDONLY)

    indep_read_1 = os.read(fd_a, 3)   # reads "ABC"
    indep_read_2 = os.read(fd_b, 3)   # also reads "ABC" (independent!)

    print()
    print("  Part B: Two open() calls -- independent file descriptions")
    print(f"    fd_a={fd_a}, fd_b={fd_b}")
    print(f"    Read 3 bytes from fd_a: {indep_read_1}  (expect b'ABC')")
    print(f"    Read 3 bytes from fd_b: {indep_read_2}  (expect b'ABC')")
    indep_shares = (indep_read_1 != indep_read_2)
    print(f"    Offset shared: {indep_shares}")
    print("    -> Each open() creates a SEPARATE file description with")
    print("       its own offset.")

    os.close(fd_a)
    os.close(fd_b)
    os.unlink(test_path)

    print()
    print("  Three-table architecture recap:")
    print("    Process fd table  -->  Open file table  -->  Inode table")
    print("    dup():  two fds   -->  ONE entry        -->  one inode")
    print("    open(): two fds   -->  TWO entries      -->  one inode")

    return {
        "dup_read_1": dup_read_1,
        "dup_read_2": dup_read_2,
        "independent_read_1": indep_read_1,
        "independent_read_2": indep_read_2,
        "dup_shares_offset": dup_shares,
        "independent_shares_offset": indep_shares,
    }


def _identify_fd_type(fd):
    """Helper: identify the type of a file descriptor using fstat."""
    try:
        st = os.fstat(fd)
        mode = st.st_mode
        if stat.S_ISREG(mode):
            return "regular_file", mode
        elif stat.S_ISFIFO(mode):
            return "pipe/fifo", mode
        elif stat.S_ISSOCK(mode):
            return "socket", mode
        elif stat.S_ISDIR(mode):
            return "directory", mode
        elif stat.S_ISCHR(mode):
            return "char_device", mode
        elif stat.S_ISBLK(mode):
            return "block_device", mode
        elif stat.S_ISLNK(mode):
            return "symlink", mode
        else:
            return "unknown", mode
    except OSError:
        return "invalid/closed", 0


def solution_4():
    """FD type inspector."""
    results = []
    fds_to_close = []
    test_path = "/tmp/fd_type_test.txt"

    # 1. Regular file
    reg_fd = os.open(test_path, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o644)
    fds_to_close.append(reg_fd)

    # 2. Pipe
    pipe_r, pipe_w = os.pipe()
    fds_to_close.extend([pipe_r, pipe_w])

    # 3. stdin (fd 0) -- type depends on terminal vs pipe vs redirect
    # 4. stdout (fd 1)
    # 5. /dev/null -- character device
    devnull_fd = os.open(os.devnull, os.O_RDONLY)
    fds_to_close.append(devnull_fd)

    test_fds = [
        (reg_fd, f"regular file ({test_path})"),
        (pipe_r, "pipe (read end)"),
        (pipe_w, "pipe (write end)"),
        (0, "stdin (fd 0)"),
        (1, "stdout (fd 1)"),
        (devnull_fd, f"character device ({os.devnull})"),
    ]

    print("  FD Type Inspector:")
    print(f"    {'FD':>4}  {'Detected Type':<15}  {'st_mode':>10}  Description")
    print(f"    {'-'*4}  {'-'*15}  {'-'*10}  {'-'*30}")

    for fd, description in test_fds:
        fd_type, mode = _identify_fd_type(fd)
        entry = {
            "fd": fd,
            "type": fd_type,
            "st_mode": mode,
            "description": description,
        }
        results.append(entry)
        print(f"    {fd:>4}  {fd_type:<15}  {oct(mode):>10}  {description}")

    # Cleanup
    for fd in fds_to_close:
        try:
            os.close(fd)
        except OSError:
            pass
    try:
        os.unlink(test_path)
    except OSError:
        pass

    print()
    print("  The VFS 'everything is a file' abstraction means read()/write()")
    print("  work on regular files, pipes, sockets, and devices uniformly.")
    print("  Each type provides its own file_operations vtable implementation.")
    return results


def _get_open_fds():
    """Get the set of currently open fd numbers for this process."""
    # Try /dev/fd (macOS) or /proc/self/fd (Linux)
    for fd_dir in ["/dev/fd", "/proc/self/fd"]:
        try:
            entries = os.listdir(fd_dir)
            # listdir itself opens an fd, so we filter it out by doing
            # a stable snapshot
            fds = set()
            for e in entries:
                try:
                    fds.add(int(e))
                except ValueError:
                    pass
            return fds
        except OSError:
            continue

    # Fallback: probe fds 0..255
    fds = set()
    for i in range(256):
        try:
            os.fstat(i)
            fds.add(i)
        except OSError:
            pass
    return fds


def solution_5():
    """FD leak detector."""
    print("  FD Leak Detector:")

    # Step 1: snapshot before
    fds_before = _get_open_fds()
    count_before = len(fds_before)
    print(f"    Snapshot before: {count_before} open fds")

    # Step 2: open resources
    tmp_a = "/tmp/leak_test_a.txt"
    tmp_b = "/tmp/leak_test_b.txt"
    fd_a = os.open(tmp_a, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o644)
    fd_b = os.open(tmp_b, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o644)
    pipe_r, pipe_w = os.pipe()
    print(f"    Opened: file fd_a={fd_a}, file fd_b={fd_b}, "
          f"pipe=({pipe_r}, {pipe_w})")

    # Step 3: "forget" to close fd_b and pipe_w (simulate leak)
    os.close(fd_a)       # properly closed
    os.close(pipe_r)     # properly closed
    # fd_b and pipe_w are "leaked"
    print(f"    Closed fd_a={fd_a} and pipe_r={pipe_r} (properly)")
    print(f"    'Forgot' to close fd_b={fd_b} and pipe_w={pipe_w} (leaked!)")

    # Step 4: snapshot after
    fds_after = _get_open_fds()
    count_after = len(fds_after)
    leaked_fds = sorted(fds_after - fds_before)
    print(f"    Snapshot after:  {count_after} open fds")

    # Step 5: report
    leaked_types = []
    print()
    print(f"    Leak Report:")
    print(f"      FDs before: {count_before}")
    print(f"      FDs after:  {count_after}")
    print(f"      Leaked fds: {leaked_fds}")
    if leaked_fds:
        print(f"      {'FD':>6}  {'Type':<15}  Note")
        print(f"      {'-'*6}  {'-'*15}  {'-'*20}")
        for lfd in leaked_fds:
            fd_type, _ = _identify_fd_type(lfd)
            leaked_types.append(fd_type)
            print(f"      {lfd:>6}  {fd_type:<15}  LEAKED!")
    else:
        print("      No leaks detected.")

    # Step 6: cleanup the leaked fds
    for lfd in leaked_fds:
        try:
            os.close(lfd)
        except OSError:
            pass
    for p in [tmp_a, tmp_b]:
        try:
            os.unlink(p)
        except OSError:
            pass

    print()
    print("  FD leaks are insidious in long-running HFT processes:")
    print("  - Each leaked fd consumes a slot toward RLIMIT_NOFILE")
    print("  - Leaked sockets hold kernel buffers and connections")
    print("  - Tools: lsof -p <pid>, /proc/<pid>/fd/, valgrind --track-fds")
    print("  - Prevention: RAII in C++, context managers in Python,")
    print("    O_CLOEXEC to auto-close on exec()")

    return {
        "fds_before": count_before,
        "fds_after": count_after,
        "leaked_fds": leaked_fds,
        "leaked_types": leaked_types,
    }


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 43: FILE DESCRIPTORS & VFS")
    print("=" * 60)

    print("\n--- Solution 1: System FD Limits ---")
    solution_1()

    print("\n--- Solution 2: FD Allocation and Reuse ---")
    solution_2()

    print("\n--- Solution 3: dup() vs Independent Open ---")
    solution_3()

    print("\n--- Solution 4: FD Type Inspector ---")
    solution_4()

    print("\n--- Solution 5: FD Leak Detector ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
