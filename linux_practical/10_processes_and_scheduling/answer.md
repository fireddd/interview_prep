# Processes and scheduling

## Process creation: fork, exec, clone, vfork, posix_spawn

### The three primitives

`fork()` duplicates the calling process. The child gets a copy of the address space, the file descriptor table, signal dispositions, and the current working directory. It returns twice: `0` in the child, the child's PID in the parent.

`execve()` does not create a process. It replaces the current process image — text, data, heap, stack — with a new program, keeping the PID, the parent, open file descriptors (unless `FD_CLOEXEC`), and most of the process's kernel-side identity.

`clone()` is the real syscall. Both `fork()` and `pthread_create()` are thin wrappers over it, differing only in flags:

```bash
# fork ≈ clone(SIGCHLD)
# pthread_create ≈ clone(CLONE_VM|CLONE_FS|CLONE_FILES|CLONE_SIGHAND|CLONE_THREAD|CLONE_SYSVSEM|CLONE_SETTLS|...)
strace -f -e trace=clone,clone3,execve ./myprog
```

The kernel has no separate concept of "thread". It schedules `task_struct`s. A thread is a task that shares `mm_struct` (address space) with its peers and shares a thread group ID (the TGID, which userspace calls the PID).

### Copy-on-write, and why fork still fails

`fork()` does not copy pages. It marks every writable page read-only in both parent and child and bumps refcounts; the first write faults and copies that page. So forking a 100 GB process copies almost no data.

It still costs, and can still fail:

- **Page tables are copied eagerly.** Copy-on-write shares the *pages*, not the *page tables*. A 100 GB RSS at 4 KiB pages is ~25 M PTEs, ~200 MB of page-table memory to walk and duplicate. That is real CPU time (hundreds of milliseconds) and real memory, and it happens with `mmap_lock` held.
- **Overcommit.** With `vm.overcommit_memory=2` (strict), the kernel accounts the child's would-be commit charge and refuses. Even with the default heuristic mode (`0`), a fork of a huge process can trip the heuristic and return `ENOMEM` on a box with free RAM. This is the classic "I have 200 GB free and `fork()` returned ENOMEM" — Redis background-save hits it constantly.
- **Fork storms.** Every COW fault after the fork is a minor fault plus a memcpy; a write-heavy parent can effectively re-materialize its whole heap.

```bash
sysctl vm.overcommit_memory vm.overcommit_ratio
grep -E 'Commit' /proc/meminfo
```

### Why posix_spawn and vfork exist

The common pattern is `fork()` immediately followed by `execve()` — the entire copied address space is thrown away microseconds later. In a large process that page-table copy is pure waste.

- `vfork()` suspends the parent and lets the child *borrow* the parent's address space; no page tables are copied. The child may only `_exit()` or `exec()`. It is fast and dangerous.
- `posix_spawn()` is the sane wrapper: glibc implements it with `clone(CLONE_VM|CLONE_VFORK)` and does the fd redirection/signal reset in the child before exec'ing. Constant time regardless of parent size.
- Java's `ProcessBuilder` and Go's `os/exec` use `posix_spawn`/`vfork` for exactly this reason.

The other reason to avoid `fork()` in big services: the child inherits every fd, every lock in whatever state it was in, and only the forking thread — a `malloc` in the child of a multithreaded process can deadlock on a mutex held by a thread that no longer exists. Only async-signal-safe calls are legal between `fork` and `exec`.

## Process states

```bash
ps -eo pid,tid,stat,wchan:24,pcpu,comm --sort=-pcpu | head -30
```

| STAT | Meaning | Operational read |
|---|---|---|
| `R` | Running or runnable (on a run queue) | Consuming CPU or waiting for it |
| `S` | Interruptible sleep | Waiting on something, wakes on signal — normal idle |
| `D` | **Uninterruptible sleep** | Blocked in kernel, usually I/O — the alarm bell |
| `T` | Stopped (SIGSTOP/SIGTSTP) or traced (`t`) | Someone suspended it, or a debugger is attached |
| `Z` | Zombie / defunct | Exited, parent hasn't reaped it |
| `I` | Idle kernel thread | Ignore in load debugging (since 4.2, not counted in load) |

