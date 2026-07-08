# Pop Quiz — Python Concurrency, Week 6: Multiprocessing

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech process-basics`

<!-- FORMAT: `## Tech — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Tech` + number. -->

## Multiprocessing Basics (Processes) — `day_52_process_basics.py`
1. Why does multiprocessing exist when you already have threads — what does it get past?
2. The `Process` API mirrors `Thread`: what do `start()`, `join()`, and `exitcode` each do?
3. In the separate-memory demo, a child sets `shared_list[i] = value` but the parent still sees `[0,0,0]`. Why?
4. `fork` vs `spawn` vs `forkserver` — the trade-offs?
5. Why is the `if __name__ == "__main__"` guard mandatory on spawn/Windows?
6. In the CPU-bound benchmark, why do threads show ~1× speedup but processes show real speedup?
7. What is a zombie process, and how do you prevent it in Python?
8. What is an orphan process, and what happens to it?
9. When should you NOT use processes — what's the cost vs threads/asyncio?

## Inter-Process Communication — `day_53_ipc.py`
1. Why can't two processes just share a regular Python variable like two threads can?
2. Name the four IPC mechanisms and the one-line "use it when" for each.
3. `Queue` vs `Pipe` — what's the difference in endpoints and safety?
4. What backs `multiprocessing.Value`/`Array`, and how do you mutate one safely?
5. What does a `Manager` spawn, and what's its performance trade-off?
6. In the shared-counter demo, why does the unlocked version lose increments?
7. What's the one hard requirement on any object you put through a Queue or Pipe?
8. Stream of work items vs shared counter vs shared dict — which mechanism for each?

## Process Pools — `day_54_pool.py`
1. What problem does a process pool solve versus spawning one process per task?
2. `pool.map` vs `imap` vs `imap_unordered` vs `starmap` — one line each.
3. `multiprocessing.Pool` vs `ProcessPoolExecutor` — which for new code and why?
4. What is chunk size, and what's the trade-off of larger vs smaller chunks?
5. What's the rule-of-thumb starting chunk size, and when do you use `chunksize=1`?
6. How do arguments and results get to and from workers, and what's the implication?
7. What is a worker initializer for?
8. When is an exception from a pooled task actually raised?
9. Why should you always use a pool as a context manager?

## Advanced Shared Memory — `day_55_shared_memory_advanced.py`
1. What overhead do Queue/Pipe pay that `shared_memory` avoids?
2. How do you get a zero-copy NumPy view over a shared-memory block?
3. State the performance hierarchy for sharing large arrays, fastest to slowest.
4. What's the lifecycle rule for a `SharedMemory` block — who calls `close()` and who calls `unlink()`?
5. What happens if you forget to `unlink()`?
6. In the parallel fill-then-reduce demo, why is no lock needed during the fill?
7. `create=True` vs `create=False` — what does each do?
8. When is a plain Queue still the better choice over shared memory?

## Memory Pools & mmap — `day_56_memory_pools_and_mmap.py`
1. Why is `malloc`/`free` slow enough to matter in an HFT hot path — what does each actually do?
2. Memory pool vs arena allocator — how does each allocate and free, and the key limitation of the arena?
3. What is `mmap`, and what three properties make it good for concurrency?
4. What is an anonymous mmap, and how does it relate to `multiprocessing.shared_memory`?
5. What is `pymalloc`, and what is its 512-byte boundary?
6. Sketch the pymalloc hierarchy: arenas → pools → blocks (sizes).
7. What is object pooling, and name three real-world examples of the pattern.
8. What's the HFT rule for allocation in the hot path?

