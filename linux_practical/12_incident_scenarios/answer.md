# Incident scenarios

Everything else in this folder explains a topic. This file is different: it's eight worked scenarios, phrased the way an interviewer actually phrases them — vague, incomplete, and slightly wrong on purpose.

The single most important thing to internalise: **the clarifying questions are the graded part.** Interviewers report that the most common failure mode at senior level is a candidate who starts naming commands before establishing what "slow" means, which hosts, and since when. That behaviour mirrors how you'd behave on a real page. Ask first. Then narrow. Then mitigate. Root cause is the *last* step, not the first.

---

## Scenario 1 — "The API got slow after this morning's deploy."

**The report.** "We shipped at 09:15. By 09:40 the dashboard was red. Latency is up. Can you look?"

**Questions you ask first** (graded)
- Slow how — p50, p99, or both? A flat p50 with a blown p99 is a different bug from both moving together.
- Which endpoints, or all of them? One endpoint means code; all of them means a shared dependency or resource.
- What actually shipped — app code, config, a schema migration, a feature flag flip?
- Did traffic change at 09:15? Deploys often coincide with a cache flush, a restart storm, or a marketing send.
- Is it every host running the new build, or a subset? Are old and new versions both live?

**How you narrow it**
1. Overlay the deploy marker on the latency graph. If the rise *precedes* the deploy, the deploy is a bystander — that's the trap.
2. Split latency by build version (canary vs baseline). Same version, same latency on both = not the code.
3. `p50` vs `p99` vs request rate on one chart. p99 only + flat p50 = queueing, GC, or one bad instance.
4. Trace one slow request end to end. Where did the extra time land — app CPU, DB, downstream call, or *waiting to be picked up*?
5. Check restart effects: cold caches, JIT warmup, and empty connection pools all produce a 5-15 minute post-deploy hump that self-resolves.
6. Diff the *config* in the release, not only the code — timeouts, pool sizes, feature flags, sampling rates. This is what separates cause 3 from cause 4, and step 2 cannot: a flag flipped globally makes old-version hosts slow too, so it looks identical to an unrelated coincidence. The tell is that rolling back the binary changes nothing while flipping the flag back fixes it at once.
7. Check the *downstream* accept queues across the deploy window: `nstat -az | grep -i listen` for `TcpExtListenOverflows` and `ListenDrops`, plus connection counts per backend. A rolling restart reconnects everything at once, and a downstream with a small backlog drops the surge silently.

**Likely causes, ranked**
1. **New code path is genuinely slower** — an N+1 query, a lost index hint, a sync call that used to be async. Tell: latency delta is confined to the new version and to specific endpoints.
2. **Cold start artefact** — cache miss storm after restart. Tell: latency decays back toward baseline on its own; cache hit-rate graph shows the dip recovering.
3. **Correlation, not causation** — traffic ramp, a cron job, or an upstream partner's change landed at the same time. Tell: old-version hosts are equally slow.
4. **Config/flag, not code** — a timeout or pool size changed in the same release. Tell: rollback of code alone doesn't help.
5. **Connection churn** — new build reconnects everything, exhausting a downstream's accept queue.

**The staff-level answer.** Roll back first, diagnose after. You do not need to know the cause to stop the bleeding, and a rollback is itself a clean experiment: if latency recovers, the release is implicated; if it doesn't, you've eliminated it in one move and saved an hour. Say the blast radius out loud — what fraction of requests, which customers, is it error-budget-consuming or just ugly. Then the prevention: this should have been caught by a canary with an automatic latency-regression gate comparing canary p99 against baseline, not by a human noticing a red dashboard 25 minutes later. Add per-version latency as a first-class dimension so "is it the deploy" is a dropdown, not an investigation.

---

## Scenario 2 — "CPU is at 100% on one box in the fleet."

**The report.** "Host `api-07` is pegged. The other nineteen are fine. It's been like this for an hour."