Modifiers: `<` high priority, `N` low priority (niced), `L` has pages locked, `s` session leader, `l` multi-threaded, `+` foreground process group.

### D state is the top diagnostic

A `D`-state task is inside the kernel in an uninterruptible wait. **It cannot be killed — `SIGKILL` is queued but not delivered until the wait completes.** `kill -9` doing nothing is the signature. Causes, in order of likelihood: a hung NFS mount, a dying disk with long retries, a saturated device queue, a stuck FUSE daemon, a blocked cgroup writeback, or a kernel bug.

Find out *where* it is stuck:

```bash
ps -eo pid,stat,wchan:32,comm | awk '$2 ~ /D/'
cat /proc/<PID>/wchan            # kernel function it is sleeping in
cat /proc/<PID>/stack            # full kernel stack (needs root, CONFIG_STACKTRACE)
cat /proc/<PID>/status | grep -i sig
dmesg -T | tail -50              # "task X blocked for more than 120 seconds"
```

`hung_task_timeout_secs` (default 120) is what produces those dmesg splats. Some newer waits use `TASK_KILLABLE` (state `D` but SIGKILL *does* work) — NFS added this precisely because unkillable stuck mounts were so painful.

## Zombies and orphans

A **zombie** is a child that has exited but whose parent has not called `wait()`/`waitpid()`. The kernel has already freed its memory, fds, and everything else; all that remains is the entry in the process table holding the exit status and the PID. A zombie consumes no CPU and no memory beyond a `task_struct` — but it holds a PID slot, and `kernel.pid_max` is finite.

You cannot kill a zombie. It is already dead. The fix is the parent:

```bash
ps -eo pid,ppid,stat,comm | awk '$3 ~ /Z/'
kill -CHLD <PPID>          # nudge; only helps if the parent has a working handler
# if that fails, kill/restart the parent — the zombies reparent to PID 1 and init reaps them
```

Correct parent behaviour is either a `SIGCHLD` handler that loops `waitpid(-1, &st, WNOHANG)` until it returns ≤ 0, or `signal(SIGCHLD, SIG_IGN)` / `SA_NOCLDWAIT` to have the kernel auto-reap.

An **orphan** is a live child whose parent died. It is reparented — to PID 1, or to the nearest ancestor marked with `prctl(PR_SET_CHILD_SUBREAPER)` (this is how systemd and container runtimes track service trees). Init's job is to `wait()` in a loop, which is why a container whose PID 1 is your app rather than a real init accumulates zombies: your app never reaps the grandchildren it inherits. That's what `docker run --init` / `tini` fixes.

A zombie *flood* is always a parent bug: a fork-per-request server that never reaps. It ends with `fork()` returning `EAGAIN` when PIDs or `RLIMIT_NPROC` run out.

## Load average

The most misunderstood number in Linux.

```bash
cat /proc/loadavg       # 1min 5min 15min running/total lastpid
uptime
```

Three things people get wrong:

1. **It is not CPU utilization.** On Linux, load counts tasks in state `R` (running or runnable) **plus tasks in state `D` (uninterruptible sleep)**. This was a deliberate 1993 change by Matthias Urlichs, merged by Linus, so the number reflected total system demand rather than CPU demand alone. Consequence: **a load of 40 with 95% idle CPU means I/O, not CPU.** A dying disk or a hung NFS server will drive load to hundreds while the box is bored.
2. **It is an exponentially damped moving average**, sampled roughly every 5 seconds, with 1/5/15-minute time constants. It is not a mean over the interval — it is EWMA, so it lags. Compare the three numbers for direction: 1min ≫ 15min means the problem is arriving; 1min ≪ 15min means it is clearing.
3. **It is not normalized by core count.** Load 8 on 8 cores is saturated; on 64 cores it is 12% busy. Always divide by `nproc`.

### PSI is the better metric

Pressure Stall Information (kernel 4.20+) reports the *percentage of wall time tasks were stalled* on each resource, which is what you actually care about, and it is per-resource and cgroup-aware:

```bash
cat /proc/pressure/cpu /proc/pressure/io /proc/pressure/memory
# some avg10=12.3 avg60=8.1 avg300=3.2 total=...   <- at least one task stalled
# full avg10=...                                    <- ALL non-idle tasks stalled
cat /sys/fs/cgroup/<slice>/cpu.pressure             # per-cgroup, works in containers
```

