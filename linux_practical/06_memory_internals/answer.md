# Memory internals

## Virtual memory: how does a process address become physical RAM?

Every pointer your process holds is a **virtual address**. It means nothing to the DRAM chips. The MMU translates it, per access, using page tables the kernel maintains per process (`mm_struct` → `pgd`).

On x86-64 with 4 KB pages, translation is **4-level** (5 with LA57 on newer CPUs). A 48-bit virtual address splits into 9+9+9+9 index bits plus a 12-bit page offset:

```
[ PGD 9 | PUD 9 | PMD 9 | PTE 9 | offset 12 ]
CR3 → PGD → PUD → PMD → PTE → physical frame + offset
```

That is four dependent memory reads for one translation. Nobody could ship that, so the CPU caches translations in the **TLB**. A TLB hit is ~1 cycle. A TLB miss costs a page walk — tens to a couple hundred cycles, and the walk itself can miss cache. TLBs are small (hundreds to a couple thousand entries), so a process touching a working set much larger than `TLB_entries × 4 KB` spends real time in walks. Context switches flush or tag the TLB (PCID/ASID reduce this).

**Huge pages** (2 MB, 1 GB) exist to fix exactly that: one TLB entry covers 512× more memory, and the walk terminates one level early at the PMD. That's why databases and JVMs with 100 GB heaps care.

```bash
getconf PAGESIZE                    # 4096
grep -i huge /proc/meminfo
cat /sys/kernel/mm/transparent_hugepage/enabled
perf stat -e dTLB-load-misses,dTLB-loads -p <PID> -- sleep 10
```

**Why VSZ is meaningless.** VSZ is the size of the address space — every mapping, whether or not a single byte is backed by physical memory. A `mmap(PROT_NONE)` of 1 TB costs zero RAM. The JVM reserves its whole heap up front. Go's runtime reserves large arenas. A process with 40 GB VSZ and 200 MB RSS is completely healthy. **Never alert on VSZ.**

## What happens on a page fault?

The MMU finds no valid PTE (or a permission mismatch) and traps into the kernel's fault handler. Three outcomes:

### Minor fault
The page is resolvable without touching disk. The kernel just fixes up the page table.
- First touch of anonymous memory: `malloc` gave you address space; the physical page is allocated on first write (demand paging). Until then all reads hit the shared zero page.
- The page is already in page cache and another process mapped it — map it in, done.
- **Copy-on-write after `fork()`**: parent and child share every page read-only. The first write faults, the kernel copies that one page. This is why `fork()` of a 30 GB process is fast, and also why a forking process can suddenly balloon under write load (Redis `BGSAVE` is exactly this).

### Major fault
The kernel must do I/O: read from a file on disk, or swap in. This costs milliseconds on spinning rust, ~100 µs on NVMe. Sustained major faults = your working set doesn't fit and you are thrashing. **This is the number that matters.**

### Invalid fault
No valid mapping and no rule that would create one → `SIGSEGV`.

```bash
ps -o pid,comm,min_flt,maj_flt -p <PID>
awk '{print "minflt="$10" majflt="$12}' /proc/<PID>/stat   # fields 10 and 12
pidstat -r 1                       # rolling minflt/s majflt/s per process
vmstat 1                           # 'si'/'so' = swap in/out pages per second
perf trace -F maj -p <PID>         # trace major faults live
```

Minor faults are normal and high — ignore the absolute number, watch the rate of change. Major faults should be ~0 in steady state after warmup.

## RSS vs VSZ vs PSS vs USS

- **VSZ** — address space reserved. Useless for capacity.
- **RSS** — pages currently resident in RAM for this process, **including shared pages counted in full**. Excludes swapped-out pages.
- **PSS** — proportional set size: private pages + each shared page divided by the number of processes mapping it. PSS sums correctly across processes.
- **USS** — private-only. What you'd actually reclaim by killing this process.

The classic trap: 40 nginx workers each showing 200 MB RSS is not 8 GB. They share the binary, libc, and copy-on-write parent pages. Summing RSS double-counts and can exceed physical RAM — which is a tell that you're doing it wrong.

```bash
cat /proc/<PID>/smaps_rollup        # Rss, Pss, Private_Clean/Dirty, Swap
smem -k -s pss                      # per-process PSS/USS, sorted
smem -k -P nginx -t                 # totals for a process group
pmap -x <PID>                       # per-mapping RSS and dirty
```

