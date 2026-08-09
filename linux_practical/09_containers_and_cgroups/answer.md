# Containers and cgroups

## What IS a container?

### The answer that scores

There is no "container" object in the Linux kernel. There is no `struct container`, no `create_container()` syscall. A container is a **normal process** that the kernel has been told to lie to:

- **namespaces** control what the process can *see* (its view of the system)
- **cgroups** control what it can *use* (its share of resources)
- a **layered root filesystem** (overlayfs) plus `pivot_root`/`chroot` gives it its own `/`
- **capabilities, seccomp, LSM (AppArmor/SELinux)** narrow what it's allowed to *do*

Runtimes like `runc` are just programs that call `clone(2)` with the right `CLONE_NEW*` flags, write to some cgroup files, mount an overlay, and `execve` your binary. `ps aux` on the host shows the container's processes as ordinary processes, because that's what they are. This is why containers start in milliseconds and why they share the host kernel — a kernel panic or a kernel CVE is a shared blast radius, unlike a VM.

### The namespaces

| Namespace | Isolates | Flag |
|---|---|---|
| `mnt` | mount points / filesystem view | `CLONE_NEWNS` |
| `pid` | process IDs; first process becomes PID 1 | `CLONE_NEWPID` |
| `net` | interfaces, routes, iptables, sockets, ports | `CLONE_NEWNET` |
| `uts` | hostname and domainname | `CLONE_NEWUTS` |
| `ipc` | SysV IPC, POSIX message queues, shared memory | `CLONE_NEWIPC` |
| `user` | uid/gid mappings — root inside ≠ root outside | `CLONE_NEWUSER` |
| `cgroup` | the cgroup root you see in `/proc/self/cgroup` | `CLONE_NEWCGROUP` |
| `time` | `CLOCK_MONOTONIC`/`BOOTTIME` offsets (5.6+) | `CLONE_NEWTIME` |

`user` is the only one an unprivileged process can create, which is what makes rootless containers (Podman, rootless Docker) possible.

### Prove it on a shell

```bash
# a "container" in one command: new pid+mount+uts ns
sudo unshare --pid --mount --uts --fork --mount-proc bash
hostname demo; ps aux        # you are PID 1, only your procs visible

lsns                          # every namespace on the box + owning pid
ls -l /proc/$$/ns/            # inode per ns; same inode = same namespace
readlink /proc/1/ns/net /proc/$PID/ns/net   # compare to see if shared

# join an existing container's namespaces from the host
CPID=$(docker inspect -f '{{.State.Pid}}' web)
sudo nsenter -t $CPID -n -p -m ip addr
```

Two processes are "in the same container" precisely when those `/proc/PID/ns/*` inodes match.

## cgroups v1 vs v2

### Why v1 was a mess

v1 gave each controller (`cpu`, `cpuacct`, `memory`, `blkio`, `pids`, `devices`…) its **own independent hierarchy**. A process could sit at `/sys/fs/cgroup/memory/foo` and `/sys/fs/cgroup/cpu/bar` simultaneously. Controllers couldn't cooperate — the classic casualty being memory vs blkio, so writeback I/O could never be attributed and throttled coherently. `cpu` and `cpuacct` were split for no user-facing reason.

### v2: the unified hierarchy

One tree. A process belongs to exactly one cgroup, and controllers are enabled per-subtree via `cgroup.subtree_control`. Key rules: only leaf cgroups may contain processes ("no internal process" constraint), and delegation to unprivileged users is a supported first-class feature (this is what makes systemd user slices and rootless containers work).

v2 is the default on essentially everything modern: systemd 243+ defaults (v243 flipped the build-time default to the unified hierarchy; 232-era systemd was still legacy/hybrid), Fedora 31+, Ubuntu 21.10+, RHEL 9, Amazon Linux 2023, and Kubernetes has had cgroup v2 GA since 1.25.

```bash
stat -fc %T /sys/fs/cgroup      # cgroup2fs = v2, tmpfs = v1 (or hybrid)
cat /proc/self/cgroup           # v2: single line "0::/user.slice/..."
ls /sys/fs/cgroup/kubepods.slice/...scope/   # cpu.max cpu.stat memory.max io.stat
cat /sys/fs/cgroup/cgroup.controllers
```

Name-mapping worth memorizing: v1 `cpu.cfs_quota_us`/`cpu.cfs_period_us` → v2 `cpu.max`; v1 `memory.limit_in_bytes` → v2 `memory.max`; v1 `memory.usage_in_bytes` → v2 `memory.current`.

## CPU limits and throttling

This is the highest-value modern debugging topic. Learn it cold.

