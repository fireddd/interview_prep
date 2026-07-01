"""
Exercise -- Day 48: File System Internals
===========================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_48.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Which of the following is NOT stored in an inode?
    A) File size and timestamps (atime, mtime, ctime)
    B) Owner UID/GID and permission bits
    C) The filename
    D) Block pointers or extent tree root

Q2: Why are extents superior to indirect block pointers for large
    sequential files?
    A) Extents use less memory because they are stored in user space
    B) A single 12-byte extent can map millions of contiguous blocks,
       while indirect pointers need one entry per block
    C) Extents bypass the journal, making writes faster
    D) Indirect pointers cannot address blocks beyond 4 GB

Q3: In ext4's default "ordered" journaling mode, what is journaled?
    A) Both data and metadata are written to the journal
    B) Only metadata is journaled, but data is flushed before the
       metadata commit
    C) Only metadata is journaled, and data writes are unordered
    D) Nothing is journaled; ext4 uses copy-on-write instead

Q4: After creating a new file and calling fsync() on it, why might the
    file still be lost after a crash?
    A) fsync() only flushes to the disk controller cache, not platters
    B) The new directory entry pointing to the file may not be persisted
       unless the parent directory is also fsync'd
    C) The kernel delays fsync for new files by 30 seconds
    D) fsync() does not work on ext4, only on XFS

Q5: How can a filesystem run out of inodes while free disk space remains?
    A) Inodes are allocated in a fixed count at mkfs time; creating many
       small files can exhaust inodes before filling data blocks
    B) Inodes are dynamically allocated and cannot run out
    C) The kernel reclaims unused inodes automatically
    D) This can only happen on FAT32, not on ext4

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  Filenames are in directory entries, not inodes. A directory maps
        names to inode numbers. Hard links work because multiple entries
        can point to the same inode.

Q2 = B  An extent is (logical_block, physical_block, length) in 12 bytes.
        One extent can describe a 128 MB contiguous region. With indirect
        blocks, a 128 MB file needs ~32K pointers and multiple indirection
        levels.

Q3 = B  "Ordered" journals only metadata but guarantees data blocks are
        written before the metadata commit. This prevents stale data
        exposure. "Journal" mode writes both; "writeback" has no ordering.

Q4 = B  fsync on the file flushes its data and inode, but the parent
        directory's block (containing the new dir entry) may still be
        cached. A crash loses the name. Fix: fsync the parent directory.

Q5 = A  ext4 fixes inode count at mkfs (typically 1 per 16 KB). Millions
        of tiny files can exhaust inodes with most data blocks unused.
        Check with: df -i
"""

import os
import time
import stat
import tempfile
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Filesystem Info Reader
# =============================================================================
def exercise_1():
    """
    TODO: Read filesystem statistics using os.statvfs(".").

    Extract: block_size (f_frsize), total/free blocks (f_blocks/f_bavail),
    total/free inodes (f_files/f_favail). Compute total_size_gb, free_size_gb,
    inode_usage_pct.

    Return dict: block_size, total_size_gb, free_size_gb, total_inodes,
                 free_inodes, inode_usage_pct
    """
    pass


# =============================================================================
# EXERCISE 2: Inode Inspector
# =============================================================================
def exercise_2():
    """
    TODO: Display all inode metadata for a file using os.stat().

    Create a temp file, call os.stat(). Extract: st_ino, st_dev, st_nlink,
    st_uid, st_gid, st_size, st_mode (decode with stat.filemode()),
    st_atime/mtime/ctime, st_blocks.

    Create a hard link, show both paths share the same inode number and
    link_count increased from 1 to 2. Clean up.

    Return dict: inode_number, link_count_before, link_count_after,
                 same_inode, size, mode_string, blocks_allocated
    """
    pass


# =============================================================================
# EXERCISE 3: Hard Link Demonstrator
# =============================================================================
def exercise_3():
    """
    TODO: Demonstrate hard link behavior and inode sharing.

    1. Create temp file with "Hello, filesystem!", get inode + link count (1).
    2. Create 3 hard links. Verify all 4 paths share the same inode, count=4.
    3. Modify via one path, read from another -- change is visible.
    4. Unlink 2 links, verify count=2, file still readable. Clean up.

    Return dict: initial_link_count, after_links_count, all_same_inode,
                 shared_modification, after_unlink_count, still_readable
    """
    pass


# =============================================================================
# EXERCISE 4: fsync Latency Benchmark
# =============================================================================
def exercise_4():
    """
    TODO: Measure fsync cost on individual writes.

    Create temp file. Run 50 iterations of: write 4096 bytes, os.fsync(fd),
    record time. Repeat with os.fdatasync if available. Measure baseline:
    50 writes without fsync. Clean up.

    Return dict: num_iterations, write_size, fsync_avg_us, fsync_min_us,
                 fsync_max_us, fdatasync_avg_us (or "N/A"), no_sync_avg_us,
                 fsync_overhead_ratio
    """
    pass


