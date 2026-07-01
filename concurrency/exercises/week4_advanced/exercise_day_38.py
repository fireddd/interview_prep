"""
Exercise -- Day 38: Hybrid Concurrency Pipelines
==================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_55.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: You need to download 500 files, parse them (CPU-heavy), and insert
    results into a database.  What is the optimal concurrency split?
    A) asyncio for all three stages
    B) multiprocessing for all three stages
    C) asyncio for download, processes for parsing, threads for DB writes
    D) threads for all three stages

Q2: What does asyncio.loop.run_in_executor(pool, func, arg) do?
    A) Runs func in the event loop thread
    B) Runs func in the given pool and returns an awaitable Future
    C) Creates a new event loop in the pool
    D) Replaces the event loop with the pool's executor

Q3: Why use bounded queues between pipeline stages?
    A) They make the code simpler
    B) They prevent a fast producer from overwhelming a slow consumer
    C) They automatically parallelize the work
    D) They are required by asyncio

Q4: How many sentinel values should you send to shut down a stage that
    has 4 worker coroutines reading from the same queue?
    A) 1
    B) 2
    C) 4 (one per worker)
    D) 0 (they shut down automatically)

Q5: What is asyncio.to_thread() a shorthand for?
    A) run_in_executor with ProcessPoolExecutor
    B) run_in_executor with the default ThreadPoolExecutor
    C) Creating a new thread manually
    D) Running the event loop in a background thread

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  Match each stage's concurrency model to its bottleneck type.
Q2 = B  run_in_executor bridges blocking code into the async world.
Q3 = B  Bounded queues provide backpressure, preventing OOM.
Q4 = C  Each worker needs its own sentinel to break its while loop.
Q5 = B  to_thread() is shorthand for run_in_executor(None, func, ...).
"""

import asyncio
import multiprocessing
import os
import time
import math
import hashlib
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Build a 3-stage pipeline from scratch
# =============================================================================
def exercise_1_three_stage_pipeline():
    """
    TODO:
    Build a hybrid pipeline that:
      1. Generates 30 "raw data" items (simulate with asyncio.sleep)
      2. Transforms each item using CPU-heavy work (run in ProcessPool)
      3. Stores each result using blocking I/O (run in ThreadPool)

    Requirements:
      - Use asyncio.Queue between stages (maxsize=4).
      - Use run_in_executor for stages 2 and 3.
      - All 3 stages must run concurrently (overlap).
      - Use sentinel values for clean shutdown.
      - Return: dict with keys "generated", "transformed", "stored" (counts).

    Simulated workloads:
      - Generate: asyncio.sleep(0.01) per item, yield {"id": i, "data": i*i}
      - Transform: compute sum(math.sin(j) for j in range(10_000)),
        return {"id": item["id"], "result": computed_value}
      - Store: time.sleep(0.01), return item["id"]
    """
    pass


# =============================================================================
# EXERCISE 2: Add error handling and retry to a pipeline
# =============================================================================
def exercise_2_pipeline_with_errors():
    """
    TODO:
    Take the pipeline from exercise 1 and add:
      - The transform stage randomly fails 20% of the time (raise ValueError).
      - On failure, retry up to 2 times before skipping the item.
      - Track successful, failed, and retried counts.

    Return: dict {"stored": int, "failed": int, "retried": int}
    """
    pass


