#!/usr/bin/env python3
"""
================================================================================
DAY 48 - FILE SYSTEM INTERNALS
================================================================================
Phase 6: I/O and Filesystems | OS Internals for HFT Engineers

THEORY
------
A filesystem translates the abstraction "file" into physical block placement
on a storage device. Understanding the internals -- block groups, inodes,
extents, journaling -- is critical for HFT engineers who need deterministic
write latency, crash safety, and optimal sequential I/O throughput.

We focus on ext4, the dominant Linux production filesystem, but the concepts
(inodes, journaling, fsync semantics) generalize across filesystems.


EXT4 BLOCK GROUP LAYOUT
========================

An ext4 filesystem is divided into fixed-size block groups. Each block group
contains its own bookkeeping structures plus a slice of the data blocks.
Typical block size: 4 KB.

  Block Group 0         Block Group 1         Block Group N
  +------------------+  +------------------+  +------------------+
  | Superblock (copy)|  | Superblock (copy)|  | Superblock (copy)|
  |   (1 block)      |  |   (sparse)       |  |   (sparse)       |
  +------------------+  +------------------+  +------------------+
  | Group Descriptors|  | Group Descriptors|  | Group Descriptors|
  |   (N blocks)     |  |   (sparse)       |  |   (sparse)       |
  +------------------+  +------------------+  +------------------+
  | Block Bitmap     |  | Block Bitmap     |  | Block Bitmap     |
  |   (1 block)      |  |   (1 block)      |  |   (1 block)      |
  +------------------+  +------------------+  +------------------+
  | Inode Bitmap     |  | Inode Bitmap     |  | Inode Bitmap     |
  |   (1 block)      |  |   (1 block)      |  |   (1 block)      |
  +------------------+  +------------------+  +------------------+
  | Inode Table      |  | Inode Table      |  | Inode Table      |
  |   (M blocks)     |  |   (M blocks)     |  |   (M blocks)     |
  +------------------+  +------------------+  +------------------+
  | Data Blocks      |  | Data Blocks      |  | Data Blocks      |
  |   (rest of group)|  |   (rest of group)|  |   (rest of group)|
  +------------------+  +------------------+  +------------------+

  - Superblock: global filesystem metadata (total blocks/inodes, block size,
    mount count, etc.). Copies in groups 0, 1, and powers of 3, 5, 7 (sparse).
  - Group Descriptors: location of bitmaps, inode table, free counts per group.
  - Block Bitmap: 1 bit per data block in the group -- 0=free, 1=allocated.
  - Inode Bitmap: 1 bit per inode slot -- 0=free, 1=allocated.
  - Inode Table: array of fixed-size inode structures (256 bytes each in ext4).
  - Data Blocks: the actual file content.


INODE STRUCTURE (ext4, 256 bytes)
=================================

  +----------------------------------------------+
  | Mode (permissions + file type)    2 bytes     |
  | Owner UID                         2 bytes     |
  | Size (lower 32 bits)              4 bytes     |
  | Access Time (atime)               4 bytes     |
  | Creation Time (ctime)             4 bytes     |
  | Modification Time (mtime)         4 bytes     |
  | Deletion Time                     4 bytes     |
  | Group GID                         2 bytes     |
  | Link Count (hard links)           2 bytes     |
  | Block Count (512-byte units)      4 bytes     |
  | Flags                             4 bytes     |
  +----------------------------------------------+
  | Block Pointers / Extent Tree      60 bytes    |
  |                                               |
  |  ext4 default: extent tree header + up to     |
  |  4 extents inline. Overflow -> extent tree    |
  |  nodes stored in data blocks (HTree).         |
  |                                               |
  |  Each extent:                                 |
  |    logical_block (4B) + length (2B)           |
  |    + physical_block (6B) = 12 bytes           |
  |                                               |
  |  Maps contiguous logical blocks to contiguous |
  |  physical blocks -- far more efficient than   |
  |  indirect block pointers for large files.     |
  +----------------------------------------------+
  | Extended attributes, extra timestamps, etc.   |
  +----------------------------------------------+

  Key point: the inode does NOT contain the filename.
  Directories are special files that map names -> inode numbers.


EXTENTS vs INDIRECT BLOCKS
===========================

  ext2/ext3 indirect blocks:          ext4 extents:
  inode -> block ptr 0                inode -> extent 0
  inode -> block ptr 1                  (logical=0, len=1000, phys=50000)
  ...                                 inode -> extent 1
  inode -> indirect block               (logical=1000, len=500, phys=80000)
    -> block ptr 12
    -> block ptr 13                   One extent can map thousands of
    ...                               contiguous blocks in a single entry.
  inode -> double indirect
    -> indirect block                 Result: fewer metadata lookups,
      -> block ptr ...                better sequential read/write perf,
                                      less metadata overhead.

  Up to 4 extents fit directly in the inode (60 bytes / 12 bytes each,
  minus the 12-byte extent header). Beyond that, ext4 uses a B-tree
  (HTree) of extent nodes stored in data blocks.


JOURNALING MODES (ext4)
========================

  Mode        What is journaled       Safety vs Speed
  ----------  ----------------------  ----------------------------------
  journal     Data + Metadata         Safest. All writes go through the
                                      journal. Roughly 2x write overhead.

  ordered     Metadata only, but      Default. Data is written to its
  (default)   data written BEFORE     final location BEFORE the metadata
              metadata commit         journal commit. Crash-safe: metadata
                                      always points to valid data.

  writeback   Metadata only.          Fastest. Data may be written after
              No ordering guarantee   metadata commit. After crash, files
              for data writes.        may contain stale/garbage data in
                                      newly allocated blocks.

  HFT note: "ordered" is the safe default. "writeback" gives max throughput
  when your application has its own crash-recovery mechanism (e.g., write-
  ahead log with checksums). "journal" mode is rarely used in practice due
  to the write amplification.


FSYNC SEMANTICS
===============

  fsync(fd) guarantees:
  1. All dirty data pages for this file descriptor are flushed to the
     storage device's persistent media.
  2. All metadata (size, timestamps, block mappings) is persisted.
  3. A disk cache flush command (FLUSH CACHE / FUA) is issued so the
     data is on non-volatile storage, not just in the drive's write cache.

  SUBTLE TRAP: fsync on a *new* file does NOT guarantee the directory
  entry is persisted. You must also fsync the parent directory:

      fd = os.open("data.log", os.O_WRONLY | os.O_CREAT)
      os.write(fd, data)
      os.fsync(fd)          # data is on disk
      os.close(fd)
      dir_fd = os.open(".", os.O_RDONLY)
      os.fsync(dir_fd)      # directory entry is on disk
      os.close(dir_fd)

  Without the directory fsync, a crash could leave the file's data on disk
  but the directory entry missing -- the file effectively vanishes.


INTERVIEW Q&A
=============

Q1: "What happens when you call fsync()?"
A:  The kernel flushes all dirty pages belonging to the file descriptor to
    the storage device. It then writes any updated metadata (size, mtime,
    block mappings). Finally, it issues a cache flush command to the storage
    controller to ensure data has left any volatile write cache and reached
    persistent media. fsync() returns only after all of this completes. On
    an SSD this typically takes ~0.5-2ms; on a spinning disk, potentially
    5-15ms depending on write cache behavior.

Q2: "What's the difference between ext4 journaling modes?"
A:  - journal mode: both file data and metadata are written to the journal
      before being committed to their final locations. Safest but slowest
      (~2x write amplification).
    - ordered mode (default): only metadata is journaled, but the kernel
      guarantees data blocks are written to their final location BEFORE the
      metadata journal transaction commits. This ensures metadata always
      points to valid data after a crash.
    - writeback mode: only metadata is journaled with no ordering guarantee
      for data writes. Fastest, but after a crash, newly allocated blocks
      may contain stale data from previously deleted files.

Q3: "Why might fsync not be enough for crash safety?"
A:  When you create a new file and fsync it, only the file's data and
    metadata are guaranteed on disk. The parent directory entry (the name ->
    inode mapping) lives in the directory file, which has its own dirty pages.
    Without calling fsync on the parent directory, a crash could result in
    the file's data being on disk but the directory entry being lost -- the
    file becomes an orphan. Most applications forget this step. Additionally,
    some cheap SSDs ignore the flush-cache command, violating fsync semantics.

Q4: "What is an extent and why is it better than indirect blocks?"
A:  An extent is a descriptor that maps a contiguous range of logical file
    blocks to a contiguous range of physical disk blocks. It stores just
    three values: starting logical block, length, and starting physical
    block (12 bytes total). A single extent can represent thousands of
    contiguous blocks. Compare this to indirect block pointers where each
    block needs its own 4-byte pointer, plus intermediate indirect blocks
    for files larger than 48 KB. Extents dramatically reduce metadata
    overhead and improve performance for large sequential files -- exactly
    the access pattern of HFT market data logs.

Q5: "How can you run out of inodes before running out of disk space?"
A:  The inode count is fixed at filesystem creation time (mkfs). Each inode
    is typically allocated per 16 KB of disk space by default. If an
    application creates millions of tiny files (e.g., a maildir with one
    file per email, or a cache directory), it can exhaust all inodes while
    most data blocks remain free. `df -i` shows inode usage. This is
    especially relevant in HFT systems that create per-symbol or per-
    timestamp log files without rotation.


HFT RELEVANCE
=============

- fsync latency: ~0.5-2ms on NVMe SSD. On the hot trading path, even one
  fsync per order can add milliseconds of latency. Strategy: batch writes,
  use O_DIRECT + io_uring for async persistence, or accept writeback risk
  with application-level checksums.

- Pre-allocate log files: use fallocate() to reserve contiguous extents
  BEFORE trading starts. This avoids extent allocation (which may trigger
  journal writes and block group searches) during the critical path.

- Journaling mode: "ordered" is the safe default. Switch to "writeback"
  when you have your own WAL with checksums -- saves the ordering overhead.

- Inode exhaustion: monitor with `df -i`. Use tmpfs for ephemeral data
  that doesn't need inode persistence.

- ext4 extents: ideal for large sequential market data files. Fragmentation
  is the enemy -- use fallocate and sequential writes to maintain contiguity.
================================================================================
"""

