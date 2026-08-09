# Firm-attributed questions — AI labs and big tech infra

## How to read this

Every question below is in one of two tiers, and the tier is stated explicitly. This
matters more than the questions themselves.

**Tier A — Reported.** Someone published this as a question they were actually asked,
or the company published it themselves. Source URL is inline. Tier A here is genuinely
thicker than in the HFT space: Cloudflare published its own TCP question list on the
corporate blog, community SRE question banks tag individual questions with the company
that asked them, and Meta/Google's interview structures are documented well enough that
the *shape* of the round is not in dispute.

**Tier B — Representative.** No public report ties this question to that company. It is
inferred from the company's published stack, its engineering blog, its job descriptions,
and what the role archetype demands. Useful for practice. **Not evidence that anyone was
ever asked it.** Tier B is labelled *representative, not reported* at the section level — every question under a Tier B heading carries that caveat, whether or not the individual line repeats it.

Three caveats that apply to all of Tier A:

1. **Self-reported questions are garbled.** A candidate writes up an interview from
   memory days later. Nuance is the first casualty — the interviewer's actual probe
   ("why did you reach for `strace` before `perf`?") disappears and what survives is the
   surface prompt ("they asked me about strace").
2. **They are stale.** Question banks accumulate over a decade. Google's SRE loop, Meta's
   PE loop, and every AI lab's infra loop have all been restructured since most of these
   posts were written. AI-lab loops in particular are less than four years old and still
   moving.
3. **Topic clusters beat attributions.** Nobody has a list of the exact questions your
   panel will ask. What is stable is the *cluster*: "here is a slow server, find out why"
   is asked by Google, Meta, Amazon, LinkedIn, Dropbox, Stripe, and Datadog, in slightly
   different words. Prepare clusters. Treat the attributions as flavour, not a study plan.

Siblings: `../05_debugging_a_slow_server/` is the single highest-yield prep for the SRE/PE
archetype. `../09_containers_and_cgroups/` covers the container failure modes below.
`../12_incident_scenarios/` covers the incident-response and postmortem cluster.

## What each employer actually probes

