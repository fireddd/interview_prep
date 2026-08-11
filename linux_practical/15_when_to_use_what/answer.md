# When to use what

Every other file in this track teaches a tool. This one decides which tool you open first, and — more importantly — when to close it and open a different one. On-call performance is mostly routing. The person who is fast is not the person who knows more flags; it's the person who spends the first minute eliminating three-quarters of the search space.

## The routing question

Before typing anything, answer three questions. Out loud, in an interview. Silently, at 3am.

**1. Resource problem or logic problem?**
A resource problem means something is saturated or contended: CPU, memory, disk, network, file descriptors, a connection pool, a lock. It shows up in counters — utilization, saturation, errors — and scales with load. A logic problem means the code is doing the wrong thing: a bad deploy, a config flip, a poisoned cache, a retry storm, a feature flag. It does *not* correlate with load, and no amount of `iostat` will find it. The tell: if load dropped 50% and latency stayed bad, it's logic. Resource problems route to system tools. Logic problems route to diffs, deploy logs, and flag history.

**2. Steady-state or an event?**
Steady-state means "it has been like this for an hour and still is" — you can attach tools and observe it happening. An event means "it spiked at 14:32 for ninety seconds and recovered" — the thing you want to observe is gone. You cannot `perf record` the past. Events route to metrics, logs, and whatever you had already recorded: `dmesg`, `/var/log`, `sar` history, distributed traces, cgroup counters that only increment. If you find yourself running live tools to diagnose a spike that ended, you are looking at a healthy system and learning nothing.

**3. One host or the whole fleet?**

This is the question that changes everything, and the one people skip.

If one host out of 200 is slow, it is a host problem: bad disk, noisy neighbor, wedged process, degraded NIC, a cgroup that got misconfigured on that box. Log in. System tools are exactly right.

If all 200 are slow, it is almost never a host problem. Two hundred machines do not spontaneously develop the same kernel-level pathology at the same minute. Something *common* changed: a deploy, a config push, a dependency (database, cache, an upstream API), a traffic shift, a schema migration, a certificate, a DNS change. The right first move is the deploy timeline and the dashboards, not a shell. Running `strace` on one box while all 200 are slow is the classic wasted twenty minutes — you will find that the process is, indeed, waiting on the database, which you could have seen from a dashboard in five seconds.

The corollary: always check the *shape* of the badness across hosts before drilling into one. If it's uniform, go up a layer. If it's one host or one AZ or one instance type, go down.

## The decision tree

```
"Something is slow"
│
├─ Is it actually slow?  (compare to baseline; check the measurement path)
│  └─ Only the dashboard/one client is slow, server-side timings flat
│     → measurement artifact. Check clock skew, the metrics pipeline,
│       client-side DNS/TLS, monitoring agent CPU. STOP touching the server.
│
├─ Fleet-wide?
│  ├─ YES → deploy log, config/flag changes, upstream dependency health,
│  │        traffic volume, DB dashboard. Do NOT ssh yet.
│  └─ NO  → continue on the affected host(s)
│
└─ On the affected host: uptime; vmstat 1 5
   │
   ├─ CPU near 100%, low idle
   │  ├─ mostly %us (user)      → perf top / perf record -F 99 -g → flame graph
   │  ├─ mostly %sy (system)    → syscall churn: perf, or bpftrace on sys_enter
   │  ├─ mostly %si/%hi (irq)   → network/IRQ storm: /proc/interrupts, ethtool -S
   │  └─ high %st (steal)       → hypervisor/noisy neighbor. Not your code.
   │
   ├─ CPU idle but load average high
   │  ├─ many D-state procs     → blocked on I/O
   │  │   → iostat -xz 1 : await high, %util high  → disk saturated
   │  │                    await high, %util low   → device/backend latency
   │  │                    all flat                → it's NFS/network FS or
   │  │                                              a remote call, not disk
   │  └─ few D-state, many R    → runqueue contention: check nr_throttled,
   │                              cgroup CPU quota, or too many threads
   │
   ├─ CPU idle, load normal, latency bad → blocked on something not counted
   │  ├─ lock contention  → off-CPU profile (offcputime), thread dump,
   │  │                     /proc/PID/wchan, futex waits in perf sched
   │  ├─ network wait     → ss -tin (rtt, retrans), tcp retransmits,
   │  │                     connection pool saturation, upstream p99
   │  └─ queueing         → ss -lnt Recv-Q/Send-Q, app-level queue depth,
   │                        accept backlog overflow (nstat TcpExtListenDrops)
   │
   ├─ Memory pressure
   │  ├─ swap in/out active (si/so in vmstat)   → oversubscribed; find the hog
   │  ├─ free low but cache high, no swapping   → normal. Not your problem.
   │  ├─ PSI memory some/full rising            → real reclaim stall
   │  └─ OOM kills in dmesg                     → cgroup limit vs host OOM?
   │        cgroup → memory.max too low or a leak; host → total overcommit
   │
   └─ Containerized and none of the above fits
      → cgroup throttling. cpu.stat nr_throttled/throttled_usec,
        memory.events, io.stat. Throttling looks exactly like a slow app
        with an idle-looking host.
```

