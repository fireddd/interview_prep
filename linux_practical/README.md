# Practical Linux & Networking

This track covers the questions that actually get asked in a 45-minute phone screen or an on-site systems round. Not "explain the CFS red-black tree" — but "the server is slow, what do you type first?" and "what does `mv *` do?". These are the questions an interviewer uses to find out whether you have *lived* on a Linux box or only read about one. The answers are short, mechanical, and verifiable: you can run every command in here yourself and watch it behave.

It differs from the `os/` and `networks/` curricula in this repo by altitude, not by topic. `os/` goes down into the kernel: page tables, the scheduler, VFS internals, the block layer. `networks/` goes down into the protocols: congestion control state machines, TCP header fields, cipher construction. This track sits one layer up, where the two meet the terminal — shell mechanics (globbing, redirection, signals), filesystem reality (inodes, hard links, deleted-but-open files, `df -i`), the end-to-end path of a request (URL → DNS → TCP → TLS → HTTP → pixels), and live production debugging (USE method, the 60-second checklist). Where a question has real depth behind it, the answer points down into the other tracks rather than duplicating them.

The thing you are training for is a **3-5 minute spoken answer** — that is the real constraint in an interview: not what you know, but what you can sequence coherently under mild pressure without a whiteboard.

Be clear that the files themselves are much longer than that. They run 1,800 to 5,700 words, which is 15 to 40 minutes of reading, because they are written as *reference* — the spoken answer plus the follow-ups an interviewer reaches for next, plus the commands to verify each claim yourself. Your job on the second pass is to compress each one down to the 3-5 minutes you would actually say. If you cannot deliver a 30-second version cold, you do not know the answer yet.

## Layout

```
linux_practical/
├── 01_shell_and_globbing/     # listing files without ls, pipes vs redirects, mv *, SIGTERM vs SIGKILL
├── 02_inodes_and_ls/          # what an inode is, hard links, df -i, and the full syscall path of `ls`
├── 03_url_to_pixels_and_dns/  # URL → pixels end to end, and DNS resolution in detail
├── 04_tls_handshake/          # TLS 1.3 and 1.2 handshakes, cert validation, resumption, s_client
├── 05_debugging_a_slow_server/# USE method, the 60-second checklist, CPU/mem/disk/net triage
│
│   # --- internals depth, for senior and staff rounds ---
├── 06_memory_internals/       # page faults, RSS/PSS, malloc arenas, OOM killer, swap, THP, cgroup memory
├── 07_networking_internals/   # TIME_WAIT vs CLOSE_WAIT, accept queues, Nagle, PMTU, epoll, conntrack
├── 08_tracing_and_profiling/  # strace, perf, flame graphs, eBPF/bpftrace, py-spy, coordinated omission
├── 09_containers_and_cgroups/ # namespaces, CPU throttling, exit 137, PID 1 signals, overlayfs
├── 10_processes_and_scheduling/ # fork/COW, D state, zombies, load average, CFS/EEVDF, run queue latency
├── 11_filesystem_and_storage/ # the write path, fsync durability, journaling, disk-full triage, NFS
├── 12_incident_scenarios/     # 8 worked staff-level scenarios, from vague report to root cause
│
│   # --- interview framing ---
├── 13_firm_questions_hft/     # quant and HFT firms: what each probes, and what is actually sourced
├── 14_firm_questions_ai_and_bigtech/ # AI labs, SRE/PE ladders, and the GPU/distributed-training cluster
├── 15_when_to_use_what/       # the router: symptom -> tool, decision tree, 60s/5min/30min budgets
└── 16_more_scenarios/         # 10 further scenarios, chosen for shapes 12 doesn't cover
```

The first five answer the questions as asked. `06`–`11` go a layer deeper into the areas an
interviewer drills into once you've answered well. `12` and `16` are the format those drills
usually take at staff level — 18 deliberately vague symptoms you have to narrow yourself.
`15` is the router that sits above every per-topic playbook: given a symptom, which tool, in
what order, and when to stop. `13` and `14` are about the interview rather than the machine:
what each employer actually probes, with sourced questions kept strictly separate from
representative ones.