### How the limit actually works

```bash
cat /sys/fs/cgroup/cpu.max
# "50000 100000"  => 50ms of CPU time per 100ms period == "0.5 CPU"
# "max 100000"    => unlimited (no limit set)
```

The CFS bandwidth controller is **not** a rate governor that smooths you to 50%. It's a bucket refilled every 100 ms. Your cgroup burns quota at the rate of *all runnable threads combined*. A 10-thread Go or Java app with a 0.5 CPU limit consumes its 50 ms of quota in **5 ms of wall clock**, then every thread is dequeued and the cgroup **stalls for the remaining 95 ms** of the period.

Average CPU on the dashboard reads 45%. p99 latency is destroyed, because any request unlucky enough to land in the stalled window eats up to ~95 ms of pure waiting. This is why "we're only at 40% CPU but p99 exploded" is a throttling signature, not a capacity signature.

### Measure it

```bash
cat /sys/fs/cgroup/cpu.stat
# nr_periods 12043      periods elapsed
# nr_throttled 4102     periods in which we ran out of quota
# throttled_usec 918_000_000   total stalled time
```

`nr_throttled / nr_periods` is the throttle ratio. Anything above a few percent is meaningful for a latency-sensitive service; 20% throttling routinely turns a 30 ms p99 into 130 ms.

```bash
kubectl exec POD -- sh -c 'cat /sys/fs/cgroup/cpu.stat || cat /sys/fs/cgroup/cpu/cpu.stat'
# cluster-wide, from cAdvisor:
# rate(container_cpu_cfs_throttled_periods_total[5m])
#   / rate(container_cpu_cfs_periods_total[5m])
```

### The runtimes don't know they're in a container

`nproc`, `runtime.NumCPU()`, `os.cpus()`, and older JVMs all report the **host's** CPU count — but get the mechanism right, because interviewers probe it. coreutils `nproc` and Go's `runtime.NumCPU()` use `sched_getaffinity(2)`; only Node's `os.cpus()` actually reads `/proc/cpuinfo` (which is indeed not namespaced). They see every host CPU because `cpu.max` is a **bandwidth** limit, not an affinity mask, and `sched_getaffinity` is untouched by CFS quota. A `cpuset` limit, by contrast, *would* change what `nproc` reports. A Go binary with `GOMAXPROCS=96` and a 1-CPU limit creates 96 P's that thrash and instantly exhaust quota.

- Go: set `GOMAXPROCS` from the limit, or use `go.uber.org/automaxprocs` (Go 1.25+ is container-aware by default).
- JVM: `-XX:+UseContainerSupport` (default since 8u191/10) sizes heap and CPU from cgroups; `-XX:ActiveProcessorCount=N` to force it. Confirm with `java -XshowSettings:system -version`.
- Node: thread pool via `UV_THREADPOOL_SIZE`; `--max-old-space-size` for heap.

### Requests vs limits in Kubernetes

`requests.cpu` sets `cpu.weight` (a *share* — only matters under contention) and drives scheduling. `limits.cpu` sets `cpu.max` — a hard ceiling enforced whether or not the node is busy. The widely-adopted guidance for latency-sensitive services: **set CPU requests, omit CPU limits**, and let shares arbitrate contention; keep memory requests == limits since memory is incompressible. If you must set CPU limits (multi-tenant, cost chargeback), set them well above steady-state, and consider a shorter `cpu.cfs_period` or CPU Manager `static` policy for pinned, guaranteed pods.

## Memory limits and OOM

### The mechanics

```bash
cat /sys/fs/cgroup/memory.max      # hard limit; hit it -> cgroup OOM kill
cat /sys/fs/cgroup/memory.high     # soft: reclaim + throttle the allocator, no kill
cat /sys/fs/cgroup/memory.current  # RSS + page cache + kernel memory charged here
cat /sys/fs/cgroup/memory.events   # low high max oom oom_kill  <-- counters
cat /sys/fs/cgroup/memory.stat     # anon, file, slab, sock breakdown
```

A container gets **OOM-killed while the host has tens of GB free**. That's the point: the cgroup OOM killer fires when *this cgroup* exceeds `memory.max` and reclaim fails, and it picks a victim from within the cgroup only. The global OOM killer is a different thing — it fires under system-wide pressure and its victim selection (`oom_score`) can hit a process in an entirely innocent cgroup. Distinguishing "we exceeded our limit" from "the node ran out" is exactly what interviewers want.

Exit code **137** = 128 + 9 (SIGKILL). In Kubernetes, `kubectl describe pod` shows `Reason: OOMKilled`, `Last State: Terminated`. Confirm from the node with `dmesg -T | grep -i "memory cgroup out of memory"` — the kernel logs the cgroup path and the victim's RSS.