## Symptom → tool, at a glance

| Symptom | First command | If that shows | Then reach for |
|---|---|---|---|
| High p99 only, p50 fine | app metrics / trace percentiles | tail is in one endpoint | distributed trace for slow spans, then off-CPU profile of that path |
| High p99 only, p50 fine | `ss -tin` on the hot socket | retransmits or high rtt var | `nstat -az`, `tcpretrans`, check upstream/NIC |
| High latency everywhere | deploy timeline + dashboards | recent deploy | roll back first, diagnose from the artifact |
| High latency everywhere | upstream dependency dashboard | DB/cache p99 up | stop looking at hosts; it's downstream |
| CPU pinned at 100% user | `perf top -g` | one hot symbol | `perf record -F 99 -g -p PID` → flame graph |
| CPU pinned at 100% system | `perf record -e raw_syscalls:sys_enter` or `bpftrace` count | syscall storm | find the caller; check for busy-poll loops, `epoll` misuse |
| CPU high, `%st` nonzero | `vmstat 1` / `mpstat -P ALL` | steal > few % | hypervisor contention — migrate instance, not code |
| Load high, CPU idle | `ps -eo stat,wchan,comm \| grep ^D` | procs in D state | `iostat -xz 1`, then `biolatency`/`biosnoop` |
| Load high, CPU idle, no D state | `perf sched latency` or off-CPU profile | futex/lock waits | thread dump, `offcputime -df -p PID 30`, lock instrumentation |
| Memory climbing steadily | `smem` / `ps -eo rss --sort=-rss` | one RSS growing | heap profiler in-process; `memleak` (bcc) for native |
| Memory climbing, RSS flat | `cat /proc/meminfo`, `slabtop` | slab or page tables growing | kernel-side leak: dentry/inode cache, socket buffers |
| OOM kills | `dmesg -T \| grep -i oom` | "Memory cgroup out of memory" | container limit: `memory.max`, `memory.events`, right-size or fix leak |
| OOM kills | `dmesg -T \| grep -i oom` | global OOM, oom_score list | host overcommit — check total limits vs RAM, `vm.overcommit_memory` |
| Disk full | `df -h` then `df -i` | inodes exhausted, blocks fine | millions of small files — find the directory, not the big file |
| Disk full, `df` and `du` disagree | `lsof +L1` | deleted-but-open files | restart the holder; do not `rm` more |
| Disk slow | `iostat -xz 1` | `aqu-sz` high **and** `await` high (ignore `%util` on NVMe — see `05`) | genuinely saturated: find the writer with `iotop` / `biosnoop` |
| Disk slow | `iostat -xz 1` | `await` high, `%util` low | device-side latency (degraded disk, throttled EBS) — check `dmesg`, cloud IOPS credits |
| Connection refused | `ss -lnt \| grep PORT` | nothing listening | process is dead or bound to `127.0.0.1` not `0.0.0.0` |
| Connection refused | `ss -lnt` | listening, still refused | wrong netns/container port map; `nsenter -t PID -n ss -lnt` |
| Connection timeouts | `ss -s`, `nstat -az` | `ListenOverflows`/`ListenDrops` | accept backlog too small or app not accepting fast enough |
| Connection timeouts | `curl -w` / `mtr` | fails past a hop | routing/firewall — `iptables -L -n -v`, security groups, `conntrack -S` |
| Intermittent 5xx | app logs grouped by host | one host over-represented | that host: check its cgroup, disk, kernel messages |
| Intermittent 5xx | error rate vs deploy/canary | correlates with canary | it's the new build; roll back |
| Intermittent 5xx | `nstat -az \| grep -i drop` | conntrack table full | `nf_conntrack_max`, or stop tracking that traffic |
| Process hung | `cat /proc/PID/stack` and `wchan` | blocked in kernel | uninterruptible I/O — NFS, dying disk, kernel bug |
| Process hung | `strace -p PID` (briefly!) | stuck in one syscall | that's your answer; detach immediately |
| Process hung, userspace | `gdb -p PID` / language thread dump | deadlock across threads | lock ordering bug; capture the dump before killing |
| Process won't die (`kill -9` ignored) | `ps -o stat` | `D` state | it's in uninterruptible sleep — kill won't work until I/O completes or times out |
| Process won't die | `ps -o stat` | `Z` (zombie) | it's already dead; fix the parent's `wait()`, or kill the parent |
| Container restarting | `kubectl describe` / `docker inspect` exit code | 137 | OOMKilled → `memory.max` vs actual usage |
| Container restarting | exit code | 143 / liveness probe | probe timeout too tight, or app slow to respond under load |
| Throughput ceiling, CPU not maxed | `ss -s`, `ulimit -n`, `/proc/PID/limits` | fd or conn cap reached | raise limits, or find the pool that's sized too small |
| Throughput ceiling, one core pinned | `mpstat -P ALL 1` | single CPU at 100% in `%si` | IRQ not spread — RSS/RPS config, `ethtool -L` |
| Request queue growing | Little's Law: queue = arrival × latency | latency up, arrivals flat | it's a service-time problem, go back to the tree |
| Request queue growing | queue depth + concurrency limit | arrivals up, latency flat | it's a capacity problem — scale out or shed load |
| Everything looks fine but users complain | check the client path | DNS/TLS/CDN/mobile network | your server is not the problem; instrument the client |

