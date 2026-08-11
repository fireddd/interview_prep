# More incident scenarios

Ten more vague reports. Same five-part treatment as `../12_incident_scenarios/answer.md`.
The questions are the graded part — an interviewer is watching whether you narrow the
space before you touch a keyboard.

---

## 1. "A process is stuck and `kill -9` does nothing."

**The report.** "There's a process on box-7 that's wedged. We tried `kill -9`, tried it
as root, it's still in the process table. Can you get rid of it? We need the box back."

**Questions you ask first.**
- What does `ps` show for its state column — `D`, `Z`, or `R`?
- What is the process doing — reading a mount, writing to a device, talking to a FUSE
  filesystem, a container overlay?
- Is anything else on the box also wedged, or only this one process?
- Is there an NFS/iSCSI/EBS mount involved, and is the server behind it healthy?
- Does the box still need to serve traffic, or can we drain and reboot it?

**How you narrow it.**
- `ps -eo pid,stat,wchan:32,comm | grep -v ' S'` — `D` means uninterruptible sleep, `Z`
  means the parent never reaped it (a very different problem: the process is already
  dead, you need to kill or restart the parent). `wchan` names the kernel function it is
  blocked in.
- `cat /proc/PID/stack` — the kernel stack. `nfs_wait_bit_killable`, `io_schedule`,
  `wait_on_page_bit` each point at a different layer.
- `dmesg -T | tail -50` — `nfs: server X not responding`, `blk_update_request: I/O
  error`, `EXT4-fs error`, SCSI resets. This is usually the answer outright.
- `cat /proc/PID/io`, `ls -l /proc/PID/fd` — which file or socket it is stuck on.
- `mount | grep nfs`, then `stat` the mountpoint from another shell. If that hangs too,
  the mount is the problem, not the process.

**Likely causes, ranked.**
1. **Hung NFS/network mount** — `wchan` mentions `nfs`, `dmesg` shows "server not
   responding", other processes touching the same mount hang identically.
2. **Failing local disk or degraded EBS volume** — I/O errors in `dmesg`, `iostat -x 1`
   shows `await` in the seconds and near-zero throughput.
3. **Zombie, not stuck** — state `Z`; signals to it are meaningless, the parent must reap.
4. **FUSE daemon dead** — the userspace filesystem process died, leaving requests
   unanswered forever.
5. **Kernel bug / driver deadlock** — rare, diagnosed by elimination and a stack that
   makes no other sense.

**The staff-level answer.** Blast radius first: `D` state processes count toward load
average, so load looks catastrophic while CPU is idle — check whether the box is actually
failing requests or just looking bad. The key fact is that `kill -9` usually cannot work:
signals are delivered when a task returns to userspace, and a task in uninterruptible sleep
never does.

Say the exception out loud, because it is what separates a memorised answer from a real one.
Linux has *two* uninterruptible states. Classic `TASK_UNINTERRUPTIBLE` ignores everything
including SIGKILL. `TASK_KILLABLE` — added in 2.6.25 precisely because hung NFS mounts were
unkillable — blocks ordinary signals but *does* accept a fatal one. You can read which you
are in straight off the stack: a `wchan` ending in `_killable`, like the
`nfs_wait_bit_killable` in step 3 above, means SIGKILL **will** land. A plain `io_schedule`
under a block-device path generally will not.

So: try `kill -9` first and watch the stack. If the frame is a killable wait, the process
dies. If it doesn't, your options are to make the I/O complete (restore the NFS server,
`umount -f` / `umount -l`, fail the device so the kernel returns `EIO`), or reboot.
Mitigate by draining box-7 out of the load balancer immediately and letting it sit — do
not let a stuck box keep taking traffic while you investigate. Detectable sooner with an
alert on count of `D`-state processes and on `dmesg` I/O errors, not just on load average.
Prevention: mount network filesystems with `soft` and a bounded `timeo`/`retrans` where the
workload tolerates the risk of a short read turning into an I/O error, or stop putting hard
NFS dependencies in the request path at all. Do **not** reach for `intr` — it has been a
no-op on Linux since 2.6.25, kept only so old fstabs don't fail to parse. The kernel change
that retired it is the same one that introduced `TASK_KILLABLE` above: killable waits made
`intr` unnecessary.

---