# =============================================================================
# EXERCISE 5: Filesystem Layout Calculator
# =============================================================================
def exercise_5():
    """
    TODO: Calculate ext4 block group layout parameters.

    Given: block_size=4096, inode_size=256, total_disk=100GB,
           inodes_per_group=8192, blocks_per_group=32768.

    Compute: total_blocks, num_block_groups, total_inodes,
    inode_table_blocks_per_group = ceil(inodes_per_group * inode_size / block_size),
    overhead_per_group = 1(super) + 1(gd) + 1(blk_bmp) + 1(ino_bmp) + inode_table,
    data_blocks_per_group, overhead_pct, max_files, bytes_per_inode.

    Return dict: total_blocks, num_block_groups, total_inodes,
                 inode_table_blocks_per_group, overhead_per_group_blocks,
                 data_blocks_per_group, overhead_pct, max_files, bytes_per_inode
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Filesystem info reader using os.statvfs()."""
    try:
        vfs = os.statvfs(".")
    except (OSError, AttributeError):
        print("  os.statvfs() not available on this platform.")
        return {"error": "statvfs not available"}

    bs = vfs.f_frsize
    total_gb = (bs * vfs.f_blocks) / (1024 ** 3)
    free_gb = (bs * vfs.f_bavail) / (1024 ** 3)
    t_ino, f_ino = vfs.f_files, vfs.f_favail
    usage = ((t_ino - f_ino) / t_ino * 100) if t_ino > 0 else 0.0

    result = {"block_size": bs, "total_size_gb": round(total_gb, 2),
              "free_size_gb": round(free_gb, 2), "total_inodes": t_ino,
              "free_inodes": f_ino, "inode_usage_pct": round(usage, 2)}
    print(f"  Filesystem: blk={bs}B total={total_gb:.2f}GB free={free_gb:.2f}GB")
    print(f"    Inodes: {t_ino:,} total, {f_ino:,} free ({usage:.2f}% used)")
    return result


def solution_2():
    """Inode inspector using os.stat()."""
    fd, path = tempfile.mkstemp(prefix="inode_inspect_")
    os.write(fd, b"Inode metadata demonstration content\n" * 10)
    os.close(fd)
    link_path = path + ".hardlink"

    try:
        st = os.stat(path)
        ino, lc_before = st.st_ino, st.st_nlink
        size, mode_str, blocks = st.st_size, stat.filemode(st.st_mode), st.st_blocks

        os.link(path, link_path)
        lc_after = os.stat(path).st_nlink
        same_inode = os.stat(link_path).st_ino == ino

        result = {"inode_number": ino, "link_count_before": lc_before,
                  "link_count_after": lc_after, "same_inode": same_inode,
                  "size": size, "mode_string": mode_str, "blocks_allocated": blocks}
        print(f"  Inode Inspector: ino={ino} size={size} mode={mode_str}")
        print(f"    uid/gid={st.st_uid}/{st.st_gid} links={lc_before}->{lc_after} "
              f"same_inode={same_inode} blocks={blocks}")
        print(f"    mtime={time.ctime(st.st_mtime)}")
        print(f"    NOTE: Filename NOT in inode -- stored in directory entry")
        return result
    finally:
        os.unlink(path)
        if os.path.exists(link_path):
            os.unlink(link_path)


def solution_3():
    """Hard link demonstrator."""
    fd, base = tempfile.mkstemp(prefix="hardlink_demo_")
    os.write(fd, b"Hello, filesystem!")
    os.close(fd)
    links = [base + f".link{i}" for i in range(3)]

    try:
        st = os.stat(base)
        init_lc, base_ino = st.st_nlink, st.st_ino

        for lp in links:
            os.link(base, lp)

        all_same = all(os.stat(p).st_ino == base_ino for p in [base] + links)
        after_lc = os.stat(base).st_nlink

        with open(links[0], "a") as f:
            f.write(" Modified via link!")
        with open(links[2], "r") as f:
            shared_mod = "Modified via link!" in f.read()

        os.unlink(links[0])
        os.unlink(links[1])
        unlink_lc = os.stat(base).st_nlink

        with open(base, "r") as f:
            readable = len(f.read()) > 0

        result = {"initial_link_count": init_lc, "after_links_count": after_lc,
                  "all_same_inode": all_same, "shared_modification": shared_mod,
                  "after_unlink_count": unlink_lc, "still_readable": readable}
        print(f"  Hard Links: ino={base_ino} links={init_lc}->{after_lc}->{unlink_lc}")
        print(f"    same_inode={all_same} shared_mod={shared_mod} readable={readable}")
        return result
    finally:
        for p in [base] + links:
            if os.path.exists(p):
                os.unlink(p)