- **01_shell_and_globbing** — what the shell does before any program runs: glob expansion, file descriptor plumbing, and how processes are asked (or forced) to die.
- **02_inodes_and_ls** — the filesystem's real data model, and a syscall-level walkthrough of the single most-asked "what happens when you type X" question.
- **03_url_to_pixels_and_dns** — the full request path, with DNS broken out as its own answer because it is asked standalone at least as often.
- **04_tls_handshake** — both handshake versions, why 1.3 is one round trip, what the certificate chain actually proves, and how to debug it from the command line.
- **05_debugging_a_slow_server** — the structured methodology plus the exact commands, so you have an answer that isn't "I'd check the logs".

## The questions

| Question | Where |
| --- | --- |
| How would you list files in a directory if `ls` doesn't work? | [01_shell_and_globbing/answer.md](01_shell_and_globbing/answer.md) |
| What are inodes? | [02_inodes_and_ls/answer.md](02_inodes_and_ls/answer.md) |
| Pipe vs redirects | [01_shell_and_globbing/answer.md](01_shell_and_globbing/answer.md) |
| SIGTERM vs SIGKILL | [01_shell_and_globbing/answer.md](01_shell_and_globbing/answer.md) |
| What does `mv *` do? | [01_shell_and_globbing/answer.md](01_shell_and_globbing/answer.md) |
| What happens when you hit a URL in a browser? | [03_url_to_pixels_and_dns/answer.md](03_url_to_pixels_and_dns/answer.md) |
| How does DNS resolution happen? | [03_url_to_pixels_and_dns/answer.md](03_url_to_pixels_and_dns/answer.md) |
| What happens in a TLS handshake? | [04_tls_handshake/answer.md](04_tls_handshake/answer.md) |
| How do you debug a Linux server that's slowing down? | [05_debugging_a_slow_server/answer.md](05_debugging_a_slow_server/answer.md) |
| What commands give you memory and network state? | [05_debugging_a_slow_server/answer.md](05_debugging_a_slow_server/answer.md) |
| What happens when you type `ls` in a Linux shell? | [02_inodes_and_ls/answer.md](02_inodes_and_ls/answer.md) |

Then test yourself with [pop_quiz.md](pop_quiz.md) — 30 questions, weighted toward the counterintuitive ones.

### Going deeper — the senior and staff rounds

The table above is the surface. These are the follow-ups, and each file closes with a
**"Questions you'll actually get"** list drawn from what these questions look like in real loops.

| Area | Representative questions | Where |
| --- | --- | --- |
| Memory | Why does RSS keep climbing when the heap is flat? Why did the OOM killer pick the database? Why is `free` the wrong column? | [06_memory_internals](06_memory_internals/answer.md) |
| Networking | Thousands of `TIME_WAIT` — is that a problem? What's in `CLOSE_WAIT` and whose bug is it? Why does the handshake succeed then hang? | [07_networking_internals](07_networking_internals/answer.md) |
| Tracing | Why won't you run `strace` on a hot production process? How do you read a flame graph? Where does blocked time hide? | [08_tracing_and_profiling](08_tracing_and_profiling/answer.md) |
| Containers | What *is* a container? Why does p99 spike while average CPU looks fine? Why did `docker stop` take 10 seconds? | [09_containers_and_cgroups](09_containers_and_cgroups/answer.md) |
| Processes | Load average is 40 but CPU is idle — what's happening? Why won't `kill -9` kill this process? | [10_processes_and_scheduling](10_processes_and_scheduling/answer.md) |
| Storage | `write()` returned success — is the data safe? Why must you fsync the directory too? Disk full but `du` disagrees? | [11_filesystem_and_storage](11_filesystem_and_storage/answer.md) |
| Scenarios | Eight worked incidents: the clarifying questions, the narrowing order, ranked causes, and the staff-level move. | [12_incident_scenarios](12_incident_scenarios/answer.md) |
| Tool choice | Symptom is X — what do you run first, and when do you stop? | [15_when_to_use_what](15_when_to_use_what/answer.md) |
| More scenarios | Flat throughput ceiling, degrades-after-a-week, 502s with no backend log, errors up after adding a replica. | [16_more_scenarios](16_more_scenarios/answer.md) |
| Firms — HFT | What DE Shaw, HRT, Jane Street, Citadel and peers actually probe. | [13_firm_questions_hft](13_firm_questions_hft/answer.md) |
| Firms — AI / big tech | Google SRE, Meta PE, OpenAI/Anthropic infra, and the GPU debugging cluster. | [14_firm_questions_ai_and_bigtech](14_firm_questions_ai_and_bigtech/answer.md) |