## 2. "Throughput plateaus at exactly the same number no matter how many workers we add."

**The report.** "We scaled from 10 workers to 40. Throughput went from 2,000 rps to
2,000 rps. Latency went up. CPU is fine everywhere. What are we missing?"

**Questions you ask first.**
- Is it *exactly* flat, or flat-ish? A hard number like 2,000 or 1,024 is a clue in itself.
- Where is the extra latency accumulating — queue wait in the app, or downstream response
  time?
- What is between the workers and the data store: a connection pool, a proxy, a sidecar?
- Did the plateau move at all between 10 and 40 workers, or was it identical at 20 too?
- Is there a rate limit or quota on any downstream service or API?

**How you narrow it.**
- Plot throughput vs worker count. Flat means a shared constraint; a *declining* curve
  means contention on top of the constraint.
- Check pool config: max connections, max in-flight, semaphore permits. If max pool is 32
  and each query takes 16 ms, your ceiling is ~2,000/s by arithmetic. Do that arithmetic
  out loud — interviewers love it.
- `ulimit -n`, `cat /proc/PID/limits`, `ss -s` — fd exhaustion caps concurrent sockets.
- `cat /sys/fs/cgroup/cpu.max` — a cgroup quota of `200000 100000` is 2 CPUs regardless of
  how many threads you start; confirm with `cpu.stat` `throttled_time` climbing.
- Downstream: look for 429s, or a suspiciously constant response rate from the dependency.
- If none of the above: profile for a global lock — one mutex, one GIL, one single-threaded
  event loop, one shared logger.

**Likely causes, ranked.**
1. **Connection pool / semaphore ceiling** — the number matches pool size × 1/latency, and
   queue-wait time rises linearly with workers.
2. **Downstream rate limit or its own saturation** — 429s, or downstream latency rising
   while its throughput stays pinned.
3. **cgroup CPU quota** — `throttled_time` increasing; host CPU looks idle because you are
   capped, not busy.
4. **Single-threaded bottleneck or global lock** — one thread at 100% while the rest idle.
5. **fd / ephemeral port limits** — `EMFILE` in logs, or `ss -s` flat at a round number.

**The staff-level answer.** The shape *is* the diagnosis: a flat ceiling under increasing
offered load means a hard limit, and hard limits are configured, not emergent. Adding
workers past the ceiling is strictly harmful — it converts a queue you can't see into
latency your users can. Mitigate by scaling *back* to just above the knee so latency drops,
then raise the actual limit once you have identified it. Detectable sooner by exporting
saturation metrics for every pool and semaphore (in-use / max, plus wait time), which is
the USE method's "utilization and saturation" applied to software resources rather than
hardware. Prevention: load-test to the knee before shipping and record the ceiling as a
documented capacity number, so the next person knows what the limit is instead of
rediscovering it during an incident.

---

## 3. "The service works fine until it runs for a week, then degrades."

**The report.** "Every service instance gets slow after six or seven days. We restart them
and everything's fine again. There's a weekly restart cron now but I don't love it."

**Questions you ask first.**
- Does degradation track *uptime* or *wall-clock time* — do all instances degrade together
  on Sunday, or each one seven days after its own start?
- Does it track cumulative *work done* rather than time? Is a low-traffic instance slower
  to degrade?
- What degrades exactly: latency, memory, error rate, or all three?
- Does the process's own memory grow, or is the host under pressure?
- Is the restart a full process restart or a container replacement?

**How you narrow it.**
- Bisect by uptime: sort instances by age and plot the metric against age. A clean
  correlation with uptime confirms accumulation and rules out anything environmental.
- `ps -o pid,etime,rss,vsz`, plus RSS over time in your metrics — steady climb, no plateau,
  is a leak.
- `ls /proc/PID/fd | wc -l` vs `ulimit -n` — fd leak. Watch the ratio, not the raw count.
- `ss -tan state time-wait | wc -l`, `sysctl net.ipv4.ip_local_port_range` — port exhaustion.
- `conntrack -C` vs `net.netfilter.nf_conntrack_max`, and `dmesg` for
  `nf_conntrack: table full, dropping packet` — a classic week-long fill.
