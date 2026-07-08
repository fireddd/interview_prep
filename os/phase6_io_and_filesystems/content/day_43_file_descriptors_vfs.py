#!/usr/bin/env python3
"""
===============================================================================
 DAY 43 - FILE DESCRIPTORS & THE VIRTUAL FILE SYSTEM (VFS)
 OS Internals for HFT Systems (HRT, Jane Street, Jump Trading)
===============================================================================

THEORY: THE THREE-TABLE ARCHITECTURE
=====================================

Every I/O operation in Unix/Linux traverses three kernel tables. Understanding
this architecture is essential for debugging fd leaks, reasoning about fork
semantics, and knowing why kernel bypass (DPDK, io_uring) exists in HFT.


 THE THREE-TABLE RELATIONSHIP
 ============================

  Process A (fd table)       Process B (fd table)
  +----+-----------+         +----+-----------+
  | fd | ptr       |         | fd | ptr       |
  +----+-----------+         +----+-----------+
  |  0 | -------+  |         |  0 | ------+   |
  |  1 | ----+  |  |         |  1 | ---+  |   |
  |  2 | -+  |  |  |         |  2 | -+ |  |   |
  |  3 | -|--|--+  |         +----+-|-|--|-----+
  +----+-----------+                | |  |
          |  |  |                   | |  |
          |  |  +-------------------|-|--+
          |  |                      | |
          v  v                      v v
  System-Wide Open File Table (kernel)
  +-------+--------+-------+--------+
  | entry | offset | flags | inode* |
  +-------+--------+-------+--------+
  |   0   |   0    | O_RD  |  --+   |   <- stdin (shared after fork)
  |   1   |   0    | O_WR  |  --|   |   <- stdout
  |   2   |   0    | O_WR  |  --|-+ |   <- stderr
  |   3   |  4096  | O_RD  |  -+| | |   <- /var/log/trades.log
  +-------+--------+-------+---|||-+|
                                ||| |
          +---------------------+|| |
          |    +------------------+| |
          |    |    +--------------+ |
          v    v    v                v
  Inode Table (on-disk + in-memory cache)
  +-------+------+-------+--------+-----------+
  | inode | size | perms | blocks | link_cnt  |
  +-------+------+-------+--------+-----------+
  |  101  | 4096 | 0644  | [5,6]  |     1     |  <- /dev/tty
  |  102  | 8192 | 0755  | [9,10] |     2     |  <- /var/log/trades.log
  +-------+------+-------+--------+-----------+


 KEY INSIGHT: dup() and fork() create new fd table entries pointing to the
 SAME open file description. That's why offset is shared - two processes
 writing to the same inherited fd will interleave, not overwrite.


 THE VFS ABSTRACTION LAYER
 =========================

  User space:    read(fd, buf, n)    write(fd, buf, n)    stat(path, &s)
                      |                    |                    |
  =================== | ================== | ================== | ========
                      v                    v                    v
  VFS Layer:   +-------------------------------------------------+
               |              Virtual File System                |
               |                                                 |
               |  Superblock    - filesystem metadata            |
               |  Inode ops     - create, lookup, link, unlink   |
               |  Dentry cache  - path -> inode mapping (fast)   |
               |  File ops      - read, write, seek, mmap, poll  |
               +-----------+----------+----------+---------------+
                           |          |          |
               +-----------+--+ +-----+----+ +--+-----------+
               |    ext4      | |   tmpfs   | |   procfs     |
               |  read_ext4() | | read_tmp()| | read_proc()  |
               |  write_ext4()| | write_t() | | write_proc() |
               +--------------+ +----------+ +--------------+

  VFS Objects:
  +-------------+--------------------------------------------------+
  | Object      | Purpose                                          |
  +-------------+--------------------------------------------------+
  | superblock  | Represents a mounted filesystem instance         |
  |             | (block size, max file size, fs type, root inode)  |
  +-------------+--------------------------------------------------+
  | inode       | Represents a specific file (metadata, no name!)  |
  |             | Contains: size, uid, gid, permissions, timestamps|
  |             | block pointers, link count, inode operations      |
  +-------------+--------------------------------------------------+
  | dentry      | Maps name -> inode. Cached in dcache for speed.  |
  |             | Example: "trades.log" -> inode 102               |
  |             | Negative dentries cache "file not found" too!    |
  +-------------+--------------------------------------------------+
  | file        | Represents an open file. Contains:               |
  |             | offset, access mode, file_operations pointer     |
  |             | This is the "open file description" in POSIX     |
  +-------------+--------------------------------------------------+


 "EVERYTHING IS A FILE" - HOW IT WORKS
 ======================================

  Each fd type provides its own file_operations vtable:

  +------------------+------------------------------------------+
  | fd type          | file_operations implementation           |
  +------------------+------------------------------------------+
  | Regular file     | ext4_file_operations (disk I/O)          |
  | Pipe             | pipefifo_fops (ring buffer in kernel)    |
  | Socket           | socket_file_ops (network stack)          |
  | /dev/null        | null_fops (discard writes, EOF on read)  |
  | /proc/self/maps  | proc_pid_maps_ops (generate on read)     |
  | eventfd          | eventfd_fops (counter for signaling)     |
  | timerfd          | timerfd_fops (readable when timer fires) |
  | epoll fd         | eventpoll_fops (poll aggregator)         |
  +------------------+------------------------------------------+

  This uniformity is WHY epoll/select/poll can monitor sockets, pipes,
  timerfds, and eventfds all in one call - they all implement .poll().


 HFT RELEVANCE
 =============

  1. FD LIMITS: Each TCP connection = 1 fd. A market data gateway receiving
     feeds from 50 exchanges with 200 instruments each = 10,000+ fds.
     Default ulimit is often 1024. Running out = connection refused = missed
     trades = catastrophic loss.

  2. FD INHERITANCE: After fork(), child inherits ALL parent fds. If your
     process supervisor forks worker processes, leaked fds to risk management
     sockets could let child processes send unauthorized orders.

  3. VFS OVERHEAD: Every read()/write() traverses VFS dispatch, dentry
     lookup, inode lock acquisition. For nanosecond-sensitive trading:
       - Kernel bypass (DPDK) eliminates VFS for network I/O
       - io_uring reduces syscall overhead with submission queues
       - mmap() avoids read/write syscall path for shared memory
       - hugetlbfs reduces TLB misses for large working sets

  4. FILE DESCRIPTION SHARING: After fork(), parent and child share the
     same open file description (and thus the same offset). Concurrent
     writes without coordination = corrupted log files. This is why HFT
     systems use separate log files per process or lock-free ring buffers.


 INTERVIEW Q&A
 =============

 Q1: "What happens when you call open('/path/to/file', O_RDONLY)?"
 A1: Step by step:
     1. Syscall entry -> VFS layer
     2. Path lookup: resolve each component via dentry cache (dcache)
        - dcache hit: instant inode lookup (common case)
        - dcache miss: call filesystem's .lookup() to read directory
     3. Permission check against inode's mode + caller's uid/gid
     4. Allocate new struct file (open file description) in kernel
        - Set offset = 0, flags = O_RDONLY, f_op = filesystem's file_ops
     5. Find lowest available fd number in process's fd table
     6. Point fd table entry at the new struct file
     7. Return fd number to userspace
     Total: ~1-2 microseconds (cached), ~50+ microseconds (disk read needed)

 Q2: "What's the difference between a file descriptor and a file description?"
 A2: fd = per-process integer index into that process's fd table (just a
     number like 3, 4, 5). File description (aka "open file description") =
     kernel object (struct file) containing the current offset, access
     flags, and pointer to the inode. Multiple fds (via dup() or fork())
     can point to the SAME file description, sharing the offset. This is
     why after fork(), parent and child writes interleave rather than
     overwrite - they share the same offset counter.

 Q3: "Why does 'everything is a file' matter for systems programming?"
 A3: Uniform interface means:
     - select/poll/epoll work on ANY fd type (socket, pipe, timerfd, etc.)
     - Tools compose: `cat /proc/cpuinfo | grep MHz` works because both
       procfs and pipes implement read/write
     - One set of syscalls (read/write/close/dup/fcntl) handles all I/O
     - New subsystems get monitoring for free by implementing file_operations
     In HFT: your event loop uses epoll on sockets, timerfds, and eventfds
     all in one call. Without VFS uniformity, you'd need separate APIs.

 Q4: "How many files can a process open? How do you increase the limit?"
 A4: Three limits to check:
     - Per-process soft limit: ulimit -n (default 1024 on many systems)
       -> changeable by the process itself up to the hard limit
     - Per-process hard limit: only root can raise
       -> set in /etc/security/limits.conf or systemd unit files
     - System-wide limit: /proc/sys/fs/file-max (kernel parameter)
       -> total open files across ALL processes
     For HFT: set soft=hard=1048576 in production. Monitor with
     /proc/sys/fs/file-nr (allocated, free, max). Alert if usage > 80%.

 Q5: "What is the dentry cache and why does it matter?"
 A5: The dentry cache (dcache) maps pathname components to inodes in memory.
     Without it, every open() would require reading directory blocks from
     disk to resolve each path component. The dcache also caches "negative
     dentries" - remembering that a file does NOT exist, so repeated failed
     lookups don't hit disk. In HFT, the dcache is critical for config file
     hot-reloading and log file rotation without latency spikes.

===============================================================================
"""