## Tool selection principles

**Start with counters, not traces.** `vmstat`, `iostat`, `mpstat`, `ss -s`, `nstat`, `/proc/pressure/*` read numbers the kernel already maintains. They cost essentially nothing and they eliminate whole branches of the tree in seconds. `strace` and `perf record` produce per-event data and cost real overhead. Counters narrow, traces confirm. If you open a tracer before you've read a counter, you are guessing about where to point it.

**Measure before you change anything, and change one thing at a time.** Capture the current numbers first — you need them to know whether your fix worked, and to know what "normal" was when someone asks tomorrow. If you bump three sysctls and restart the service and it gets better, you have learned nothing and you now own a config change nobody can justify.

**Prefer in-kernel aggregation over per-event dumps on anything hot.** `strace` stops the process twice per syscall via ptrace; on a process doing 50k syscalls/sec it can slow the target by 10-100x, which either masks the problem or creates a new one. eBPF tools (`bpftrace`, `funclatency`, `biolatency`, `execsnoop`) aggregate into histograms in kernel space and hand you a summary. Same question, two orders of magnitude less perturbation. `strace` is fine on a process making three syscalls a minute, or when you already know the process is stuck and you just want the syscall name.

**Sampling tells you WHERE time goes; tracing tells you WHY one call was slow.** `perf record` at 99Hz over 30 seconds answers "which code paths consume CPU" — a distribution question. It will never explain why one specific request took 4 seconds. For that you need tracing: a distributed trace span, a `funclatency` histogram plus outlier capture, or `biosnoop` showing the exact 900ms I/O. Ask yourself which question you have before picking. "It's slow on average" is a sampling question. "This one request was slow" is a tracing question.