## Map-Reduce — `day_57_map_reduce.py`
1. What are the two phases of map-reduce, and what does each produce?
2. Why is the map phase "embarrassingly parallel" — how many synchronization points are there?
3. How do you choose the number of chunks, and why split text on line boundaries?
4. Too few chunks vs too many chunks — what goes wrong with each?
5. In the word-count demo, what does each mapper return and how does the reducer combine them?
6. Why does map-reduce give simple fault tolerance?
7. If task durations vary, how should you adjust the chunk count?
8. What is the `reduce` phase typically implemented with in the generic framework, and why is it usually cheap?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Multiprocessing Basics (Processes)
1. The GIL prevents threads from running Python bytecode in parallel, so threads give no speedup for CPU-bound work. Multiprocessing spawns separate OS processes, each with its own interpreter and its own GIL — true parallelism across cores.
2. `start()` launches the child (non-blocking — parent continues immediately). `join()` blocks the parent until the child finishes (and reaps it). `exitcode` is `None` while running, `0` on success, non-zero/negative on failure or signal.
3. Processes don't share memory. Each child gets its own copy of the parent's memory (copy-on-write on fork, fresh interpreter on spawn), so its mutation only touches its private copy — invisible to the parent. You need explicit IPC to share.
4. `fork` (Linux default): fast copy-on-write clone, but unsafe if the parent has threads/held locks (forked locks can deadlock). `spawn` (macOS 3.8+/Windows): fresh interpreter — safe but slower, and target + args must be picklable. `forkserver`: fork from a clean single-threaded server — safe middle ground.
5. On spawn/forkserver the child re-imports your module from scratch to reconstruct the target. Without the guard, top-level process-creation code runs again in the child → infinite recursive spawning.
6. Threads share one interpreter and the GIL serializes Python bytecode, so CPU-bound threads run one-at-a-time (~1×). Processes each have their own interpreter/GIL and run on separate cores in true parallel, giving near-linear speedup up to core count.
7. A child that has exited but whose parent hasn't `wait()`/`join()`ed it yet — its process-table entry (exit status) lingers, consuming a PID slot. Prevent it by always calling `p.join()` (or reading `exitcode`), which reaps it.
8. A child whose parent terminated first. It's re-parented to init (PID 1)/systemd, which eventually `wait()`s on it. (Daemon processes are killed when the parent exits, avoiding orphans.)
9. Not for I/O-bound work — process creation, memory duplication, and IPC serialization all cost more than threads. Reserve processes for work that genuinely saturates CPU cores; for I/O use threads or asyncio.

## Inter-Process Communication
1. Each process has its own virtual address space. On fork the child gets a copy-on-write clone, but any mutation makes a private copy — nothing is shared. To share you need a mechanism outside any single process's memory: OS shared memory, pipes/sockets, or a manager proxy.
2. **Queue** — producer-consumer streams / distributing work items. **Pipe** — fast two-endpoint request/response. **Value/Array** — shared counter or small numeric buffer. **Manager** — complex shared structures (dict/list) across many processes.
3. `Queue` is a process-safe FIFO (built on pipes + locks), many-to-many, items pickled. `Pipe` returns exactly two `Connection` endpoints, lower overhead but connects only two processes — and a single end is NOT safe for concurrent access without a lock.
4. ctypes-backed OS shared memory (`'i'` int, `'d'` double, etc.). Mutate safely with the built-in lock: `with counter.get_lock(): counter.value += 1`.
5. It spawns a SERVER process that hosts real Python objects (dict, list, …) and hands out proxy objects; every read/write is forwarded to the server. Trade-off: every operation is an IPC round-trip, so it's the slowest but most flexible option.
6. `value += 1` is read-modify-write, non-atomic across processes. Without the lock, two processes read the same value, both increment, and one write overwrites the other — increments are lost. The lock serializes the mutation.
7. It must be picklable — Queue and Pipe serialize objects with pickle to cross the process boundary.
8. Stream of work items → Queue. Shared counter/small buffer → Value/Array. Shared dict/list/complex → Manager.

## Process Pools
1. It pre-forks a fixed set of worker processes once and reuses them across many tasks, avoiding the cost of creating and tearing down a process per task.
2. `map` — blocking, ordered results. `imap` — lazy iterator, ordered. `imap_unordered` — lazy iterator, fastest-first (great for progress bars). `starmap` — like `map` but unpacks each argument tuple for multi-arg functions.
3. Prefer `ProcessPoolExecutor` (concurrent.futures) for new code: cleaner exception handling, Future objects with callbacks/`as_completed`, and a shared interface with `ThreadPoolExecutor` for easy swapping. `Pool` still wins when you need its extras (`starmap`, `imap_unordered`, `initializer`).
4. Chunk size = how many items are batched into one IPC message per worker. Larger chunks reduce pipe/serialization overhead but cause load imbalance when task durations vary; smaller chunks balance load but add overhead.
5. Start with `len(iterable) // (num_workers * 4)` for uniform tasks. For variable-duration tasks use `chunksize=1` (often with `imap_unordered`) so fast tasks don't wait behind slow ones.
6. Arguments and results are pickled and sent over a pipe to/from the worker. Implication: keep payloads small — large args/results dominate cost via serialization.
7. `initializer=func, initargs=(…)` runs setup ONCE per worker process (e.g. open a DB connection, load a model) instead of per task, storing it as a per-worker global.
8. Lazily — when you access the result: reading it from `Pool.map`/iterating, or calling `.result()` on a Future. The exception is re-raised there, not at submission time.
9. So the pool is properly closed and workers are joined/terminated on exit (even on error) — no leaked worker processes.