Report **PSS** for "how much is this service costing us", **USS** for "how much do I get back if I kill it", **RSS** only for the OOM killer's point of view (it scores on RSS + swap + page tables).

## malloc vs mmap: why freed memory doesn't come back

glibc `malloc` has two paths:

- **Small allocations** come from the heap, grown with `brk`/`sbrk` — a contiguous region you can only shrink from the top.
- **Large allocations** (default ≥ `M_MMAP_THRESHOLD`, 128 KB) get their own `mmap`. `free()` on those `munmap`s and RSS drops immediately. The threshold is dynamic: glibc raises it up to 32 MB when it sees large blocks being freed, which is a common source of "it used to return memory and now it doesn't".

**Why RSS doesn't drop after you free.** If you allocate a million small objects and free 999,999, the one survivor at the top of the heap pins the whole `brk` region. glibc can only trim from the top. The memory is free *to your process* — future `malloc`s reuse it — but it is not returned to the OS. That is **fragmentation, not a leak**, and it plateaus.

**Arenas.** glibc creates per-thread arenas to avoid lock contention, up to `8 × nproc` by default. On a 64-core box that's 512 arenas, each with its own top-of-heap that can't be trimmed. Threaded services on big machines see RSS inflate for no application reason. This is the single most common "our Java/Python/C++ service leaks in production but not in staging (which has 4 cores)" story.

```bash
export MALLOC_ARENA_MAX=2           # the standard mitigation
export MALLOC_TRIM_THRESHOLD_=131072
export MALLOC_MMAP_THRESHOLD_=131072
LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libjemalloc.so.2 ./myapp
gdb -p <PID> -batch -ex 'call (int)malloc_trim(0)'   # forcibly trim, prod-risky
```

The real fix is usually **jemalloc** or **tcmalloc**: they use size-class-segregated arenas, return memory with `MADV_DONTNEED`/`MADV_FREE`, and have far better fragmentation behavior under long-running mixed workloads. This is why Redis, Rust services, and half of the JVM world ship with them. jemalloc also gives you `MALLOC_CONF=prof:true` heap profiling for free — which is how you find a native leak in production.

## The OOM killer

When the kernel cannot satisfy an allocation and reclaim fails, it invokes `out_of_memory()`. `oom_badness()` scores each eligible task:

```
score ≈ (rss + swap + page_table_pages) normalized to /1000 of total memory
        + oom_score_adj
```

`oom_score_adj` ranges −1000 (never kill; −1000 makes the task immune) to +1000. It's added directly to the normalized score, so it dominates.

```bash
cat /proc/<PID>/oom_score /proc/<PID>/oom_score_adj
echo -900 | sudo tee /proc/<PID>/oom_score_adj     # protect the database
dmesg -T | grep -iE 'oom|killed process'
journalctl -k --since "1 hour ago" | grep -i oom
grep -i oom /sys/fs/cgroup/<path>/memory.events
```

The `dmesg` receipt is the whole answer to "did we OOM?" — it prints the invoking task, the constraint (system-wide vs cgroup vs mempolicy), a full per-task table of RSS/pgtables/oom_score_adj, and the victim. Read the table, not just the last line.

**Why it kills the wrong process.** The score is essentially "biggest RSS wins". Your 24 GB Postgres is a bigger target than the 200 MB leaking sidecar that caused the pressure. Combine that with the invoking-task heuristics and you get the classic outcome: the leaker survives, the database dies. Fix with `oom_score_adj` on the things you care about and per-cgroup limits on the things you don't trust.

**Overcommit** is why `malloc` almost never returns NULL on Linux. `vm.overcommit_memory=0` (default) is a heuristic that grants nearly any single reasonable request; the kernel only finds out it lied when you *touch* the page, and by then the only remedy is killing something. So the failure surfaces as `SIGKILL`, not as an allocation error your code can handle.

```bash
sysctl vm.overcommit_memory vm.overcommit_ratio    # 0=heuristic 1=always 2=strict
grep -E 'Commit' /proc/meminfo                     # CommitLimit, Committed_AS
```