import os
import sys
import stat
import struct
import signal
import socket
import resource
import platform
import subprocess
import time
import errno

IS_MACOS = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"

SEPARATOR = "=" * 78


def demo_1_fd_table_exploration():
    """
    DEMO 1: File Descriptor Table Exploration
    ==========================================
    Open multiple files, inspect their fd numbers, and examine
    the per-process fd table.

    Key concept: fd numbers are allocated as the LOWEST AVAILABLE integer.
    After close(3), the next open() reuses fd 3, not fd N+1.
    """
    print(SEPARATOR)
    print("DEMO 1: FILE DESCRIPTOR TABLE EXPLORATION")
    print(SEPARATOR)

    # Show the three fds every process starts with
    print("\n[1] Every process starts with three open fds:")
    print(f"    fd 0 = stdin  -> {os.ttyname(0) if os.isatty(0) else 'redirected'}")
    print(f"    fd 1 = stdout -> {os.ttyname(1) if os.isatty(1) else 'redirected'}")
    print(f"    fd 2 = stderr -> {os.ttyname(2) if os.isatty(2) else 'redirected'}")

    # Open several files and observe fd allocation
    print("\n[2] Opening files - observe sequential fd allocation:")
    fds = []
    tmp_dir = "/tmp/day43_demo"
    os.makedirs(tmp_dir, exist_ok=True)

    for i in range(5):
        path = os.path.join(tmp_dir, f"file_{i}.txt")
        fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
        fds.append(fd)
        print(f"    os.open('{path}') -> fd {fd}")

    # Show fd reuse after close
    print(f"\n[3] Closing fd {fds[1]} (second file) and fd {fds[3]} (fourth file)...")
    os.close(fds[1])
    os.close(fds[3])

    reuse_path = os.path.join(tmp_dir, "reuse_test.txt")
    new_fd = os.open(reuse_path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
    print(f"    Next os.open() got fd {new_fd} (reuses lowest available!)")
    fds_to_close = [new_fd]

    new_fd2 = os.open(reuse_path, os.O_RDONLY)
    print(f"    Another os.open() got fd {new_fd2} (next lowest available)")
    fds_to_close.append(new_fd2)

    # Inspect the process's fd table
    print("\n[4] Inspecting this process's open file descriptors:")
    if IS_LINUX:
        fd_dir = f"/proc/{os.getpid()}/fd"
        print(f"    Reading {fd_dir}:")
        try:
            for entry in sorted(os.listdir(fd_dir), key=lambda x: int(x)):
                try:
                    target = os.readlink(os.path.join(fd_dir, entry))
                    print(f"      fd {entry:>3s} -> {target}")
                except OSError:
                    print(f"      fd {entry:>3s} -> [cannot read link]")
        except PermissionError:
            print("    (Permission denied reading /proc/self/fd)")
    elif IS_MACOS:
        # macOS: use lsof to inspect open fds for this process
        print(f"    Using lsof for PID {os.getpid()} (macOS lacks /proc/self/fd):")
        try:
            result = subprocess.run(
                ["lsof", "-p", str(os.getpid()), "-F", "fn"],
                capture_output=True, text=True, timeout=5
            )
            lines = result.stdout.strip().split("\n")
            fd_lines = []
            current_fd = None
            for line in lines:
                if line.startswith("f") and line[1:].strip().isdigit():
                    current_fd = line[1:].strip()
                elif line.startswith("n") and current_fd is not None:
                    fd_lines.append((current_fd, line[1:]))
                    current_fd = None
            for fd_num, name in fd_lines[:15]:  # limit output
                print(f"      fd {fd_num:>3s} -> {name}")
            if len(fd_lines) > 15:
                print(f"      ... and {len(fd_lines) - 15} more")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print("    (lsof not available or timed out)")
    else:
        print(f"    (Platform {platform.system()} not supported for fd inspection)")

    # Demonstrate fstat to get file info from an fd
    print("\n[5] Using os.fstat() to get inode info from an fd:")
    test_fd = fds[0]  # first file is still open
    st = os.fstat(test_fd)
    print(f"    fd {test_fd}:")
    print(f"      inode    = {st.st_ino}")
    print(f"      size     = {st.st_size} bytes")
    print(f"      mode     = {oct(st.st_mode)}")
    print(f"      nlink    = {st.st_nlink}")
    print(f"      dev      = {st.st_dev}")
    print(f"      uid/gid  = {st.st_uid}/{st.st_gid}")

    # Cleanup
    for fd in fds_to_close:
        try:
            os.close(fd)
        except OSError:
            pass
    for fd in fds:
        try:
            os.close(fd)
        except OSError:
            pass

    print("\n    KEY INSIGHT: fd numbers are just indices into a per-process")
    print("    table. The kernel allocates the lowest available number.")
    print("    This is why closing fd 0 then opening a file gives you fd 0")
    print("    - which can cause subtle bugs if stdin is accidentally replaced.")


def demo_2_dup_and_fd_aliasing():
    """
    DEMO 2: dup() / dup2() - File Descriptor Aliasing
    ==================================================
    Two fds pointing to the same open file description share the
    file offset and flags. Writes through either fd advance the
    same offset.

    INTERVIEW: "What's the difference between opening a file twice
    vs. using dup()?"
    - Two open() calls: two separate open file descriptions, independent offsets.
    - dup(): two fds sharing ONE open file description, shared offset.
    """
    print(f"\n{SEPARATOR}")
    print("DEMO 2: dup() / dup2() - FILE DESCRIPTOR ALIASING")
    print(SEPARATOR)

    tmp_path = "/tmp/day43_demo/dup_test.txt"
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)

    # Part A: dup() creates an alias
    print("\n[1] dup() creates a new fd pointing to the same open file description:")
    fd1 = os.open(tmp_path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
    fd2 = os.dup(fd1)
    print(f"    fd1 = {fd1}, fd2 = os.dup(fd1) = {fd2}")
    print(f"    fd1 != fd2: {fd1 != fd2} (different fd numbers)")

    # Write through fd1, check offset via fd2
    os.write(fd1, b"HELLO")
    offset1 = os.lseek(fd1, 0, os.SEEK_CUR)
    offset2 = os.lseek(fd2, 0, os.SEEK_CUR)
    print(f"\n    After writing 'HELLO' via fd1:")
    print(f"    offset via fd1 = {offset1}")
    print(f"    offset via fd2 = {offset2}  <- SAME! Shared open file description")

    os.write(fd2, b" WORLD")
    offset1 = os.lseek(fd1, 0, os.SEEK_CUR)
    offset2 = os.lseek(fd2, 0, os.SEEK_CUR)
    print(f"\n    After writing ' WORLD' via fd2:")
    print(f"    offset via fd1 = {offset1}  <- Both advanced!")
    print(f"    offset via fd2 = {offset2}")

    os.close(fd1)
    os.close(fd2)

    # Verify file contents
    with open(tmp_path, "r") as f:
        content = f.read()
    print(f"\n    File contents: '{content}'  <- writes are sequential, not overlapping")

    # Part B: Compare with opening the same file twice
    print("\n[2] Compare: opening the same file TWICE creates independent descriptions:")
    fd_a = os.open(tmp_path, os.O_RDONLY)
    fd_b = os.open(tmp_path, os.O_RDONLY)
    print(f"    fd_a = {fd_a}, fd_b = {fd_b}")

    os.read(fd_a, 5)
    offset_a = os.lseek(fd_a, 0, os.SEEK_CUR)
    offset_b = os.lseek(fd_b, 0, os.SEEK_CUR)
    print(f"\n    After reading 5 bytes via fd_a:")
    print(f"    offset via fd_a = {offset_a}")
    print(f"    offset via fd_b = {offset_b}  <- DIFFERENT! Separate file descriptions")

    os.close(fd_a)
    os.close(fd_b)

    # Part C: dup2() for targeted fd replacement (how shell redirection works)
    print("\n[3] dup2() replaces a specific fd (this is how shell redirection works):")
    print("    Shell '>' redirection does: fd = open(file); dup2(fd, 1); close(fd);")

    # Redirect stdout to a file, then restore it
    saved_stdout = os.dup(1)  # save original stdout
    log_path = "/tmp/day43_demo/redirected_output.txt"
    log_fd = os.open(log_path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)

    print("    (This line goes to real stdout)")
    os.dup2(log_fd, 1)        # fd 1 now points to the log file
    os.close(log_fd)          # close the extra fd, stdout still points to file
    os.write(1, b"    This was written to fd 1 while it pointed to a file\n")

    os.dup2(saved_stdout, 1)  # restore stdout
    os.close(saved_stdout)

    with open(log_path, "r") as f:
        redirected = f.read().strip()
    print(f"    Redirected output captured in file: '{redirected}'")

    print("\n    DIAGRAM: dup() vs two open() calls:")
    print()
    print("    dup(fd1) -> fd2:                 open() twice:")
    print("    +-----+     +-----+              +-----+     +-----+")
    print("    | fd1 |--+--| fd2 |              | fdA |     | fdB |")
    print("    +-----+  |  +-----+              +-----+     +-----+")
    print("             |                          |           |")
    print("        +----+----+               +-----+---+ +----+----+")
    print("        |  file   |               |  file   | |  file   |")
    print("        |  desc   |               |  desc A | |  desc B |")
    print("        | off=5   |               |  off=5  | |  off=0  |")
    print("        +---------+               +---------+ +---------+")
    print("             |                         |           |")
    print("        +----+----+               +----+-----------+----+")
    print("        |  inode  |               |       inode        |")
    print("        +---------+               +--------------------+")


def demo_3_fork_fd_inheritance():
    """
    DEMO 3: fork() and File Descriptor Inheritance
    ===============================================
    When a process forks, the child gets a COPY of the parent's fd table.
    Both copies point to the SAME open file descriptions (shared offsets).

    HFT RELEVANCE: Process supervisors that fork worker processes must be
    careful about fd inheritance. Leaked fds to risk management connections
    or exchange sockets can be catastrophic.
    """
    print(f"\n{SEPARATOR}")
    print("DEMO 3: fork() AND FILE DESCRIPTOR INHERITANCE")
    print(SEPARATOR)

    tmp_path = "/tmp/day43_demo/fork_test.txt"
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)

    # Open a file before forking
    fd = os.open(tmp_path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o644)
    os.write(fd, b"PARENT_BEFORE_FORK|")

    print("\n[1] Parent opens file, gets fd", fd)
    print("    Parent writes 'PARENT_BEFORE_FORK|' (offset now at",
          os.lseek(fd, 0, os.SEEK_CUR), ")")

    pid = os.fork()

    if pid == 0:
        # --- CHILD PROCESS ---
        child_offset = os.lseek(fd, 0, os.SEEK_CUR)
        os.write(fd, b"CHILD_WRITE|")
        # Report to parent via pipe-like mechanism (write to stderr for simplicity)
        msg = f"    [Child PID {os.getpid()}] Inherited fd {fd}, offset was {child_offset}\n"
        os.write(2, msg.encode())
        msg2 = f"    [Child] Wrote 'CHILD_WRITE|', offset now {os.lseek(fd, 0, os.SEEK_CUR)}\n"
        os.write(2, msg2.encode())
        os.close(fd)
        os._exit(0)
    else:
        # --- PARENT PROCESS ---
        # Wait for child to finish
        _, status = os.waitpid(pid, 0)
        time.sleep(0.1)  # Let stderr flush

        # Parent's offset has advanced because the open file description is shared
        parent_offset = os.lseek(fd, 0, os.SEEK_CUR)
        print(f"\n[2] After child exits:")
        print(f"    [Parent PID {os.getpid()}] fd {fd} offset = {parent_offset}")
        print(f"    (Offset advanced because parent & child share the file description!)")

        os.write(fd, b"PARENT_AFTER_FORK|")
        os.close(fd)

        with open(tmp_path, "r") as f:
            content = f.read()
        print(f"\n[3] File contents: '{content}'")
        print("    Writes are sequential because shared offset prevents overwriting!")

        # Demonstrate close-on-exec flag
        print("\n[4] Preventing fd inheritance with O_CLOEXEC (FD_CLOEXEC):")
        print("    Set O_CLOEXEC flag so fd is automatically closed on exec()")
        print("    This is CRITICAL for security - prevents leaking fds to child processes")
        print()
        print("    Example flags for HFT process supervisor:")
        print("    risk_socket = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0)")
        print("    exchange_fd = open('/dev/fpga0', O_RDWR | O_CLOEXEC)")
        print()
        print("    Without CLOEXEC, a forked child could:")
        print("    - Read/write on the parent's exchange connection")
        print("    - Send unauthorized orders via inherited risk management socket")
        print("    - Hold resources open, preventing parent from cleaning up")