**On-CPU profiling misses blocked time.** If the flame graph is flat, shallow, or the process barely appears in it, that's not "no problem" — that's the process not being on CPU, which is exactly what latency from locks, I/O, and network waits looks like. Switch to off-CPU analysis: `offcputime` with stacks, `perf sched`, `/proc/PID/wchan`, or wall-clock profiling in your language runtime. Most latency bugs in service code are off-CPU bugs, and on-CPU profiling is the default, which is why people miss them.

**A tool that perturbs the target changes the answer.** `strace`, verbose/debug logging, synchronous log flushing, debug builds, and even very high-frequency `perf` sampling all add overhead. Under load, that overhead becomes the bottleneck and you end up diagnosing your own instrumentation. If enabling debug logging "fixes" or "worsens" the symptom, treat that as evidence about timing sensitivity, not as a measurement.

**If it's fleet-wide, go to dashboards and recent changes first.** Restated because it's the most common routing error. Fleet-wide symptoms have common causes: deploys, config, flags, dependencies, traffic. The shell tells you about one host. Use the shell when the badness is localized, or after you've narrowed a fleet-wide cause to something host-observable.

**Know when to stop.** Set a timer. If fifteen minutes of tooling hasn't narrowed the problem and users are affected, mitigate: roll back the last deploy, shed load, fail over, scale out, restart the wedged instance — but capture state first (`/proc/PID/stack`, a thread dump, a core, the last 5 minutes of metrics). Then diagnose from the artifacts with the pressure off. Diagnosis and mitigation are separate jobs and mitigation wins during an incident. Saying this in an interview is a strong signal; it's what actual senior on-call looks like.

## The 60-second, 5-minute, 30-minute budgets

**First 60 seconds — orient, don't drill.**
```
uptime                    # load trend: 1/5/15 tells you rising or recovering
dmesg -T | tail -50       # OOM, disk errors, link flaps, kernel gripes
vmstat 1 5                # r, b, si/so, us/sy/id/wa/st — the big split
mpstat -P ALL 1 3         # is it one core or all cores
iostat -xz 1 3            # await, %util, aqu-sz
free -m                   # and read cache correctly
df -h && df -i            # the dumbest cause, checked in one second
ss -s                     # socket totals, TIME-WAIT, orphans
pidstat -u -r -d 1 3      # per-process CPU / mem / IO in one view
```
Plus, in parallel and often *before* the shell: the deploy timeline and the top-level dashboard. Sixty seconds should end with a branch chosen, not a root cause.

**At 5 minutes — narrow within the chosen branch.**
- CPU: `perf top -g`, `pidstat -t` for per-thread, check cgroup `cpu.stat` for `nr_throttled`.
- I/O: `iotop -oPa`, `biolatency`, `biosnoop`, per-mount `iostat`, filesystem-level `fatrace`.
- Memory: `/proc/pressure/memory`, `smem -tk`, `slabtop -o`, cgroup `memory.stat` and `memory.events`.
- Network: `ss -tin` on real connections (rtt, cwnd, retrans), `nstat -az` deltas, `tcpretrans`, `conntrack -S`.
- Locks/blocked: `/proc/PID/stack`, `wchan` across threads, language-level thread dump.
- Containers: `cpu.stat`, `memory.events`, `io.stat`, `pids.current` vs `pids.max`.

**Willing to spend 30 minutes on — only after the branch is confirmed.**
- `perf record -F 99 -a -g -- sleep 30` → `perf script` → flame graph.
- Off-CPU profile: `offcputime-bpfcc -df -p PID 30` → off-CPU flame graph. Do **not** pass `-K` here: it keeps kernel stacks only, throwing away the userspace frames that tell you *which* lock and *which* caller.
- `tcpdump -i any -s 128 -w /tmp/cap.pcap 'port 5432'` for 30-60s, analyze offline. Bounded size, bounded time, never open-ended on a busy interface.
- Core dump or full thread dump for a hung process, then kill it and analyze the corpse.
- `bpftrace` one-liner tailored to the hypothesis (latency histogram on one function, argument distribution on one syscall).

