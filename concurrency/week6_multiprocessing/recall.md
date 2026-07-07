# Recall — Week 6: Multiprocessing

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track concurrency/week6_multiprocessing`.

## Day 52 — Multiprocessing Basics
- Q: Why do CPU-bound tasks need processes instead of threads in CPython, and what's the cost?
  A: The GIL lets only one thread run Python bytecode at a time, so threads
     give ~1x speedup on CPU work. Processes each get their own interpreter
     and memory, sidestepping the GIL for true multi-core parallelism — but
     pay for process creation, memory duplication, and IPC serialization.
- Q: Contrast the fork and spawn start methods and their safety tradeoffs.
  A: fork (Linux default) clones the parent via copy-on-write — fast but
     unsafe if the parent holds locks/threads (forked locks can deadlock).
     spawn (macOS/Windows default) launches a fresh interpreter — safe but
     slower and requires picklable target + args since the child re-imports.
- Q: Why is the `if __name__ == "__main__"` guard mandatory under spawn?
  A: On spawn the child re-imports your module from scratch to reconstruct
     the target. Without the guard, top-level process-creation code runs
     again in every child → infinite recursive spawning.
- Q: Define zombie vs orphan and how each is resolved.
  A: Zombie = child exited but parent hasn't join()/wait()'d, so its exit
     status still occupies a PID slot — fix by calling p.join(). Orphan =
     parent died first; the child is re-parented to init/systemd which reaps it.

## Day 53 — Inter-Process Communication
- Q: Why can't processes share a plain Python variable, and what must you use instead?
  A: Each process has its own virtual address space; a fork gives a
     copy-on-write clone, and any mutation makes a private copy. To share
     state you need something outside a single process's memory: Queue,
     Pipe, Value/Array (shared memory), or a Manager proxy.
- Q: Match each IPC mechanism to its ideal use case: Queue, Pipe, Value/Array, Manager.
  A: Queue → producer-consumer streams (picklable items, many-to-many).
     Pipe → fast two-endpoint request/response (lower overhead, only 2 ends).
     Value/Array → shared counters / small numeric buffers (ctypes + lock).
     Manager → complex shared dict/list, slowest (server process + IPC per op).
- Q: What makes a Manager the most flexible but slowest IPC option?
  A: A Manager spawns a server process hosting the real objects and hands
     out proxies; every read/write is forwarded and serialized as an IPC
     round-trip, so it supports arbitrary mutable structures but pays a
     network-style cost per operation.
- Q: Why does an unlocked `Value` lose increments across processes, and the fix?
  A: `value += 1` is read-modify-write, not atomic across processes, so
     concurrent increments interleave and clobber each other. Fix: use the
     built-in lock via `with counter.get_lock():` around the mutation.

## Day 54 — Process Pools
- Q: How does a process pool avoid per-task process cost, and how are args/results moved?
  A: It pre-forks N workers (usually one per core) once, then dispatches
     tasks to idle workers. Args and results are pickled and sent over a
     pipe, executed, and pickled back — so keep payloads small.
- Q: How does chunksize trade off overhead vs load balance, and a starting value?
  A: Larger chunks batch more items per IPC message → less pipe overhead
     but worse balance when task durations vary. Start at
     len(iterable)//(workers*4); for variable tasks use chunksize=1 with
     imap_unordered so fast tasks don't wait on slow ones.
- Q: When do you pick `imap_unordered` over `map`, and what does it give up?
  A: When you want results as soon as any worker finishes (progress bars,
     fastest-first). It yields in completion order, giving up the input
     ordering that map/imap preserve.
- Q: Why prefer ProcessPoolExecutor over multiprocessing.Pool for new code?
  A: Cleaner exception handling, Future objects with .result()/callbacks/
     as_completed(), and an interface shared with ThreadPoolExecutor for
     easy swapping. Pool is kept for its extra methods (starmap,
     imap_unordered, initializer).

## Day 55 — Shared Memory Advanced
- Q: How do you share a large NumPy array between processes with zero copy?
  A: Allocate a named region with multiprocessing.shared_memory, then wrap
     it with `np.ndarray(shape, dtype, buffer=shm.buf)`. Both processes mmap
     the same physical pages — no pickle, no pipe copy. Coordinate access so
     readers/writers don't overlap.
- Q: Rank the data-sharing mechanisms fastest to slowest and why.
  A: (1) SharedMemory + NumPy view — microseconds, memcpy speed, no
     serialization. (2) multiprocessing.Array — milliseconds, ctypes + lock.
     (3) Queue with pickle — tens of ms, full serialize + kernel pipe copy.
- Q: What is the SharedMemory lifecycle rule, and the consequence of breaking it?
  A: Exactly one process calls `unlink()` to destroy the block; every
     process calls `close()` to unmap. Forgetting unlink() leaks the OS
     resource until reboot or resource-tracker cleanup.
- Q: In the parallel fill+reduce demo, why do the fill workers need no lock?
  A: Each worker writes a disjoint, non-overlapping slice of the shared
     array, so there's no shared write target — no data race, hence no lock.

## Day 56 — Memory Pools, mmap, and Allocation Strategies
- Q: Why is malloc unacceptable in an HFT hot path?
  A: malloc searches a free-list/tree, may syscall mmap/brk for pages, and
     locks internally — ~50-100 ns typical, up to ~1-10 μs under contention
     or on page acquisition. That latency and non-determinism is fatal in
     the critical path, so you pre-allocate.
- Q: Contrast a fixed-size memory pool with a bump-pointer arena.
  A: Pool: O(1) alloc/free by pop/push on a free list of same-size blocks,
     no fragmentation, supports individual frees. Arena: alloc = advance a
     pointer (fastest possible) but you can only free everything at once via
     reset — good for allocate-batch-then-discard.
- Q: Why does mmap enable zero-copy IPC?
  A: mmap maps a file or anonymous region directly into the address space;
     multiple processes can map the same pages, so writes by one are visible
     to others with no read() syscall, no user-buffer copy, no pickle. It's
     how multiprocessing.shared_memory works internally.
- Q: What is pymalloc's 512-byte boundary and why does it matter?
  A: Objects ≤512 bytes use pymalloc — pool-based (256 KiB arenas → 4 KiB
     pools → size-class blocks), O(1), no fragmentation. Objects >512 bytes
     go straight to system malloc (slower). Most Python objects are small,
     so pymalloc handles the common case fast.

## Day 57 — Map-Reduce Pattern
- Q: Why is the map phase "embarrassingly parallel" and what's the single sync point?
  A: Mappers process disjoint chunks with no shared state and never
     communicate with each other, so they run fully in parallel. The only
     synchronization is the shuffle/reduce barrier where partial results are
     aggregated.
- Q: How do you choose the number of chunks, and why split text on line boundaries?
  A: Match chunk count to CPU cores so each worker stays busy — too few
     underutilize cores, too many add scheduling/IPC overhead. Split text on
     line boundaries so words aren't cut in half; for variable task
     durations use 2-4x cores so fast workers grab the next chunk.
- Q: What makes fault tolerance cheap in MapReduce?
  A: Because mappers are independent and stateless, a failed mapper only
     requires re-running its own chunk — no global rollback, no coordination
     with other mappers.
- Q: What contract must map_fn and reduce_fn satisfy to run in a process pool?
  A: They must be picklable (top-level functions, not lambdas/closures)
     since the pool serializes them to workers, and reduce_fn should be a
     commutative/associative fold so partial merges combine correctly.