**Questions you ask first** (graded)
- 100% of one core, or all cores? `top` showing 100% means different things depending on normalisation.
- Is it user time or system time? `sy`-heavy is kernel work — syscalls, softirq, page reclaim, not your hot loop.
- Is the box still serving traffic correctly, or is it also erroring/slow? A pegged-but-healthy box is a capacity question, not an incident.
- Has it been drained from the load balancer yet?
- Is `api-07` special — older hardware, different instance type, a sticky session, a shard owner, the leader?

**How you narrow it**
1. `mpstat -P ALL 1` — one hot core vs all. One core = single-threaded work, or interrupts pinned to CPU0.
2. `pidstat -t 1` — per-*thread*. Finds the one runaway thread inside a healthy-looking process.
3. `top -H -p <pid>`, then map the thread ID to a stack: `jstack`/`py-spy`/`perf top -p <pid>`.
4. GC check: for JVM/Go/Node, is CPU in the collector? GC threads at 100% with flat application throughput is the tell.
5. Ask what makes this host different — LB stickiness, consistent-hash shard, a single expensive tenant.
6. Rule out the hypervisor and the hardware before you blame your own code: `vmstat 1` and read the `st` column (steal — non-zero means the host is being descheduled by a neighbour), and check for thermal or power throttling via `dmesg -T | grep -i therm` and the `MHz` column of `lscpu`/`turbostat`. On a fleet where only one box is hot, this is a genuinely common answer and costs ten seconds to eliminate.

**Likely causes, ranked**
1. **Poison-pill request** — one pathological input (regex backtracking, huge payload, unbounded pagination) parked on a worker. Tell: one thread, one endpoint, one customer ID in the access log, and the CPU started at a specific request.
2. **Runaway/leaked thread** — a spin loop or busy-wait retry. Tell: constant 100% of exactly one core, no correlation with traffic.
3. **GC death spiral** — heap nearly full, collector running constantly. Tell: GC time %, allocation rate, and rising RSS; usually precedes Scenario 4.
4. **Uneven load** — LB stickiness or hashing sent this box disproportionate traffic. Tell: request rate on `api-07` is genuinely higher.
5. **Noisy neighbour / degraded hardware** — steal time non-zero (`vmstat` `st` column), or thermal throttling.

