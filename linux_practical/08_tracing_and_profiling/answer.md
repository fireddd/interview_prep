# Tracing and profiling

The interview version of this topic is not "list the flags." It is: given a symptom, name the cheapest tool that answers the question, know what that tool costs you in production, and know how to read its output without embarrassing yourself.

## strace

### How it works

`strace` uses `ptrace(2)`. The tracer becomes the parent-of-record for the target and the kernel stops the tracee on *entry to* and *exit from* every syscall. Each stop is a context switch out to strace, a `PTRACE_PEEKDATA`/`process_vm_readv` to pull arguments out of the target's address space, then a resume. That is two stops and several context switches per syscall.

### The caveat that gets you hired or rejected

This makes the target **10-100x slower** on syscall-heavy workloads. Never casually attach to a hot production process: a service doing 200k syscalls/sec will fall over, health checks time out, and you cause the outage you were investigating. Also, `strace -p` on a process that is already wedged is fine; `strace -p` on nginx under load is a resume-generating event.

Second gotcha: detaching. If strace dies uncleanly the tracee can be left stopped. And a process can only have one tracer — if gdb is attached, strace can't be.

```bash
strace -c -p 1234                 # syscall time/count histogram, summary only
strace -f -p 1234                 # follow forks and threads (-ff with -o for per-pid files)
strace -T -e trace=openat,stat -p 1234   # per-call wall duration, filtered
strace -y -yy -p 1234             # decode fds to paths / socket endpoints
strace -e trace=network -s 200 -p 1234   # network syscalls, 200 bytes of buffers
strace -k -e trace=connect -p 1234       # stack trace per syscall (needs symbols)
timeout 5 strace -f -p 1234       # ALWAYS bound it in prod
```

### When strace is genuinely the right tool

- A process appears hung — one `strace -p` tells you it is blocked in `futex`, `epoll_wait`, `read` on an fd, or spinning.
- An unexplained `EACCES`/`ENOENT` — you see the exact path and the exact errno.
- "Where is it reading config from?" — `strace -f -e trace=openat -y prog` beats reading the docs.
- Low-rate, short-lived, or already-broken processes, where the overhead doesn't matter.

## ltrace

Traces dynamic *library* calls by patching the PLT/GOT (or via breakpoints). It is much less useful today: `-Wl,-z,now` + full RELRO, `-fno-plt`, static linking, LTO and internal symbol binding all defeat it, and it's even slower than strace. Mention it, then say you'd reach for `perf probe` on a uprobe or a bpftrace `uprobe:/lib/x86_64-linux-gnu/libc.so.6:malloc` instead.

## perf

### Sampling vs tracing

This distinction is the whole point. **Sampling** interrupts at a fixed frequency and records a stack — cost is proportional to sample rate, not to workload, so it's safe at scale but statistical (you can miss rare events). **Tracing** fires on every event — exact, but cost scales with event rate. `perf record -F 99` is sampling; `perf trace` and tracepoints are tracing. Use 99 Hz rather than 100 to avoid lockstep with timers that fire on round intervals.

```bash
perf top -g                                    # live, what's on CPU right now
perf record -F 99 -a -g -- sleep 30            # whole system, 30s
perf record -F 99 -g -p 1234 -- sleep 30       # one process
perf report --stdio --sort comm,dso,sym
perf script                                    # raw samples, feed to flamegraph tools
```

### Stacks: frame pointers vs DWARF

`-g` unwinds using frame pointers, which the kernel walks cheaply at sample time. Compilers omit frame pointers under `-O2` (`-fomit-frame-pointer`), and for years distros shipped everything that way — the symptom is a suspiciously shallow, flat flame graph full of `[unknown]`. Fixes:

```bash
perf record -F 99 -g --call-graph dwarf,16384 -p 1234 -- sleep 20   # copies stack, unwinds later
perf record -F 99 --call-graph lbr -p 1234 -- sleep 20              # Intel LBR, cheap, shallow
```
DWARF unwinding copies up to 64KB of stack per sample into the ring buffer — huge perf.data, dropped samples, truncated deep stacks. LBR is cheap but limited depth and Intel-only. The real fix is `-fno-omit-frame-pointer` in your build; Fedora and Ubuntu 24.04+ re-enabled frame pointers distro-wide for exactly this reason. Also install debug symbols and, for JIT languages, a `/tmp/perf-<pid>.map` (Node `--perf-basic-prof`, JVM `perf-map-agent`).

### perf stat and perf trace

```bash
perf stat -p 1234 -- sleep 10                  # IPC, cycles, cache/branch misses, ctx switches
perf stat -e cache-misses,LLC-load-misses,dTLB-load-misses -a sleep 5
perf trace -p 1234                             # strace-like, tracepoint-based, far cheaper
```
IPC below ~0.5 says memory-bound/stalled; above ~2 says the CPU is happy and your problem is elsewhere. `perf stat` is the first thing to run when someone says "it's CPU bound" — it tells you whether it's *executing* or *stalling*.

Permissions: `/proc/sys/kernel/perf_event_paranoid` (set to 1 or lower, or grant `CAP_PERFMON`) and `kptr_restrict` for kernel symbols. In containers you usually need `--cap-add SYS_ADMIN`/`PERFMON` and the host kernel's debug symbols.

## Flame graphs

### How to read one

- **x-axis is NOT time.** It is alphabetically sorted stack frames, merged. This is the classic misread — candidates say "so it starts here and moves right." No. Left-to-right ordering is meaningless.
- **Width = fraction of samples** in which that frame was present, i.e. time spent in that function *and its children*.
- **y-axis = stack depth**, root at the bottom (icicle graphs invert this).
- Look for **wide plateaus near the top** — that's a leaf burning CPU. A wide frame with a wide single child is just a pass-through.

```bash
perf record -F 99 -a -g -- sleep 30
perf script | stackcollapse-perf.pl | flamegraph.pl > cpu.svg
```

### On-CPU vs off-CPU

A CPU flame graph only shows threads *running*. If your request takes 500ms and 480ms of it is blocked on a mutex, a disk read, or a downstream RPC, the CPU flame graph shows nothing. That blocked time lives in an **off-CPU flame graph**, built by tracing scheduler switch-outs and attributing the time until switch-in, with the stack at block time.

```bash
/usr/share/bcc/tools/offcputime -df -p 1234 30 | flamegraph.pl --color=io > offcpu.svg
```
Say "on-CPU plus off-CPU is the complete picture of where wall-clock time went" and you've answered the question. Bonus: **wakeup / chain graphs** attribute blocked time to the thread that eventually woke you — that's how you find the lock holder, not just the lock waiter.

### Differential flame graphs

Two profiles, before and after, rendered as one graph with red = more samples after, blue = fewer. Answers "what got slower in this release" directly, instead of eyeballing two SVGs in adjacent browser tabs.

```bash
difffolded.pl before.folded after.folded | flamegraph.pl > diff.svg
```

## eBPF: bcc and bpftrace

### Why it superseded the above