- `df -h`, `df -i`, and log directory size — slow disk or inode fill.
- In-process: heap dump / `jmap` / `pprof` at day 1 vs day 6 and diff. Look for unbounded
  caches and maps keyed by something unbounded (request id, customer id, hostname).

**Likely causes, ranked.**
1. **Unbounded in-process cache or map** — heap grows, GC time grows with it, latency
   follows the GC curve.
2. **File-descriptor or connection leak** — fd count climbs monotonically; eventually
   `EMFILE` / "too many open files".
3. **Conntrack table filling** — packet drops in `dmesg`, affects the whole host not just
   the app.
4. **Log or temp file growth** — disk fills or the filesystem fragments; `df -i` catches
   the inode variant.
5. **Ephemeral port / TIME_WAIT exhaustion** — outbound connects start failing under load.
6. **Memory fragmentation / native allocator growth** — RSS climbs while heap doesn't.

**The staff-level answer.** Blast radius is everything, just staggered — that's why it
hides. Mitigate with the rolling restart you already have, but treat it as a tourniquet
with an expiry date, not a fix; an unattended leak eventually outruns the restart interval.
Root-cause with a diff of two heaps or two fd tables, one young instance and one old — the
delta is the leak, and it's usually five minutes of reading once you have it. Detectable
sooner by alerting on *derivatives*, not thresholds: RSS growth rate, fd count as a
fraction of limit, conntrack as a fraction of max. Prevention: every cache gets a bound and
an eviction policy at code-review time, every `open`/`connect` has a matching close in a
`defer`/`finally`, and long-running soak tests run in CI so week-seven behaviour shows up
before week seven in production.

---

## 4. "Deploys are fine but the first request after a scale-up is always slow."

**The report.** "New pods pass health checks, then the first few requests they serve take
eight seconds. After that they're at 40 ms. Users on autoscaling events see timeouts."

**Questions you ask first.**
- Is it literally the first request, or the first N requests / first 30 seconds?
- What does the health check actually exercise — a static `/healthz`, or a real code path?
- Is the slow part in your process, or in a dependency call the new pod makes?
- Is it JIT/interpreted (JVM, .NET, Node) or AOT? Is class loading or codegen involved?
- Are connection pools, DNS, and TLS sessions established eagerly at startup or lazily on
  first use?

**How you narrow it.**
- Trace one cold request end to end. The span that's 7.9 s of the 8 s names the cause
  directly — this is the single highest-value step.
- Compare cold vs warm span breakdown: if the gap is in "connect" or "TLS", it's pool/
  handshake; if it's spread evenly across CPU-bound spans, it's JIT.
- JVM: `-XX:+PrintCompilation`, or watch `jvm_classes_loaded` climb through the first
  requests. .NET/Node have equivalents.
- `dig` timing and `/etc/nsswitch.conf`/nscd status — cold DNS with a slow or far resolver
  can be seconds if the first lookup falls back through search domains.
- `ss -ti` on the new pod — check whether connections exist before traffic arrives.
- If the pod reads large files, look for major faults on first touch — cold page cache, a
  JAR or binary being paged in from disk or a network volume. `vmstat 1` will *not* show
  these: its `si`/`so` are swap and `bi`/`bo` are block I/O, neither of which is a fault
  count. Use `sar -B 1` (the `majflt/s` column), `ps -o maj_flt= -p PID`, or field 12 of
  `/proc/PID/stat`.

**Likely causes, ranked.**
1. **Lazy initialisation** — pool, client, config fetch, or schema load happening on first
   request; the trace shows one long setup span that never recurs.
2. **JIT warmup / class loading** — CPU-bound, decays over hundreds of requests rather than
   cliff-dropping after one.
3. **Cold connection pool + TLS handshakes** — cost is per new upstream connection; visible
   as many short connect spans on the first burst.
4. **Cold DNS cache** — first resolution is slow or falls through search domains; identical
   for every fresh pod.
5. **Cold page cache** — major faults, worst on network-backed volumes.
6. **Health check too shallow** — the pod is marked ready before it can actually serve.