def solution_4():
    """fsync latency benchmark."""
    N, SZ = 50, 4096
    data = b"X" * SZ
    fd, path = tempfile.mkstemp(prefix="fsync_bench_")

    try:
        # fsync benchmark
        fsync_times = []
        for _ in range(N):
            os.write(fd, data)
            t0 = time.perf_counter()
            os.fsync(fd)
            fsync_times.append((time.perf_counter() - t0) * 1e6)

        # fdatasync if available
        if hasattr(os, "fdatasync"):
            fds_times = []
            for _ in range(N):
                os.write(fd, data)
                t0 = time.perf_counter()
                os.fdatasync(fd)
                fds_times.append((time.perf_counter() - t0) * 1e6)
            fds_avg = round(sum(fds_times) / N, 1)
        else:
            fds_avg = "N/A"

        # no-sync baseline
        nosync_times = []
        for _ in range(N):
            t0 = time.perf_counter()
            os.write(fd, data)
            nosync_times.append((time.perf_counter() - t0) * 1e6)

        f_avg, f_min, f_max = (sum(fsync_times) / N, min(fsync_times), max(fsync_times))
        ns_avg = sum(nosync_times) / N
        ratio = f_avg / ns_avg if ns_avg > 0 else float('inf')

        result = {"num_iterations": N, "write_size": SZ,
                  "fsync_avg_us": round(f_avg, 1), "fsync_min_us": round(f_min, 1),
                  "fsync_max_us": round(f_max, 1), "fdatasync_avg_us": fds_avg,
                  "no_sync_avg_us": round(ns_avg, 1),
                  "fsync_overhead_ratio": round(ratio, 1)}
        print(f"  fsync Benchmark ({N} iters, {SZ}B writes):")
        print(f"    fsync:     avg={f_avg:.1f}us min={f_min:.1f}us max={f_max:.1f}us")
        print(f"    fdatasync: {fds_avg}")
        print(f"    no-sync:   avg={ns_avg:.1f}us  overhead={ratio:.1f}x")
        print(f"    HFT: avoid fsync on hot path; pre-allocate with fallocate")
        return result
    finally:
        os.close(fd)
        os.unlink(path)


def solution_5():
    """Filesystem layout calculator for ext4 block groups."""
    blk_sz, ino_sz = 4096, 256
    disk = 100 * (1024 ** 3)
    ino_per_grp, blk_per_grp = 8192, 32768

    total_blk = disk // blk_sz
    num_grp = math.ceil(total_blk / blk_per_grp)
    total_ino = num_grp * ino_per_grp
    ino_tbl_blk = math.ceil(ino_per_grp * ino_sz / blk_sz)

    # super + group_desc + block_bitmap + inode_bitmap + inode_table
    overhead = 1 + 1 + 1 + 1 + ino_tbl_blk
    data_blk = blk_per_grp - overhead
    overhead_pct = (overhead / blk_per_grp) * 100
    bpi = disk // total_ino

    result = {"total_blocks": total_blk, "num_block_groups": num_grp,
              "total_inodes": total_ino, "inode_table_blocks_per_group": ino_tbl_blk,
              "overhead_per_group_blocks": overhead, "data_blocks_per_group": data_blk,
              "overhead_pct": round(overhead_pct, 2), "max_files": total_ino,
              "bytes_per_inode": bpi}
    print(f"  ext4 Layout (100 GB, blk={blk_sz}, ino={ino_sz}):")
    print(f"    Blocks: {total_blk:,} total, {num_grp:,} groups")
    print(f"    Inodes: {total_ino:,} (1 per {bpi:,} bytes)")
    print(f"    Per group: {ino_tbl_blk} ino_table + {overhead} overhead + {data_blk} data blocks")
    print(f"    Overhead: {overhead_pct:.2f}%")
    print(f"    Inode exhaustion: >{total_ino:,} files = out of inodes with space remaining")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 48: FILE SYSTEM INTERNALS")
    print("=" * 60)

    print("\n--- Solution 1: Filesystem Info Reader ---")
    solution_1()

    print("\n--- Solution 2: Inode Inspector ---")
    solution_2()

    print("\n--- Solution 3: Hard Link Demonstrator ---")
    solution_3()

    print("\n--- Solution 4: fsync Latency Benchmark ---")
    solution_4()

    print("\n--- Solution 5: Filesystem Layout Calculator ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
