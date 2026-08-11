# Filesystem and storage

Inodes, hard links, `ls -l` field-by-field, and the deleted-but-still-open file case are covered in `../02_inodes_and_ls/answer.md` — assume that material and don't repeat it here. This file is about everything past it: what happens after `write()` returns, why durability is harder than it looks, and how to triage a full or slow disk.

## The write path

### What actually happens on `write()`

```
write(fd, buf, n)
  -> copy into page cache, mark page dirty      [fast, no device I/O]
  -> writeback (kworker/flush) after dirty_expire or ratio threshold
  -> filesystem builds bios, block layer merges + schedules
  -> driver -> device queue -> disk write cache -> platters/NAND
```

`write()` returning `n` means "the bytes are in your process's view of the file". Nothing more. A read-back by any process sees the new data (the page cache is coherent), but a power loss at that instant loses it. Buffered `write()` to page cache costs a memcpy; the device I/O happens later, from a different context, and its errors land somewhere you are not looking.

### Durability requires an explicit flush

- `fsync(fd)` — flush data pages **and** inode metadata (size, mtime, block map) for this file, and issue a device cache flush.
- `fdatasync(fd)` — flush data plus only metadata *needed to read the data back*. It skips mtime/atime updates. If the file size didn't change (overwrite in place, e.g. a preallocated WAL), `fdatasync` avoids a second inode write and is meaningfully cheaper. Databases preallocate WAL files precisely so `fdatasync` stays on the cheap path.
- `sync_file_range()` — start writeback for a byte range without a durability guarantee. Useful for smoothing, never for durability.
- `O_SYNC` / `O_DSYNC` on open — makes every `write()` behave like write + `fsync`/`fdatasync`. Simple, and slow if you write in small chunks.
- `O_DIRECT` bypasses the page cache, but is **not** durability: the device write cache is still in play, you still need `fsync`, and you inherit alignment requirements.

### Error handling: fsync can only be checked once

If writeback fails, the kernel records the error and reports it to `fsync` — but historically the dirty page state and per-file error seen bit meant a second `fsync` could return 0 even though data was lost ("fsyncgate", the PostgreSQL 2018 incident). Modern kernels use errseq_t so each fd sees the error once. Practical rule: **an `fsync` error is unrecoverable at the application level** — you cannot retry it and assume success; Postgres panics and recovers from WAL. Saying this in an interview is a strong signal.

## fsync, rename, and the classic trap

The idiomatic "atomic file replace" is:

```bash
# write new content to tmp, then swap it in
write(tmp); fsync(tmp); close(tmp)
rename("cfg.tmp", "cfg")       # atomic within a filesystem
fsync(dirfd of the parent directory)   # <-- the step everyone forgets
```

`rename()` is atomic with respect to other readers — nobody ever sees a half-written `cfg`. It is **not** durable. The rename is a directory metadata change; until the directory entry hits stable storage, a crash can leave you with the old file, or (on some configurations) a zero-length new one. So: `fsync` the **file**, then `rename`, then `fsync` the **parent directory**. Same applies to `creat`, `link`, `unlink`, `mkdir`, `rmdir`; for a cross-directory rename you must fsync both parents.

ext4 added a heuristic ("auto_da_alloc") that flushes data before a replace-via-rename because so much userspace got this wrong — but it's a mitigation, not a contract, and XFS/btrfs don't owe you the same behaviour. Write the correct code.

### The layer that can lie to you

Every flush above assumes the device honours it. Disks have volatile write caches; a cache flush (`REQ_OP_FLUSH`) or FUA (Force Unit Access) write is what makes them commit. Two failure modes:

- The filesystem is mounted `nobarrier`/`barrier=0` (or the storage stack drops flushes) — the FS's own ordering guarantees evaporate and a crash can corrupt metadata, not just lose data.
- Cheap consumer SSDs and some USB/virtualised paths acknowledge flushes they haven't completed. Nothing above them can fix that.

```bash
hdparm -W /dev/sda            # 1 = volatile write cache on
hdparm -W0 /dev/sda           # disable it (safe, slower)
cat /sys/block/sda/queue/write_cache   # "write back" vs "write through"
mount | grep -o 'nobarrier'   # you should find nothing
```

Battery/capacitor-backed RAID or enterprise SSDs with power-loss protection make write-back caching safe — that's what you're paying for.

## Journaling