`vm.overcommit_memory=2` with a ratio makes `malloc` actually fail — deterministic, and how you run a box that must never OOM-kill — at the cost of refusing allocations that would have been fine.

## Swap

Swap is not "emergency RAM". It lets the kernel evict genuinely cold anonymous pages so page cache and hot anon pages can use RAM. A long-running service always has cold pages: init-time config, unused code paths, a thread stack touched once.

```bash
sysctl vm.swappiness                # 60 default; 10 for DBs, 1 rarely 0
vmstat 1                            # si/so columns
free -m                             # Swap used vs free
for p in /proc/[0-9]*; do awk '/VmSwap/{print $2, FILENAME}' $p/status; done | sort -rn | head
```

**Swap *used* is not a problem. Swap *traffic* is.** A box with 2 GB swapped out and `si`/`so` at 0 is fine — those pages are cold and you got 2 GB of RAM for free. A box with 100 MB swapped and `si`/`so` in the thousands is thrashing and effectively down. `si`/`so` in `vmstat 1` is the only signal that matters.

"Disable swap" is usually wrong: with zero swap the kernel's only reclaim option for anon pressure is the OOM killer, so you trade graceful degradation for a hard kill, and you force it to evict *file-backed* pages (your hot code, your page cache) instead of cold anon pages. The exceptions are real — Kubernetes historically required swap off for predictable QoS, and latency-critical DBs set `swappiness=1` — but "swap = slow, remove it" is a red flag in an interview.

## Page cache

```bash
free -h        # look at "available", not "free"
```

`free` is low on every healthy Linux box, because unused RAM is wasted RAM — the kernel fills it with page cache. **`available`** is the honest number: free plus reclaimable cache plus reclaimable slab. Alert on `available`.

**Dirty page writeback** is a real latency source. Written pages sit dirty in cache until flushed:

- `vm.dirty_background_ratio` (default 10%) — kernel starts flushing in the background.
- `vm.dirty_ratio` (default 20%) — writers are **blocked synchronously** until flush catches up.

On a 256 GB box that's 51 GB of dirty pages before writers stall — then a multi-second stall as it all hits the disk. That's the "periodic p99 spike every N seconds with no CPU change" bug. Lower both (e.g. 5/10) or set `vm.dirty_bytes`/`dirty_background_bytes` to absolute values sized to your disk throughput.

```bash
grep -E 'Dirty|Writeback' /proc/meminfo
sysctl vm.dirty_ratio vm.dirty_background_ratio vm.dirty_expire_centisecs
```

`echo 3 > /proc/sys/vm/drop_caches` throws away all clean cache. It doesn't fix anything — it drops nothing that wasn't already reclaimable on demand — and it guarantees a storm of major faults and disk reads while everything warms back up. Legitimate only for benchmarking cold-cache behavior. Doing it in production to make a graph look better is the anti-pattern.

## Transparent Huge Pages

THP gives you 2 MB pages automatically. Great for large sequential heaps; bad for anything latency-sensitive with sparse access:

- **Allocation stalls.** With `enabled=always` and `defrag=always`, a fault that needs a huge page can trigger synchronous compaction — the process blocks while the kernel shuffles physical memory. Multi-hundred-millisecond stalls, uncorrelated with anything in your app.
- **khugepaged** scans and collapses pages in the background, causing periodic CPU and lock activity.
- **Memory bloat.** A structure touching 8 KB inside a 2 MB region pins the whole 2 MB. Sparse-access workloads (Mongo's WiredTiger, Redis's COW pages during `BGSAVE`, Oracle) inflate RSS badly. Redis's case is specific: with THP, one 8-byte write during a fork-based save copies 2 MB instead of 4 KB, so latency and memory both blow up.

That's why Mongo, Redis, Oracle, Couchbase, and most JVM tuning guides say disable it.

```bash
cat /sys/kernel/mm/transparent_hugepage/enabled   # [always] madvise never
cat /sys/kernel/mm/transparent_hugepage/defrag
echo never | sudo tee /sys/kernel/mm/transparent_hugepage/enabled
grep -E 'AnonHugePages|ShmemHugePages' /proc/meminfo
grep AnonHugePages /proc/<PID>/smaps | awk '{s+=$2} END {print s" kB"}'
```

`madvise` is the good middle ground: off by default, on for processes that explicitly ask.