| Company | Role archetype | What the systems round tends to cover |
|---|---|---|
| Google | SRE (SWE and SysEng ladders) | Unix internals dive, a dedicated troubleshooting round on a broken service, NALSD (non-abstract large system design — real capacity numbers, not boxes and arrows), coding |
| Meta | Production Engineer | Two-part: PE-coding (practical, plain editor, no autocomplete) and "PE basics" — open-ended Linux/OS debugging of an unhealthy web server or DB. You get raw `top`/`strace`/`lsof`/`/proc` output and interpret it live |
| LinkedIn | SRE | Linux debugging, JVM-adjacent memory questions, on-call scenarios, Kafka-shaped distributed systems design |
| Dropbox | SRE | Linux and networking depth, storage systems, capacity/design; historically strong on filesystem and block-layer questions |
| Stripe | Infra / Platform SWE | A long *debugging round on a real working codebase* — you get a repo and a bug. Plus API/reliability design, idempotency, retries |
| Databricks | Infra SWE | JVM/Spark internals, shuffle and spill behaviour, object-store semantics, multi-tenant isolation |
| Snowflake | Infra SWE | Query execution, storage/compute separation, caching layers, C++ systems depth |
| Cloudflare | Infra / Edge SWE | Deep TCP/IP and Linux networking — they publish the flavour of it. eBPF/XDP, anycast, Rust/Go systems |
| Datadog | Infra SWE / SRE | Time-series ingest at volume, agent internals (an agent *is* a Linux process on someone else's box), cardinality, observability design |
| Netflix | SRE / Core Platform | JVM and Linux performance analysis (Brendan Gregg's USE method originated in this org), chaos/failure injection, regional failover |
| Amazon / AWS | SysDE, SDE-Infra | Linux boot process, "what happens when you curl", TCP vs UDP, on-call troubleshooting walkthroughs, plus LP behavioural in every round |
| Microsoft / Azure | Infra SWE / SRE | Hypervisor and virtualisation, host/guest boundaries, multi-tenancy, Windows+Linux hybrid |
| Uber | SRE / Infra | Sharding, service mesh, Go runtime, mobile-to-backend latency chains |
| Airbnb | Infra / Prod Platform | Service migration, deploy safety, MySQL-shaped data layer |
| Coinbase / Rubrik | Infra / SRE | Rubrik leans hard on filesystem, storage, and distributed-consensus internals; Coinbase on availability and key-management-adjacent reliability |
| OpenAI | Compute Infra / Training Platform | GPU and NIC topology, NCCL and collective communication behaviour, firmware/thermals/failure modes, cluster scheduling bottlenecks, profiling training workloads end to end |
| Anthropic | Infrastructure Engineer | Large-scale training and serving infra, GPU cluster management, Kubernetes/Terraform, and explicit failure-mode-first design thinking |
| NVIDIA | Systems SW / Solutions Architect | CUDA and the driver stack, multi-GPU NCCL misconfiguration, TensorRT/Triton serving, RDMA/RoCE and InfiniBand, Linux kernel networking |

The four archetypes differ from each other far more than the companies within an
archetype do. An OpenAI compute-infra loop and a Google SRE loop share maybe 40% of
surface area; a Google SRE loop and a Meta PE loop share 80%.

## Tier A — reported questions

### Cloudflare — published by Cloudflare itself

This is the strongest Tier A source in the whole document: the company posted its own
question list. Source: <https://blog.cloudflare.com/cloudflare-interview-questions/>

- "What is the lowest TCP port number?"
- "The TCP frame has an URG pointer field, when is it used?"
- "Can the RST packet have a payload?"
- "What does the PSH flag actually do?"
- "Can a 'UDP' packet have a checksum field set to zero?"
- "What is a stupid window syndrome?" (silly window syndrome)
- "What are the CWE and ECE flags in TCP header?" [sic — the post says CWE; the flag is CWR]
- "Can a SYN packet have a payload?" (the post's own hint is "new RFC proposals"; it is pointing at TCP Fast Open)
- ICMP packet-too-big messages contain part of the original packet — what is the minimal
  payload length Linux accepts?
- "Linux has a `tcp_no_metrics_save` sysctl setting. What does it save and for how long?"
- "What are the differences in checksumming algorithms in IPv4 and IPv6?"

Read the tone: these are trivia-shaped on the surface but they are screening for someone
who has actually read packet captures and RFCs rather than someone who has memorised the
three-way handshake diagram.

### Google — SRE

Community bank with per-question company tags, source:
<https://github.com/rishiloyola/SRE-Interviews>

- "A fork bomb has been launched on your system. How do you stop it?" *(tagged Google)*
- "You are trying to run a command but it says no more PIDs available. What can be the
  reason? How will you solve the issue?" *(tagged Google)*
- Difference between the external `kill` binary and the shell built-in `kill`. *(tagged Google)*
- Which Linux commands are shell built-ins? *(tagged Google)*
- "Explain a routing protocol. You can pick any routing protocol." *(tagged Google)*
- "How many machines do you need when you design an online photo uploading service?" —
  follow-ups on SPOF and load balancing. *(tagged Google, and this is the NALSD shape:
  the question is explicitly about machine counts, not architecture diagrams)*

Structure of the loop is widely and consistently reported: a Unix/systems internals dive,
a dedicated troubleshooting round, NALSD, and coding. Sources:
<https://igotanoffer.com/blogs/tech/google-site-reliability-engineer-interview>,
<https://github.com/AceInterviews/google-sre-interview-handbook>. The community handbooks
are prep material rather than reported transcripts — treat their *questions* as Tier B and
their *structure* claims as Tier A.

### Meta — Production Engineer

Source: <https://gist.github.com/ameenkhan07/4f0a65fb2bdec58656850f09ef8e2c48> and
<https://igotanoffer.com/blogs/tech/facebook-production-engineer-interview>

Reported round definition, near-verbatim: *"45-minute systems interview, focus on
responding to real world problems with an unhealthy service, such as a web server or
database."* Reported design round framing: *"taking an ambiguous question of how you might
build a system and letting you guide the way."*

Reported topic surface for the systems round: memory management and allocation, swapping,
I/O performance, CPU analysis, the UNIX process lifecycle, system calls, `tcpdump`, shell
scripting. Reported tool surface you are expected to read output from: `uptime`, `dmesg`,
`vmstat`, `mpstat`, `pidstat`, `iostat`, `free`, `sar`, `top`, `ps`, `strace`, `tcpdump`,
`netstat`, `lsof`.

Reported specific scenarios: diagnosing "no space left on device" when `df` shows free
space (inodes), diagnosing paging/swapping behaviour, network fault isolation. The
methodology framing reported is explicitly Brendan Gregg's — USE method, workload
characterisation, CPU profile method with flame graphs — and the anti-pattern the write-up
names is the "drunk man anti-method" of firing off commands with no hypothesis.

### Amazon / AWS — Systems Development Engineer

Sources: Blind threads
<https://www.teamblind.com/post/Systems-Development-Interview-at-Amazon-JR0Ly6RG>,
<https://www.teamblind.com/post/amazon-system-development-engineer-ii-interview-experience-dssle8vm>,
and <https://www.geeksforgeeks.org/amazon-interview-experience-for-system-development-engineer-exp-6-months/>

- "What happens when you `curl` a URL?" (reported as a phone-screen staple)
- TCP vs UDP, and when you would choose each
- A troubleshooting round structured as a conversation about an on-call problem — a
  crashing or erroring service — where each answer generates the next question
- "What would you do if the webpage you are currently on blacks out?"

(An earlier draft also listed "explain the Linux boot process from power-on to the login
prompt" here. It appears in none of the three sources cited for this section, so it has been
removed from Tier A — it is a plausible Amazon question, but not a sourced one.)

Reported structurally: for some SysDE loops, Linux and networking depth *replaces* a
coding round rather than supplementing it.

### NVIDIA

Sources: <https://igotanoffer.com/en/advice/nvidia-software-engineer-interview>,
<https://www.glassdoor.com/Interview/NVIDIA-Solutions-Architect-Interview-Questions-EI_IE7633.0,6_KO7,26.htm>,
<https://www.teamblind.com/post/nvidia-system-software-cuda-driver-team-interview-vbpwrhzi>

Reported themes rather than clean verbatim questions: how to keep a CUDA kernel scalable
across GPU architectures; how to optimise host-to-device transfer; common CUDA pitfalls.
For the customer-facing architect ladder, reported scenario categories include TensorRT
engine build failures, NCCL misconfiguration in multi-GPU setups, and KV-cache memory
pressure in a live deployment. Systems-software ladders report NCCL/NVSHMEM, RDMA/RoCE,
DPDK, and Linux kernel networking as the surface.

### OpenAI and Anthropic

**Honestly thin.** I found no credible public transcript of a specific Linux or GPU
debugging question asked in an OpenAI or Anthropic infra loop. The loops are new, the
candidate pool is small, and NDA compliance appears higher than at the big-tech firms.

What *is* Tier A is the published job description surface, which is unusually specific and
is effectively a syllabus. OpenAI's Compute Infrastructure posting
(<https://openai.com/careers/software-engineer-compute-infrastructure-san-francisco/>)
names: improving NCCL and collective-communication behaviour; reasoning about GPUs, NICs,
topology, firmware, thermals, and failure modes; profiling training workloads across
compute, memory, storage, networking, and cluster scheduling bottlenecks. Anthropic infra
postings name GPU cluster management, Kubernetes, Terraform, and failure-mode-first
resilience design.

Everything specific in the GPU section below is therefore **Tier B**.

### Stripe, Databricks, Netflix, Snowflake, Datadog, Uber, Airbnb, Dropbox, LinkedIn, Coinbase, Rubrik

Thin on verbatim Tier A. The one solid structural report is Stripe's **debugging round on
a real repository** — you are handed a working codebase with a bug and must find it, which
is a different skill from whiteboard troubleshooting
(<https://medium.com/tech-pulse/navigating-the-debugging-interview-insights-from-stripe-and-retool-697cead7c4db>).
Glassdoor pages exist for all of these but the systems-round content is mostly summarised
into uselessness ("asked about my experience"). I am not going to pad this section with
questions I cannot source.

## Tier B — representative questions by topic cluster

*Everything in this section is representative, not reported.*

### Linux triage under time pressure
*Emphasised by: Google SRE, Meta PE, Amazon SysDE, LinkedIn, Dropbox, Netflix.*

1. Load average is 40 on an 8-core box but CPU is 15% idle-ish and `%us`+`%sy` is low. Where is the load coming from?
2. `df` says the disk is 40% full; writes fail with ENOSPC. Explain.
3. A process is in `D` state and won't die. What is it waiting on and how do you find out?
4. `free -m` shows 200 MB free out of 128 GB. Is the machine out of memory?
5. Latency on one service jumped from 2 ms to 200 ms with no deploy. Walk me through the first five minutes.
6. You can't SSH into a host but it answers ICMP and its service still serves traffic. What's happening?
7. A file was deleted but disk space wasn't reclaimed. Why, and how do you reclaim it without a restart?
8. `strace` shows the process spending all its time in `futex`. What does that tell you?

### Container and Kubernetes failure modes
*Emphasised by: Anthropic, Datadog, Databricks, Uber, Airbnb, and every AI lab running training on K8s.*

1. A pod is OOMKilled but the application never saw an allocation failure. Explain the mechanism.
2. Why does a JVM (or any runtime) inside a container see the host's core count, and what breaks as a result?
3. A container is throttled to 40% of its CPU quota while showing 30% utilisation. Explain CFS quota and period.
4. Pod-to-pod traffic works; pod-to-external-service intermittently times out. Where do you look?
5. Node reports `DiskPressure` and starts evicting. What actually filled up?
6. A sidecar keeps the pod alive after the main container exits. How do you model job completion correctly?
7. Why can a `readinessProbe` passing while `livenessProbe` fails create a rolling outage?

### Distributed systems failure
*Emphasised by: Stripe, Snowflake, Databricks, Cloudflare, Coinbase, Rubrik.*

1. A retry policy caused an outage. Describe the mechanism and the fix (jitter, budgets, circuit breaking).
2. Your service is up, downstream is up, and end-to-end fails. How do you find the layer?
3. Explain how a clock skew of 400 ms breaks a system you have worked on.
4. Cache stampede after a deploy — three ways to prevent it, with trade-offs.
5. Design idempotency for a payment API where clients retry aggressively.
6. Half the fleet sees a new config, half doesn't, and behaviour is inconsistent. How do you make rollout atomic enough?

### Observability and on-call
*Emphasised by: Datadog, Netflix, Google SRE, LinkedIn.*

1. Design an alert for "the checkout flow is broken" that doesn't page on a single-host blip.
2. Your p99 is fine and users are complaining. Explain how both can be true.
3. Metric cardinality exploded and the TSDB fell over. What did someone add, and how do you prevent it structurally?
4. What do you instrument first in a service you did not write?
5. Distinguish SLI, SLO, and error budget with a concrete number, and say what you do when the budget is exhausted.
6. Logs, metrics, traces: what question is each one *bad* at answering?

### Capacity and load
*Emphasised by: Google (NALSD is exactly this), Amazon, Snowflake, Uber.*

1. Estimate the machine count for a photo-upload service at 10k uploads/sec. Show the arithmetic — disk, network, IOPS.
2. Your service needs 2× headroom. How do you prove the current headroom rather than guess it?
3. A load test saturates at 60% CPU. What is the actual bottleneck likely to be?
4. Compute the storage and network cost of retaining 90 days of logs at 50 GB/day, compressed.
5. When is vertical scaling the right answer, and what stops it?

### Incident response and postmortems
*Emphasised by: everyone; weighted heaviest at Google, Meta, Amazon (via LPs), Netflix.*

1. Walk me through an incident you ran. What did you do in the first 60 seconds?
2. Mitigate first or diagnose first — when do you choose which?
3. Write the trigger, the root cause, and the contributing factors for an outage you have lived through, and keep them distinct.
4. What makes a postmortem blameless in practice rather than in wording?
5. How do you decide to roll back versus roll forward at 3 a.m.?

See `../12_incident_scenarios/` for worked versions.

## The GPU / distributed-training cluster, in more depth

*All Tier B — representative, not reported. Derived from the OpenAI/Anthropic/NVIDIA
published role surface. This is the cluster that separates AI-infra loops from ordinary
SRE loops, and it is badly under-covered in standard prep.*

1. **A distributed training job hangs with no error. All ranks alive, GPUs at 100% util, no progress.**
   Strong answer: a collective is mismatched — one rank entered a different op or a
   different shape. Util is 100% because NCCL spins. Dump per-rank stacks (`py-spy dump`
   on every rank), set `NCCL_DEBUG=INFO` and `TORCH_NCCL_ASYNC_ERROR_HANDLING=1`, compare
   the last collective each rank logged, find the rank that diverged and why (a data-dependent
   branch, a rank-specific `if`, an uneven last batch).

2. **Find the straggler rank in a 1024-GPU job.**
   Strong answer: instrument per-step time per rank and look at the *distribution*, not the
   mean; in a synchronous all-reduce everyone reports the max, so you need per-rank timing
   *before* the collective barrier. Then correlate with host: thermals, clocks
   (`nvidia-smi -q -d PERFORMANCE` for throttle reasons), ECC errors, NIC error counters,
   a slow NFS mount.

3. **The job runs at full speed for six hours, then throughput drops 30% and stays there.**
   Strong answer: enumerate the things that change over time — thermal/power throttling as
   the datacentre warms, memory fragmentation forcing allocator syncs, a filesystem or
   object-store client degrading, a leaked host-memory buffer pushing you into swap,
   checkpoint cadence coinciding with the drop, or one node degrading and dragging the
   collective. Diff `nvidia-smi` throttle reasons and per-rank step time before/after.

4. **You get CUDA OOM at step 5000 when steps 1–4999 were fine.**
   Strong answer: this is fragmentation or a slow leak, not a sizing error. Distinguish
   *reserved* vs *allocated* in the allocator stats — if reserved is high and allocated is
   low, it's fragmentation from variable-length sequences. Fixes: bucket/pad sequence
   lengths, set `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`, drop the peak with
   activation checkpointing. A real leak shows monotonically rising allocated.

5. **Distinguish GPU OOM from host OOM in a training job, from symptoms alone.**
   Strong answer: GPU OOM raises a catchable Python exception naming device memory; host
   OOM gets you killed by the kernel OOM-killer — check `dmesg` and the cgroup's
   `memory.events`. Host OOM is usually the dataloader: too many workers × prefetch depth
   × pinned buffers.

6. **Why does the training loop stall on a fast filesystem when the GPU is idle 20% of the time?**
   Strong answer: it's the input pipeline. Check whether workers are CPU-bound (augmentation),
   IO-bound (small random reads on an object store — fix with sharded sequential formats),
   or transfer-bound. Pinned memory plus non-blocking H2D copies plus a prefetch depth of
   ≥2 lets the copy overlap compute; without pinning, the copy is staged through a bounce
   buffer and serialises.

7. **How much host RAM should you provision per GPU, and why is pinned memory a distinct budget?**
   Strong answer: pinned (page-locked) memory is unswappable and reduces what the kernel
   can reclaim; over-pinning starves the page cache and can trigger host OOM even with
   "free" memory reported. Budget explicitly: dataloader workers × per-worker buffers ×
   prefetch, plus the checkpoint staging buffer.

8. **PCIe vs NVLink topology — when does it change your parallelism strategy?**
   Strong answer: NVLink intra-node is roughly an order of magnitude faster than PCIe, so
   the parallelism dimension with the heaviest per-step communication (tensor parallelism)
   belongs *inside* the NVLink domain, and the cheapest (data/pipeline parallel) crosses
   nodes. Read the actual topology with `nvidia-smi topo -m` before assuming. A job placed
   across two NUMA/PCIe roots without NVLink between the paired GPUs will silently run at a
   fraction of expected speed.

9. **NUMA effects on a GPU host.**
   Strong answer: bind dataloader workers and the NIC to the same NUMA node as the GPU they
   feed. Cross-socket H2D copies traverse the inter-socket link and cost bandwidth and
   latency. `numactl`, `nvidia-smi topo -m`, and the NIC's `local_cpulist` are the tools.

10. **GPUDirect RDMA — what does it eliminate, and when does it silently not engage?**
    Strong answer: it lets the NIC DMA straight into GPU memory, removing the host bounce
    buffer and a pair of copies. It requires the GPU and NIC under the same PCIe switch (or
    at least the same root complex), the right kernel module (`nvidia_peermem`/`gdrdrv`),
    and matching driver/firmware. When the prerequisites are missing, NCCL falls back to
    host-staged transfer and you just see "slower than expected" with no error — `NCCL_DEBUG=INFO`
    tells you which transport was actually selected.

11. **InfiniBand vs RoCE: what changes operationally?**
    Strong answer: RoCEv2 runs RDMA over Ethernet and therefore needs a lossless fabric
    built by hand — PFC and ECN/DCQCN tuned consistently across every switch. Misconfigure
    it and you get pause storms or silent congestion collapse under all-reduce. IB brings
    credit-based flow control natively. Either way, check link error counters and rate,
    because one degraded link at 25% rate throttles the whole collective.

12. **Checkpoint write amplification at scale — why does saving a 1 TB checkpoint cost far more than 1 TB of writes?**
    Strong answer: naive checkpointing has every rank write its own shard plus optimizer
    state (often 2–4× parameter bytes for Adam), and if all ranks write simultaneously you
    burst the storage backend and stall every rank. Mitigations: asynchronous/staged
    checkpointing (copy to host, write in background), sharded checkpoint formats, staggered
    writers, and checkpointing at a cadence justified by MTBF arithmetic — the right interval
    is roughly `sqrt(2 × checkpoint_cost × MTBF)`.

13. **Detect a single bad GPU in a 4096-GPU cluster before a training run finds it for you.**
    Strong answer: continuous health-checking — `dcgmi diag` at increasing levels, XID error
    monitoring in `dmesg`/`nvidia-smi -q`, ECC volatile/aggregate error counts, per-device
    achieved bandwidth on a synthetic all-reduce, and per-device step-time outlier detection
    on real jobs. Then automate draining and cordoning: the goal is that a bad GPU removes
    itself, not that a human notices a slow job.

14. **A job crashes with `NCCL error: unhandled system error` on one node only.**
    Strong answer: NCCL surfaces almost everything as a generic error, so triage by layer —
    driver/firmware version skew between nodes (`nvidia-smi -q` VBIOS and driver), fabric
    (link down, `ibstat`, error counters), transport selection (`NCCL_DEBUG=INFO` shows
    ring/tree construction and chosen transport), then host limits (file descriptors, shared
    memory size, `ulimit -l` for pinned memory — a small `memlock` limit is a classic
    silent killer in containers).

15. **How do you make a 10,000-GPU job survive a node failure?**
    Strong answer: the failure rate at that scale means node loss is routine, not
    exceptional. Requires fast failure detection (collective timeouts, not TCP timeouts),
    elastic or restart-from-checkpoint semantics, spare capacity pre-warmed, deterministic
    data-loader resumption so you don't re-train on the same samples, and checkpoint
    intervals derived from measured MTBF.

## The 20 questions to actually prepare

Ranked by expected value across the whole employer set.

1. **"The server is slow — go."** Strong answer: a stated hypothesis before every command; USE method; narrow to CPU/memory/IO/network/lock before touching the app.
2. **`df` shows space free, writes fail ENOSPC.** Inodes, or a deleted-but-open file holding blocks.
3. **Process stuck in `D` state.** Uninterruptible sleep on IO; `/proc/PID/stack`, `/proc/PID/wchan`, the underlying device or NFS mount.
4. **High load, low CPU.** Runnable + uninterruptible both count toward Linux load; find the IO or lock.
5. **OOMKilled container with no in-app allocation failure.** cgroup limit enforced by the kernel, not the allocator; `memory.events`, `dmesg`.
6. **What happens when you `curl` a URL.** DNS → TCP → TLS → HTTP, with the syscalls and the failure mode at each layer. Cross-ref `../03_url_to_pixels_and_dns/`.
7. **CPU throttling at low utilisation.** CFS quota/period; bursty work exhausts quota within a period.
8. **Latency jumped with no deploy.** Change-detection discipline: config, dependency, data volume, neighbour, hardware.
9. **Design an alert that doesn't page falsely.** SLO-based, multi-window multi-burn-rate, symptom not cause.
10. **NALSD: machine count for a stated workload.** Real arithmetic — bytes, IOPS, cores — and a stated bottleneck.
11. **`strace` vs `perf` vs eBPF — when each.** Syscall-level vs sampling vs low-overhead production tracing. Cross-ref `../08_tracing_and_profiling/`.
12. **TCP connection failure taxonomy.** SYN retransmit vs RST vs timeout vs accept-queue overflow; `ss -s`, `netstat -s`, listen backlog.
13. **Debugging a hung NCCL all-reduce.** Per-rank stack dump, last-collective diff, `NCCL_DEBUG=INFO`.
14. **GPU OOM at step 5000.** Fragmentation vs leak; reserved vs allocated; variable sequence lengths.
15. **Finding the straggler rank.** Per-rank timing before the barrier; correlate with thermals, ECC, NIC counters.
16. **Retry storm postmortem.** Exponential backoff with jitter, retry budgets, circuit breakers, load shedding.
17. **Memory: RSS vs VSZ vs PSS, and what "free" means.** Page cache is not used memory; shared pages are double-counted in RSS. Cross-ref `../06_memory_internals/`.
18. **Fork bomb / PID exhaustion.** `pids` cgroup controller, `ulimit -u`, `kernel.pid_max`, and why you may not be able to spawn a shell to fix it.
19. **Checkpointing strategy at scale.** MTBF-derived interval, async staging, sharded writes, deterministic resumption.
20. **Run an incident.** Mitigate before diagnose; declare roles; communicate on a cadence; write the postmortem with trigger and root cause kept distinct.

Numbers 1–12 cover the SRE/PE/cloud archetypes. Numbers 13–15 and 19 are the AI-infra
differentiator — if you are targeting OpenAI, Anthropic, or NVIDIA, they are not optional
extras, they are the round.