**The staff-level answer.** Blast radius is proportional to how often you scale, which
means it's worst exactly when traffic is spiking — a self-inflicted amplifier on your worst
minute. Mitigate immediately by making the readiness probe exercise a real request path so
cold pods don't receive traffic until they're warm, and by having the LB ramp new backends
(slow start / gradual weight) rather than sending them a full share instantly. Fix properly
by warming at startup: pre-open the pool, do one real dependency call, pre-resolve DNS,
pre-touch hot code, and only then report ready. Detectable sooner by measuring latency *by
instance age* — p99 overall hides it, p99 for pods under 60 s old exposes it instantly.
Prevention: scale up earlier and more gradually so warmup happens before the load arrives,
and treat "time to first good response" as a tracked SLI of the deploy pipeline.

---

## 5. "We see occasional 502s from the load balancer but the backend logs nothing."

**The report.** "About one in three thousand requests gets a 502. The LB says upstream
error. The application has no corresponding log line, no error, nothing. Backends look
healthy."

**Questions you ask first.**
- What exact upstream error does the LB record — connection refused, connection reset,
  read timeout, header parse error? These are four different bugs.
- Are the 502s spread evenly, or clustered around deploys, scale events, or traffic dips?
- Do they concentrate on particular backends?
- What are the keepalive/idle timeouts on the LB and on the backend, and which is smaller?
- Does the backend log on *accept*, or only after it has parsed a full request? (If the
  latter, "nothing logged" is expected for anything that fails earlier.)

**How you narrow it.**
- The absence of a backend log is the strongest signal you have: the request died before
  the app saw it. Everything below tests *where*.
- `netstat -s | grep -i listen` / `nstat -az TcpExtListenDrops TcpExtListenOverflows` on
  the backends — nonzero and climbing means accept-queue overflow. Compare `somaxconn`,
  the app's `listen()` backlog, and `ss -lnt` `Recv-Q`/`Send-Q` on the listening socket.
- Compare idle timeouts numerically. If backend keepalive is 5 s and LB keepalive is 60 s,
  the backend closes idle pooled connections and the LB races a request onto a socket that
  is already being torn down — the reset arrives with no request ever reaching the app.
- LB health-check history: flapping backends get requests routed to them in the window
  between failure and eviction.
- `tcpdump -i any 'tcp[tcpflags] & (tcp-rst) != 0'` on a backend, correlated by timestamp
  with a 502. A RST from the backend confirms the keepalive race.
- Check for anything between LB and app: a sidecar, a proxy, an iptables/conntrack layer
  that can drop mid-flight.

**Likely causes, ranked.**
1. **Keepalive race** — LB idle timeout ≥ backend idle timeout; 502s correlate with low
   traffic (idle connections) rather than high.
2. **Accept-queue overflow** — `ListenOverflows` climbing, correlates with traffic bursts,
   and the app genuinely never accepted the connection.
3. **Backend closing during graceful shutdown** — 502s cluster at deploy/scale-down times;
   in-flight connections dropped instead of drained.
4. **Health-check flapping** — 502s cluster per-backend, right before an eviction.
5. **Timeout inversion** — an upstream timeout shorter than the downstream one, so the LB
   gives up while the app is still working, and the app logs a *success* seconds later.
   Note this one breaks the premise: the backend **does** log, just late and as a 200, so
   it only fits if step 1's "no backend log" turns out to mean "no log at the time we
   looked". It also usually surfaces as **504 Gateway Timeout**, not 502 — if you are
   genuinely seeing 502, rank this last and check the four above first.

**The staff-level answer.** Blast radius: 0.03% sounds ignorable until you notice retries
aren't safe on non-idempotent endpoints, and that a checkout flow with 30 calls has ~1%
user-visible failure. Mitigate by making the backend's idle timeout comfortably *longer*
than the LB's (the side that opens the connection should be the side that closes it), and
by enabling safe retries on idempotent requests at the LB. Then fix the real one: raise
backlog and `somaxconn` if overflows are real, implement proper graceful shutdown (stop
accepting, drain in-flight, then exit) with a `preStop` delay covering LB deregistration.
Detectable sooner by putting LB-side error codes and `TcpExtListenOverflows` on a
dashboard, and by joining LB request IDs to app logs so "no matching app log" becomes a
countable metric rather than an anecdote. Prevention: write timeout and keepalive budgets
down as a layered table — each layer's timeout strictly longer than the layer inside it.

---

## 6. "CPU usage is low, latency is high, and the thread pool is fully occupied."

