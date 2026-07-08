"""
Day 38: Hybrid Concurrency -- Combining asyncio, threads, and processes
========================================================================

Real workloads are rarely pure I/O or pure CPU.  Consider:

    "Download 500 files, process (parse/transform) each one, dump the
     results into a database."

This has THREE stages with different bottlenecks:

    Stage 1 - Download:  I/O-bound (network)  → asyncio or threads
    Stage 2 - Process:   CPU-bound (parsing)   → multiprocessing
    Stage 3 - DB write:  I/O-bound (database)  → asyncio or threads

No single concurrency model is optimal for all three.  The answer is a
HYBRID PIPELINE that uses the right tool for each stage.

=============================================================================
1. THE HYBRID PIPELINE ARCHITECTURE
=============================================================================

    ┌─────────────┐     ┌──────────────┐     ┌─────────────┐
    │   STAGE 1   │     │   STAGE 2    │     │   STAGE 3   │
    │  Download   │────►│   Process    │────►│  DB Write   │
    │  (asyncio)  │     │ (processes)  │     │  (threads)  │
    └─────────────┘     └──────────────┘     └─────────────┘
     500 concurrent       8 CPU workers       10 DB connections
     connections          (= cpu_count)       (= pool limit)

    Why this split?
    - asyncio handles 500 concurrent downloads on 1 thread, no GIL issue.
    - ProcessPoolExecutor runs CPU-heavy parsing on all cores.
    - ThreadPoolExecutor writes to DB (blocking driver) without starving
      the event loop.

    How they connect:
    - asyncio.Queue bridges Stage 1 → Stage 2 (bounded, with backpressure).
    - A second queue bridges Stage 2 → Stage 3.
    - Sentinel values signal "no more items" so stages shut down cleanly.

    INTERVIEW: "When would you combine asyncio with multiprocessing?" → When your workload has both I/O-bound and CPU-bound stages. Use asyncio for high-concurrency I/O (e.g., 500 concurrent downloads on one thread), ProcessPoolExecutor for CPU-heavy processing (bypasses the GIL), and ThreadPoolExecutor for blocking I/O (database drivers). Connect stages with bounded queues for backpressure.

=============================================================================
2. run_in_executor() -- THE BRIDGE
=============================================================================

    asyncio.loop.run_in_executor(executor, func, *args)

    This runs a BLOCKING function in a thread pool or process pool, and
    returns an awaitable Future.  This is how you call blocking code from
    inside an async function without freezing the event loop.

    For CPU work:
        result = await loop.run_in_executor(process_pool, cpu_func, data)

    For blocking I/O (DB drivers, file I/O):
        result = await loop.run_in_executor(thread_pool, db_write, row)

    INTERVIEW: "What is run_in_executor and why do you need it?" → asyncio.loop.run_in_executor() runs a blocking function in a thread or process pool and returns an awaitable Future. You need it because calling a blocking function directly inside a coroutine freezes the entire event loop. It is the bridge between async and synchronous worlds.

=============================================================================
3. asyncio.to_thread() -- SIMPLER BRIDGE (Python 3.9+)
=============================================================================

    result = await asyncio.to_thread(blocking_func, arg1, arg2)

    Shorthand for run_in_executor with the default ThreadPoolExecutor.
    Cannot be used with ProcessPoolExecutor -- use run_in_executor for that.

=============================================================================
4. DESIGN PRINCIPLES FOR HYBRID PIPELINES
=============================================================================

    1. PROFILE FIRST.  Identify which stages are I/O-bound vs CPU-bound.
       Don't guess -- measure with cProfile, py-spy, or simple timers.

    2. USE BOUNDED QUEUES between stages for natural backpressure.
       If downloads are faster than processing, an unbounded queue will
       eat all your RAM.  maxsize=2*workers is a good starting point.

    3. SIZE EACH POOL INDEPENDENTLY.
       - Download pool:  many tasks, low CPU → asyncio (no pool needed)
       - CPU pool:       os.cpu_count() workers
       - DB pool:        match your DB's max connection count

    4. HANDLE ERRORS PER STAGE.  A parse failure shouldn't kill downloads.
       Log the error, skip the item, continue processing.

    5. GRACEFUL SHUTDOWN.  Send sentinel values through queues so each
       stage knows when to stop.  Don't rely on daemon threads dying.
"""

import asyncio
import multiprocessing
import os
import time
import math
import hashlib
import json
import random
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor


# ---------------------------------------------------------------------------
# Simulated workloads (replace with real I/O and CPU work in practice)
# ---------------------------------------------------------------------------