def demo_4_fd_limits():
    """
    DEMO 4: File Descriptor Limits
    ==============================
    Explore soft/hard limits and system-wide limits.

    HFT RELEVANCE: A market data gateway handling 10,000+ exchange
    connections will hit the default 1024 fd limit instantly.
    Running out of fds means socket() returns EMFILE, which means
    you can't accept new connections = trading system down.
    """
    print(f"\n{SEPARATOR}")
    print("DEMO 4: FILE DESCRIPTOR LIMITS")
    print(SEPARATOR)

    # Get current limits
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    print(f"\n[1] Current process fd limits:")
    print(f"    Soft limit (RLIMIT_NOFILE): {soft:>10,d}")
    print(f"    Hard limit (RLIMIT_NOFILE): {hard:>10,d}")
    if hard == resource.RLIM_INFINITY:
        print(f"    (Hard limit is RLIM_INFINITY)")
    print()
    print(f"    Soft limit: process can raise up to hard limit without root")
    print(f"    Hard limit: only root (CAP_SYS_RESOURCE) can raise this")

    # Show system-wide limit (Linux only)
    print(f"\n[2] System-wide fd limits:")
    if IS_LINUX:
        try:
            with open("/proc/sys/fs/file-max", "r") as f:
                file_max = int(f.read().strip())
            print(f"    /proc/sys/fs/file-max = {file_max:,d}")
            print(f"    (Maximum total open files across ALL processes)")

            with open("/proc/sys/fs/file-nr", "r") as f:
                parts = f.read().strip().split()
            allocated, unused, maximum = int(parts[0]), int(parts[1]), int(parts[2])
            print(f"\n    /proc/sys/fs/file-nr = {allocated} {unused} {maximum}")
            print(f"      Allocated: {allocated:,d}")
            print(f"      Unused:    {unused:,d}")
            print(f"      Maximum:   {maximum:,d}")
            usage_pct = (allocated - unused) / maximum * 100 if maximum > 0 else 0
            print(f"      Usage:     {usage_pct:.1f}%")
        except (FileNotFoundError, PermissionError) as e:
            print(f"    Cannot read /proc filesystem: {e}")
    elif IS_MACOS:
        try:
            result = subprocess.run(
                ["sysctl", "kern.maxfiles", "kern.maxfilesperproc"],
                capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.strip().split("\n"):
                print(f"    {line}")
        except (subprocess.TimeoutExpired, FileNotFoundError):
            print("    (sysctl not available)")
    else:
        print(f"    (Platform {platform.system()} - no /proc/sys/fs/file-max)")

    # Demonstrate what happens when you approach the limit
    print(f"\n[3] Demonstrating fd exhaustion (with a safe low limit):")

    # Temporarily lower the soft limit for demonstration
    original_soft, original_hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    test_limit = min(64, original_soft)  # use a small but safe limit

    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (test_limit, original_hard))
        print(f"    Temporarily set soft limit to {test_limit}")

        opened_fds = []
        try:
            for i in range(test_limit + 10):
                fd = os.open("/dev/null", os.O_RDONLY)
                opened_fds.append(fd)
        except OSError as e:
            print(f"    Opened {len(opened_fds)} fds before hitting limit")
            print(f"    Error: {e}")
            print(f"    errno = {e.errno} ({errno.errorcode.get(e.errno, 'unknown')})")
            if e.errno == errno.EMFILE:
                print(f"    EMFILE = per-process limit reached")
            elif e.errno == errno.ENFILE:
                print(f"    ENFILE = system-wide limit reached")
        finally:
            for fd in opened_fds:
                os.close(fd)
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (original_soft, original_hard))
        print(f"    Restored soft limit to {original_soft}")

    # Production configuration advice
    print(f"\n[4] Production fd limit configuration for HFT:")
    print(f"    +-----------------------------------------------+")
    print(f"    | Component        | Recommended NOFILE limit   |")
    print(f"    +-----------------------------------------------+")
    print(f"    | Market data GW   | 1,048,576 (1M)             |")
    print(f"    | Order router     |   262,144 (256K)            |")
    print(f"    | Risk manager     |    65,536 (64K)             |")
    print(f"    | Strategy engine  |    65,536 (64K)             |")
    print(f"    | Logging daemon   |     4,096 (4K)              |")
    print(f"    +-----------------------------------------------+")
    print(f"    Set in: /etc/security/limits.conf (PAM)")
    print(f"            LimitNOFILE= in systemd unit file")
    print(f"            Docker: --ulimit nofile=1048576:1048576")
    print()
    print(f"    MONITORING: Alert when fd usage > 80% of limit")
    print(f"    Linux: count entries in /proc/<pid>/fd/")
    print(f"    Or: cat /proc/<pid>/limits | grep 'open files'")