`memory.high` is the underused one: instead of killing, it forces reclaim and throttles the allocating task, converting an abrupt kill into observable slowdown. Good for batch, bad for latency.

### Runtime sizing

Page cache counts toward `memory.current`, so a container doing heavy file I/O can approach its limit on cache alone — the kernel will reclaim it rather than kill, but it muddies dashboards. Use `memory.stat` `anon` for real usage.

JVM: `-XX:MaxRAMPercentage=75` (with `UseContainerSupport`) rather than a fixed `-Xmx`, and remember heap ≠ RSS — metaspace, code cache, thread stacks (1 MB each), and direct buffers live outside it, which is why a container with `-Xmx1g` and `memory.max=1Gi` gets killed. Node needs `--max-old-space-size` for the same reason: default heap sizing ignores the cgroup limit on many versions.

## PID 1 and signals

### The classic bug

The kernel gives PID 1 special treatment: signals with a default action of *terminate* are **not delivered to PID 1 unless it has installed an explicit handler**. This protects init from being accidentally killed. Inside a PID namespace, your app is PID 1.

So: `docker stop` sends SIGTERM to PID 1. If your app never registered a SIGTERM handler, the kernel drops it. Docker waits out the grace period (10 s default; Kubernetes `terminationGracePeriodSeconds`, 30 s default), then SIGKILLs. Every shutdown is a hard kill — connections cut mid-flight, no draining, no flush.

The second trap is the **shell form**:

```dockerfile
CMD python app.py          # -> /bin/sh -c "python app.py"; sh is PID 1,
                           #    sh doesn't forward SIGTERM, app never sees it
CMD ["python", "app.py"]   # exec form: python IS PID 1
ENTRYPOINT ["/entrypoint.sh"]   # inside: exec python app.py   <-- must exec
```

### Fixes

1. Use exec-form `CMD`/`ENTRYPOINT`; in wrapper scripts, `exec` the real binary so it replaces the shell.
2. Handle SIGTERM explicitly: stop accepting new work, drain, close, exit.
3. Use a real init: `docker run --init` (injects `tini`), `ENTRYPOINT ["/tini","--"]`, or `shareProcessNamespace`/`pause` semantics in k8s. Tini forwards signals and reaps zombies in ~10 KB.

### Zombie reaping

PID 1's other job. Orphaned processes are re-parented to PID 1; if PID 1 never calls `wait()`, they stay as zombies consuming PID table entries forever. An app that shells out (backups, ffmpeg, git) and doesn't reap will eventually hit the `pids.max` limit and fail to fork. Symptom: `ps` inside the container showing a growing list of `<defunct>`. Fix is `--init`/tini, not application heroics.

## Storage: overlayfs

Images are stacked read-only layers (`lowerdir`), unioned under a single writable `upperdir` for the container, presented as one `merged` mount.

```bash
mount | grep overlay
docker inspect -f '{{json .GraphDriver.Data}}' web | jq
```

### Copy-up

The first write to any file that lives in a lower layer triggers a **copy-up**: overlayfs copies the *entire file* into the upper layer before applying the write. Appending one byte to a 5 GB file in an image layer copies 5 GB first. This is why the first write is pathologically slow and why databases and any write-heavy workload must use a volume or bind mount (which bypasses the union filesystem entirely). Also: `chmod`/`chown` on a directory tree, or a build step that touches many inherited files, silently doubles image size.

### Disk exhaustion

```bash
docker system df -v            # images, containers, volumes, build cache
docker system prune -a --volumes
du -sh /var/lib/docker/overlay2/* | sort -h | tail
journalctl --disk-usage; ls -lh /var/lib/docker/containers/*/*-json.log
```

Unbounded container JSON logs and orphaned build cache are the two most common causes of a node hitting `DiskPressure` and evicting pods. Set `log-opts max-size/max-file` or use a logging driver; watch kubelet's image GC thresholds.

## Container networking

Each container gets a **net namespace** with its own loopback, interfaces, routes, and iptables rules. Connectivity is a **veth pair**: one end (`eth0`) inside the namespace, the peer on the host attached to a bridge (`docker0`, `cni0`).

```bash
ip -d link show type veth        # host side; peer index links to container
sudo nsenter -t $CPID -n ip route
iptables -t nat -L DOCKER -n     # DNAT rules for published ports
conntrack -C ; sysctl net.netfilter.nf_conntrack_max
```