async def _simulate_download(file_id, latency_range=(0.02, 0.08)):
    """Simulate downloading a file (I/O-bound)."""
    latency = random.uniform(*latency_range)
    await asyncio.sleep(latency)
    size = random.randint(1000, 50000)
    return {
        "id": file_id,
        "data": f"raw-content-{file_id}-{'x' * 100}",
        "size": size,
    }


def _simulate_process(item):
    """Simulate CPU-heavy processing (parsing, transforming)."""
    data = item["data"]
    total = 0.0
    for i in range(50_000):
        total += math.sin(i) * math.cos(i)
    result = {
        "id": item["id"],
        "hash": hashlib.md5(data.encode()).hexdigest(),
        "computed": total,
        "size": item["size"],
    }
    return result


def _simulate_db_write(record):
    """Simulate writing to a database (I/O-bound, blocking driver)."""
    time.sleep(random.uniform(0.01, 0.03))
    return record["id"]


# ---------------------------------------------------------------------------
# Demo 1: Naive approach -- everything sequential
# ---------------------------------------------------------------------------

def demo_sequential():
    """Baseline: download, process, and write sequentially."""

    print("=" * 65)
    print("DEMO 1: Sequential Baseline (no concurrency)")
    print("=" * 65)

    num_files = 20

    async def download_all():
        results = []
        for i in range(num_files):
            results.append(await _simulate_download(i))
        return results

    t0 = time.perf_counter()

    downloaded = asyncio.run(download_all())
    processed = [_simulate_process(item) for item in downloaded]
    written = [_simulate_db_write(record) for record in processed]

    elapsed = time.perf_counter() - t0

    print(f"  Files: {num_files}")
    print(f"  Total time: {elapsed:.2f}s")
    print(f"  Downloaded: {len(downloaded)}, Processed: {len(processed)}, "
          f"Written: {len(written)}")
    print(f"  This is slow because each stage waits for the previous one,")
    print(f"  and within each stage, items are processed one at a time.\n")

    return elapsed


# ---------------------------------------------------------------------------
# Demo 2: Each stage concurrent, but stages still sequential
# ---------------------------------------------------------------------------

def demo_staged_concurrent():
    """Each stage uses concurrency internally, but stages run sequentially.
    Better than fully sequential, but still leaves resources idle."""

    print("=" * 65)
    print("DEMO 2: Staged Concurrent (stages run one at a time)")
    print("=" * 65)

    num_files = 20
    cpu_workers = min(4, os.cpu_count() or 2)

    t0 = time.perf_counter()

    # Stage 1: async download all
    async def download_all():
        tasks = [_simulate_download(i) for i in range(num_files)]
        return await asyncio.gather(*tasks)

    downloaded = asyncio.run(download_all())

    # Stage 2: process all in parallel
    with ProcessPoolExecutor(max_workers=cpu_workers) as pool:
        processed = list(pool.map(_simulate_process, downloaded))

    # Stage 3: write all in parallel
    with ThreadPoolExecutor(max_workers=8) as pool:
        written = list(pool.map(_simulate_db_write, processed))

    elapsed = time.perf_counter() - t0

    print(f"  Files: {num_files}, CPU workers: {cpu_workers}")
    print(f"  Total time: {elapsed:.2f}s")
    print(f"  Faster, but Stage 2 doesn't start until ALL downloads finish,")
    print(f"  and Stage 3 doesn't start until ALL processing finishes.")
    print(f"  We can overlap stages with a pipeline for even better throughput.\n")

    return elapsed


# ---------------------------------------------------------------------------
# Demo 3: Full hybrid pipeline with overlapping stages
# ---------------------------------------------------------------------------