def demo_5_fd_types():
    """
    DEMO 5: fd Types - Everything is a File
    ========================================
    Regular files, pipes, sockets, and special files all get fds.
    The VFS layer makes them all respond to read/write/close/poll.

    This uniformity is what makes epoll-based event loops possible -
    you can monitor sockets, pipes, timerfds, and eventfds all in
    one epoll instance.
    """
    print(f"\n{SEPARATOR}")
    print("DEMO 5: FD TYPES - EVERYTHING IS A FILE")
    print(SEPARATOR)

    fd_info = []

    # 1. Regular file
    tmp_path = "/tmp/day43_demo/regular_file.txt"
    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)
    reg_fd = os.open(tmp_path, os.O_CREAT | os.O_RDWR | os.O_TRUNC, 0o644)
    os.write(reg_fd, b"regular file data")
    st = os.fstat(reg_fd)
    fd_info.append(("Regular file", reg_fd, stat.S_ISREG(st.st_mode), st))
    print(f"\n[1] Regular file:")
    print(f"    fd = {reg_fd}, inode = {st.st_ino}, size = {st.st_size}")
    print(f"    S_ISREG = {stat.S_ISREG(st.st_mode)}")

    # 2. Pipe
    read_end, write_end = os.pipe()
    os.write(write_end, b"pipe data")
    st_pipe = os.fstat(read_end)
    fd_info.append(("Pipe (read)", read_end, stat.S_ISFIFO(st_pipe.st_mode), st_pipe))
    print(f"\n[2] Pipe:")
    print(f"    read_fd = {read_end}, write_fd = {write_end}")
    print(f"    S_ISFIFO = {stat.S_ISFIFO(st_pipe.st_mode)}")
    print(f"    Pipe has an inode too: {st_pipe.st_ino} (anonymous, in pipefs)")

    # Read from pipe to verify it works like any fd
    data = os.read(read_end, 100)
    print(f"    os.read(pipe_fd, 100) = {data}")

    # 3. Socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock_fd = sock.fileno()
    st_sock = os.fstat(sock_fd)
    fd_info.append(("Socket", sock_fd, stat.S_ISSOCK(st_sock.st_mode), st_sock))
    print(f"\n[3] Socket:")
    print(f"    fd = {sock_fd}")
    print(f"    S_ISSOCK = {stat.S_ISSOCK(st_sock.st_mode)}")
    print(f"    Socket inode: {st_sock.st_ino} (in sockfs)")

    # 4. /dev/null - character device
    null_fd = os.open("/dev/null", os.O_RDWR)
    st_null = os.fstat(null_fd)
    fd_info.append(("/dev/null", null_fd, stat.S_ISCHR(st_null.st_mode), st_null))
    print(f"\n[4] Character device (/dev/null):")
    print(f"    fd = {null_fd}")
    print(f"    S_ISCHR = {stat.S_ISCHR(st_null.st_mode)}")
    print(f"    Major:Minor = {os.major(st_null.st_rdev)}:{os.minor(st_null.st_rdev)}")

    # 5. /dev/zero - another character device
    zero_fd = os.open("/dev/zero", os.O_RDONLY)
    st_zero = os.fstat(zero_fd)
    data = os.read(zero_fd, 16)
    fd_info.append(("/dev/zero", zero_fd, stat.S_ISCHR(st_zero.st_mode), st_zero))
    print(f"\n[5] Character device (/dev/zero):")
    print(f"    fd = {zero_fd}")
    print(f"    os.read(fd, 16) = {data.hex()} (all zeros)")
    print(f"    S_ISCHR = {stat.S_ISCHR(st_zero.st_mode)}")

    # Summary table
    print(f"\n[6] Summary - All fd types and their stat modes:")
    print(f"    {'Type':<20s} {'fd':>4s} {'Mode':>8s} {'Check':>10s}")
    print(f"    {'-'*20} {'-'*4} {'-'*8} {'-'*10}")
    type_checks = [
        ("S_ISREG", stat.S_ISREG),
        ("S_ISFIFO", stat.S_ISFIFO),
        ("S_ISSOCK", stat.S_ISSOCK),
        ("S_ISCHR", stat.S_ISCHR),
        ("S_ISCHR", stat.S_ISCHR),
    ]
    for (name, fd, _, st), (check_name, check_fn) in zip(fd_info, type_checks):
        print(f"    {name:<20s} {fd:>4d} {oct(st.st_mode):>8s} {check_name}=True")

    # Demonstrate poll/select uniformity
    print(f"\n[7] Uniform I/O: select() works on ALL fd types:")
    print(f"    import select")
    print(f"    readable, _, _ = select.select([pipe_fd, sock_fd, reg_fd], [], [], 0)")
    print(f"    This is WHY 'everything is a file' matters!")
    print(f"    epoll/kqueue can monitor sockets, pipes, timerfds all at once.")

    # HFT event loop pattern
    print(f"\n[8] HFT Event Loop Pattern:")
    print(f"    +--------------------------------------------------+")
    print(f"    | epoll_fd = epoll_create1(EPOLL_CLOEXEC)          |")
    print(f"    |                                                  |")
    print(f"    | epoll_ctl(epoll_fd, ADD, market_data_socket)     |")
    print(f"    | epoll_ctl(epoll_fd, ADD, order_gateway_socket)   |")
    print(f"    | epoll_ctl(epoll_fd, ADD, timer_fd)    # trading  |")
    print(f"    | epoll_ctl(epoll_fd, ADD, event_fd)    # signals  |")
    print(f"    | epoll_ctl(epoll_fd, ADD, pipe_fd)     # ipc      |")
    print(f"    |                                                  |")
    print(f"    | while running:                                   |")
    print(f"    |     events = epoll_wait(epoll_fd, ...)           |")
    print(f"    |     for fd, event in events:                     |")
    print(f"    |         dispatch[fd](event)  # handler table     |")
    print(f"    +--------------------------------------------------+")
    print(f"    All fd types in ONE event loop. This is the VFS payoff.")

    # Cleanup
    os.close(reg_fd)
    os.close(read_end)
    os.close(write_end)
    sock.close()
    os.close(null_fd)
    os.close(zero_fd)