`some` = some work is delayed. `full` = nothing is progressing. Rising `io.some` with flat `cpu.some` disambiguates the exact case load average conflates. This is what Facebook/Meta built `oomd` on.

## CFS, EEVDF, and the real-time classes

### The fair-share model

CFS (2.6.23 through 6.5) had no fixed timeslice. Each task carried a **virtual runtime** (`vruntime`) — actual runtime scaled by the task's weight — and the scheduler always ran the task with the smallest `vruntime`, kept in an rbtree. Tuning knobs:

```bash
sysctl -a | grep '^kernel.sched'
# kernel.sched_latency_ns          target period to run every runnable task once (~6-24ms)
# kernel.sched_min_granularity_ns  floor on a slice, prevents switch thrashing
# kernel.sched_wakeup_granularity_ns  how much better a waker must be to preempt
# kernel.sched_migration_cost_ns   how "hot" a task is considered for cache affinity
```

On many distros these live under `/sys/kernel/debug/sched/` rather than sysctl.

**`nice` is a weight, not a priority.** Each nice level is ~1.25× CPU share; nice −20 to +19 spans `sched_prio_to_weight[]` from 88761 down to 15 — roughly **1:5900**, not the 1:1000 often quoted. Two tasks at nice 0 and nice 5 do not queue-jump; they get roughly 3:1 of CPU. `cpu.weight` / `cpu.shares` in cgroups is the same mechanism at group granularity.

### EEVDF (Linux 6.6+)

EEVDF — Earliest Eligible Virtual Deadline First — replaced CFS's core picking logic in 6.6. Each task accumulates **lag**: positive lag means it is owed CPU, negative means it has overrun its share. A task is *eligible* when its lag ≥ 0; among eligible tasks the scheduler picks the **earliest virtual deadline**, where deadline = eligible time + request size (slice). This gives latency-sensitive tasks (short, frequent slices) better wakeup latency without needing the wakeup-preemption heuristics CFS accumulated, and it let the scheduler drop most of CFS's tunables rather than reinterpret them. Get this the right way round: 6.6 **removed** `sched_latency_ns`, `sched_min_granularity_ns` and `sched_wakeup_granularity_ns`, replacing them with a single `sysctl_sched_base_slice` (`/sys/kernel/debug/sched/base_slice_ns`, default 3 ms). Per-task slice hints via `sched_setattr()`'s `sched_runtime` for `SCHED_NORMAL` landed later still, in **6.12**. Practically: same fairness model, better tail latency, and several CFS tunables became no-ops or moved.

### Real-time classes

```bash
chrt -p <PID>                       # show policy and priority
chrt -f 50 ./latency_sensitive      # SCHED_FIFO prio 50
chrt -r 50 ./thing                  # SCHED_RR — FIFO plus a round-robin quantum
```

- `SCHED_FIFO`: runs until it blocks or yields. Priorities 1–99, always beat every `SCHED_OTHER` task.
- `SCHED_RR`: FIFO with a timeslice among equal priorities (`/proc/sys/kernel/sched_rr_timeslice_ms`).
- `SCHED_DEADLINE`: EDF/CBS — you declare runtime/deadline/period and the kernel admission-controls it. Outranks FIFO.
- `SCHED_IDLE` / `SCHED_BATCH`: below normal; batch disables wakeup preemption for throughput work.

**A runaway SCHED_FIFO thread that spins without blocking will monopolize its CPU and can wedge the box** — you cannot even get a shell scheduled to kill it. The only safety net is RT throttling:

```bash
sysctl kernel.sched_rt_period_us    # 1000000
sysctl kernel.sched_rt_runtime_us   # 950000 -> RT capped at 95% per period
```

Setting `sched_rt_runtime_us=-1` (common in "low-latency tuning" guides) removes that net. That is the trap question.

## Context switches

```bash
grep ctxt /proc/<PID>/status
# voluntary_ctxt_switches:    182344
# nonvoluntary_ctxt_switches: 41
vmstat 1        # 'cs' = system-wide switches/sec, 'in' = interrupts/sec
pidstat -w 1    # cswch/s and nvcswch/s per task
pidstat -wt 1   # per thread
```

