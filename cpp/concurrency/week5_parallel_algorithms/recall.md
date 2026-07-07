# Recall — Week 5: Parallel Algorithms

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/concurrency/week5_parallel_algorithms`.

## Day 36 — Processes vs Threads
- Q: At the OS level, what is shared between threads vs between processes?
  A: Threads live inside one process and SHARE its address space (one pile of
     memory), file descriptors, etc. — which is why they need mutexes/atomics.
     Processes each get their OWN private memory; a write in one is invisible to the
     other, so they must talk through an explicit channel (pipe/socket/shared mem).

- Q: What does fork() return, and what does the child receive?
  A: fork() clones the caller and returns TWICE: the child's PID in the parent, 0 in
     the child; both continue from the same line. The child gets a private COPY of
     all memory. To run a different program the child calls exec*(), which replaces
     its image.

- Q: What is copy-on-write and how does fork() use it?
  A: After fork, parent and child share the same physical RAM pages marked
     read-only; the kernel only DUPLICATES a page the moment either side writes to
     it. So the copy is logical (each side has private memory) but the physical
     duplication is lazy — making fork cheap.

- Q: Walk the child lifecycle and say what a zombie is and how to avoid it.
  A: fork -> (child) exec a new program -> exit with an 8-bit status (0..255) ->
     parent calls waitpid() to read WEXITSTATUS and REAP it. A child that has exited
     but not yet been waited-for is a ZOMBIE, lingering in the process table. Always
     waitpid to reap it.

## Day 37 — Inter-Process Communication (IPC)
- Q: Rank pipe, Unix domain socket, and shared memory for IPC by latency and note the trade-off.
  A: pipe (simple one-way byte stream) < Unix socket (bidirectional, flexible, can
     pass fds) < shared memory (lowest latency: same physical pages mapped into both
     processes, NO per-message syscall — why HFT feeds use it). Shared memory's catch:
     it gives you shared bytes but NOT synchronization.

- Q: You serialize a struct across a pipe — what breaks, and how do you fix it?
  A: A channel carries BYTES, not C++ objects. Raw struct writes depend on both sides
     agreeing on struct padding, field order, integer width, and endianness — two
     builds/CPUs can disagree. Fix with a stable WIRE FORMAT: fixed-width types
     (uint32_t), an explicit byte order (manual big-endian encode/decode), no padding.

- Q: Forked workers write into a shared-memory segment — what synchronization can you NOT use, and what can you?
  A: A normal std::mutex does NOT work across processes (it lives in one process's
     memory). You must put coordination INSIDE the shared segment: a process-shared
     lock, or atomics in process-shared mode, or a lock-free ring buffer built in the
     region itself.

## Day 38 — Thread Pools and Work Distribution
- Q: What is oversubscription and why does pool size track hardware_concurrency for CPU-bound work?
  A: Oversubscription = more threads than cores, so threads fight over cores and add
     context-switch overhead with NO extra speedup for CPU-bound work. So size ~
     hardware_concurrency (the count of hardware threads); beyond that you just pay
     switching cost.

- Q: Static vs dynamic partitioning — why does static underperform, and how does dynamic fix it?
  A: Static divides input into N equal ranges up front (zero coordination) but if
     some ranges are heavier, fast workers idle while one straggler runs — load
     imbalance caps speedup (e.g. prime-testing the top range costs ~sqrt(N) more).
     Dynamic chops many small chunks pulled via a shared atomic cursor, so a worker
     that draws easy chunks just comes back for more — self-balancing.

- Q: Why does per-worker local accumulation beat a shared atomic accumulator on the hot path?
  A: A shared atomic is contended — every increment is a cross-core CAS/RMW on one
     cache line. Instead each worker accumulates a LOCAL partial with no sharing and
     merges once at the end, keeping the hot loop contention-free. Work stealing
     generalizes dynamic further with per-worker deques that idle workers steal from.

## Day 39 — False Sharing and Cache Lines
- Q: What is false sharing and why does throughput collapse without any correctness bug?
  A: Two threads write DIFFERENT variables that happen to sit in the SAME cache line.
     Hardware tracks ownership per LINE, not per variable, so under MESI every write
     by A yanks the line from B and back — the line ping-pongs between cores over the
     interconnect. Counts stay correct; throughput can drop ~10x. Symptom: 100% CPU,
     near-zero progress.

- Q: How do you fix false sharing without touching the algorithm, and what size do you use?
  A: Put each hot datum on its OWN cache line with alignas(N), so no two threads ever
     share a line. The portable size is std::hardware_destructive_interference_size
     (from <new>). Same algorithm, same result — only the memory layout changes.

- Q: Why can the standard interference-size constant under-report, per the lesson?
  A: On the libc++ toolchain here it reports 64, but the physical line on Apple
     Silicon is 128 bytes. Padding to 64 removes MOST of the penalty; padding to the
     true 128 squeezes out the last bit. (On x86-64, 64 is exact.)

## Day 40 — Parallel Map-Reduce
- Q: Why must the reduce operation be associative to parallelize it?
  A: Associativity — (a op b) op c == a op (b op c) — lets you reduce disjoint chunks
     INDEPENDENTLY and merge the partials in ANY grouping/order. Each worker builds a
     local partial over its slice with no synchronization; a final merge folds them.
     Without associativity, splitting the data would change the answer.

- Q: Give the concrete counterexample the lesson uses for a non-associative reduce.
  A: Floating-point addition. With a=1e16, b=-1e16, c=1: (a+b)+c = 0+1 = 1, but
     a+(b+c) = 1e16+(-1e16) = 0. Rounding makes grouping matter, so a parallel FP sum
     wobbles per run depending on how chunks split. Fixes: fixed reduction order,
     Kahan summation, a wider accumulator, or aggregate in integer "cents".

- Q: Why does the lesson hand-roll the parallel reduce instead of using std::execution::par?
  A: C++17's std::reduce(std::execution::par, ...) exists, but libc++ (the toolchain
     here) ships the parallel algorithms SEQUENTIAL or not at all — so relying on
     `par` may silently give you no parallelism. Hence build the map (parallel slices)
     + reduce (merge local partial maps) by hand.