def demo_hybrid_pipeline():
    """The real deal: stages overlap using queues.  Download, process, and
    write all happen simultaneously.  Items flow through as soon as ready."""

    print("=" * 65)
    print("DEMO 3: Full Hybrid Pipeline (stages overlap)")
    print("=" * 65)

    num_files = 20
    cpu_workers = min(4, os.cpu_count() or 2)
    db_workers = 4
    SENTINEL = None

    stats = {
        "downloaded": 0,
        "processed": 0,
        "written": 0,
        "errors": 0,
    }

    async def run_pipeline():
        loop = asyncio.get_event_loop()

        download_q = asyncio.Queue(maxsize=cpu_workers * 2)
        write_q = asyncio.Queue(maxsize=db_workers * 2)

        process_pool = ProcessPoolExecutor(max_workers=cpu_workers)
        db_pool = ThreadPoolExecutor(max_workers=db_workers)

        # -- Stage 1: Download (asyncio) --
        async def download_stage():
            for i in range(num_files):
                item = await _simulate_download(i)
                await download_q.put(item)
                stats["downloaded"] += 1
            await download_q.put(SENTINEL)

        # -- Stage 2: Process (process pool via run_in_executor) --
        async def process_stage():
            while True:
                item = await download_q.get()
                if item is SENTINEL:
                    await write_q.put(SENTINEL)
                    break
                try:
                    result = await loop.run_in_executor(
                        process_pool, _simulate_process, item
                    )
                    await write_q.put(result)
                    stats["processed"] += 1
                except Exception as e:
                    stats["errors"] += 1
                    print(f"    Process error for item {item['id']}: {e}")

        # -- Stage 3: Write (thread pool via run_in_executor) --
        async def write_stage():
            while True:
                record = await write_q.get()
                if record is SENTINEL:
                    break
                try:
                    await loop.run_in_executor(
                        db_pool, _simulate_db_write, record
                    )
                    stats["written"] += 1
                except Exception as e:
                    stats["errors"] += 1
                    print(f"    Write error for record {record['id']}: {e}")

        # Launch all stages concurrently
        await asyncio.gather(
            download_stage(),
            process_stage(),
            write_stage(),
        )

        process_pool.shutdown(wait=False)
        db_pool.shutdown(wait=False)

    t0 = time.perf_counter()
    asyncio.run(run_pipeline())
    elapsed = time.perf_counter() - t0

    print(f"  Files: {num_files}, CPU workers: {cpu_workers}, "
          f"DB workers: {db_workers}")
    print(f"  Total time: {elapsed:.2f}s")
    print(f"  Downloaded: {stats['downloaded']}, "
          f"Processed: {stats['processed']}, "
          f"Written: {stats['written']}, "
          f"Errors: {stats['errors']}")
    print(f"\n  ALL THREE STAGES RAN SIMULTANEOUSLY:")
    print(f"    While file 10 was downloading, file 5 was being processed,")
    print(f"    and file 2 was being written to the database.")
    print(f"    Bounded queues provide backpressure between stages.\n")

    return elapsed


# ---------------------------------------------------------------------------
# Demo 4: Scaling to 500 files (the original question)
# ---------------------------------------------------------------------------

def demo_500_files():
    """Demonstrate the hybrid pipeline at scale with 500 files.
    Uses faster simulated work to keep demo runtime reasonable."""

    print("=" * 65)
    print("DEMO 4: The Real Scenario -- 500 Files")
    print("=" * 65)

    num_files = 500
    cpu_workers = min(os.cpu_count() or 4, 8)
    db_workers = 10
    download_concurrency = 50  # limit concurrent downloads
    SENTINEL = None

    stats = {"downloaded": 0, "processed": 0, "written": 0}

    async def run_pipeline():
        loop = asyncio.get_event_loop()
        download_q = asyncio.Queue(maxsize=cpu_workers * 2)
        write_q = asyncio.Queue(maxsize=db_workers * 2)
        process_pool = ProcessPoolExecutor(max_workers=cpu_workers)
        db_pool = ThreadPoolExecutor(max_workers=db_workers)

        # Use a semaphore to limit download concurrency
        sem = asyncio.Semaphore(download_concurrency)

        async def download_one(file_id):
            async with sem:
                item = await _simulate_download(file_id, (0.005, 0.015))
                await download_q.put(item)
                stats["downloaded"] += 1

        async def download_stage():
            tasks = [asyncio.create_task(download_one(i))
                     for i in range(num_files)]
            await asyncio.gather(*tasks)
            # Signal downstream
            for _ in range(cpu_workers):
                await download_q.put(SENTINEL)

        async def process_worker():
            while True:
                item = await download_q.get()
                if item is SENTINEL:
                    break
                result = await loop.run_in_executor(
                    process_pool, _simulate_process, item
                )
                await write_q.put(result)
                stats["processed"] += 1

        async def process_stage():
            workers = [asyncio.create_task(process_worker())
                       for _ in range(cpu_workers)]
            await asyncio.gather(*workers)
            for _ in range(db_workers):
                await write_q.put(SENTINEL)

        async def db_worker():
            while True:
                record = await write_q.get()
                if record is SENTINEL:
                    break
                await loop.run_in_executor(
                    db_pool, _simulate_db_write, record
                )
                stats["written"] += 1

        async def write_stage():
            workers = [asyncio.create_task(db_worker())
                       for _ in range(db_workers)]
            await asyncio.gather(*workers)

        await asyncio.gather(
            download_stage(),
            process_stage(),
            write_stage(),
        )

        process_pool.shutdown(wait=False)
        db_pool.shutdown(wait=False)

    t0 = time.perf_counter()
    asyncio.run(run_pipeline())
    elapsed = time.perf_counter() - t0

    print(f"  Files: {num_files}")
    print(f"  Download concurrency: {download_concurrency} (asyncio + semaphore)")
    print(f"  CPU workers: {cpu_workers} (ProcessPoolExecutor)")
    print(f"  DB workers: {db_workers} (ThreadPoolExecutor)")
    print(f"  Total time: {elapsed:.2f}s")
    print(f"  Downloaded: {stats['downloaded']}, "
          f"Processed: {stats['processed']}, "
          f"Written: {stats['written']}")

    theoretical_seq = num_files * (0.01 + 0.05 + 0.02)
    print(f"\n  Estimated sequential time: ~{theoretical_seq:.0f}s")
    print(f"  Actual pipeline time:      {elapsed:.2f}s")
    if theoretical_seq > 0:
        print(f"  Speedup: ~{theoretical_seq / elapsed:.0f}x")

    print(f"""
  ARCHITECTURE RECAP:
    ┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
    │  asyncio + sem   │────►│ ProcessPool({cpu_workers})  │────►│ ThreadPool({db_workers})  │
    │  50 downloads    │ Q   │  CPU parsing     │ Q   │  DB writes       │
    │  at a time       │     │  on all cores    │     │  10 connections  │
    └──────────────────┘     └──────────────────┘     └──────────────────┘
""")