## Leak vs fragmentation vs cache growth

Three different diseases with the same symptom (RSS climbing).

| Pattern | Likely cause |
|---|---|
| RSS climbs unbounded, never plateaus, restart resets it | Real leak |
| RSS climbs then plateaus well above expected, in-app heap flat | glibc arena fragmentation |
| RSS climbs but app-level heap (GC heap / `jemalloc` stats) also climbs | Application-level leak (retained references, unbounded cache) |
| RSS climbs, private anon flat, file-backed grows | Page cache / mmap'd files — usually fine, reclaimable |
| Grows with thread count or core count | Arenas, or per-thread caches/stacks |

```bash
pmap -x <PID> | sort -k3 -n | tail -20        # which mappings hold the RSS
grep -E 'Rss|Pss|Private|Anonymous' /proc/<PID>/smaps_rollup
awk '/^[0-9a-f]/{n=$6} /^Rss/{r[n]+=$2} END{for(k in r) print r[k], k}' /proc/<PID>/smaps | sort -rn | head
```

Many `[anon]` mappings of ~64 MB each is the glibc-arena fingerprint. One giant growing anon region is a heap leak. Growing file-backed is cache.

Tools:
- **Native:** `valgrind --leak-check=full` (dev only, 20–50× slowdown), ASAN/LSAN (`-fsanitize=address`), `heaptrack`, jemalloc heap profiles (`MALLOC_CONF=prof:true,prof_prefix:/tmp/jeprof`), `bpftrace` on `malloc`/`free` for a production-safe sample.
- **Managed runtimes:** the key distinction is **GC heap vs RSS**. A flat JVM heap with growing RSS means it's *not* a Java leak — look at Metaspace, thread stacks, direct `ByteBuffer`s, JNI, code cache, or glibc arenas. Use `jcmd <pid> VM.native_memory summary` (needs `-XX:NativeMemoryTracking=summary`). Same shape in Python: `tracemalloc` shows flat Python objects while RSS climbs → C extension or fragmentation. Go: `runtime.MemStats`/pprof heap vs RSS. Note the folklore here is stale — Go 1.12–1.15 used `MADV_FREE`, which made RSS lag real usage badly, but **1.16 reverted the default to `MADV_DONTNEED`** precisely so RSS tracks promptly. On any modern Go, `GODEBUG=madvdontneed=1` is unnecessary and rising RSS means rising usage.

## cgroup v2 memory

A container OOMs while the host shows 40 GB free because the limit is per-cgroup, not per-host. The host's `free` is irrelevant.

```bash
cd /sys/fs/cgroup/kubepods.slice/.../    # or /sys/fs/cgroup/<unit>
cat memory.current      # bytes charged now (includes page cache!)
cat memory.max          # hard limit → OOM kill on breach
cat memory.high         # soft limit → aggressive reclaim + throttling, no kill
cat memory.events       # low high max oom oom_kill  (counters)
cat memory.stat         # anon, file, slab, workingset_refault, pgmajfault
cat memory.pressure     # PSI for this cgroup
cat /proc/pressure/memory
```

- **`memory.max`** — hard wall. Exceed it and the cgroup OOM killer fires; you see `oom_kill` increment in `memory.events` and `OOMKilled`/exit 137 in Kubernetes.
- **`memory.high`** — soft wall. The kernel reclaims hard and *throttles* the allocating task instead of killing it. Great safety valve, but a container sitting above `memory.high` looks "fine" while running at a fraction of its speed — a silent latency bug. The `high` counter in `memory.events` is what catches it.
- **`memory.current` includes page cache**, so a container doing heavy file I/O can hit its limit on reclaimable cache. Usually the kernel reclaims and it's fine, but combined with dirty pages it can OOM. Check `memory.stat` for `file` vs `anon` before concluding you have a leak.

**PSI** (`memory.pressure`, `/proc/pressure/memory`) is the best early warning that exists: `some` = at least one task stalled on memory, `full` = every task stalled, averaged over 10/60/300 s plus a monotonic `total` in microseconds. Rising `some avg10` predicts an OOM kill minutes ahead of the kill itself. Alert on PSI, not on `memory.current/memory.max` ratio — the ratio is normal-looking right up until it isn't.

## Debugging playbook: "the box is running out of memory"

