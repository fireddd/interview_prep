# Debugging a Slow Production Server

## The method, before any command

The winning answer to "a box is slow, what do you do" is a *method*, not a command dump. Candidates who open with `top` and then free-associate through `netstat` sound like they've read a blog post. Candidates who say "first I define slow, then I walk resources systematically" sound like they've been paged at 3am.

State the method out loud:

**USE (Brendan Gregg)** — for every resource, check three things:
- **Utilization** — percent of time the resource was busy
- **Saturation** — how much queued work it couldn't service (run queue, I/O queue depth, swap)
- **Errors** — error counters (NIC drops, disk errors, retransmits)

Resources: CPU, memory, disk I/O, network, and in containers, the cgroup limits on each.

Before touching the box, define slow:
- Latency or throughput? p50 or p99? A p99 blowup with a flat p50 is queueing or GC, not general overload.
- Which endpoint, which service, which hosts — one box or the whole fleet? One box means hardware, a noisy neighbour, or bad routing. The fleet means a deploy or a dependency.
- Since when? Correlate against deploys, config pushes, cron, traffic ramp, cert rotation.
- Compared to what? Always have a baseline. "%util is 60" is meaningless without knowing it's normally 8.

Then narrow to **one** of CPU, memory, disk, network — and go deep on that one. Breadth first, then depth. Say that explicitly; it's the sentence the interviewer is waiting for.

## The first 60 seconds

```bash
uptime                    # load averages: 1/5/15 min trend
dmesg -T | tail -20       # OOM kills, TCP drops, disk/hardware errors
vmstat 1 5                # run queue, swap in/out, system-wide us/sy/id/wa
mpstat -P ALL 1 5         # per-core: one hot core vs all cores
pidstat 1 5               # per-process CPU, rolling
iostat -xz 1 5            # per-device await, %util, queue size
free -m                   # used vs available, swap
sar -n DEV 1 5            # per-interface throughput, nearing link speed?
sar -n TCP,ETCP 1 5       # active/passive conns, retransmits, resets
top                       # sanity check, sort by RES and %CPU
```

`uptime` gives direction — load rising or falling. `dmesg -T` is the cheapest possible win: OOM kills, `nf_conntrack: table full`, `TCP: out of memory`, EXT4 errors all land here, timestamped. `vmstat`'s `r` column is CPU saturation (runnable threads); `si`/`so` non-zero means you are actually swapping, which is a hard stop. `mpstat -P ALL` distinguishes one saturated core (single-threaded bottleneck, interrupt pinning) from all cores. `pidstat` beats `top` because it prints rolling deltas you can paste into a ticket. `iostat -xz 1` gives per-device `await` and `%util`. `free -m` tells you if you have real headroom. `sar -n DEV` shows whether you're near NIC line rate; `sar -n TCP,ETCP` shows `retrans/s` — non-zero retransmits mean the network or the far end is unhealthy.

## CPU

Load average is not utilization. On Linux, load includes tasks in **uninterruptible sleep (D state)** — so load 40 on an 8-core box can mean a hung NFS mount or a saturated disk, not CPU. Say this; it separates people who have debugged Linux from people who have read about it.

```bash
uptime; nproc                       # load relative to core count
mpstat -P ALL 1                     # per-core breakdown
pidstat -t 1                        # per-thread, find the hot thread
vmstat 1                            # 'r' = run queue, 'cs' = context switches
pidstat -w 1                        # voluntary vs involuntary switches
perf top -F 99                      # what's burning cycles right now
perf record -F 99 -a -g -- sleep 30 # then perf script | flamegraph.pl
```

Read the columns: **user** = your code; **sys** = kernel, usually syscall or lock contention; **iowait** = CPU idle waiting on I/O (go look at disk); **steal** = the hypervisor took your time slice — noisy neighbour or a throttled/burst-credit-exhausted VM, and nothing you do on the box fixes it. High **involuntary** context switches means more runnable threads than cores.

In containers, the most-missed modern cause is **cgroup CPU throttling**. The box looks 30% idle and your service is still slow because the cgroup quota is being enforced:

```bash
cat /sys/fs/cgroup/cpu.stat        # cgroup v2: nr_throttled, throttled_usec
cat /sys/fs/cgroup/cpu/cpu.stat    # cgroup v1
```

`nr_throttled` climbing means your CPU limit is too tight (or the period is too short for a bursty JVM/Go runtime). This one line has resolved more "mystery latency" incidents than perf ever has.

## Memory

`free` is misleading by design. Page cache counts as used but is reclaimable — read the **available** column, not **free**.