A journal is a write-ahead log for the filesystem's own metadata. Before mutating the inode table / bitmaps / directory blocks in place, ext4 writes the intended change to the journal, flushes, then applies it. After a crash, replaying the journal makes metadata self-consistent in seconds instead of an hours-long `fsck` over every inode.

ext4 data modes:

- `data=ordered` (default) — journal metadata only, but force **data blocks out before** the metadata that references them commits. Prevents the classic "file now points at blocks containing someone else's deleted data" exposure.
- `data=writeback` — journal metadata only, no data/metadata ordering. Fastest; after a crash a file can have the correct new size with stale garbage in its blocks.
- `data=journal` — data goes through the journal too. Safest, roughly halves write bandwidth (everything written twice).

Key interview point: **a journal protects filesystem consistency, not your data.** After a crash the filesystem mounts clean and your last N seconds of un-fsynced writes are simply gone. XFS is metadata-journal-only by design and has never had a data mode.

btrfs and ZFS take the other approach: copy-on-write. Nothing is overwritten in place; a transaction commits by atomically updating a root pointer (with an intent log — ZFS's ZIL / SLOG — to make synchronous writes fast). You get atomic snapshots and end-to-end block checksums for free, and pay in fragmentation for random-overwrite workloads (databases, VM images — hence `chattr +C` / `nodatacow` on those directories). ZFS additionally detects and repairs silent corruption when it has redundancy; ext4/XFS only checksum metadata.

`fsck` still exists for the cases journaling can't cover — bad hardware, bit rot, a bug — and running it on a mounted filesystem is a way to destroy it. `xfs_repair` requires the log be clean or replayed first.

## Page cache and writeback tuning

```bash
grep -E 'Dirty|Writeback' /proc/meminfo
sysctl vm.dirty_background_ratio vm.dirty_ratio \
       vm.dirty_expire_centisecs vm.dirty_writeback_centisecs
```

- `dirty_background_ratio` (default 10%) — above this, kernel flusher threads start writing back **in the background**; your writes stay fast.
- `dirty_ratio` (default 20%) — above this, the **writing process is blocked** and made to do writeback itself. This is the cliff.
- `dirty_expire_centisecs` (3000 = 30 s) — how old a dirty page must be before writeback picks it up.
- `dirty_writeback_centisecs` (500 = 5 s) — how often the flusher wakes.

The classic pattern: a service is fine for 30 seconds, then latency spikes for a second or two, repeatedly. A large batch of dirty pages ages out (or crosses `dirty_ratio`) and hits the device all at once, stalling everyone behind it. Fix by lowering `dirty_background_ratio`/`dirty_expire_centisecs` so writeback is continuous rather than bursty, or by using `dirty_bytes`/`dirty_background_bytes` (absolute, and the right choice on large-memory boxes where 20% of 512 GB is an absurd amount of dirty data). Application-side, periodic `sync_file_range` on written ranges achieves the same smoothing.

`sync` flushes everything; `syncfs(fd)` flushes just the filesystem containing that fd — much better in a container or on a box with one slow NFS mount you don't want to block on. `echo 3 > /proc/sys/vm/drop_caches` drops clean page cache (benchmark hygiene only; it never drops dirty data).

## "Disk is full" triage

Work the decision tree, in order — each branch has a different fix.

1. **Is it actually space?** `df -h`. If the filesystem is at 100%, go to 3.
2. **Is it inodes?** `df -i`. A mail spool or a build cache with millions of tiny files exhausts inodes while `df -h` shows 40% free — `ENOSPC` with plenty of bytes available. ext4 fixes the inode count at mkfs time; XFS allocates inodes dynamically, which is one real reason to choose it.
3. **Do `df` and `du` disagree?** If `df` says full but `du` can't find the bytes:
   - **Deleted but still open** — `lsof +L1` (link count < 1) or `lsof -nP | grep deleted`. The truncate-not-delete fix: `> /proc/<pid>/fd/<n>`. See `../02_inodes_and_ls/answer.md`.
   - **Hidden under a mountpoint** — someone wrote to `/var/log` *before* the log volume was mounted over it. Those files still consume the root filesystem and are invisible because the mount shadows them. Check by viewing the underlying tree:
     ```bash
     mkdir -p /mnt/root && mount --bind / /mnt/root
     du -xh --max-depth=2 /mnt/root | sort -h | tail -20
     umount /mnt/root
     ```
   - **Reserved blocks** — ext4 reserves 5% for root by default; non-root gets `ENOSPC` at 95%. `tune2fs -m 1 /dev/sdX` on a data volume reclaims real capacity.
4. **Otherwise find the bytes.**
   ```bash
   du -x --max-depth=1 /var 2>/dev/null | sort -h | tail
   ncdu -x /            # interactive, same thing
   find / -xdev -type f -size +1G -printf '%s %p\n' | sort -rn | head
   ```
   `-x`/`-xdev` keeps you on one filesystem — without it you'll walk `/proc`, NFS, and every bind mount.

**Sparse files** explain the other `du`/`ls -l` disagreement: `ls -l` reports the apparent size (the offset of the highest byte), `du` reports allocated blocks. A 1 TB VM image with 4 GB written shows 1 TB in `ls -l` and 4 GB in `du`. Copying it naively (without `cp --sparse=always` / `rsync -S`) inflates it to its full apparent size and fills the disk. `du --apparent-size` shows the `ls` number.

Also: snapshots (LVM, btrfs, ZFS) and thin-provisioned volumes consume space that no path in the filesystem accounts for. `btrfs filesystem usage`, `zfs list -o space`, `lvs` are the right tools there.

## I/O latency debugging

```bash
iostat -xz 1
```

- `r/s`, `w/s`, `rkB/s`, `wkB/s` — the actual load. Always look here first; a "slow disk" that's doing 50k IOPS is not slow, your workload is wrong.
- `r_await` / `w_await` — average time from request queued to completed, in ms, **including queue time**. This is what your application feels. Separating reads from writes matters: writes hitting a cache complete in µs while reads queue behind them.
- `aqu-sz` (old `avgqu-sz`) — average number of requests queued *or in service*. By Little's law `aqu-sz ≈ throughput × await`. Rising `aqu-sz` with flat throughput = saturation.
- `%util` — fraction of time at least one request was in flight. **Meaningless on SSD/NVMe.** A device with 64 hardware queues can be at `%util` 100% and 5% of capacity. It was only ever a saturation signal for single-request-at-a-time spinning disks. Trust `await` and `aqu-sz`, and compare against the device's known latency curve.

Deeper:

```bash
biolatency-bpfcc 10 1        # block I/O latency histogram — see the tail, not the mean
biosnoop-bpfcc               # per-I/O: pid, comm, device, sector, size, latency
cat /proc/diskstats          # raw counters iostat is derived from
blktrace -d /dev/nvme0n1 | blkparse -i -   # full request lifecycle when you need it
```

`await` is an average and averages hide the p99 that's actually breaking your SLO — `biolatency` histograms are how you see a bimodal distribution (cache hits at 100 µs, misses at 20 ms).

Scheduler:

```bash
cat /sys/block/nvme0n1/queue/scheduler     # [none] mq-deadline kyber bfq
cat /sys/block/nvme0n1/queue/nr_requests
```

`none` for NVMe — the device reorders better than the kernel can, and scheduling only adds CPU and latency. `mq-deadline` for SATA SSDs and anything where you want read-starvation protection. `bfq` for desktops/latency-sensitive interactive workloads where fairness between cgroups matters more than throughput. Also check `read_ahead_kb` (too large wastes bandwidth on random workloads), `rotational`, and whether the filesystem was made with the right `su`/`sw` for the RAID geometry.

## Filesystem choice

**ext4** — the safe default. Mature, well-understood recovery, good on small files, `e2fsck` is fast and honest. Fixed inode count at mkfs time, extent-based, but its block-group allocator and single-transaction journal limit parallel-write scaling on many-core boxes.

**XFS** — the default on RHEL and the right pick for large filesystems and heavy parallel I/O. Allocation groups let independent writers proceed without contending on one lock, so it scales with cores far better than ext4. Dynamic inode allocation means you can't run out of inodes while space remains. Excellent at large files and streaming throughput; historically weaker at metadata-heavy delete workloads, though modern versions closed most of that. Cannot be shrunk.

**btrfs / ZFS** — CoW filesystems with snapshots, send/receive, transparent compression, and end-to-end data checksums (ZFS will self-heal from a mirror; btrfs likewise with RAID1). The cost is fragmentation under random overwrite, higher memory use (ZFS ARC), and a performance profile that punishes databases unless you disable CoW for those files. ZFS also owns volume management, which is a feature or a licensing/packaging problem depending on your distro. btrfs RAID5/6 remains not-production-ready — say so if asked.

## mmap vs read/write

`mmap` maps file pages directly into the address space; access faults them in from page cache with no syscall and no copy.

**Wins:** random access over a large file (no `pread` syscall per access), read-mostly data shared across many processes (one physical copy of the page cache for all of them), and pointer-chasing structures you'd otherwise deserialize. Lucene/Elasticsearch maps its index segments for exactly this reason, and its "give the JVM half the RAM, leave the rest to the OS" advice is really "leave room for page cache backing those mappings".

**Loses:** page-fault storms — a cold random workload turns into a fault per 4 KB, each a minor or major fault with TLB and mmap_lock cost, and readahead may be wrong for your access pattern. There is no error return: an I/O failure on a mapped page delivers **SIGBUS**, which almost no application handles, and a truncated file behind a mapping does the same. You cannot bound latency, because any load instruction may block on disk. Writes through a mapping still need `msync` and you have less control over ordering than with `write` + `fsync`. And on 32-bit or with huge datasets, address space itself is a limit.

MongoDB's original MMAPv1 engine is the cautionary tale — it outsourced all caching and eviction policy to the kernel, then had no way to prioritise or bound anything; WiredTiger replaced it with an explicit buffer pool. SQLite offers mmap I/O but keeps it off by default, and documents that an I/O error becomes a process crash. Rule of thumb: mmap for read-mostly, latency-tolerant, random-access data; `pread`/`pwrite` (or `io_uring`) when you need error handling, bounded latency, or write control.

## Mounts and namespaces

`/etc/fstab` is intent; `/proc/mounts` (`/proc/self/mountinfo`) is reality. Always read the latter when debugging — it shows the actual options after defaults, remounts, and autofs. `findmnt` renders it as a tree, which is how you spot shadowed mounts.

```bash
findmnt -t ext4,xfs
mount --bind /data/app /srv/app        # same tree, second location
mount -o remount,ro /mnt/x
```

Bind mounts expose one subtree at another path without a second device; they're the primitive behind container volume mounts and `chroot`-style layouts.

**atime**: POSIX says reading a file updates its access time — a *write* for every *read*, catastrophic for cache-heavy workloads. Linux defaults to `relatime`: atime is only updated if the old atime is older than mtime/ctime or older than 24h, which keeps mutt-style "has this been read since modified" working at near-zero cost. `noatime` removes it entirely and is the right choice for a database or a build cache. `lazytime` keeps timestamps in memory and writes them out only with other metadata.

**Mount propagation** matters the moment containers are involved: `shared` propagates mount events both ways, `private` neither, `slave` receives but doesn't send, `unbindable` refuses binds. A container runtime typically makes its own mount namespace `rslave` off the host so host mounts appear inside but container mounts don't leak out. Bugs here look like "the volume is empty inside the container" or "unmounting on the host didn't take effect" — check `/proc/self/mountinfo`, whose optional fields carry the propagation flags and peer group ids.

## NFS specifics

`hard` (the default) means an RPC that times out is retried **forever**. If the server dies, every process touching that mount goes into uninterruptible sleep — `D` state. Whether you can kill it depends on which wait it is parked in: NFS converted most of its waits to `TASK_KILLABLE`, so `SIGKILL` **usually does** work (that is what a `wchan` like `nfs_wait_bit_killable` is telling you), while an RPC already in flight or an older path can still be genuinely unkillable. Load average climbs with zero CPU use. `df` and even shell tab-completion hang, because they stat every mountpoint. `ls` on an unrelated directory is fine; `df` is not.

- `soft` returns `EIO` after `retrans` timeouts. Sounds better, is dangerous: a write that times out returns an error the application probably mishandles, and you can get silent data corruption. Use `soft` only for read-only, idempotent data.
- `intr` (historic) allowed signals to interrupt hard mounts; since Linux 2.6.25 it's a no-op — hard mounts are interruptible by fatal signals in most paths anyway.
- Practical middle ground: `hard,timeo=600,retrans=2` plus `_netdev` and autofs so unused mounts aren't mounted at all.

Triage: `df -h` hanging → skip it, read `/proc/mounts` (a plain file, doesn't touch the server). Find the stuck processes with `ps -eo pid,stat,wchan:30,comm | awk '$2 ~ /D/'` and check `/proc/<pid>/stack`. `nfsstat -c` shows retransmit counts; a high retrans rate is the network, not the server. Only remedy for a truly dead server is `umount -f` then `umount -l` (lazy — detaches the tree, processes still hang until the server returns or they're reaped on reboot). Also know `close-to-open` consistency: NFS only guarantees a client sees another client's writes if the writer closed and the reader then opened; anything relying on shared-file locking or immediate visibility across NFS is a design bug.

## Debugging playbook: "the disk is full" and "the disk is slow"

### The disk is full

```bash
df -h                                        # 1. which fs, and is it really 100%?
df -i                                        # 2. inodes exhausted?
lsof +L1 2>/dev/null | head -30              # 3. deleted-but-open holding space
du -x --max-depth=1 / 2>/dev/null | sort -h  # 4. walk down, one fs only
ncdu -x /var                                 # 5. interactive drill-down
mkdir -p /mnt/r && mount --bind / /mnt/r && du -xh --max-depth=2 /mnt/r | sort -h | tail
                                             # 6. files hidden under a mountpoint
find / -xdev -type f -size +1G -printf '%s %p\n' | sort -rn | head
                                             # 7. individual giants
tune2fs -l /dev/sdX | grep -i reserved       # 8. root-reserved blocks (ext4)
btrfs filesystem usage / ; zfs list -o space # 9. snapshots eating the pool
```

Immediate relief without a restart: truncate the fd of a deleted-but-open log (`> /proc/PID/fd/N`), not `rm` — `rm` is what got you here.

### The disk is slow

```bash
iostat -xz 1                                 # 1. r_await/w_await, aqu-sz, actual IOPS
                                             #    ignore %util on NVMe
pidstat -d 1                                 # 2. which process is issuing the I/O
iotop -oPa                                   # 3. same, interactive, cumulative
biolatency-bpfcc 10 1                        # 4. latency histogram — find the tail
biosnoop-bpfcc | head -50                    # 5. per-I/O attribution: pid, size, lat
grep -E 'Dirty|Writeback' /proc/meminfo      # 6. writeback stall / dirty_ratio cliff
cat /sys/block/DEV/queue/{scheduler,nr_requests,read_ahead_kb,rotational}
smartctl -a /dev/DEV                          # 7. reallocated sectors, media errors
dmesg -T | grep -iE 'i/o error|reset|nvme|ata' # 8. link resets, retries, failing device
```

Then decide which of the four it is: (a) too much I/O — fix the workload; (b) the wrong I/O — random where it should be sequential, check readahead and access pattern; (c) queueing behind a writeback burst — tune `dirty_*`; (d) the device is degraded or a RAID is rebuilding — `smartctl`, `mdadm --detail`, controller logs.

## Questions you'll actually get

**"After `write()` returns successfully, is the data on disk?"**
Checking whether you know the page cache exists and that durability needs an explicit `fsync`.

**"What's the difference between `fsync` and `fdatasync`, and when does it matter?"**
Checking that you know `fdatasync` skips non-essential metadata, and why preallocated WAL files make that cheap.

**"You write a temp file and rename it over the real one. Is that crash-safe?"**
The staff-level filter. They want fsync(file) → rename → fsync(parent directory).

**"What does an ext4 journal actually protect you from?"**
Checking you say "metadata consistency, so I don't need a full fsck" and *not* "it protects my data".

**"`df` says the disk is full but `du` only accounts for half of it. What's going on?"**
Deleted-but-open files, files hidden under a mountpoint, sparse files, reserved blocks, snapshots.

**"`df -h` shows 40% free but writes fail with ENOSPC."**
Inode exhaustion. `df -i`. Bonus if you mention XFS's dynamic inode allocation.

**"Walk me through diagnosing high disk latency."**
Checking your `iostat -x` literacy — `await` vs `%util`, and whether you know `%util` lies on NVMe.

**"Why is `%util` at 100% but the NVMe drive clearly isn't saturated?"**
Deep-queue devices service many requests in parallel; `%util` only measures "something in flight".

**"Our p99 spikes every 30 seconds with no traffic change."**
Dirty page writeback bursting at `dirty_expire_centisecs` / `dirty_ratio`. Explain the tuning.

**"When would you use `mmap` instead of `read`?"**
Checking you can name the downside too: SIGBUS on I/O error, page-fault storms, unbounded latency.

**"A process is stuck in D state and won't die. What now?"**
Uninterruptible sleep, usually NFS on a hard mount or a failing device. `wchan`, `/proc/<pid>/stack`, why `SIGKILL` doesn't help.

**"ext4 or XFS for a 20 TB volume with many parallel writers?"**
XFS — allocation groups scale with cores, dynamic inodes, better at large files. Note it can't be shrunk.

**"What does a disk write cache have to do with database durability?"**
Whether you understand flush/FUA and that a device lying about flushes defeats every layer above it.