**The report.** "All 200 worker threads are busy, requests are queuing, p50 is 3 seconds.
CPU is at 12%. Scaling up the box didn't help. Neither did more threads."

**Questions you ask first.**
- What are the threads actually doing — can we get a thread dump or a stack sample?
- Is there a single downstream call in the slow path, and what's *its* latency?
- Is any blocking I/O happening on an event loop or async thread pool that assumes it won't?
- Did a dependency's latency change at the same time, even slightly?
- Does adding threads make throughput better, flat, or worse?

**How you narrow it.**
- Thread dump three times, ten seconds apart (`jstack`, `py-spy dump`, `dlv`, `gdb thread
  apply all bt`). If the same stacks appear all three times, you have your answer without
  any tooling ceremony.
- Classify the blocked frames: socket read = downstream; `lock`/`monitor`/`futex` = lock
  contention; disk read = synchronous I/O; `sleep`/backoff = retry loops.
- Off-CPU analysis: `offcputime-bpfcc -p PID 10` gives blocked time by stack, which is
  exactly the right tool and exactly the thing most candidates don't name.
- `pidstat -w -p PID 1` — and read it the right way round. A thread parked on a lock or a
  socket calls into the kernel and yields, so **lock contention and I/O both show up as
  *voluntary* switches** (`cswch/s`). *Involuntary* switches (`nvcswch/s`) mean the
  scheduler preempted a thread that still wanted CPU — which at 12% CPU would be surprising
  and would point at cgroup throttling rather than contention.
- Downstream latency metrics side by side with your queue depth. A dependency going from
  20 ms to 200 ms multiplies your required concurrency by 10 — Little's Law, say it.
- Check whether a single mutex serialises the hot path: `perf lock`, or contention counters
  if the runtime exposes them.

**Likely causes, ranked.**
1. **Slow downstream dependency** — stacks parked in socket reads; downstream p99 moved,
   even if its "availability" is still 100%.
2. **Lock contention** — stacks in monitor/futex wait on one lock; adding threads makes it
   strictly worse.
3. **Blocking I/O on an async/event-loop thread** — a small fixed pool, so a handful of
   blocked tasks stall everything; symptom is wildly disproportionate to the offending call.
4. **Exhausted connection pool behind the thread pool** — threads blocked waiting to
   *acquire a connection*, not on the query itself; the tell is wait-time, not query-time.
5. **Retry storm** — threads sleeping in backoff, amplifying load on the thing that's slow.

**The staff-level answer.** Low CPU with saturated concurrency means your service isn't
computing, it's *waiting* — and you cannot fix waiting with more CPU. That reframe is the
whole answer. Blast radius: because every thread is occupied, unrelated cheap endpoints on
the same pool are down too, so this presents as a total outage even though one dependency
is at fault. Mitigate by shedding load and by bulkheading — separate pools per downstream so
one slow dependency cannot consume all concurrency — plus a circuit breaker and a hard
timeout on the offending call so blocked work is bounded. Detectable sooner by monitoring
*saturation* (queue depth, pool utilisation, acquire-wait time), not just utilisation; CPU
graphs are silent on this failure by construction. Prevention: every outbound call gets a
timeout, a retry budget, and a bulkhead; no blocking calls on async threads, enforced by a
lint or a runtime blocking-call detector.

---

## 7. "A cron job occasionally takes 10x as long."

**The report.** "The nightly aggregation usually takes 12 minutes. Maybe twice a week it
takes two hours and the morning report is late. Same data volume, same code."

**Questions you ask first.**
- Do the slow runs fall on particular days or times — and what else is scheduled then?
- Is the job's own work slower, or is it waiting (on a lock, a queue, a peer)?
- Is input volume genuinely identical on slow days, or only assumed to be?
- Does it run on a shared host / shared cluster, and what else lands there?
- Is there a backup, snapshot, index rebuild, or log rotation in the same window?

**How you narrow it.**
- Instrument the job into phases and log per-phase duration. "The job is slow" becomes "the
  export phase is slow" and the search space collapses.
- Correlate slow-run timestamps against the crontab of *every* host involved, plus managed
  backup/snapshot schedules. Overlap is usually visible immediately.
- On a slow run: `iostat -x 1`, `vmstat 1`, `pidstat -d 1` — high `await` and low
  throughput means you're queuing behind another I/O consumer.