## How to use this

Three passes, in order, and the second two are the ones that matter:

1. **Read the answer.** Once, properly, including the follow-ups section. Don't skim the syscall traces.
2. **Close the file and say it out loud from memory.** Time yourself; aim for 3-5 minutes. Speaking is a different skill from reading, and the gap between "I understood that" and "I can sequence that under pressure" is exactly what an interview measures. If you stall, note *where* you stalled and reread only that part.
3. **Run the commands on a real Linux box.** Every claim in these answers is falsifiable with `strace`, `stat`, `ss`, `dig`, or `openssl`. Watching `strace -f ls` scroll past does more for recall than a fourth reread.

**macOS will lie to you.** The Mac userland is BSD, not GNU: there is no `/proc`, no `strace` (it's `dtruss`, and SIP restricts it), `ss` doesn't exist, `stat` takes different flags, `free` doesn't exist, and `ls -l` output columns differ. Do the hands-on pass in a Linux container:

```bash
docker run -it --rm ubuntu bash
# then, inside:
apt-get update && apt-get install -y \
  strace procps iproute2 dnsutils curl openssl file \
  sysstat lsof linux-tools-generic bpfcc-tools conntrack chrony
```

That gets you `strace`, `free`/`ps`/`vmstat`, `ss`/`ip`, `dig`, `curl`, `openssl s_client`, plus
`sysstat` (`pidstat`/`mpstat`/`iostat`/`sar`), `lsof` and `conntrack`. Add `--privileged` if you
want `strace` to attach to other processes, and `pip install py-spy` for the Python profiler.

**`perf` and the bcc tools will not work this way, and it is worth knowing why** — the reason is
itself an interview answer. Both reach into the running kernel: `perf` needs a build matching the
booted kernel and readable symbols, and bcc/bpftrace need `CAP_BPF`+`CAP_PERFMON`, kernel headers
or BTF, and a 5.x-ish kernel. In Docker Desktop on macOS your container is a guest of a Linux VM
whose kernel `linux-tools-generic` knows nothing about, so the `perf` you install is the wrong
build for the kernel you are on. `--privileged` does not fix a version mismatch. For those two
families use a real Linux host or a full VM (`multipass`, `lima`, a cloud box) rather than a
container. `08_tracing_and_profiling` covers the permission model in detail; everything in
`01`–`07` and `09`–`16` runs fine in the container above.

## Related tracks

Go here when an interviewer pushes past the practical layer and asks *why*:

- **[`../os/`](../os/)** — kernel depth. `phase6_io_and_filesystems` for what an inode really is in the VFS, how the dentry cache makes path resolution fast, and why `getdents64` exists at all; `phase7_network_stack` for the socket layer, sk_buffs, and how a packet actually gets from the NIC to `read()`.
- **[`../networks/`](../networks/)** — protocol depth. `phase8_security_tls` for the cryptography behind the handshake in `04_`, key exchange, and certificate chain construction; `phase1_fundamentals` for the layering model behind the URL-to-pixels walkthrough; `phase4_tcp` for the handshake, congestion control, and connection states (`TIME_WAIT`, `CLOSE_WAIT`) that show up in `ss -tan` during a live debug.