```bash
free -m
cat /proc/meminfo                 # MemAvailable, Dirty, Writeback, Slab
vmstat 1                          # si/so: real swap traffic
smem -rs pss   # or ps_mem        # PSS: shared memory counted honestly
ps aux --sort=-rss | head
pmap -x PID | tail -1
dmesg -T | grep -i -E 'oom|killed process'
```

RSS counts shared pages once per process (so summing RSS over-counts); VSZ is address space reserved and is nearly meaningless; **PSS** divides shared pages across sharers and is the number you want for "who is actually using memory". `pmap -x` shows the mapping breakdown — heap vs mmap'd files vs stacks.

The OOM killer leaves a receipt in `dmesg -T`: the killed PID, its RSS, and the per-process table at kill time. If your process "just restarted", check here before blaming the app.

In containers, host memory is irrelevant — check the cgroup:

```bash
cat /sys/fs/cgroup/memory.current /sys/fs/cgroup/memory.max
cat /sys/fs/cgroup/memory.events    # 'high' and 'oom' counters
```

Other classics: page cache pressure causing constant reclaim (`vmstat` `free` low, high `sys`, direct reclaim stalls); `echo 3 > /proc/sys/vm/drop_caches`, which you should essentially never do in production — it drops warm cache and makes latency worse; and **transparent huge pages**, where `khugepaged` compaction produces multi-hundred-ms latency spikes (a common fix is `never` for defrag). Distinguish a leak (RSS monotonically climbing) from fragmentation (RSS high, allocator can't reuse) — leaks trend, fragmentation plateaus badly.

## Disk I/O

```bash
iostat -xz 1
iotop -oPa                        # only processes doing I/O, accumulated
cat /proc/diskstats
df -h; df -i                      # space full vs inodes full
lsof +L1                          # deleted files still held open
biolatency; biosnoop              # bcc, if available
blktrace -d /dev/nvme0n1 -o - | blkparse -i -
```

In `iostat -xz`: `%util` is time the device had at least one request in flight — on NVMe with deep queues, 100% does *not* mean saturated, so don't over-read it. `await` (ms per request) is the number that correlates with app latency; `aqu-sz` (queue depth) is saturation. `r/s`/`w/s` plus `rkB/s`/`wkB/s` tell you whether it's IOPS-bound or bandwidth-bound — small random writes at high IOPS is a very different fix from a big sequential dump.

`df -h` full and `df -i` full are different failures with identical symptoms; check both. `lsof +L1` catches the classic where you deleted a 40GB log but the process still holds the fd, so space never came back — restart the process or truncate via `/proc/PID/fd/N`. fsync storms (a database checkpoint, or an app fsyncing per request) show as high `await` with modest throughput.

And repeat the caveat: **iowait is a CPU accounting artifact** — it's idle time that happened to coincide with outstanding I/O. Low iowait does not mean I/O is fine (busy CPUs hide it), and high iowait on an idle box may be harmless.

## Network

```bash
ss -s                              # socket summary by state
ss -tanp | awk '{print $1}' | sort | uniq -c | sort -rn
ss -tanp state close-wait          # who is leaking fds
ip -s link                         # RX/TX errors, drops, overruns
sar -n DEV 1; sar -n TCP,ETCP 1
nstat -az | grep -E 'ListenOverflows|ListenDrops|Retrans|SynCookies'
netstat -s | grep -i -E 'retrans|overflow|prune'
ping -c 20 db.internal; mtr -rwzbc 50 db.internal
tcpdump -ni any port 443 -c 100
dig @127.0.0.1 api.internal +stats | grep 'Query time'
conntrack -C; sysctl net.netfilter.nf_conntrack_max
ss -s | grep -i ports; sysctl net.ipv4.ip_local_port_range
```

State distribution is the fast read. Piles of **TIME_WAIT** on the client side are normal for high connection churn and usually benign (fix with keepalive / connection pooling, not by mangling sysctls). Piles of **CLOSE_WAIT** mean the peer closed and **your application never called close()** — that's your bug, and it leaks file descriptors until you hit `ulimit -n`.

`ListenOverflows`/`ListenDrops` incrementing means the accept queue overflowed: the app isn't accepting fast enough, or `somaxconn`/the app's listen backlog is too small — connections get dropped silently and clients see timeouts with a totally idle-looking server. `ip -s link` drops/errors point at the NIC, ring buffers, or the switch. `mtr` separates "the far end is slow" from "hop 6 is dropping packets". `dig +stats` catches DNS resolution latency, which is invisible in app metrics and is a top-five real cause. In NAT-heavy or container environments, **conntrack table exhaustion** (`nf_conntrack: table full, dropping packet` in dmesg) and **ephemeral port exhaustion** both present as random connection failures under load.

## Per-process deep dive

Once you have the PID:

```bash
strace -c -p PID -f              # syscall time histogram; Ctrl-C to print
strace -f -T -p PID              # per-call wall time, find the slow one
lsof -p PID | wc -l              # fd count
cat /proc/PID/limits             # actual NOFILE limit for this process
cat /proc/PID/status             # threads, ctx switches, VmRSS
cat /proc/PID/wchan              # what a D-state task is blocked in
cat /proc/PID/stack              # kernel stack (root)
py-spy dump --pid PID            # Python
jstack PID / jcmd PID Thread.print  # JVM
gdb -p PID -batch -ex 'thread apply all bt'
```

`strace -c` immediately tells you whether the process is stuck in `futex` (lock contention), `epoll_wait` (idle, waiting on the network — so the problem is downstream), `read`/`fsync` (disk), or `poll` on a socket. Note `strace` adds real overhead — say that, and say you'd prefer `perf` or eBPF on a hot production process. For a D-state process, `wchan` plus `/proc/PID/stack` names the exact kernel path it's wedged in. Check `/proc/PID/limits` rather than `ulimit -n` in your shell — the process may have been started with a different limit.

## The things that are usually actually wrong

Being able to name these is the strongest signal of real production time:

- A bad deploy (start here, always — check the deploy timeline first)
- A full disk, or a full inode table
- A runaway log file or debug logging left on
- DNS timeouts / resolver misconfiguration
- Connection-pool exhaustion (app waits on a pool, box looks idle)
- A missing database index after a data-size threshold was crossed
- GC pauses (JVM/Go) — p99 spikes, p50 flat
- cgroup CPU throttling on an "idle" container
- A noisy neighbour or burst-credit exhaustion on a cloud VM
- An fd leak from unclosed sockets (visible as CLOSE_WAIT)

Notice how many of these make the box *look* healthy. That's the point.

## Command cheat sheet

| Resource | Command | What you're looking for |
|---|---|---|
| CPU | `uptime`, `nproc` | Load vs cores; trend across 1/5/15 |
| CPU | `mpstat -P ALL 1` | One hot core vs all; steal, iowait, sys |
| CPU | `vmstat 1` | `r` run queue (saturation), `cs` switches |
| CPU | `pidstat -t 1` | Per-thread offender |
| CPU | `perf top` / `perf record -g` | Hot functions, flame graph |
| CPU | `cat /sys/fs/cgroup/cpu.stat` | `nr_throttled` — container throttling |
| Memory | `free -m` | **available**, not free; swap used |
| Memory | `vmstat 1` | `si`/`so` — real swapping |
| Memory | `smem -rs pss` / `ps_mem` | Honest per-process usage |
| Memory | `dmesg -T \| grep -i oom` | OOM kill receipts |
| Memory | `cat /sys/fs/cgroup/memory.max` | Container limit vs current |
| Disk | `iostat -xz 1` | `await`, `aqu-sz`, `%util`, r/s vs w/s |
| Disk | `iotop -oPa` | Which process is doing the I/O |
| Disk | `df -h; df -i` | Space full vs inodes full |
| Disk | `lsof +L1` | Deleted-but-open files holding space |
| Disk | `biolatency` (bcc) | Block latency distribution, not average |
| Network | `ss -s`, `ss -tanp` | State mix; CLOSE_WAIT = your fd leak |
| Network | `ip -s link` | Interface errors, drops, overruns |
| Network | `nstat -az \| grep Listen` | `ListenOverflows` — backlog too small |
| Network | `sar -n DEV 1` | Throughput vs link capacity |
| Network | `mtr -rwzbc 50 host` | Which hop loses packets |
| Network | `dig +stats` | DNS query time |
| Network | `conntrack -C` | Conntrack table exhaustion |
| Process | `strace -c -p PID` | Syscall time distribution |
| Process | `cat /proc/PID/wchan` | What a D-state task blocks on |
| Process | `lsof -p PID`, `/proc/PID/limits` | fd count vs NOFILE ceiling |
| Process | `py-spy` / `jstack` / `gdb` | Application-level stacks |

## What the interviewer is actually testing

- **That you have a method, not a list of commands.** USE, a 60-second triage, then depth on one resource. Anyone can memorize `iostat` flags; almost nobody structures the search.
- **That you define the problem before you debug it.** Which metric, which endpoint, since when, versus what baseline. Candidates who skip this debug the wrong box for twenty minutes.
- **That you know the classic misreads.** Load average includes D-state, `free` isn't free, iowait is an accounting artifact, `%util` lies on NVMe, CLOSE_WAIT is your bug. These are the traps that separate reading from experience.
- **That you'd think about containers and the cloud.** cgroup throttling, memory limits, steal time, conntrack — the modern failure modes, where the host metrics look fine and the workload is still starved.