# =============================================================================
# EXERCISE 3: Dynamic scaling -- adjust workers based on queue depth
# =============================================================================
def exercise_3_dynamic_scaling():
    """
    TODO:
    Build a pipeline where the number of CPU workers scales dynamically:
      - Start with 2 process workers.
      - Monitor the download→process queue depth every 0.5s.
      - If queue depth > 8, spawn an additional process worker (up to max 6).
      - If queue depth < 2, remove a worker (down to min 1).

    Process 50 items total.  Return a list of (timestamp, worker_count)
    snapshots taken at each monitoring interval.

    Hint: use multiple process_worker coroutines and track them in a list.
    Launch/cancel them dynamically.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _transform_item(item):
    total = 0.0
    for j in range(10_000):
        total += math.sin(j)
    return {"id": item["id"], "result": total}


def _store_item(record):
    time.sleep(0.01)
    return record["id"]


def solution_1_three_stage_pipeline():
    SENTINEL = None
    num_items = 30
    cpu_workers = min(4, os.cpu_count() or 2)
    stats = {"generated": 0, "transformed": 0, "stored": 0}

    async def run():
        loop = asyncio.get_event_loop()
        q_gen = asyncio.Queue(maxsize=4)
        q_store = asyncio.Queue(maxsize=4)
        pp = ProcessPoolExecutor(max_workers=cpu_workers)
        tp = ThreadPoolExecutor(max_workers=4)

        async def generate():
            for i in range(num_items):
                await asyncio.sleep(0.01)
                await q_gen.put({"id": i, "data": i * i})
                stats["generated"] += 1
            await q_gen.put(SENTINEL)

        async def transform():
            while True:
                item = await q_gen.get()
                if item is SENTINEL:
                    await q_store.put(SENTINEL)
                    break
                result = await loop.run_in_executor(pp, _transform_item, item)
                await q_store.put(result)
                stats["transformed"] += 1

        async def store():
            while True:
                record = await q_store.get()
                if record is SENTINEL:
                    break
                await loop.run_in_executor(tp, _store_item, record)
                stats["stored"] += 1

        await asyncio.gather(generate(), transform(), store())
        pp.shutdown(wait=False)
        tp.shutdown(wait=False)

    asyncio.run(run())
    print(f"[Solution 1] Pipeline: {stats}")
    assert stats["generated"] == num_items
    assert stats["transformed"] == num_items
    assert stats["stored"] == num_items
    return stats


def _transform_item_flaky(item):
    import random
    if random.random() < 0.2:
        raise ValueError(f"Random failure on item {item['id']}")
    total = 0.0
    for j in range(10_000):
        total += math.sin(j)
    return {"id": item["id"], "result": total}


def solution_2_pipeline_with_errors():
    SENTINEL = None
    num_items = 30
    max_retries = 2
    stats = {"stored": 0, "failed": 0, "retried": 0}

    async def run():
        loop = asyncio.get_event_loop()
        q_gen = asyncio.Queue(maxsize=4)
        q_store = asyncio.Queue(maxsize=4)
        pp = ProcessPoolExecutor(max_workers=2)
        tp = ThreadPoolExecutor(max_workers=4)

        async def generate():
            for i in range(num_items):
                await asyncio.sleep(0.01)
                await q_gen.put({"id": i, "data": i * i})
            await q_gen.put(SENTINEL)

        async def transform():
            while True:
                item = await q_gen.get()
                if item is SENTINEL:
                    await q_store.put(SENTINEL)
                    break
                success = False
                for attempt in range(max_retries + 1):
                    try:
                        result = await loop.run_in_executor(
                            pp, _transform_item_flaky, item
                        )
                        await q_store.put(result)
                        success = True
                        if attempt > 0:
                            stats["retried"] += 1
                        break
                    except ValueError:
                        if attempt < max_retries:
                            continue
                if not success:
                    stats["failed"] += 1

        async def store():
            while True:
                record = await q_store.get()
                if record is SENTINEL:
                    break
                await loop.run_in_executor(tp, _store_item, record)
                stats["stored"] += 1

        await asyncio.gather(generate(), transform(), store())
        pp.shutdown(wait=False)
        tp.shutdown(wait=False)

    asyncio.run(run())
    print(f"[Solution 2] Pipeline with errors: {stats}")
    assert stats["stored"] + stats["failed"] == num_items
    return stats


def solution_3_dynamic_scaling():
    SENTINEL = None
    num_items = 50
    stats = {"processed": 0}
    snapshots = []

    async def run():
        loop = asyncio.get_event_loop()
        q_in = asyncio.Queue(maxsize=20)
        pp = ProcessPoolExecutor(max_workers=6)

        active_workers = []
        worker_stop_events = []
        start_time = time.monotonic()

        async def producer():
            for i in range(num_items):
                await asyncio.sleep(0.02)
                await q_in.put({"id": i, "data": i})
            for _ in range(len(active_workers) + 4):
                await q_in.put(SENTINEL)

        async def process_worker(stop_event):
            while not stop_event.is_set():
                try:
                    item = await asyncio.wait_for(q_in.get(), timeout=0.1)
                except asyncio.TimeoutError:
                    continue
                if item is SENTINEL:
                    break
                await loop.run_in_executor(pp, _transform_item, item)
                stats["processed"] += 1

        def spawn_worker():
            ev = asyncio.Event()
            worker_stop_events.append(ev)
            task = asyncio.create_task(process_worker(ev))
            active_workers.append(task)

        # Start with 2 workers
        for _ in range(2):
            spawn_worker()

        async def monitor():
            while stats["processed"] < num_items:
                await asyncio.sleep(0.3)
                depth = q_in.qsize()
                count = len(active_workers)
                snapshots.append((time.monotonic() - start_time, count))

                if depth > 8 and count < 6:
                    spawn_worker()
                elif depth < 2 and count > 1:
                    ev = worker_stop_events.pop()
                    ev.set()
                    task = active_workers.pop()

        prod = asyncio.create_task(producer())
        mon = asyncio.create_task(monitor())

        await prod
        await asyncio.sleep(0.5)
        for ev in worker_stop_events:
            ev.set()
        for w in active_workers:
            await asyncio.wait_for(w, timeout=2)
        mon.cancel()
        pp.shutdown(wait=False)

    asyncio.run(run())
    print(f"[Solution 3] Dynamic scaling: processed={stats['processed']}")
    print(f"  Worker count over time:")
    for ts, count in snapshots:
        print(f"    t={ts:.1f}s: {count} workers")
    return snapshots


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 55 Exercises -- Hybrid Concurrency Pipelines")
    print("=" * 60)

    print("\n--- Solution 1: Three-Stage Pipeline ---")
    solution_1_three_stage_pipeline()

    print("\n--- Solution 2: Pipeline with Error Handling ---")
    solution_2_pipeline_with_errors()

    print("\n--- Solution 3: Dynamic Scaling ---")
    solution_3_dynamic_scaling()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