# ---------------------------------------------------------------------------
# Demo 5: Summary comparison
# ---------------------------------------------------------------------------

def demo_comparison(seq_time, staged_time, pipeline_time):
    """Show all three approaches side by side."""

    print("=" * 65)
    print("DEMO 5: Approach Comparison (20 files)")
    print("=" * 65)

    approaches = [
        ("Sequential", seq_time),
        ("Staged concurrent", staged_time),
        ("Hybrid pipeline", pipeline_time),
    ]

    print(f"\n    {'Approach':<25} {'Time':>8} {'Speedup':>8}")
    print(f"    {'-'*25} {'-'*8} {'-'*8}")
    for name, t in approaches:
        speedup = seq_time / t if t > 0 else float('inf')
        print(f"    {name:<25} {t:>7.2f}s {speedup:>7.1f}x")

    print(f"""
  The hybrid pipeline is fastest because:
    1. Stages OVERLAP -- downloading and processing happen simultaneously.
    2. Each stage uses the RIGHT concurrency model for its bottleneck.
    3. Bounded queues prevent any stage from overwhelming the next.
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 38: HYBRID CONCURRENCY PIPELINES")
    print("*" * 65)
    print()

    seq = demo_sequential()
    staged = demo_staged_concurrent()
    pipeline = demo_hybrid_pipeline()
    demo_comparison(seq, staged, pipeline)
    demo_500_files()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. USE THE RIGHT TOOL FOR EACH STAGE
       I/O-bound (network/disk) → asyncio or threads
       CPU-bound (parsing/compute) → processes (ProcessPoolExecutor)
       Blocking I/O (DB drivers) → threads (ThreadPoolExecutor)

    2. run_in_executor() IS THE BRIDGE
       It runs blocking code in a pool and returns an awaitable.
       Use it to call CPU work or blocking I/O from inside async code.
         await loop.run_in_executor(process_pool, cpu_func, data)
         await loop.run_in_executor(thread_pool, db_write, record)

    3. PIPELINE WITH BOUNDED QUEUES
       asyncio.Queue between stages provides:
       - Overlap: Stage 2 processes file 1 while Stage 1 downloads file 2.
       - Backpressure: if processing is slow, downloads pause (queue full).
       - Decoupling: each stage scales independently.

    4. LIMIT DOWNLOAD CONCURRENCY
       500 simultaneous HTTP connections will get you rate-limited or OOM.
       Use asyncio.Semaphore(50) to cap concurrent downloads.

    5. SIZE PROCESS POOL = cpu_count
       More processes than cores means context switching with no benefit.
       Thread pool for I/O can be larger (matching DB pool or API limits).

    6. SEND SENTINEL VALUES FOR CLEAN SHUTDOWN
       Each stage watches for a sentinel (None) on its input queue.
       Multi-worker stages need one sentinel per worker.
       This ensures all items are processed before the pipeline exits.

    7. HANDLE ERRORS PER ITEM, NOT PER STAGE
       A parse error on file 42 should not kill the processing of file 43.
       Log the error, skip the item, continue the pipeline.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: asyncio.to_thread — offload a blocking call off the event
#   loop
#   https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread
# - Python docs: loop.run_in_executor — bridge asyncio to thread and process
#   pools
#   https://docs.python.org/3/library/asyncio-eventloop.html#asyncio.loop.run_in_executor
# - Python docs: ProcessPoolExecutor — the CPU-bound stage of a hybrid
#   pipeline
#   https://docs.python.org/3/library/concurrent.futures.html#processpoolexecutor
# =============================================================================