The budget structure is itself the point: escalating cost, each stage justified by the previous stage's result.

## Interview framing

The structure that scores, in order:

1. **Restate the symptom precisely.** "p99 on the checkout endpoint went from 80ms to 900ms starting at 14:00; p50 unchanged." Vague symptom, vague answer.
2. **Ask the three routing questions.** Resource or logic. Steady-state or event. One host or fleet. Ask them of the interviewer — they're usually holding the answer and waiting to see if you ask.
3. **Name your first three commands and what each rules out.** Not a list of commands: a list of *eliminations*. "`vmstat 1` — if idle is near zero we're CPU-bound and I go to `perf`; if `b` is high and `wa` is up we're I/O-blocked and I go to `iostat -xz`; if both look fine, it's off-CPU wait and I go to socket stats and thread state." That sentence is the whole interview.
4. **Branch on the answer they give you.** Then repeat: next command, what it rules out.
5. **Say when you'd stop and mitigate**, and what you'd capture first.

Two failure modes to avoid explicitly:

- **The command list.** Reciting `top`, `htop`, `vmstat`, `iostat`, `sar`, `strace`, `perf`, `tcpdump`, `netstat`… with no ordering and no branching. It reads as memorized, and it tells the interviewer nothing about how you think. One command with a stated hypothesis beats twenty names.
- **The premature root cause.** "Sounds like a memory leak, I'd bump the heap." You've now committed to a branch before gathering anything, and if you're wrong the rest of the answer is wasted. State hypotheses as things to *test*, not as conclusions.

A third, subtler one: don't skip the boring checks because they feel beneath you. `df -h` and `dmesg` find real incidents constantly, and skipping them to talk about eBPF reads as showing off.

## Anti-patterns

- **`strace` on a hot production process.** ptrace overhead can slow the target 10-100x and turn a latency problem into an outage. Use `bpftrace`/bcc aggregation, or attach for two seconds and detach.
- **`kill -9` as the first response.** It destroys the state you needed and skips cleanup — no flush, no unlock, no graceful drain, sometimes corrupt data or orphaned resources. Try `SIGTERM`, capture `/proc/PID/stack` and a thread dump, *then* escalate. And note that `-9` does nothing at all to a `D`-state process.
- **Restarting before capturing state.** The restart fixes the symptom and destroys the evidence, and you get the same page next week with nothing new to work from. Thirty seconds of capture buys you the whole postmortem.
- **`echo 3 > /proc/sys/vm/drop_caches` as a fix.** It makes `free` look better and makes the system slower by throwing away useful page cache. Cache is not leaked memory. This is a debugging tool for benchmark reproducibility, not a remedy.
- **Reading averages when the complaint is about tails.** Mean latency hides p99 completely; a 1% pathology is invisible in an average and is the entire user complaint. Same for `iostat` averages over a 10s interval hiding 2-second stalls. Use percentiles and histograms.
- **Tuning sysctls without a measurement.** Raising `somaxconn`, `nf_conntrack_max`, or TCP buffer sizes from a blog post, with no counter showing that limit being hit, adds unexplainable config and usually changes nothing. Find the incrementing counter first.
- **Blaming the network without evidence.** "It's the network" is the default guess and is usually wrong. Evidence looks like: retransmit counters climbing, `mtr` loss at a specific hop, `ss -tin` rtt inflation, NIC error counters in `ethtool -S`. Latency alone is not evidence — a slow database over a healthy network looks identical from the client.
- **Drilling into one host during a fleet-wide event.** Repeated a third time because it's the highest-cost mistake on this list. Check the shape across hosts before you `ssh`.
- **Trusting a single sample.** One `top` snapshot, one `curl`, one 1-second `iostat`. Watch for at least a few intervals; transient values look like root causes.