**The staff-level answer.** Drain the host from the load balancer before you debug it — that's mitigation, and it converts a customer-facing incident into a lab specimen you can profile at leisure. Capture state before restarting: thread dump, `perf` profile, heap dump. A restart destroys the evidence and guarantees a repeat. Then ask the class question: one box being able to absorb this at all means the LB health check didn't notice latency, only liveness. The prevention is per-host outlier alerting (this host's p99 vs fleet median), request-size and complexity limits, and a per-tenant concurrency cap so a single caller can't monopolise a worker pool.

---

## Scenario 3 — "Requests time out intermittently, about 1% of the time."

**The report.** "Around one in a hundred calls just hangs and times out. No pattern we can see. It's been happening for a couple of weeks."

**Questions you ask first** (graded)
- Timeout on the client side or a real server-side error? A client timeout with a 200 in the server log means the request completed and the client gave up.
- Is 1% uniform across hosts, or is it 20% on one host and 0% elsewhere? This single question resolves the scenario more often than anything else.
- Do the failures cluster in time (bursty) or scatter evenly? Bursty = GC/lock/conntrack. Even = a bad instance or a bad tuple.
- What's the timeout value, and are there retries? Retries turn a small problem into a load problem.
- Same endpoint, same tenant, same payload size?

**How you narrow it**
1. Break the error rate down by *every* dimension you have: host, AZ, upstream instance, client version, endpoint. 1% overall is often 100% of one thing.
2. Latency histogram, not average. A bimodal distribution with a second lump at exactly the timeout value means something is hitting a fixed timer — DNS (5s), TCP connect, a downstream timeout.
3. `ss -s` and `ss -tan state syn-sent` — connections stuck in SYN_SENT point at packet loss or a firewall/conntrack drop.
4. `netstat -s` / `nstat` — look at retransmits, `ListenOverflows`, `ListenDrops`. Non-zero accept-queue overflow means the app isn't accepting fast enough.
5. `conntrack -S` for `insert_failed`/`drop`; `dmesg` for `nf_conntrack: table full`.
6. GC logs correlated against the failure timestamps. A 1.2s stop-the-world at p99.5 is exactly a 1%-shaped symptom.
7. Connection pool metrics: wait time to acquire, pool exhaustion count. Zero-instrumented pools are the usual reason this takes two weeks.

**Likely causes, ranked**
1. **One bad backend instance** behind a VIP/DNS round-robin. Tell: failures are ~1/N where N is the instance count. Pin a client to each instance and the guilty one shows 100%.
2. **Connection-pool exhaustion** — bursts of concurrency exceed pool size, callers queue past the timeout. Tell: failures correlate with request-rate spikes; acquire-wait metric spikes.
3. **DNS** — a resolver timing out and falling back after 5s. Tell: latency lump at exactly 5s (or `timeout` × `attempts` from `/etc/resolv.conf`); `ndots` misconfiguration in Kubernetes causing extra lookups.
4. **GC / stop-the-world pauses.** Tell: failure timestamps line up with pause logs; bursty clustering.
5. **conntrack table full or NAT port exhaustion.** Tell: kernel log lines, `insert_failed` climbing, worse at peak.
6. **Retry amplification** — the 1% is real but retries triple the load and widen the window. Tell: upstream request rate is 3x downstream's view.

**The staff-level answer.** Name the shape: intermittent, low-rate failures are almost always *one thing being 100% broken* hiding inside an average, or a *queue* that occasionally overflows. Say that up front — it's the reasoning an interviewer is listening for. Mitigate by making the system tolerant while you hunt: outlier ejection at the load balancer, retries with jittered backoff *and* a retry budget so you can't amplify, and a hedged request for read-only calls. The detection gap is the real finding — two weeks means you have no per-upstream-instance success rate and no acquire-wait metric. Both are cheap. Note also that a 1% error rate may be well inside the error budget, which is exactly why nobody paged; that's a policy conversation, not just a debugging one.

---

## Scenario 4 — "Memory keeps climbing until the pod gets OOMKilled every ~6 hours."

**The report.** "It restarts overnight and nobody noticed for a month. Now it's every six hours and it's dropping requests."

**Questions you ask first** (graded)
- What is the *shape* between kills — linear, stepped, or flat-then-sudden? An OOMKill destroys the address space, so RSS always restarts from the same floor; there is no "rising floor" to look for, and anyone who offers you one is describing a process that is being restarted, not killed. The slope is the signal: linear with traffic = per-request retention, linear with time = a timer or poller, stepped = a cache admitting on a schedule, flat-then-cliff = a single large allocation.
- Is the growth proportional to traffic or to time? Traffic-proportional suggests per-request retention; time-proportional suggests a timer or a background accumulator.
- Heap or RSS? If heap is flat and RSS grows, it's off-heap: native buffers, mmap, thread stacks, or allocator fragmentation.
- Did the six hours change because of a deploy, or because traffic grew? Same leak + more traffic = shorter period.
- What's the memory limit, and what's the JVM/runtime heap sized to relative to it?

**How you narrow it**
1. Graph RSS, heap used-after-GC, and traffic on one chart. Used-after-GC trending upward is the definition of a leak; everything else is noise.
2. `kubectl describe pod` → confirm `OOMKilled` and exit 137, not a liveness-probe kill dressed up as one.
3. Two heap dumps an hour apart, diff by retained size. The growing class is usually a map, a list, or a listener registry.
4. If off-heap: `pmap -x <pid>` for anonymous region growth, `jcmd VM.native_memory` for JVM NMT, `malloc_stats` or switching to jemalloc to test fragmentation.
5. Check the caches: is anything unbounded — no max size, no TTL, no eviction? An "LRU" without a size limit is just a leak with better branding.

**Likely causes, ranked**
1. **Unbounded cache or buffer.** Tell: growth tracks distinct keys, not request volume; heap dump shows one dominant map.
2. **Genuine leak** — listeners, thread-locals in a pooled thread, static registries, unclosed resources. Tell: used-after-GC rises monotonically and never recovers under pressure.
3. **Legitimate cache growth colliding with a too-tight limit.** Tell: heap plateaus if given more room; this is a sizing bug, not a leak.
4. **Native/off-heap growth** — direct byte buffers, a leaking native library, unbounded thread creation. Tell: RSS ≫ heap.
5. **Allocator fragmentation** — RSS high, heap low, no single retainer. Tell: glibc arenas; improves with `MALLOC_ARENA_MAX` or jemalloc.

**The staff-level answer.** Mitigation first: a scheduled rolling restart ahead of the OOM window turns a hard kill (dropped in-flight requests, no graceful drain) into a controlled event, buying you daylight to find the leak. Say plainly that this is a band-aid and you'd track it as such. Blast radius matters — an OOMKill drops every in-flight request on that pod, so the user-visible cost is concentrated and invisible in an averaged success rate. The prevention: alert on the *trend* (memory growth rate, or projected-time-to-limit) rather than on the OOM event itself, so you're paged before the kill; enforce bounds on every cache by policy; and note the month it ran unnoticed — a container restarting cleanly is exactly the kind of failure that self-heals into invisibility. Restart count should be an SLI.

---

## Scenario 5 — "Disk filled up overnight on the logging host."

**The report.** "`/var` hit 100%. We deleted a bunch of old logs and it's still full."

**Questions you ask first** (graded)
- Which filesystem, and is it blocks or inodes? `df -h` says full, `df -i` says something completely different.
- Did the growth start at a specific time, or has it been creeping for weeks?
- Did anything change — a deploy, a log-level change, a new rotation config, a new service on the host?
- "Still full after deleting" — did you check whether a process still holds those files open?
- Is this host the aggregator for the fleet, or does it log only for itself?

**How you narrow it**
1. `df -h` and `df -i` together. Inode exhaustion with 40% blocks free means millions of tiny files, not one big one.
2. `du -xh --max-depth=2 /var | sort -h | tail` — find the directory, staying on one filesystem.
3. `lsof +L1` — files with link count 0 that are still open. This is the "deleted but still consuming space" answer, and it's the point of the scenario.
4. `ls -l /proc/<pid>/fd` to confirm the writer still holds the deleted inode.
5. `logrotate -d /etc/logrotate.conf` — dry run. Check for a missing `copytruncate` or a missing `postrotate` signal to the writer.
6. Sample the log itself — is it a DEBUG level left on, a stack trace in a hot loop, or one client hammering a 404?

**Likely causes, ranked**
1. **Rotation renamed the file but never signalled the writer.** Tell: `lsof +L1` shows a large deleted file held open; space returns instantly when the process is HUP'd or restarted.
2. **Debug logging left enabled** after an investigation. Tell: log volume steps up at a deploy or config-push timestamp and stays.
3. **An error loop** — a retry storm writing a stack trace per attempt. Tell: log lines are near-identical and rate is orders of magnitude above baseline.
4. **Inode exhaustion.** Tell: `df -i` at 100% while `df -h` isn't; usually a per-request or per-session file that's never cleaned.
5. **Rotation never ran** — cron/timer dead, or rotation config pointing at a path that changed.

**The staff-level answer.** Mitigation is truncation, not deletion: `: > /var/log/big.log` (or `truncate -s 0`) reclaims space immediately without breaking the open file descriptor, whereas `rm` on an open file gives you back nothing. Never `rm` an active log. Then the systems point: a full disk on a logging host is a *dependency* failure — if applications block on writing logs, or if the log agent backs up, a disk-full event becomes an application outage. Blast radius is the question to raise. Prevention: alert on disk *rate of change* and projected time-to-full, not on a 90% static threshold that gives you no lead time; put logs on their own filesystem so filling them can't take out the root or the database; cap total log size in rotation config rather than trusting age-based rules; and make log level a runtime-adjustable setting with automatic expiry so "temporarily turn on debug" can't become permanent.

---

## Scenario 6 — "The database is fine but the app says it can't get a connection."

**The report.** "App logs are full of connection timeouts. The DBA says the database is healthy — low CPU, plenty of connection headroom."

**Questions you ask first** (graded)
- Is the error "can't connect to the database" or "timed out waiting for a connection from the pool"? Completely different problems; the phrasing in the log tells you which.
- Pool size, and how many app instances? 40 instances × 100 connections is 4000 connections to a database configured for 500.
- Did this start at a deploy, at a traffic level, or gradually?
- Is it all app instances or a subset?
- Any long-running transactions or a recent schema migration holding locks?

**How you narrow it**
1. Read the exact error string. "Pool exhausted / timeout acquiring" = client-side queueing; the DB genuinely is fine and both parties are correct.
2. App side: `ss -tanp | grep :5432 | awk '{print $1}' | sort | uniq -c` — how many ESTABLISHED, how many in CLOSE_WAIT. A pile of CLOSE_WAIT means the app isn't closing connections the server already closed.
3. DB side: `pg_stat_activity` grouped by `state`. Many `idle in transaction` is the smoking gun — connections checked out, doing nothing, holding locks.
4. Compare the two counts, and be careful reading them. A *leaked* checkout is still a live TCP connection — the DB sees it sitting in `idle`, so the counts still **match**. App-count matching DB-count therefore rules nothing out. What app-count ≫ DB-count actually means is the opposite: the pool is holding entries whose server side is already gone (an idle reaper on the DB, a firewall dropping idle flows, a `pg_terminate_backend`), and the app will only discover it on next use. Cross-check against step 2 — dead entries show up as `CLOSE_WAIT` on the app side.
5. Pool metrics: active, idle, waiting, mean acquire time. If these don't exist, that's the finding.
6. `pg_locks` joined to `pg_stat_activity` for blocking chains; `pg_stat_statements` for a query that got slower and now holds connections longer.

**Likely causes, ranked**
1. **Connections leaked on an exception path** — a `close()` outside a `finally`/`try-with-resources`, so only the error path leaks. Tell: pool depletes in proportion to error rate, not traffic; restart fixes it temporarily; and on the DB side the leaked connections are visible and `idle` — never in a transaction, never running a query, and never returning to the pool. The count matching is not evidence against a leak.
2. **Pool too small for actual concurrency.** Tell: acquire-wait rises smoothly with load, no leak, restart doesn't help for long.
3. **A slow query holding connections longer** — nothing leaked, everything just takes 10x longer, so effective pool capacity collapsed. Tell: DB p99 query time rose first; Little's Law explains the rest.
4. **`idle in transaction`** — a transaction opened and left open across an external call. Tell: `pg_stat_activity` state, plus lock waits piling behind it.
5. **Pool larger than the DB's `max_connections`** across the fleet, so the DB refuses new ones. Tell: error is a refusal from the server, not a client-side timeout.

**The staff-level answer.** The framing that earns the level: "the database is fine" and "the app can't get a connection" are both true simultaneously, because the constrained resource is the *pool*, which nobody owns and nobody monitors. Mitigate by rolling-restarting the app to reclaim leaked handles (and say out loud that you know that's a reset, not a fix), or by putting a pooler like PgBouncer in front to decouple app concurrency from DB connections. Bigger pools are usually the wrong instinct — a pool sized above what the DB can concurrently execute just moves the queue somewhere with worse observability. Prevention: instrument acquire-wait and checked-out-count as first-class metrics with alerts, add a leak-detection threshold on the pool (warn when a connection is held longer than N seconds with a stack trace), and set a statement timeout so one pathological query can't hold a connection indefinitely.

---

## Scenario 7 — "Latency doubled but only for users in one region."

**The report.** "Our APAC users are seeing 2x latency since about 04:00 UTC. US and EU are normal. Nothing was deployed."

**Questions you ask first** (graded)
- Is it the *users* in that region or the *servers* in that region? Traffic could be routing to a distant region entirely.
- Server-side latency or client-observed latency? If server-side p99 is unchanged, the extra time is in the network or at the edge — a much shorter list of suspects.
- Which ISPs/ASNs? One carrier vs the whole region distinguishes peering from infrastructure.
- Did anything change in the region — an AZ evacuation, an autoscaling event, a failover, a certificate or DNS TTL rollover?
- Is the regional dependency (DB replica, cache, auth service) local or cross-region right now?

**How you narrow it**
1. Split the latency metric by client region *and* serving region. If APAC users are being served from us-east, that alone is the answer.
2. Compare server-side histogram vs RUM/client-side. Divergence localises it to the network path.
3. From an APAC vantage point: `mtr`/`traceroute` to spot an added hop, a path change, or loss at a specific AS boundary. Compare against a known-good day.
4. `dig` from the affected region — is geo-steering returning the right edge/endpoint, or has a health check pulled the local edge out of rotation?
5. CDN metrics: cache hit ratio and origin-fetch latency per POP. A hit-ratio collapse at one POP doubles latency without any code change.
6. Check for cross-AZ or cross-region hops introduced by a failover: a database primary that moved, a cache that's now remote. One extra 80ms round trip on a chatty path is worth hundreds of milliseconds.

**Likely causes, ranked**
1. **A regional dependency failed over out of region.** Tell: server-side latency rose too, concentrated on calls to that dependency; timing matches a failover event, not a deploy.
2. **CDN/edge POP degraded or removed from rotation.** Tell: client-side latency up, server-side flat, cache hit ratio down at that POP.
3. **Routing/peering change (BGP).** Tell: traceroute path changed; correlates by ASN, not by your infrastructure; often affects one carrier only.
4. **DNS geo-steering broken** — the wrong endpoint returned after a config or health-check change. Tell: `dig` from the region returns an out-of-region address.
5. **Capacity in-region** — an autoscaling event or AZ evacuation left the region under-provisioned, so queueing added latency. Tell: utilisation and queue depth up on regional hosts only.
6. **A regional third party** (payments, auth, maps) degraded. Tell: it's isolated to endpoints that call it.

**The staff-level answer.** Blast radius first: what fraction of revenue and users is APAC, and does 2x latency actually breach the SLO there or just look bad? That determines whether you fail traffic away (mitigation: shift the region to the next-nearest serving stack, accepting worse-but-stable latency) or investigate calmly. If the cause is outside your control — a transit provider's path change — the honest answer is that you mitigate around it and open a ticket with the provider; you can't fix BGP from your laptop, and knowing that is itself a signal. The detection gap: latency was almost certainly aggregated globally, so a 2x regional regression barely moved the global number. Per-region SLOs and per-region alerting are the fix, plus synthetic probes from real vantage points in each region so client-path problems are visible without waiting for a customer to complain.

---

## Scenario 8 — "Everything looks fine in the dashboards but customers are complaining."

**The report.** "Support has six tickets this morning saying the app is unusable. Every dashboard is green. Uptime is 99.99%."

**Questions you ask first** (graded)
- What exactly did the customers do, and what did they see — an error, a spin, a wrong result? "Unusable" is not a symptom.
- Are the six tickets one customer segment — same tenant, same region, same client version, same device?
- What do the dashboards actually measure, and *where*? Server-side success rate excludes everything that never reached the server.
- Is the graph showing an average or a percentile, and over what window? A 5-minute average erases a 90-second total outage.
- Does the health check verify the service *works*, or only that the process is listening?

**How you narrow it**
1. Reproduce as the customer: same tenant, same endpoint, same client. A single reproduction beats an hour of dashboard-staring.
2. Re-read the graph as a distribution. Average latency hides a p99 that's 40x worse and affects the heaviest, most valuable users.
3. Check what's *missing*. Coordinated omission: your load generator/instrumentation only records requests it managed to send, so during a stall the slowest requests are never measured and the graph looks fine because it's quiet, not because it's healthy. A drop in request *volume* alongside flat latency is a stall, not a good day.
4. Check sampling: traces sampled at 1% will show you nothing about a 0.5% failure; head-based sampling systematically discards errors unless you sample errors specifically.
5. Walk the layers the dashboard doesn't cover: CDN, load balancer, TLS termination, client-side JS, mobile app version, third-party scripts. Server-side 200s tell you nothing about a broken bundle.
6. Look at the health check definition. If it's `GET /health` returning a static 200, it proves the process is alive and nothing else.

**Likely causes, ranked**
1. **Averages hiding the tail.** Tell: p99 (and p99.9) are wildly off while the mean is flat; complaints come from the heaviest users.
2. **Monitoring the wrong layer.** Tell: server metrics green, client/RUM metrics bad; the failure is at the edge, the CDN, or in the browser.
3. **Segment-specific breakage** — one tenant, one region, one app version. Tell: aggregate is fine because the segment is 0.5% of traffic; break down by every dimension you have.
4. **Coordinated omission / a stall.** Tell: request volume dipped, latency didn't move. The missing requests are the incident.
5. **Health check too shallow** — process alive, dependency dead, LB keeps routing. Tell: the box passes health checks while returning garbage or 500s.
6. **The complaint is real but not technical** — a data or business-logic error producing correct-looking 200s. Tell: no metric will ever show this; only correctness checks will.

**The staff-level answer.** Say the sentence: *"green dashboards are a claim about my monitoring, not about my users."* When your telemetry and your customers disagree, the customers are right and the telemetry is the bug — treat the observability gap as the primary incident. Mitigation here is partly organisational: get the customer's request ID or session, trace it end to end, and treat support tickets as a legitimate signal source with a path into on-call. The staff-level output is a reclassification: this isn't one incident, it's the discovery that your SLIs don't measure the user's experience. The fixes are structural — SLIs defined at the client boundary (RUM or synthetic user journeys), percentile-based alerting rather than averages, tail-based sampling so errors and slow traces are always kept, deep health checks that exercise a real dependency, and per-segment SLO breakdowns so a small-but-total failure can't hide inside a large healthy aggregate.

---

## The general method

- **Define the symptom before touching anything.** "Slow" is not a symptom. Slow for whom, on which endpoint, at which percentile, since when, compared to what.
- **Establish a baseline.** Every number is meaningless alone. 60% utilisation is a crisis if normal is 8% and unremarkable if normal is 55%.
- **Bisect by layer, not by guess.** Client → DNS → network → LB → app → runtime → dependency → kernel → hardware. Each check should rule a layer in or out, halving the search space. If a check can't change your mind, don't run it.
- **Break the aggregate down by every dimension you have.** Host, version, region, tenant, endpoint, client version. Low-rate symptoms are usually one thing failing totally, hidden inside an average.
- **Mitigate before you diagnose.** Roll back, drain the host, fail out the region, restart on a schedule. Stopping customer pain does not require understanding. The rollback is also a free experiment.
- **Change one thing at a time,** and write down what you changed and when. Three simultaneous fixes teach you nothing about which one worked.
- **Preserve evidence before you destroy it.** Thread dump, heap dump, `perf` capture, packet capture — take it *before* the restart, or you'll be doing this again next week.
- **Write it down as you go.** A running timeline in the incident channel is both the coordination mechanism and 80% of the postmortem.

## What separates senior from staff here

- **A senior engineer finds the cause. A staff engineer also asks why it took this long to detect, and what class of incident this belongs to.** Every scenario above has a detection gap, and the gap is usually a bigger finding than the bug.
- **Staff answers lead with blast radius and mitigation, not with the diagnosis.** How many users, how much error budget, can we stop the bleeding in five minutes — before any theory about root cause.
- **Staff engineers name contributing factors in the plural.** There's the bug, *and* the missing alert that let it run for twenty minutes, *and* the stale runbook, *and* the canary gate that only checked error rate. Single-root-cause postmortems are a smell.
- **Staff engineers generalise the fix.** Not "I bounded that cache" but "no cache in this codebase has a bound, and nothing enforces that" — the fix targets the class, not the instance.
- **Staff engineers know when to stop.** They can say "this is a transit provider's routing change; I'll mitigate around it and file with them," or "this is inside our error budget, we fix it Monday" — and they can distinguish an incident from a capacity-planning problem wearing an incident's clothes.