- **Voluntary** — the task gave up the CPU: blocked on I/O, a lock, a socket read, a sleep. High and rising voluntary switches with low CPU = the task is waiting on something external.
- **Involuntary (nonvoluntary)** — the scheduler preempted it: its slice expired or a higher-priority task woke. High involuntary switches = **CPU contention**, more runnable work than cores.

That distinction is the whole answer to "is my latency from waiting on I/O or waiting for a CPU?"

Cost: the switch itself is ~1–3 µs of direct work (register save/restore, `switch_mm`, possibly a TLB flush — and with KPTI, CR3 writes on every user/kernel transition). The *indirect* cost is larger and invisible in the number: L1/L2/LLC and TLB working set is evicted by the incoming task, and the outgoing task refaults it all back in. Tens of microseconds of degraded IPC is normal. This is why a 100k cs/sec box can look "idle" but perform terribly, and why pinning and batching pay off.

## Run queue latency — the metric that actually shows CPU starvation

Utilization tells you cores are busy; it does not tell you your task waited. **Run queue latency** is the time from a task becoming runnable to it actually getting a CPU. That is the number that maps to your p99.

```bash
runqlat 10 1              # bcc: histogram of scheduler wait, microseconds
runqlat -m -P 5           # per-process, milliseconds
runqlen 5                 # run queue length sampled per-CPU
runqslower 10000          # print any task that waited >10ms
bpftrace -e 'tracepoint:sched:sched_switch { @[args->prev_comm] = count(); }'
```

Without eBPF, `/proc/schedstat` (and `/proc/<PID>/schedstat`) gives cumulative fields: time on CPU (ns), **time waiting on the run queue (ns)**, and timeslices run. Delta the second field over an interval and divide by the third to get mean wait per slice. `/proc/<PID>/sched` shows `se.statistics.wait_sum`/`wait_max` when `CONFIG_SCHEDSTATS` is on (`sysctl kernel.sched_schedstats=1`).

A box at 60% CPU with a 40 ms p99 runqlat is starved — usually by cgroup CPU throttling, an unbalanced NUMA/affinity setup, or bursty arrivals. Check throttling explicitly:

```bash
cat /sys/fs/cgroup/<path>/cpu.stat   # nr_throttled, throttled_usec  (v2)
cat /sys/fs/cgroup/cpu/<path>/cpu.stat  # nr_throttled, throttled_time (v1)
```

Nonzero and climbing `nr_throttled` with mid CPU utilization is the classic Kubernetes CFS-quota latency bug.

## Threads vs processes

Same `clone()` underneath; only the flags differ.

**Shared by threads in a process:** address space (`CLONE_VM`), file descriptor table (`CLONE_FILES`), filesystem info/cwd (`CLONE_FS`), signal handlers (`CLONE_SIGHAND`), PID/TGID, and the memory cgroup.
**Private to each thread:** stack, registers/instruction pointer, TID, `errno` (via TLS), signal mask, scheduling priority and affinity, and kernel stack.

Practical consequences: threads communicate through memory with no serialization but need locks; processes are isolated so a segfault takes down one worker, not all of them (nginx and PostgreSQL both exploit this). Threads are cheaper to create (~10–20 µs vs ~100+ µs for fork+exec) but not free.

Python's GIL means CPython threads never execute bytecode in parallel — use `multiprocessing`/subinterpreters for CPU-bound work, threads only for I/O-bound. (3.13+ has an opt-in free-threaded build; assume the GIL unless told otherwise.)

Thread-per-connection costs ~8 MB of virtual stack each plus a context switch per event; it dies around 10k connections. An event loop (epoll + a small worker pool sized to cores) keeps concurrency in userspace data structures instead of the run queue. The modern middle ground is N event loops pinned one per core with `SO_REUSEPORT`.

## CPU affinity and NUMA

```bash
taskset -pc 0-3 <PID>            # pin to CPUs 0-3
taskset -c 4 ./prog
numactl --hardware               # nodes, cores per node, node distances
numactl --cpunodebind=0 --membind=0 ./prog
numastat -p <PID>                # per-node hits/misses for this process
lscpu | grep -i numa
cat /proc/<PID>/status | grep -i cpus_allowed_list
```