def key_takeaways():
    """Print the key takeaways section."""
    print(f"\n{SEPARATOR}")
    print("KEY TAKEAWAYS")
    print(SEPARATOR)

    takeaways = [
        (
            "Three-Table Architecture",
            "fd table (per-process) -> open file table (system-wide) -> inode table.\n"
            "    fd is just an integer index. The kernel object with offset/flags is the\n"
            "    'open file description'. Multiple fds can share one description (dup/fork)."
        ),
        (
            "dup() vs open() Semantics",
            "dup() creates a new fd pointing to the SAME open file description (shared\n"
            "    offset). Opening the same file twice creates INDEPENDENT descriptions.\n"
            "    This distinction matters for concurrent writes after fork()."
        ),
        (
            "fork() Shares File Descriptions",
            "Child inherits ALL parent fds, pointing to the SAME open file descriptions.\n"
            "    Shared offsets mean interleaved writes, not overwrites. Use O_CLOEXEC to\n"
            "    prevent fd leakage to exec'd processes. Critical for security in HFT."
        ),
        (
            "fd Limits Are Production-Critical",
            "Default 1024 is far too low for HFT. Each TCP connection, pipe, timerfd,\n"
            "    eventfd, and epoll instance consumes an fd. Set to 1M+ for market data\n"
            "    gateways. Monitor with /proc/<pid>/fd count. EMFILE = disaster."
        ),
        (
            "VFS Makes 'Everything is a File' Work",
            "VFS provides uniform interface via file_operations vtable. Every fd type\n"
            "    implements read/write/poll, which is WHY epoll can monitor sockets,\n"
            "    pipes, and timerfds in one call. VFS overhead is also WHY kernel bypass\n"
            "    (DPDK, io_uring) exists for latency-critical HFT paths."
        ),
    ]

    for i, (title, detail) in enumerate(takeaways, 1):
        print(f"\n  {i}. {title}")
        print(f"    {detail}")

    print(f"\n{'=' * 78}")
    print("  PERFORMANCE HIERARCHY (latency per I/O operation):")
    print("  +---------------------------------------------------------+")
    print("  | Method                  | Latency     | VFS involved?   |")
    print("  +---------------------------------------------------------+")
    print("  | Shared memory (mmap)    | ~50 ns      | Initial only    |")
    print("  | io_uring (batched)      | ~200 ns     | Reduced         |")
    print("  | read()/write() syscall  | ~1-2 us     | Full path       |")
    print("  | pread()/pwrite()        | ~1-2 us     | Full path       |")
    print("  | Network socket I/O     | ~10-50 us   | Full path       |")
    print("  | DPDK (kernel bypass)    | ~1-2 us     | None            |")
    print("  +---------------------------------------------------------+")
    print("  VFS overhead is small (~200ns) but adds up at millions of")
    print("  operations/second. That is the motivation for kernel bypass.")
    print(f"{'=' * 78}\n")