1. `free -h` — read **available**, not free. If available is healthy, you don't have a host memory problem; go to step 8 (cgroups).
2. `dmesg -T | grep -i -E 'oom|killed process'` — is there already a receipt? The kill table tells you the victim, the constraint (host vs cgroup), and every task's RSS at kill time. Cheapest possible win.
3. `vmstat 1 10` — `si`/`so` non-zero means active swap thrashing (real emergency). `free` column trend, `buff`/`cache` size. Rules in/out swap death spiral.
4. `cat /proc/pressure/memory` — `some avg10` high means the kernel is stalling tasks reclaiming. Confirms real pressure vs a scary-looking but healthy graph.
5. `ps -eo pid,ppid,comm,rss,vsz,%mem --sort=-rss | head -20` — who's big. Then `smem -k -s pss` to get numbers you can actually sum and report.
6. `pidstat -r 1` — who's *growing*, and who's taking major faults. Growth rate beats absolute size for finding a leak.
7. `slabtop -s c` and `grep -E 'Slab|SReclaimable|SUnreclaim|KernelStack|PageTables' /proc/meminfo` — if user RSS doesn't sum to used memory, it's kernel: dentry/inode cache, unreclaimable slab (a driver or nf_conntrack leak), or huge page tables from many processes mapping a big shared region.
8. `cat memory.current memory.max memory.events memory.stat` for the cgroup — a container OOM with a healthy host lives entirely here. `oom_kill > 0` or a climbing `high` counter is your answer.
9. Narrow to the process: `cat /proc/<PID>/smaps_rollup`, then `pmap -x <PID> | sort -k3 -n | tail`. Distinguish anon vs file, one big region vs many 64 MB arenas.
10. Classify: does RSS plateau? (fragmentation) Does the runtime's own heap track RSS? (app leak) Does it scale with threads/cores? (arenas → `MALLOC_ARENA_MAX=2` or jemalloc). Only then reach for `heaptrack`/jemalloc profiles/ASAN.
11. Mitigate now, fix later: `oom_score_adj` on the process that must survive, a `memory.high` on the suspect, a scheduled restart. Say this out loud — interviewers want to hear that you stop the bleeding before you find the root cause.

## Questions you'll actually get

- **"Walk me through what happens when a process dereferences a pointer."** — Do you actually know page tables, MMU, and TLB, or just "virtual memory is an abstraction"?
- **"`top` says this process has 40 GB VSZ but the box has 16 GB of RAM. Explain."** — Do you understand that VSZ is address space, not memory? Instant filter.
- **"I summed RSS across all processes and got more than physical RAM. What did I do wrong?"** — Shared pages and PSS. Tests whether you've ever actually done memory accounting.
- **"Difference between a minor and a major page fault, and which one should I alert on?"** — Demand paging and disk I/O. Major faults, and only the rate.
- **"My service frees a gigabyte and RSS doesn't move. Is it a leak?"** — Fragmentation vs leak, glibc arenas, `malloc_trim`, jemalloc. The best single senior-level memory question.
- **"`free` shows 200 MB free out of 64 GB. Should I be worried?"** — Page cache and `available`. Checks for cargo-cult panic.
- **"A container is OOMKilled but the node has 30 GB free. Why?"** — cgroup limits, `memory.max`, and whether you know where `/sys/fs/cgroup` is.
- **"How does the kernel pick the OOM victim, and how do I stop it killing my database?"** — `oom_badness` = RSS-driven, plus `oom_score_adj`.
- **"Why does `malloc` almost never return NULL on Linux?"** — Overcommit. Follow-up: how would you make it fail deterministically? (`vm.overcommit_memory=2`)
- **"Should I disable swap on a production database?"** — `swappiness`, swap used vs `si`/`so`, and whether you parrot bad advice.
- **"Why do Mongo/Redis docs tell you to turn off transparent huge pages?"** — Compaction stalls, khugepaged, COW amplification.
- **"Our p99 spikes every 30 seconds and CPU is flat. Where do you look?"** — Dirty writeback (`vm.dirty_ratio`), THP compaction, or GC. Tests whether you connect memory tunables to latency.
- **"How do you tell an application leak from a native leak in a JVM/Python service?"** — GC heap vs RSS. The distinction most candidates never make.