On a multi-socket box, memory attached to a remote node costs roughly 1.5–2× the latency and shares limited interconnect bandwidth. Linux allocates first-touch on the node of the thread that touches the page, so *where you initialize memory determines where it lives* — a common bug is a single init thread faulting in a heap that all workers then access remotely. `numa_balancing` (`sysctl kernel.numa_balancing`) migrates pages at runtime to fix this, at the cost of NUMA hinting faults.

Pinning helps latency-sensitive work: stable cache, no migrations, no cross-node access. Done naively it hurts:

- Pinning to a busy CPU while others idle destroys throughput — the scheduler can no longer load-balance you.
- Pinning without also binding memory leaves you with remote allocations.
- Pinning to sibling hyperthreads means two "cores" sharing one physical core's execution units.
- Isolation for RT work is `isolcpus=` / `nohz_full=` plus IRQ affinity, not just `taskset`.

## Priority inversion and the thundering herd

**Priority inversion:** a low-priority task holds a lock a high-priority task needs, and a medium-priority task preempts the low one — so the high-priority task is blocked indefinitely by an unrelated medium task. This is the Mars Pathfinder bug. Fixes: priority inheritance (`PTHREAD_PRIO_INHERIT`, `futex` `FUTEX_LOCK_PI`) so the holder temporarily inherits the waiter's priority, or priority ceilings.

**Thundering herd:** N waiters are woken for one available resource; one wins, N−1 burn a context switch and go back to sleep. Classic on a shared `accept()` (fixed by `EPOLLEXCLUSIVE` and `SO_REUSEPORT`) and on a `pthread_cond_broadcast` where `signal` would do. Also the cache-stampede pattern at the application layer.

**Futex** is the primitive under both. A glibc mutex is a word in user memory manipulated with atomic compare-and-swap. **In the uncontended case there is no syscall at all** — lock and unlock are a few nanoseconds of atomic instruction. Only on contention does the loser call `futex(addr, FUTEX_WAIT, expected)` to sleep in the kernel, and only a contended unlock calls `FUTEX_WAKE`. That is why "lock overhead" measured in a microbenchmark with no contention looks free and then falls off a cliff under load, and why `strace` shows an idle-looking process suddenly exploding in `futex` calls.

```bash
strace -c -f -p <PID>                       # futex dominating = lock contention
perf lock record ./prog && perf lock report
bpftrace -e 'tracepoint:syscalls:sys_enter_futex { @[ustack] = count(); }'
```

## Debugging playbook: "the box has high load"

Goal: separate **CPU-bound**, **I/O-bound (D state)**, and **throttled/starved** in under two minutes.

```bash
# 1. What is the load, and is it per-core high?
uptime; nproc
# load / nproc  > 1 means demand exceeds cores IF the load is CPU load

# 2. Is the CPU actually busy? Where?
vmstat 1 5
#   r  = runnable queue length -> if r >> nproc, it IS CPU
#   b  = blocked (D state)     -> if b is high and r is low, it is I/O
#   us/sy/wa/st: high wa = I/O wait, high sy = kernel, HIGH st = STOLEN (noisy neighbour/hypervisor)
mpstat -P ALL 1 3               # per-core: is one core pegged (single-threaded bottleneck)?
```

```bash
# 3. Split the load: count R vs D
ps -eo stat= | awk '{s=substr($1,1,1); c[s]++} END {for (k in c) print k, c[k]}'
```

```bash
# 4a. If R dominates -> CPU-bound. Find who and why.
top -H -b -n1 | head -25            # per-thread
pidstat -u 1 3
perf top -g                          # where the cycles go, kernel + user
perf record -F 99 -a -g -- sleep 20; perf report --stdio
```

```bash
# 4b. If D dominates -> I/O-bound. Find what and where.
ps -eo pid,stat,wchan:32,comm | awk '$2 ~ /D/'
cat /proc/<PID>/stack
iostat -xz 1 5                       # %util, await, aqu-sz per device
biolatency 10 1; biosnoop            # bcc: per-IO latency and issuer
mount | grep nfs; nfsstat -c         # hung NFS is the #1 cause
dmesg -T | grep -Ei 'blocked|i/o error|nfs|timeout'
```