Programs are verified (bounded loops, no arbitrary memory access, can't panic the kernel), JIT-compiled, and — the key point — **aggregate in kernel space**. `strace` copies every event to userspace; `biolatency` increments a bucket in a BPF map and only copies the histogram out at the end. No process stopping, overhead typically well under 1%, safe on production. It's the same reason `perf stat` beats `perf record` when you only want counts.

### The greatest hits

| Tool | Answers |
|---|---|
| `execsnoop` | what short-lived processes are being spawned (cron storms, shell-outs per request) |
| `opensnoop` | which files are being opened, and which opens fail |
| `biolatency` | block I/O latency as a histogram — reveals bimodal distributions `iostat` averages away |
| `biosnoop` | per-I/O: pid, device, sector, latency — who is doing the I/O |
| `tcpconnect` / `tcpaccept` | who is connecting where (outbound connection discovery) |
| `tcpretrans` | retransmits with state — network loss vs application slowness |
| `runqlat` | scheduler run-queue latency — CPU saturation the load average hides |
| `offcputime` | blocked-time stacks |
| `funclatency` | latency histogram for one kernel or user function |
| `profile` | timed sampling profiler, aggregates stacks in kernel |
| `cachestat`, `ext4slower`, `xfsslower` | page cache hit ratio, slow FS ops above a threshold |

```bash
bpftrace -e 'tracepoint:syscalls:sys_enter_openat { @[comm] = count(); }'
bpftrace -e 'kprobe:vfs_read { @start[tid] = nsecs; }
             kretprobe:vfs_read /@start[tid]/ { @us = hist((nsecs - @start[tid])/1000); delete(@start[tid]); }'
bpftrace -e 'tracepoint:sched:sched_process_exec { printf("%d %s\n", pid, str(args->filename)); }'
```

### The real-world blockers

Kernel version (bpftrace wants 4.9+, most good tools want 5.x, BTF/CO-RE wants 5.2+ and `CONFIG_DEBUG_INFO_BTF=y`); root or `CAP_BPF` + `CAP_PERFMON` (`CAP_BPF` split out in 5.8); kernel headers or BTF present; and in Kubernetes, a privileged sidecar/host-PID daemonset. Old enterprise kernels (RHEL 7) are where the "just use eBPF" answer falls apart — that's when you say "so on that box I'd use `perf` and `ftrace`."

## ftrace

The tracer built into the kernel since 2.6.27 — no compiler, no verifier, no dependencies, driven by `/sys/kernel/tracing`. `function_graph` gives you an indented call graph with per-function durations, which eBPF cannot easily reproduce.

```bash
trace-cmd record -p function_graph -g vfs_read -P 1234 sleep 5 && trace-cmd report
cd /sys/kernel/tracing && echo function_graph > current_tracer && echo 1 > tracing_on
```
Use ftrace over eBPF when: the kernel is too old for BPF; you need the exact kernel call path through a subsystem; you want `trace-cmd`/`kernelshark` scheduler timelines; or you cannot install anything. `perf` and eBPF both consume ftrace's tracepoints anyway.

## USE, RED, and golden signals — choosing the tool

- **USE** (Utilization, Saturation, Errors) — apply per *resource*: CPU, memory, disk, network, and every bus in between. Saturation is the one people forget and it's where the answer usually is: run-queue latency (`runqlat`), swap-in rate, disk queue depth in `iostat -x` (`aqu-sz`), TCP listen backlog drops (`ss -lti`, `nstat -az TcpExtListenDrops`).
- **RED** (Rate, Errors, Duration) — apply per *service/endpoint*, from the caller's perspective. Google's four golden signals are RED plus saturation.

The interview answer: start top-down with RED to find *which* service and *which* endpoint is bad, then switch to USE on that host to find *which resource*, then drop to a tracer to find *which code path*. Don't start with strace.

## Language-level profilers

- **Python**: `py-spy` — reads the target's memory via `process_vm_readv`, no code changes, no import, no restart, works on a running prod process. This is the answer.
  ```bash
  py-spy dump --pid 1234              # instant stack of every thread — for a hang
  py-spy top --pid 1234
  py-spy record -o out.svg --pid 1234 --duration 60 --idle   # --idle includes blocked threads
  ```
- **JVM**: `jstack` / `jcmd Thread.print` for a snapshot, **async-profiler** for real profiles (uses `AsyncGetCallTrace`, avoids safepoint bias — `jstack`-based profilers only sample at safepoints and systematically lie), JFR for continuous low-overhead production profiling.
- **Go**: `pprof` (`net/http/pprof`, `go tool pprof -http=:8080`), plus the execution tracer `go tool trace` for goroutine blocking and scheduler latency.
- **Node**: `--prof` / `--cpu-prof`, or `--perf-basic-prof` to make perf see JIT frames.

### Why perf and the language profiler disagree

`perf` sees *native* frames: for CPython it shows `_PyEval_EvalFrameDefault` a hundred frames deep and no Python function names; for the JVM it shows JIT'd addresses with no symbols unless you supply a perf map. The language profiler walks the *interpreter's own* frame objects, so it shows your functions but is blind to time inside native extensions, the GC, or the kernel. They also measure different things — most language profilers report wall-clock per thread, `perf` reports on-CPU samples. The complete answer: use both, and if they disagree, the difference is usually native/GC/kernel time.

## Core dumps

```bash
ulimit -c unlimited                          # per-process, must be set before the crash
cat /proc/sys/kernel/core_pattern            # |/usr/lib/systemd/systemd-coredump ... means systemd owns it
coredumpctl list && coredumpctl gdb 1234     # systemd-journald-backed
gcore -o /var/tmp/snap 1234                  # live snapshot WITHOUT killing the process
gdb /usr/bin/myapp /var/tmp/snap.1234
  (gdb) thread apply all bt full
```
Points that score: cores are written by the kernel to `core_pattern`, which may be a *pipe* to a handler (systemd-coredump, apport, or your own) — so `ulimit -c unlimited` alone explains nothing if the pattern is a pipe. `/proc/sys/kernel/core_pattern` is namespaced-ish but the handler runs in the *host* namespace, which is why container cores go missing. A 64GB-RSS process produces a 64GB core; use `/proc/PID/coredump_filter` or `gcore` selectively, and check disk space first. `gcore` freezes the process for the duration of the dump — that's your production caveat.

## Benchmarking pitfalls

- **Cold vs warm cache** — page cache, CPU caches, JIT warmup, connection pools, DNS. First run is always a lie. Either discard warmup or measure cold deliberately and say so.
- **CPU frequency scaling and turbo** — `cpupower frequency-info`, set the `performance` governor, disable turbo (`/sys/devices/system/cpu/intel_pstate/no_turbo`), and remember turbo depends on how many cores are busy, so a 1-thread benchmark clocks higher than an 8-thread one. Thermal throttling makes long runs slower than short ones.
- **Noisy neighbours** — shared cloud hosts, steal time (`%st` in `top`/`vmstat`), C-state transitions, other tenants thrashing the LLC. Pin with `taskset`, check NUMA locality with `numactl -H` and `perf stat -e node-load-misses`.
- **Measuring the harness, not the code** — the classic: your load generator is the bottleneck, or the loop got optimized away, or you're timing `printf`. Always verify the generator is not saturated and that results scale with offered load.
- **Coordinated omission** — the strong signal. If your load generator sends a request, waits for the response, and only then sends the next, then when the server stalls for 1s the generator *stops issuing requests during the stall*. All the slow requests that should have happened never got measured, so your p99 is fabulous and production is on fire. The fix is a fixed schedule of intended request start times, measuring latency from the *intended* start (`wrk2`, `hdrhistogram`'s corrected recording, Gatling's open workload model), not from when you got around to sending. Same trap in monitoring: averaging pre-aggregated percentiles across hosts, and per-minute p99 hiding a 5-second stall.

## Which tool for which symptom

| Symptom | Tool | Command |
|---|---|---|
| Process appears hung, no CPU | strace / py-spy dump / jstack | `timeout 5 strace -p 1234` |
| High CPU, unknown cause | perf sampling + flame graph | `perf record -F 99 -g -p 1234 -- sleep 30` |
| High CPU, want it in 5 seconds | perf top | `perf top -g -p 1234` |
| CPU busy but throughput low | perf stat (IPC, cache misses) | `perf stat -p 1234 -- sleep 10` |
| Latency high, CPU idle | off-CPU flame graph | `offcputime -df -p 1234 30 \| flamegraph.pl` |
| Slow disk I/O | biolatency / biosnoop | `biolatency -mD 10 1` |
| Which process is doing the I/O | biosnoop / iotop | `biosnoop` |
| Mysterious short-lived processes | execsnoop | `execsnoop -T` |
| "File not found" / wrong config path | strace / opensnoop | `opensnoop -p 1234` |
| Permission denied, no idea why | strace | `strace -f -e trace=file -y prog` |
| Connections to unexpected hosts | tcpconnect | `tcpconnect -P 443` |
| Packet loss suspected | tcpretrans + ss | `tcpretrans -l` |
| Load average high, CPU not pegged | runqlat + vmstat | `runqlat 10 1` |
| Memory growing | perf/bcc alloc tracing, jemalloc prof, valgrind | `memleak -p 1234` |
| Python service slow | py-spy | `py-spy record -o out.svg -p 1234 --idle` |
| JVM service slow | async-profiler | `profiler.sh -d 30 -f out.html 1234` |
| Go service slow | pprof | `go tool pprof -http=:8080 host:6060/debug/pprof/profile?seconds=30` |
| Crashed process, need post-mortem | coredumpctl + gdb | `coredumpctl gdb <pid>` |
| Need a snapshot without killing it | gcore | `gcore -o /var/tmp/s 1234` |
| Exact kernel call path | ftrace function_graph | `trace-cmd record -p function_graph -P 1234 sleep 5` |
| Regression between two builds | differential flame graph | `difffolded.pl a.folded b.folded \| flamegraph.pl` |

## Questions you'll actually get

1. **"Why shouldn't you run `strace` on a busy production process?"** — checking you know ptrace stops the process on every syscall entry and exit, 10-100x slowdown, and that you'd reach for `perf trace` or eBPF instead.
2. **"Explain how to read a flame graph. What does the x-axis represent?"** — checking you don't say "time." Width = share of samples; x-order is alphabetical merge; y = stack depth.
3. **"Your flame graph is shallow and full of `[unknown]`. What's wrong?"** — frame pointers omitted, missing debug symbols, no JIT perf map. Fix with `--call-graph dwarf`, `-fno-omit-frame-pointer`, debuginfo packages.
4. **"A service has p99 of 800ms but its CPU flame graph shows almost nothing. Where's the time?"** — off-CPU: blocked on I/O, locks, or downstream calls. Checking you know on-CPU profiling is only half the picture.
5. **"What's the difference between sampling and tracing, and when do you use each?"** — cost model: sampling scales with frequency, tracing with event rate. Rare events need tracing; hot paths need sampling.
6. **"Why is eBPF safe to run in production when strace isn't?"** — in-kernel aggregation, verifier, JIT, no process stopping, per-event cost measured in nanoseconds.
7. **"How would you find out which process is hammering the disk on this box?"** — expecting `iostat -x` to confirm, then `biosnoop`/`biolatency` or `iotop`, not `lsof` guesswork.
8. **"What does `perf stat` tell you that `top` doesn't?"** — IPC, cache misses, branch mispredicts, context switches — whether the CPU is executing or stalling.
9. **"Walk me through USE vs RED. Which do you apply where?"** — resources vs services; checking you'd go top-down from user-visible symptoms, not bottom-up from `dmesg`.
10. **"How do you profile a Python process in production without restarting it?"** — `py-spy`; bonus for `--idle` and for `py-spy dump` on a hang.
11. **"Why might `perf` and your language's profiler show completely different hot functions?"** — native vs interpreter frames, wall-clock vs on-CPU, GC and native extension time invisible to one of them.
12. **"You benchmarked a change and it's 20% faster. What would make you distrust that number?"** — cold caches, frequency scaling/turbo, noisy neighbours, harness bottleneck, too few runs, no confidence interval — and coordinated omission if it's a latency benchmark.
13. **"A process crashed and there's no core file. Why?"** — `ulimit -c`, `core_pattern` piping to a handler, disk space, container namespace, `setuid` disabling dumps unless `suid_dumpable` is set.