def cleanup_tmp_files():
    """Remove temporary files created during demos."""
    import shutil
    tmp_dir = "/tmp/day43_demo"
    if os.path.exists(tmp_dir):
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    print(SEPARATOR)
    print("  DAY 43: FILE DESCRIPTORS & VIRTUAL FILE SYSTEM (VFS)")
    print("  Target: HFT Systems Engineering Interviews")
    print(f"  Platform: {platform.system()} {platform.release()}")
    print(f"  Python: {sys.version.split()[0]}")
    print(f"  PID: {os.getpid()}")
    print(SEPARATOR)

    try:
        demo_1_fd_table_exploration()
        demo_2_dup_and_fd_aliasing()
        demo_3_fork_fd_inheritance()
        demo_4_fd_limits()
        demo_5_fd_types()
        key_takeaways()
    finally:
        cleanup_tmp_files()

    print("All demos completed successfully.")


# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "Overview of the Linux Virtual File System" — inodes,
#   dentries, superblocks, files, and the VFS object model behind fds.
#   https://docs.kernel.org/filesystems/vfs.html
# - Ritchie & Thompson, "The UNIX Time-Sharing System" (1974, CACM 17(7))
#   — origin of the "everything is a file" / file-descriptor model.
#   https://www.nokia.com/bell-labs/about/dennis-m-ritchie/cacm.pdf
# =============================================================================