```bash
# 5. Neither? You are starved, throttled, or stolen.
cat /proc/pressure/cpu /proc/pressure/io /proc/pressure/memory
cat /sys/fs/cgroup/<path>/cpu.stat | grep -E 'throttled'   # CFS quota throttling
runqlat 10 1                                               # real scheduler wait
vmstat 1 | awk '{print $NF}'                               # 'st' steal time > 0 = hypervisor
grep -E 'MHz|scaling' /proc/cpuinfo; turbostat --quiet     # thermal/freq capping
```

```bash
# 6. Memory pressure masquerading as CPU/IO
free -g; sar -B 1 3                  # major faults, pgscan -> swapping/reclaim
cat /proc/pressure/memory
dmesg -T | grep -i 'oom\|killed process'
```

Decision table: `r >> nproc` → CPU. `b > 0` + `wa` high + D-state tasks → I/O. Low utilization + high `runqlat` + `nr_throttled` climbing → cgroup quota. Low utilization + high `st` → hypervisor/noisy neighbour. High `sy` → syscall or lock storm, go to `perf` / `strace -c`. High `si`/`so` or major faults → memory.

## Questions you'll actually get

**"Load average is 40 on a 16-core box but `top` shows 90% idle. What's going on?"**
*Checking:* that you know Linux load includes D-state (uninterruptible I/O), so this is almost certainly blocked I/O — not CPU pressure.

**"A process is stuck and `kill -9` does nothing. Why, and what do you do?"**
*Checking:* that you describe the mechanism correctly — a `D`-state task can have signals *recorded as pending*, it just never returns to userspace to act on them (and `TASK_KILLABLE` waits are the exception that does take SIGKILL). You diagnose with `wchan`/`/proc/PID/stack` and fix the underlying I/O (NFS, disk), not the process.

**"What actually happens when you call `fork()` on a process using 100 GB of RAM?"**
*Checking:* copy-on-write vs the eager page-table copy, and that overcommit settings can make it fail with `ENOMEM` on a box with free memory.

**"Why does `posix_spawn` exist when we already have fork+exec?"**
*Checking:* you understand the wasted address-space/page-table duplication, and the async-signal-safety hazards of forking a multithreaded process.

**"I have 5,000 zombie processes. How do I kill them?"**
*Checking:* that you know you can't — they're already dead; the bug is the parent not calling `wait()`, and PID exhaustion is the real risk.

**"What's the difference between voluntary and involuntary context switches, and what does each tell you?"**
*Checking:* voluntary = blocking on I/O or a lock; involuntary = preemption under CPU contention. This is the fastest triage split there is.

**"Explain `nice`. If I set one process to nice 0 and another to nice 10, what's the CPU split?"**
*Checking:* nice is a weight (~1.25× per level), not a strict priority — you get a ratio, not starvation.

**"What replaced CFS, and what changed?"**
*Checking:* EEVDF in 6.6 — eligibility via lag plus earliest virtual deadline, aimed at wakeup latency. Currency signal.

**"Utilization is 55% but our p99 is terrible. Where do you look?"**
*Checking:* run queue latency (`runqlat`, `/proc/schedstat`), cgroup CPU throttling (`nr_throttled`), steal time, and per-core imbalance — not the aggregate average.

**"What's the difference between a thread and a process in Linux?"**
*Checking:* both are `task_struct`s created by `clone()`; the answer is a flags list — shared address space and fd table, private stack/registers/TID.

**"A `SCHED_FIFO` thread starts spinning. What happens to the machine?"**
*Checking:* it starves everything on that CPU including your shell; RT throttling (`sched_rt_runtime_us`) is the only guardrail, and tuning guides often disable it.

**"Why does an uncontended mutex cost ~20 ns but a contended one cost microseconds?"**
*Checking:* futex — uncontended lock/unlock is a userspace atomic with no syscall; contention means `FUTEX_WAIT`/`FUTEX_WAKE` and a context switch.

**"You `taskset` a latency-sensitive service to 4 cores and throughput drops. Why?"**
*Checking:* the scheduler can no longer load-balance it, you may have picked hyperthread siblings, and pinning CPUs without `--membind` leaves remote NUMA allocations.

**"How would you tell CPU pressure from memory pressure from I/O pressure in one command?"**
*Checking:* PSI — `/proc/pressure/{cpu,io,memory}`, `some` vs `full`, and that it works per-cgroup where load average doesn't.