Outbound traffic is MASQUERADEd to the host IP; inbound `-p 8080:80` installs a DNAT rule plus a `docker-proxy` fallback. **`localhost` inside a container is that container's own loopback**, not the host's — the single most common "it works on my laptop" failure. Use the service name (compose/k8s DNS), `host.docker.internal`, or the bridge gateway IP.

In Kubernetes, all containers in a Pod share one net namespace, held open by the **pause container** — that's why sidecars reach each other over `localhost` and why a Pod has one IP. Node-level failure mode at scale: **conntrack table exhaustion** (`nf_conntrack: table full, dropping packet` in dmesg) from high connection churn, causing random connection resets; also the classic kube-proxy iptables O(n) rule blowup at thousands of services, which is why IPVS/eBPF dataplanes exist.

## Debugging a container you can't shell into

Distroless and `scratch` images have no `sh`, no `ps`, no `curl`. That's the point — and it's a common interview scenario.

```bash
# Kubernetes: ephemeral debug container sharing the target's namespaces
kubectl debug -it POD --image=busybox:1.36 --target=app -- sh
kubectl debug node/NODE -it --image=ubuntu     # node shell, host fs at /host

# Host-side: enter the namespaces with tools from the host
CPID=$(docker inspect -f '{{.State.Pid}}' web)
sudo nsenter -t $CPID -n ss -tanp        # its sockets
sudo nsenter -t $CPID -p -m ps aux       # its processes

# No nsenter needed at all — /proc gives you everything
sudo ls  /proc/$CPID/root/app            # its filesystem, from the host
sudo cat /proc/$CPID/environ | tr '\0' '\n'
sudo cat /proc/$CPID/limits /proc/$CPID/status
sudo ls -l /proc/$CPID/fd                # open files, sockets, leaked fds
sudo cat /proc/$CPID/stack               # where it's blocked in the kernel

docker cp web:/var/log/app.log ./        # works with no shell in the image
docker run --rm --pid=container:web --net=container:web nicolaka/netshoot
```

Key insight to state out loud: the container's filesystem, env, fds, and stacks are all readable from the host through `/proc/PID/`, because it's just a process.

## Common Kubernetes failure modes worth naming

### CrashLoopBackOff triage order

1. `kubectl describe pod` — `Last State`, `Reason`, `Exit Code`, and Events.
2. `kubectl logs POD --previous` — the crashed instance's output, not the new one.
3. Exit code: **137** = SIGKILL (OOMKilled, or failed to honor SIGTERM), **143** = SIGTERM, **139** = SIGSEGV, **1/2** = app error, **127** = command not found (bad `CMD`/missing binary/wrong arch), **126** = not executable.
4. `OOMKilled` vs `Error`: OOMKilled is a memory limit problem; `Error` is the app exiting non-zero — different fixes entirely.
5. Config: missing ConfigMap/Secret, bad mount, failing init container (`Init:CrashLoopBackOff`), or a dependency not yet reachable.

### Probes

Liveness misconfiguration is a self-inflicted outage: a liveness probe that hits an endpoint sharing the app's saturated thread pool times out under load, the kubelet restarts the pod, load shifts to the remaining pods, and the whole deployment rolls over. Rules: liveness = "is it deadlocked" (cheap, generous timeout, high `failureThreshold`), readiness = "should it get traffic" (dependency checks belong here), and use `startupProbe` for slow-booting apps instead of inflating `initialDelaySeconds`.

### Shutdown

`terminationGracePeriodSeconds` starts when SIGTERM is sent — but endpoint removal from Services is *asynchronous* with it, so traffic can still arrive after SIGTERM. Add a `preStop` sleep of a few seconds so the app keeps serving while endpoints propagate, then drain. If the app ignores SIGTERM (see PID 1 above), every rollout drops in-flight requests.

### Other named failures

- `ImagePullBackOff` / `ErrImagePull`: wrong tag, missing `imagePullSecrets`, registry rate limit, wrong architecture (arm64 image on amd64 node → `exec format error`).
- `Pending` with `0/N nodes available: Insufficient cpu/memory`: requests exceed allocatable on every node — a *requests* problem, not a real usage problem. Also taints/tolerations, node selectors, unbound PVC, topology spread constraints.
- `Evicted`: node under `MemoryPressure`/`DiskPressure`; QoS class decides victims (BestEffort first, then Burstable over request, Guaranteed last).
- `CreateContainerConfigError`: referenced Secret/ConfigMap key doesn't exist.

## Debugging playbook: "the container is being killed / is slow"