- Database side: check for lock waits (`pg_stat_activity` / `SHOW ENGINE INNODB STATUS`),
  and for a competing long transaction or a vacuum/analyze/compaction cycle.
- Cloud volumes: burst-credit balance. A job that's fine until credits run out is a classic
  "same code, same data, 10x slower" story.
- Check whether a previous run is still running — overlapping invocations of the same cron
  contend with themselves and the second run inherits a cold cache.

**Likely causes, ranked.**
1. **Schedule collision** — another job, backup, or snapshot in the same window; slow runs
   line up exactly with its schedule.
2. **Lock or long transaction held elsewhere** — the phase timing shows a long wait with no
   CPU or I/O of its own.
3. **Overlapping runs of the same job** — check for a stale lockfile or a missing
   `flock`/concurrency policy.
4. **I/O credit exhaustion / noisy neighbour** — `await` up, throughput down, host metrics
   otherwise unremarkable.
5. **Cold page cache or a cache flushed by the competing job** — first-touch reads dominate.
6. **Retry storm against a dependency that's also busy in that window.**

**The staff-level answer.** Blast radius is downstream-of-schedule: the late report is
visible, but anything depending on the job's output is silently stale, and the collision
also degrades whatever it collided *with* — so this is usually two incidents reported by
two teams. Mitigate by moving the job off the collision window and adding `flock` so it can
never overlap itself. The real fix is that batch jobs need an SLO and an owner: alert on
*duration*, not just on failure, because a job that finishes in 2 hours never fails and
never pages. Detectable sooner with per-phase timing, a "started/finished/duration" metric
per run, and a dead-man's-switch alert if it hasn't completed by a deadline. Prevention:
central visibility into what is scheduled where — a scattered set of per-host crontabs with
no shared calendar guarantees this class of incident recurs.

---

## 8. "Someone reports the clock is wrong and TLS started failing."

**The report.** "One host thinks it's tomorrow. We're getting certificate errors from
services calling it, and some auth is failing. It started sometime this morning — we think."

**Questions you ask first.**
- How far off is the clock, in which direction, and on how many hosts?
- Was the host recently live-migrated, suspended, restored from snapshot, or resumed from
  sleep?
- Is `chronyd`/`ntpd`/`systemd-timesyncd` running, and can it actually reach its time
  sources through the firewall (UDP/123)?
- Which failures exactly — TLS "certificate not yet valid" / "expired", JWT `nbf`/`exp`
  rejections, Kerberos `KRB_AP_ERR_SKEW`? Each names a different tolerance.
- Are any certs genuinely near expiry, so this could be a real expiry masked by a clock story?

**How you narrow it.**
- `timedatectl`, `chronyc tracking`, `chronyc sources -v` — offset, stratum, last update,
  and whether it's actually synchronised or silently unsynchronised for days.
- `date -u` on the suspect host and a known-good host in the same second.
- `journalctl -u chronyd --since today` — look for "System clock wrong by ..." and whether
  it stepped or is slewing (slewing a large offset takes a very long time).
- `openssl s_client -connect host:443 </dev/null | openssl x509 -noout -dates` — compare
  `notBefore`/`notAfter` against real time. If the cert is valid and only this host
  disagrees, the clock is the fault; if the cert is genuinely expired, the clock is a
  red herring.
- `dmesg | grep -i -E 'clocksource|tsc|hpet'` and hypervisor logs for migration/suspend.

**Likely causes, ranked.**
1. **Time daemon not running or unable to reach sources** — `chronyc sources` shows no
   reachable server; offset grows monotonically.
2. **VM suspend / snapshot restore / live migration** — a step change, not drift; the jump
   is instantaneous in the logs.
3. **Genuine certificate expiry** — the clock complaint is incidental; check dates before
   assuming skew.
4. **Freshly issued cert with a `notBefore` in the future** relative to a slow client — a
   small skew is enough.
5. **Bad clocksource / unstable TSC** on the hypervisor — steady, weird drift.