import os
import sys
import time
import stat
import struct
import tempfile
import platform
import datetime

# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------

def section(title: str) -> None:
    """Print a section header."""
    print(f"\n{'='*72}")
    print(f"  {title}")
    print(f"{'='*72}\n")


def is_macos() -> bool:
    return platform.system() == "Darwin"


def is_linux() -> bool:
    return platform.system() == "Linux"


def format_size(nbytes: int) -> str:
    """Human-readable size string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if nbytes < 1024:
            return f"{nbytes:.1f} {unit}"
        nbytes /= 1024
    return f"{nbytes:.1f} PB"


def format_timestamp(ts: float) -> str:
    """Format a Unix timestamp to a readable string."""
    return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S.%f")


# ============================================================================
# DEMO 1: Filesystem Info via os.statvfs()
# ============================================================================

def demo_filesystem_info() -> None:
    """
    Read filesystem-level information using os.statvfs().

    statvfs returns a struct with block size, total/free/available blocks,
    and inode counts -- the same information reported by `df` and `df -i`.
    """
    section("DEMO 1: Filesystem Info (os.statvfs)")

    path = "/"
    try:
        vfs = os.statvfs(path)
    except OSError as e:
        print(f"  os.statvfs('{path}') failed: {e}")
        return

    block_size   = vfs.f_frsize      # fundamental filesystem block size
    total_blocks = vfs.f_blocks       # total data blocks
    free_blocks  = vfs.f_bfree        # free blocks (superuser)
    avail_blocks = vfs.f_bavail       # free blocks (non-root)
    total_inodes = vfs.f_files        # total inodes
    free_inodes  = vfs.f_ffree        # free inodes

    total_space = total_blocks * block_size
    free_space  = free_blocks * block_size
    avail_space = avail_blocks * block_size
    used_space  = total_space - free_space

    print(f"  Filesystem path:       {path}")
    print(f"  Block size (f_frsize): {block_size} bytes")
    print(f"  Fragment size:         {vfs.f_bsize} bytes")
    print()
    print(f"  --- Block Usage ---")
    print(f"  Total blocks:          {total_blocks:>15,}")
    print(f"  Free blocks:           {free_blocks:>15,}")
    print(f"  Available blocks:      {avail_blocks:>15,}")
    print(f"  Used blocks:           {total_blocks - free_blocks:>15,}")
    print()
    print(f"  Total space:           {format_size(total_space):>15}")
    print(f"  Used space:            {format_size(used_space):>15}")
    print(f"  Free space:            {format_size(free_space):>15}")
    print(f"  Available space:       {format_size(avail_space):>15}")
    if total_space > 0:
        print(f"  Usage:                 {100 * (1 - free_space / total_space):>14.1f}%")
    print()
    print(f"  --- Inode Usage ---")
    print(f"  Total inodes:          {total_inodes:>15,}")
    print(f"  Free inodes:           {free_inodes:>15,}")
    used_inodes = total_inodes - free_inodes
    print(f"  Used inodes:           {used_inodes:>15,}")
    if total_inodes > 0:
        print(f"  Inode usage:           {100 * used_inodes / total_inodes:>14.1f}%")

    # Platform-specific notes
    if is_macos():
        print()
        print("  [macOS note] macOS uses APFS by default, which does not have")
        print("  a fixed inode count. f_files may report a very large number.")
        print("  APFS dynamically allocates inode structures as needed.")
    elif is_linux():
        print()
        print("  [Linux note] On ext4, inode count is fixed at mkfs time.")
        print("  Default: 1 inode per 16 KB of disk. Check with: df -i /")
        print("  Exhausting inodes before disk space is a real production risk.")

    # Show additional filesystem info on Linux
    if is_linux():
        print()
        print("  --- Additional ext4 info (if available) ---")
        try:
            # Try to read filesystem type from /proc/mounts
            with open("/proc/mounts", "r") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 3 and parts[1] == path:
                        print(f"  Device:     {parts[0]}")
                        print(f"  FS Type:    {parts[2]}")
                        print(f"  Mount opts: {parts[3][:80]}")
                        break
        except (IOError, IndexError):
            pass


# ============================================================================
# DEMO 2: Inode Information via os.stat()
# ============================================================================

def demo_inode_info() -> None:
    """
    Show inode-level metadata for files using os.stat().

    The stat result mirrors the inode structure: permissions, owner, size,
    timestamps, link count, inode number, device ID, and block count.
    """
    section("DEMO 2: Inode Information (os.stat)")

    # Create a temporary file to inspect
    with tempfile.NamedTemporaryFile(
        prefix="day48_inode_", suffix=".dat", delete=False
    ) as tmp:
        tmp.write(b"Hello, filesystem internals!\n" * 100)
        tmp_path = tmp.name

    try:
        st = os.stat(tmp_path)

        print(f"  File:           {tmp_path}")
        print(f"  Inode number:   {st.st_ino}")
        print(f"  Device ID:      {st.st_dev} (major:minor = "
              f"{os.major(st.st_dev)}:{os.minor(st.st_dev)})")
        print(f"  Mode:           {oct(st.st_mode)} "
              f"({stat.filemode(st.st_mode)})")
        print(f"  Link count:     {st.st_nlink}")
        print(f"  Owner UID:      {st.st_uid}")
        print(f"  Group GID:      {st.st_gid}")
        print(f"  Size (bytes):   {st.st_size}")
        print(f"  Block size:     {st.st_blksize}")
        print(f"  Blocks (512B):  {st.st_blocks}")
        print(f"  Actual storage: {st.st_blocks * 512} bytes "
              f"(may differ from size due to block alignment)")
        print()
        print(f"  --- Timestamps ---")
        print(f"  Access time  (atime):  {format_timestamp(st.st_atime)}")
        print(f"  Modify time  (mtime):  {format_timestamp(st.st_mtime)}")
        print(f"  Change time  (ctime):  {format_timestamp(st.st_ctime)}")

        # macOS has birth time (creation time)
        if hasattr(st, "st_birthtime"):
            print(f"  Birth time:            {format_timestamp(st.st_birthtime)}")

        print()
        print("  Key observations:")
        print(f"  - File size is {st.st_size} bytes but occupies "
              f"{st.st_blocks * 512} bytes on disk")
        print(f"    (rounded up to {st.st_blksize}-byte block boundary)")
        print(f"  - Inode {st.st_ino} is the unique identifier within this "
              f"filesystem")
        print(f"  - Link count = {st.st_nlink}: number of directory entries "
              f"pointing to this inode")

        # Demonstrate what information is NOT in the inode
        print()
        print("  What the inode does NOT store:")
        print("  - The filename (stored in the parent directory entry)")
        print("  - The file path (a virtual concept; names are per-directory)")
        print("  - The file content (stored in data blocks pointed to by "
              "the inode)")

    finally:
        os.unlink(tmp_path)


# ============================================================================
# DEMO 3: Hard Links and Inode Sharing
# ============================================================================

def demo_hard_links() -> None:
    """
    Demonstrate that hard links share the same inode.

    Two directory entries (names) point to the same inode. The file's data
    exists only once on disk. The link count tracks how many names reference
    the inode; the inode (and data) are freed only when link count drops to 0.
    """
    section("DEMO 3: Hard Links and Inode Sharing")

    tmpdir = tempfile.mkdtemp(prefix="day48_hardlinks_")
    original = os.path.join(tmpdir, "original.txt")
    hardlink = os.path.join(tmpdir, "hardlink.txt")

    try:
        # Create original file
        with open(original, "w") as f:
            f.write("Shared data: same inode, multiple names.\n")

        st_before = os.stat(original)
        print(f"  After creating original file:")
        print(f"    Path:       {original}")
        print(f"    Inode:      {st_before.st_ino}")
        print(f"    Link count: {st_before.st_nlink}")
        print(f"    Size:       {st_before.st_size} bytes")

        # Create hard link
        os.link(original, hardlink)

        st_original = os.stat(original)
        st_hardlink = os.stat(hardlink)

        print(f"\n  After creating hard link:")
        print(f"    Original:   {original}")
        print(f"      Inode:    {st_original.st_ino}")
        print(f"      Links:    {st_original.st_nlink}")
        print(f"    Hard link:  {hardlink}")
        print(f"      Inode:    {st_hardlink.st_ino}")
        print(f"      Links:    {st_hardlink.st_nlink}")

        # Verify they share the same inode
        assert st_original.st_ino == st_hardlink.st_ino, "Inodes should match!"
        print(f"\n  ** Same inode! Both names point to inode {st_original.st_ino}")
        print(f"  ** Link count increased from {st_before.st_nlink} to "
              f"{st_original.st_nlink}")

        # Modify through one name, read through the other
        with open(hardlink, "a") as f:
            f.write("Appended via hard link name.\n")

        with open(original, "r") as f:
            content = f.read()

        print(f"\n  Wrote via '{os.path.basename(hardlink)}', "
              f"read via '{os.path.basename(original)}':")
        for line in content.strip().split("\n"):
            print(f"    > {line}")

        # Unlink original -- file persists because link count > 0
        os.unlink(original)
        st_after_unlink = os.stat(hardlink)
        print(f"\n  After unlinking '{os.path.basename(original)}':")
        print(f"    '{os.path.basename(hardlink)}' still accessible")
        print(f"    Inode:      {st_after_unlink.st_ino} (unchanged)")
        print(f"    Link count: {st_after_unlink.st_nlink} "
              f"(decremented from {st_original.st_nlink})")
        print(f"    Data intact: {os.path.getsize(hardlink)} bytes")

        print(f"\n  Key takeaway: unlink() removes a directory entry, not the")
        print(f"  file data. Data is freed only when link count reaches 0")
        print(f"  AND no process has the file open (checked via i_nlink + "
              f"open fd count).")

    finally:
        # Cleanup
        for path in (original, hardlink):
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
        os.rmdir(tmpdir)


# ============================================================================
# DEMO 4: Directory Entries -- Names to Inodes
# ============================================================================

def demo_directory_entries() -> None:
    """
    Show how directories map filenames to inode numbers using os.scandir().

    A directory is itself a file whose data blocks contain a list of
    (name, inode_number, file_type) entries. os.scandir() exposes this
    mapping efficiently via DirEntry objects.
    """
    section("DEMO 4: Directory Entries (os.scandir)")

    tmpdir = tempfile.mkdtemp(prefix="day48_direntries_")

    try:
        # Create several files and a subdirectory
        files = {}
        for name in ("alpha.txt", "beta.dat", "gamma.log"):
            path = os.path.join(tmpdir, name)
            with open(path, "w") as f:
                f.write(f"Content of {name}\n")
            files[name] = path

        subdir = os.path.join(tmpdir, "subdir")
        os.mkdir(subdir)

        # Create a hard link to show shared inode in directory listing
        link_path = os.path.join(tmpdir, "alpha_link.txt")
        os.link(files["alpha.txt"], link_path)

        print("  Directory listing with inode numbers:")
        print(f"  Directory: {tmpdir}")
        print()
        print(f"  {'Name':<20} {'Inode':>12}  {'Type':<10} {'Size':>8}")
        print(f"  {'-'*20} {'-'*12}  {'-'*10} {'-'*8}")

        entries = []
        with os.scandir(tmpdir) as scanner:
            for entry in scanner:
                entry_stat = entry.stat()
                if entry.is_dir():
                    etype = "DIR"
                elif entry.is_symlink():
                    etype = "SYMLINK"
                else:
                    etype = "FILE"

                entries.append((entry.name, entry.inode(), etype,
                                entry_stat.st_size))

        # Sort by inode number to show grouping
        entries.sort(key=lambda x: x[1])

        for name, ino, etype, size in entries:
            print(f"  {name:<20} {ino:>12}  {etype:<10} {size:>8}")

        # Highlight the hard link sharing
        alpha_ino = os.stat(files["alpha.txt"]).st_ino
        link_ino = os.stat(link_path).st_ino
        print()
        print(f"  Notice: 'alpha.txt' and 'alpha_link.txt' share inode "
              f"{alpha_ino}")
        print(f"  The directory stores two entries pointing to the same inode.")
        print()
        print("  Directory entry structure (conceptual):")
        print("  +-------------------+----------+-----------+")
        print("  | Filename (var)    | Inode #  | File Type |")
        print("  +-------------------+----------+-----------+")
        for name, ino, etype, _ in entries:
            print(f"  | {name:<17} | {ino:>8} | {etype:<9} |")
        print("  +-------------------+----------+-----------+")

        # Show the directory itself is a file with an inode
        dir_stat = os.stat(tmpdir)
        print(f"\n  The directory itself has inode {dir_stat.st_ino}")
        print(f"  Directory link count: {dir_stat.st_nlink}")
        print(f"  (link count = 2 + number of subdirectories, because each")
        print(f"   subdirectory's '..' entry is a hard link to the parent)")

    finally:
        # Cleanup
        for name in os.listdir(tmpdir):
            path = os.path.join(tmpdir, name)
            if os.path.isdir(path):
                os.rmdir(path)
            else:
                os.unlink(path)
        os.rmdir(tmpdir)


# ============================================================================
# DEMO 5: fsync Behavior and Timing
# ============================================================================

def demo_fsync_behavior() -> None:
    """
    Demonstrate fsync() behavior: writing data, syncing, and measuring
    the cost. Also show the correct pattern for crash-safe new file creation
    (file fsync + directory fsync).
    """
    section("DEMO 5: fsync Behavior and Timing")

    tmpdir = tempfile.mkdtemp(prefix="day48_fsync_")
    filepath = os.path.join(tmpdir, "fsync_test.dat")

    try:
        # ------------------------------------------------------------------
        # Part A: Measure fsync cost
        # ------------------------------------------------------------------
        print("  Part A: Measuring fsync latency")
        print("  " + "-" * 50)

        data = b"X" * 4096  # One 4KB block worth of data
        num_syncs = 20

        fd = os.open(filepath, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)

        # Warm up
        os.write(fd, data)
        os.fsync(fd)

        # Measure individual fsync calls
        times = []
        for i in range(num_syncs):
            os.write(fd, data)

            t0 = time.perf_counter_ns()
            os.fsync(fd)
            t1 = time.perf_counter_ns()

            elapsed_us = (t1 - t0) / 1000
            times.append(elapsed_us)

        os.close(fd)

        avg_us = sum(times) / len(times)
        min_us = min(times)
        max_us = max(times)
        median_us = sorted(times)[len(times) // 2]

        print(f"  Wrote 4 KB + fsync() x {num_syncs} iterations:")
        print(f"    Average:  {avg_us:>10.1f} us")
        print(f"    Median:   {median_us:>10.1f} us")
        print(f"    Min:      {min_us:>10.1f} us")
        print(f"    Max:      {max_us:>10.1f} us")
        print()
        if avg_us > 500:
            print(f"  At {avg_us:.0f} us per fsync, this would add "
                  f"{avg_us / 1000:.1f} ms latency per order write.")
        else:
            print(f"  At {avg_us:.0f} us per fsync (fast storage detected).")
        print("  HFT strategy: batch multiple writes between fsyncs,")
        print("  or use fdatasync() which skips non-essential metadata.")

        # ------------------------------------------------------------------
        # Part B: fdatasync vs fsync
        # ------------------------------------------------------------------
        print()
        print("  Part B: fdatasync vs fsync comparison")
        print("  " + "-" * 50)

        filepath2 = os.path.join(tmpdir, "fdatasync_test.dat")
        fd = os.open(filepath2, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)

        # Pre-allocate to avoid size changes triggering metadata writes
        os.write(fd, b"\0" * 4096 * (num_syncs + 5))
        os.fsync(fd)
        os.lseek(fd, 0, os.SEEK_SET)

        if hasattr(os, "fdatasync"):
            # fdatasync available (Linux)
            fdatasync_times = []
            for i in range(num_syncs):
                os.write(fd, data)
                t0 = time.perf_counter_ns()
                os.fdatasync(fd)
                t1 = time.perf_counter_ns()
                fdatasync_times.append((t1 - t0) / 1000)

            avg_fdatasync = sum(fdatasync_times) / len(fdatasync_times)
            print(f"  fdatasync avg: {avg_fdatasync:>10.1f} us")
            print(f"  fsync avg:     {avg_us:>10.1f} us")
            if avg_us > 0:
                speedup = (avg_us - avg_fdatasync) / avg_us * 100
                print(f"  Difference:    {speedup:>+9.1f}%")
            print()
            print("  fdatasync() skips metadata updates that don't affect data")
            print("  retrieval (e.g., mtime, atime). This can save time when")
            print("  the file size hasn't changed (overwrite vs append).")
        else:
            # macOS does not have fdatasync
            print("  fdatasync() not available on this platform (macOS).")
            print("  macOS equivalent: fcntl(fd, F_FULLFSYNC) for true")
            print("  disk-cache flush. Plain fsync() on macOS may not flush")
            print("  the drive's write cache on all hardware.")
            print()
            # Demonstrate F_FULLFSYNC on macOS
            import fcntl
            fullfsync_times = []
            os.lseek(fd, 0, os.SEEK_SET)
            for i in range(num_syncs):
                os.write(fd, data)
                t0 = time.perf_counter_ns()
                try:
                    fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
                except (AttributeError, OSError):
                    os.fsync(fd)  # fallback
                t1 = time.perf_counter_ns()
                fullfsync_times.append((t1 - t0) / 1000)

            avg_fullfsync = sum(fullfsync_times) / len(fullfsync_times)
            print(f"  F_FULLFSYNC avg: {avg_fullfsync:>10.1f} us")
            print(f"  fsync avg:       {avg_us:>10.1f} us")
            print()
            print("  F_FULLFSYNC forces a true cache flush to the drive,")
            print("  which is what you want for crash-safe persistence.")

        os.close(fd)

        # ------------------------------------------------------------------
        # Part C: Crash-safe new file creation pattern
        # ------------------------------------------------------------------
        print()
        print("  Part C: Crash-safe file creation pattern")
        print("  " + "-" * 50)

        safe_path = os.path.join(tmpdir, "crash_safe.dat")

        t0 = time.perf_counter_ns()

        # Step 1: Open and write
        fd = os.open(safe_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        os.write(fd, b"Critical trading data: order_id=12345\n")

        # Step 2: fsync the file (data + file metadata)
        os.fsync(fd)
        os.close(fd)

        # Step 3: fsync the directory (persist the directory entry)
        dir_fd = os.open(tmpdir, os.O_RDONLY)
        os.fsync(dir_fd)
        os.close(dir_fd)

        t1 = time.perf_counter_ns()
        total_us = (t1 - t0) / 1000

        print("  Correct crash-safe write sequence:")
        print("    1. open(path, O_WRONLY | O_CREAT)")
        print("    2. write(fd, data)")
        print("    3. fsync(fd)        -- persist file data + metadata")
        print("    4. close(fd)")
        print("    5. open(dir, O_RDONLY)")
        print("    6. fsync(dir_fd)    -- persist directory entry")
        print("    7. close(dir_fd)")
        print(f"\n  Total time for crash-safe write: {total_us:.1f} us")
        print()
        print("  Common mistake: skipping step 6. Without the directory")
        print("  fsync, a crash could leave the file data on disk but the")
        print("  directory entry lost -- the file effectively vanishes.")
        print()
        print("  Even worse: the 'rename' pattern for atomic replacement")
        print("  also requires the directory fsync after rename().")

    finally:
        # Cleanup
        for name in os.listdir(tmpdir):
            os.unlink(os.path.join(tmpdir, name))
        os.rmdir(tmpdir)


# ============================================================================
# KEY TAKEAWAYS
# ============================================================================

def print_takeaways() -> None:
    section("KEY TAKEAWAYS")
    takeaways = [
        ("Inodes store metadata, not names",
         "The filename lives in the parent directory's data blocks. The inode "
         "stores permissions, timestamps, size, link count, and block pointers. "
         "This separation enables hard links -- multiple names for one inode."),

        ("ext4 extents beat indirect blocks for large files",
         "One 12-byte extent can map thousands of contiguous blocks vs one "
         "4-byte pointer per block with indirect addressing. Pre-allocate with "
         "fallocate() to get contiguous extents before the trading day starts."),

        ("Journaling mode is a safety-performance tradeoff",
         "ordered (default) journals metadata and orders data-before-metadata. "
         "writeback journals only metadata -- faster but risk of stale data "
         "after crash. journal mode journals everything -- safest but 2x write "
         "overhead."),

        ("fsync is expensive and subtle",
         "fsync forces data + metadata to persistent storage (~0.5-2ms on SSD). "
         "For crash safety of NEW files, you must also fsync the parent "
         "directory. On macOS, F_FULLFSYNC is needed for true cache flush."),

        ("Inode exhaustion is a production risk",
         "Fixed inode count at mkfs time. Millions of tiny files can exhaust "
         "inodes before disk space. Monitor with df -i. Relevant for HFT "
         "systems creating per-symbol or per-tick log files."),

        ("HFT: minimize fsync on the hot path",
         "Batch writes between fsyncs. Use fdatasync() when only data changed "
         "(not file size). Pre-allocate files. Consider O_DIRECT + io_uring "
         "for async persistence. Accept writeback risk when you have your own "
         "checksummed WAL."),
    ]

    for i, (title, detail) in enumerate(takeaways, 1):
        print(f"  {i}. {title}")
        # Word-wrap detail to ~68 chars
        words = detail.split()
        line = "     "
        for word in words:
            if len(line) + len(word) + 1 > 72:
                print(line)
                line = "     " + word
            else:
                line += " " + word if line.strip() else "     " + word
        if line.strip():
            print(line)
        print()


# ============================================================================
# MAIN
# ============================================================================

def main() -> None:
    print("=" * 72)
    print("  DAY 48: FILE SYSTEM INTERNALS")
    print(f"  Platform: {platform.system()} {platform.release()}")
    print(f"  Python:   {sys.version.split()[0]}")
    print("=" * 72)

    demo_filesystem_info()
    demo_inode_info()
    demo_hard_links()
    demo_directory_entries()
    demo_fsync_behavior()
    print_takeaways()

    print("=" * 72)
    print("  End of Day 48: File System Internals")
    print("=" * 72)


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - Kernel docs, "ext4 Data Structures and Algorithms" — superblock, block
#   groups, inodes, extents, and the jbd2 journal on disk.
#   https://docs.kernel.org/filesystems/ext4/
# - McKusick, Joy, Leffler & Fabry, "A Fast File System for UNIX" (1984,
#   ACM TOCS 2(3)) — cylinder groups and block/fragment layout; the
#   ancestor of ext/UFS.
#   https://dsf.berkeley.edu/cs262/FFS.pdf
# =============================================================================