```bash
# 1. Killed or crashing? Get the verdict first.
kubectl describe pod POD | sed -n '/State/,/Events/p'
#    -> OOMKilled(137) => memory. Error(N) => app. Completed => it exited on purpose.

# 2. If OOMKilled: was it our limit or the node?
cat /sys/fs/cgroup/memory.events        # oom_kill counter > 0 => our cgroup hit memory.max
cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.current
dmesg -T | grep -i "out of memory"      # names the cgroup and the victim
#    -> counter incrementing => raise limit or fix the leak/heap sizing.
#    -> counter 0 but killed => node pressure / global OOM: check node allocatable & Evicted pods.

# 3. If slow, not killed: throttling before anything else.
cat /sys/fs/cgroup/cpu.stat             # nr_throttled/nr_periods, throttled_usec
cat /sys/fs/cgroup/cpu.max
#    -> ratio >5% => raise/remove the CPU limit, or cap concurrency
#       (GOMAXPROCS / ActiveProcessorCount) so the app matches its quota.
#    -> ratio ~0 => not a quota problem; move on.

# 4. Is it even CPU-bound?
top -H -p $CPID                          # per-thread; runnable vs sleeping
cat /proc/$CPID/status | grep -E 'Threads|voluntary'
#    -> high nonvoluntary_ctxt_switches => contention/preemption
#    -> mostly sleeping => it's waiting on I/O or a downstream, not CPU.

# 5. Waiting on what?
sudo nsenter -t $CPID -n ss -tanp        # SYN-SENT / Recv-Q backlog / CLOSE_WAIT pile
sudo cat /proc/$CPID/stack               # kernel-side block point
sudo strace -f -p $CPID -c -w            # syscall time profile (needs SYS_PTRACE)
#    -> CLOSE_WAIT growth => app leaking sockets. SYN-SENT => downstream/DNS/conntrack.

# 6. Disk / io
cat /sys/fs/cgroup/io.stat; iostat -x 1 3
dmesg -T | grep -i conntrack             # "table full, dropping packet"
docker system df                          # node DiskPressure candidates

# 7. Node-level sanity, always last but never skipped
kubectl describe node NODE | sed -n '/Conditions/,/Allocated/p'
uptime; vmstat 1 5                        # steal time => noisy neighbour / cloud host
```

Order matters: verdict → memory → throttling → CPU-bound? → blocked on what → node. Each step rules a whole class out.

## Questions you'll actually get

**"What is a container, in kernel terms?"** — checking that you know there's no container primitive: namespaces + cgroups + overlayfs + a normal process.

**"Name the namespaces and what each isolates."** — breadth check; bonus for user, cgroup, and time namespaces and for knowing user ns enables rootless.

**"Container is at 40% average CPU but p99 latency is terrible. Why?"** — the flagship: CFS quota exhaustion mid-period causing hard stalls; do you reach for `cpu.stat`.

**"A pod is OOMKilled but `free -g` on the node shows 40 GB available. Explain."** — cgroup OOM killer vs global OOM killer; `memory.max` is per-cgroup.

**"Your app ignores `docker stop` and takes 10 seconds to die every deploy."** — PID 1 has no default signal handlers; shell-form CMD; `exec`, tini, `--init`.

**"What does PID 1 do besides run your app?"** — zombie reaping; consequences of not doing it (`pids.max`, `<defunct>` pileup).

**"Why does my Java/Go app see 96 CPUs when the limit is 1?"** — `cpu.max` is a bandwidth limit, not an affinity mask, so `sched_getaffinity` (what `nproc` and `runtime.NumCPU()` actually call) still returns every host CPU; a cpuset *would* change it. Fix with `GOMAXPROCS`, `UseContainerSupport`, `ActiveProcessorCount`.

**"Should you set CPU limits in Kubernetes?"** — requests vs limits, `cpu.weight` vs `cpu.max`, the "requests yes, CPU limits usually no, memory limits yes" position and its tradeoffs.

**"Why is the first write to a big file in a container so slow?"** — overlayfs copy-up of the whole file; why volumes exist.

**"Debug a distroless container with no shell."** — `kubectl debug` ephemeral containers, `nsenter`, `/proc/PID/root`, `docker cp`.

**"Why can't my container reach the service on `localhost:5432`?"** — network namespaces; loopback is per-namespace; veth/bridge/NAT; Pod-shared netns and the pause container.

**"cgroups v1 vs v2 — what changed and why do you care?"** — unified hierarchy, per-controller hierarchies were uncoordinated, v2 default since k8s 1.25, different file names when you're reading metrics.

**"Pod is Pending. Walk me through it."** — scheduling constraints: requests vs allocatable, taints, selectors, unbound PVC — and that requests, not usage, drive it.