**The staff-level answer.** Blast radius is larger than one host, because time is a shared
assumption: TLS validity windows, JWT `exp`/`nbf`, Kerberos (default 5-minute tolerance),
TOTP, cache TTLs, distributed locks with lease expiry, and anything ordering events by
timestamp. Mitigate by pulling the host out of service — a host with a wrong clock should
be *removed*, not repaired in place, because a large step correction breaks anything
holding a lease. Then resync (step it while drained, don't slew), and check for damage:
rows written with wrong timestamps, leases that expired early, log lines that will forever
appear out of order. That last one is the trap worth naming explicitly: during this
incident, cross-host log correlation is untrustworthy, and you will construct a false
causal story if you order by wall clock — order by sequence numbers or trace spans instead.
Detectable sooner by alerting on clock offset and on `chronyd` sync state on every host,
plus certificate-expiry alerting at 30/14/7 days. Prevention: NTP is infrastructure, not a
per-host detail — make sync state part of instance health, and make an unsynchronised host
fail readiness.

---

## 9. "After adding a second replica, error rates went UP."

**The report.** "We doubled capacity to handle the load. Errors tripled. We rolled back to
one replica and it got better. Nobody can explain it."

**Questions you ask first.**
- Which errors, specifically — duplicates, conflicts, timeouts, 404s, stale reads?
- Is there in-process state: a cache, a scheduler, a leader, an in-memory session store, a
  local lock?
- Were sessions sticky before, and are they still?
- Does the service run background jobs or cron-like timers on a schedule?
- Is anything downstream now seeing double the connections — a database with a fixed
  connection limit, for example?

**How you narrow it.**
- Cache hit rate before vs after. Two independent local caches halve hit rate, so downstream
  load *more* than doubles — the single most common answer here.
- Look for duplicate side effects: two emails, two charges, two rows. That means a job or
  timer assumed singleton and now runs twice.
- Check for leader election / distributed lock. If there isn't one and the code assumed a
  single instance, you have split-brain by construction.
- Session/state: are logins or wizard flows the errors? That's local session state plus
  lost stickiness.
- Downstream connection count: `SELECT count(*) FROM pg_stat_activity` or equivalent against
  `max_connections`. Two replicas × pool size can exceed the server limit.
- Test the hypothesis cheaply: run two replicas but pin all traffic to one. If errors vanish,
  it's traffic distribution (cache/stickiness); if they persist, it's a background process
  running twice.

**Likely causes, ranked.**
1. **Cache hit rate collapse** — downstream latency and load spike super-linearly; hit-rate
   metric drops by roughly half.
2. **A singleton job now running twice** — duplicate side effects, unique-constraint
   violations, double-processed messages.
3. **Lost session affinity** — errors concentrate in stateful flows (login, multi-step forms).
4. **Shared resource now contended** — connection limit, lock, rate limit, or file lock
   exhausted by the second instance.
5. **Split-brain on a local lock** — two instances both believe they hold something; the
   tell is conflicting writes.

**The staff-level answer.** The shape "more capacity, worse behaviour" always means a broken
assumption, not a capacity problem — adding resources revealed something that was only ever
correct at N=1. Blast radius: duplicated side effects may be irreversible (emails sent,
payments taken), so the first question after mitigation is "what did we double that we can't
undo?" Mitigate with the rollback you already did, but note that going back to one replica
is also a single point of failure — you are trading one risk for another and should say so.
Fix by removing the singleton assumption: distributed lock or leader election for scheduled
work, idempotency keys so duplicate execution is harmless, shared/external cache or
consistent-hash routing to preserve hit rate, and externalised sessions. Detectable sooner
by testing at N=2 in staging — "works with one instance" is not a tested configuration, it's
an accident. Prevention: treat instance count as a variable in tests, and make every job
idempotent by default so at-least-once delivery is a non-event.

---

## 10. "A single tenant's traffic is degrading everyone."

**The report.** "Since about 9am everything is slow for all customers. We think it's one
big customer doing something, but we can't prove it and we don't want to cut them off."

**Questions you ask first.**
- Can we attribute requests to a tenant at all — is there a tenant ID in logs, metrics, and
  traces?
- Is it request *volume*, or a small number of very expensive requests?
- Which resource is saturated: CPU, the database, a shared queue, a thread pool, a rate
  limit?
- Are there per-tenant quotas or limits today, anywhere in the stack?
- Is the shared queue FIFO, and does it have per-tenant fairness or is it strictly ordered?

**How you narrow it.**
- Group your existing request metrics by tenant. If you can't, that gap *is* finding #1 and
  you say so; then approximate with a log aggregation over the last hour by API key or
  account ID.
- Split volume from cost: requests/sec per tenant, and total CPU-seconds or DB-time per
  tenant. The offender is often modest in RPS and enormous in cost.
- Database: top queries by total time (`pg_stat_statements` ordered by `total_exec_time`),
  then attribute to tenant. A missing index on a tenant that grew 100x is the classic.
- Queue: look at depth and age-of-oldest-item. If one tenant's batch sits at the head, every
  other tenant waits behind it — head-of-line blocking, and it explains "everyone is slow"
  from one tenant's work.
- Fan-out: check whether one API call expands into thousands of downstream calls for large
  accounts (an unbounded N+1 across their child records).

**Likely causes, ranked.**
1. **One expensive query pattern at scale** — low RPS, dominant share of DB time; usually a
   missing index or a full scan that was fine when that tenant was small.
2. **Unbounded fan-out per request** — downstream call count per request correlates with
   tenant size.
3. **Head-of-line blocking in a shared FIFO queue** — queue age climbs for everyone while
   one tenant's batch drains.
4. **Raw volume with no quota** — obvious in RPS; the easiest case and the least common one.
5. **Shared connection pool or worker pool monopolised** — utilisation by tenant is heavily
   skewed.

**The staff-level answer.** Blast radius is the whole platform, and the asymmetry is the
point: one tenant's bad day is everyone's outage, which is a design defect rather than an
operational one. Mitigate now with a targeted, reversible control — per-tenant rate limit or
concurrency cap on the offending account, or move their work to a separate queue/pool — and
tell the account team before, not after. Resist the reflex to scale up: adding capacity buys
minutes and confirms nothing, because an unbounded workload absorbs whatever you give it.
The real fix is **isolation, not capacity**: per-tenant concurrency limits and fair queuing
(weighted round-robin or per-tenant sub-queues) so one tenant can consume at most its share;
bounded fan-out with pagination; and cost-based admission control rather than request-count
limits, since requests are not equal. Detectable sooner by making tenant a first-class label
on latency, error, and cost metrics — without it you cannot even form the hypothesis, which
is why this incident ran for hours before anyone could name a suspect. Prevention: per-tenant
quotas by default on every new endpoint, and a "top tenants by cost" dashboard reviewed
regularly so growth is noticed before it's an incident.

---

## The shapes to recognise

The causes above don't transfer between jobs. The shapes do. Learn to name the shape out
loud in an interview before you name a cause — it shows you're reasoning, not guessing.

- **A flat ceiling under increasing load means a hard limit.** Something is configured:
  pool size, semaphore, quota, `ulimit`, downstream rate limit. Look for the number, and do
  the arithmetic that produces it.
- **Degradation that tracks uptime means accumulation.** Leaks, unbounded caches, filling
  tables, growing files. Bisect by instance age; alert on growth rate, not thresholds.
- **Slow only when cold means initialisation.** Lazy setup, JIT, empty pools, cold caches.
  Measure latency by instance age, and warm before declaring ready.
- **Low CPU with high latency means blocking, not computing.** More CPU cannot fix waiting.
  Go off-CPU: thread dumps, lock contention, downstream latency, Little's Law.
- **Up-and-to-the-right immediately after a change means the change.** Deploy, config flip,
  feature flag, dependency version, schedule. Correlate with the change log before theorising.
- **Only at p99 means a queue or a tail dependency.** Averages hide queues by design; look
  at queue depth, retries, GC pauses, and the slowest dependency's tail — not its mean.
- **Worse with more capacity means contention or a broken assumption.** Split caches, lost
  affinity, singleton jobs now duplicated, shared limits now exceeded. N=1 was load-bearing.
- **Intermittent and uncorrelated with anything you can see means something upstream you
  can't see.** A shared network path, a hypervisor neighbour, a provider's own incident, a
  hidden retry layer. Widen the aperture instead of staring harder at your own graphs.
- **A gap where a log should be is itself evidence.** "The backend logged nothing" narrows
  the fault to everything *before* the app. Absence of data is data.
- **When the tool says the fix is impossible, believe it.** `kill -9` not working, a signal
  not delivered, a timeout not firing — these are telling you the problem is a layer below
  where you're looking.