## Advanced Shared Memory
1. Serialization + copy: Queue/Pipe pickle the data, copy it through OS/kernel buffers, then unpickle on the other side. For large arrays this copy-serialize-deserialize cycle dominates. `shared_memory` maps the same physical pages into both processes — zero copy.
2. Allocate a `SharedMemory` block, then `np.ndarray(shape, dtype, buffer=shm.buf)` gives a NumPy view directly over that memory — reads/writes hit the shared pages with no pickle or pipe.
3. (1) SharedMemory + NumPy view — microseconds (memcpy speed, no serialization). (2) `multiprocessing.Array` — milliseconds (ctypes + lock overhead). (3) Queue with pickle — tens of ms (full serialize + kernel copy).
4. Every process that maps the block calls `close()` (unmaps it); exactly ONE process calls `unlink()` (destroys the OS resource). Close per-process, unlink once.
5. You leak the OS shared-memory resource — it lingers until reboot or the resource tracker cleans it up.
6. Each worker writes a non-overlapping slice of the array (`arr[start:end]`), so no two workers touch the same memory — no contention, no lock required.
7. `create=True` allocates a NEW named block (sizing it). `create=False` ATTACHES to an existing block by name (what child processes use to map the parent's block).
8. For small messages, where its simplicity beats the setup/lifecycle management of shared memory — the serialization cost is negligible at small sizes.

## Memory Pools & mmap
1. `malloc` searches a free-list/tree for a fit, may syscall `mmap`/`brk` for more pages, and takes internal locks — ~50-100 ns typical, ~1-10 µs worst case. `free` coalesces adjacent blocks and may `munmap` (TLB shootdown). That latency and non-determinism is unacceptable in an HFT hot path.
2. Memory pool: fixed-size blocks, allocate = pop from a free list, free = push back — both O(1), no fragmentation (uniform size). Arena: bump a pointer forward to allocate (fastest possible), but you can't free individual objects — only `reset()` the whole arena at once.
3. `mmap` maps a file (or anonymous memory) directly into the process address space. Good for concurrency because: (1) zero-copy — no `read()` syscall into a user buffer; (2) shared — multiple processes can map the same file and see each other's writes; (3) lazy, page-fault-on-demand loading with OS page-cache caching.
4. `mmap.mmap(-1, size)` — a mapping not backed by any file (`-1` = no fd). This anonymous shared mapping is essentially how `multiprocessing.shared_memory` works internally.
5. Python's own pool-based allocator layered over malloc, serving objects ≤ 512 bytes in O(1) with no fragmentation. Objects > 512 bytes go straight to raw `malloc` (slower). 512 bytes is the boundary between the two paths.
6. Arenas of 256 KiB (requested from the OS via mmap) → Pools of 4 KiB (each dedicated to one size class) → Blocks in size classes of 8, 16, 24, … up to 512 bytes (64 classes).
7. Reusing pre-created objects instead of constructing/destroying them each time — acquire from a free list, release back — avoiding constructor/allocator cost and GC pressure. Examples: connection pools (DB/HTTP), buffer pools (network I/O), worker pools (thread/process).
8. Zero allocation in the hot path: pre-allocate everything up front, hand out from pools, and avoid any call that might trigger `mmap`/`munmap` or a GC pause.

## Map-Reduce
1. MAP: apply a function to each input chunk independently, producing intermediate key-value pairs (runs in parallel across processes). REDUCE: aggregate all the mappers' partial results into one final result.
2. Mappers never share state or communicate with each other, so they run fully independently. There's just ONE synchronization point — the shuffle/reduce barrier where partials are combined.
3. Usually match the number of CPU cores so each worker stays busy. Split text on line boundaries so you never cut a word in half between chunks.
4. Too few chunks under-utilize cores (idle workers). Too many chunks add scheduling and IPC overhead that eats the parallelism gains.
5. Each mapper returns a dict of word → count for its chunk. The reducer merges them by summing counts per word across all partials into one final dict.
6. Mappers are isolated and stateless — if one fails, only its chunk needs re-processing; you don't have to redo the whole job.
7. Use slightly more chunks than cores (e.g. 2-4×) so fast-finishing workers can pick up the next chunk instead of sitting idle waiting on a slow one (work stealing).
8. `functools.reduce` folding a binary `(acc, partial) -> acc` over the mapped results. It's cheap because combining partials (summing counts, merging Counters) is far less work than the map phase over the raw data.
