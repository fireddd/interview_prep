"""
Week 6 Capstone: Parallel Data Processing Pipeline
===================================================
A multiprocessing-based data pipeline that demonstrates:
  - multiprocessing.Pool for parallel map/reduce over synthetic number data
  - SharedMemory for zero-copy sharing of large arrays between processes
  - multiprocessing.Queue for real-time progress reporting
  - A full map-reduce pattern: generate -> map -> reduce -> collect
  - Side-by-side benchmarking of parallel vs sequential execution

Architecture:
  DataPipeline      -- orchestrates stages (generate, transform, aggregate)
  ParallelProcessor -- wraps Pool / SharedMemory / Queue mechanics

All dependencies are stdlib-only.  Fully runnable as a script.
"""
from __future__ import annotations
import math
import multiprocessing as mp
import os
import random
import struct
import time
from multiprocessing import Pool, Queue
from multiprocessing.shared_memory import SharedMemory
from typing import Any, Callable, Dict, List, Optional, Tuple

# ---------- SharedMemory helpers -------------------------------------------

def _pack_floats_to_shm(data: List[float], name: str) -> SharedMemory:
    """Create a SharedMemory block and write *data* as C doubles."""
    shm = SharedMemory(name=name, create=True, size=len(data) * 8)
    struct.pack_into(f"{len(data)}d", shm.buf, 0, *data)
    return shm

# ---------- Map functions (run inside worker processes) --------------------

def _map_transform(args: Tuple[int, List[float], None]) -> Dict[str, Any]:
    """sqrt + scale transform on a numbered chunk of floats."""
    chunk_id, numbers, _ = args
    results = [round(math.sqrt(abs(n)) * 1.5, 4) for n in numbers]
    return {"chunk_id": chunk_id, "count": len(results),
            "sum": sum(results), "min": min(results, default=0.0),
            "max": max(results, default=0.0),
            "mean": sum(results) / len(results) if results else 0.0}

def _map_statistics(args: Tuple[int, List[float]]) -> Dict[str, Any]:
    """Descriptive statistics for a chunk of numbers."""
    chunk_id, numbers = args
    n = len(numbers)
    if n == 0:
        return {"chunk_id": chunk_id, "count": 0, "sum": 0,
                "mean": 0, "variance": 0, "stddev": 0, "min": 0, "max": 0}
    total = sum(numbers)
    mean = total / n
    var = sum((x - mean) ** 2 for x in numbers) / n
    return {"chunk_id": chunk_id, "count": n, "sum": total,
            "mean": round(mean, 6), "variance": round(var, 6),
            "stddev": round(math.sqrt(var), 6),
            "min": min(numbers), "max": max(numbers)}

def _shm_worker(args: Tuple[str, int, int, int]) -> Dict[str, Any]:
    """Read a slice of shared doubles, apply log1p*2 transform."""
    shm_name, offset, length, chunk_id = args
    shm = SharedMemory(name=shm_name, create=False)
    values = list(struct.unpack_from(f"{length}d", shm.buf, offset * 8))
    shm.close()
    transformed = [round(math.log1p(abs(v)) * 2.0, 4) for v in values]
    return {"chunk_id": chunk_id, "count": len(transformed),
            "sum": sum(transformed),
            "min": min(transformed, default=0.0),
            "max": max(transformed, default=0.0),
            "mean": sum(transformed) / len(transformed) if transformed else 0.0}

# ---------- Reduce helper --------------------------------------------------

def _reduce_summaries(summaries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge per-chunk summaries into a single aggregate."""
    total_count = sum(s["count"] for s in summaries)
    total_sum = sum(s["sum"] for s in summaries)
    return {
        "total_count": total_count,
        "total_sum": round(total_sum, 6),
        "overall_min": round(min(s["min"] for s in summaries), 6) if summaries else 0.0,
        "overall_max": round(max(s["max"] for s in summaries), 6) if summaries else 0.0,
        "overall_mean": round(total_sum / total_count, 6) if total_count else 0.0,
        "num_chunks": len(summaries),
    }

# ---------- ParallelProcessor class ----------------------------------------

class ParallelProcessor:
    """Wraps Pool, SharedMemory, and Queue for parallel map-reduce."""

    def __init__(self, num_workers: Optional[int] = None):
        self.num_workers = num_workers or max(1, (os.cpu_count() or 2) - 1)
        self._progress_queue: Queue = Queue()

    @staticmethod
    def chunkify(data: List[Any], n: int) -> List[List[Any]]:
        """Split *data* into *n* roughly equal chunks."""
        k, m = divmod(len(data), n)
        return [data[i * k + min(i, m):(i + 1) * k + min(i + 1, m)]
                for i in range(n)]

    def pool_map(self, func: Callable, data: List[float],
                 num_chunks: Optional[int] = None) -> List[Dict[str, Any]]:
        """Partition *data* and map *func* across a Pool."""
        nc = num_chunks or self.num_workers
        chunks = self.chunkify(data, nc)
        tasks = [(i, chunk, None) for i, chunk in enumerate(chunks)]
        with Pool(processes=self.num_workers) as pool:
            return pool.map(func, tasks)

    def shm_map(self, data: List[float],
                num_chunks: Optional[int] = None) -> List[Dict[str, Any]]:
        """Store *data* in SharedMemory, then map workers over slices."""
        shm_name = f"capstone_{os.getpid()}"
        shm = _pack_floats_to_shm(data, shm_name)
        nc = num_chunks or self.num_workers
        total = len(data)
        k, m = divmod(total, nc)
        tasks, offset = [], 0
        for i in range(nc):
            length = k + (1 if i < m else 0)
            tasks.append((shm_name, offset, length, i))
            offset += length
        try:
            with Pool(processes=self.num_workers) as pool:
                results = pool.map(_shm_worker, tasks)
        finally:
            shm.close()
            shm.unlink()
        return results

    @staticmethod
    def reduce(mapped: List[Dict[str, Any]],
               reduce_func: Optional[Callable] = None) -> Dict[str, Any]:
        return (reduce_func or _reduce_summaries)(mapped)

    @property
    def progress_queue(self) -> Queue:
        return self._progress_queue

    def drain_progress(self) -> List[str]:
        """Collect all pending progress messages without blocking."""
        msgs: List[str] = []
        while not self._progress_queue.empty():
            try:
                msgs.append(self._progress_queue.get_nowait())
            except Exception:
                break
        return msgs

# ---------- DataPipeline class ---------------------------------------------

class DataPipeline:
    """
    High-level pipeline: generate -> transform -> stats -> shm_transform
    -> aggregate.  Also provides a sequential baseline for benchmarking.
    """

    def __init__(self, size: int = 100_000, num_workers: Optional[int] = None):
        self.size = size
        self.processor = ParallelProcessor(num_workers=num_workers)
        self.raw_data: List[float] = []
        self.transform_results: List[Dict[str, Any]] = []
        self.stats_results: List[Dict[str, Any]] = []
        self.shm_results: List[Dict[str, Any]] = []

    def generate(self, seed: int = 42) -> List[float]:
        """Create *self.size* random floats in [0, 10000)."""
        rng = random.Random(seed)
        self.raw_data = [rng.uniform(0, 10_000) for _ in range(self.size)]
        return self.raw_data

    def transform(self) -> Dict[str, Any]:
        """Parallel sqrt+scale via Pool.map, then reduce."""
        self.transform_results = self.processor.pool_map(
            _map_transform, self.raw_data)
        return self.processor.reduce(self.transform_results)

    def compute_stats(self) -> Dict[str, Any]:
        """Parallel descriptive statistics via Pool.map, then reduce."""
        nc = self.processor.num_workers
        chunks = self.processor.chunkify(self.raw_data, nc)
        tasks = [(i, chunk) for i, chunk in enumerate(chunks)]
        with Pool(processes=self.processor.num_workers) as pool:
            self.stats_results = pool.map(_map_statistics, tasks)
        return self.processor.reduce(self.stats_results)

    def shm_transform(self) -> Dict[str, Any]:
        """Parallel log1p+scale via SharedMemory, then reduce."""
        self.shm_results = self.processor.shm_map(self.raw_data)
        return self.processor.reduce(self.shm_results)

    def aggregate_all(self) -> Dict[str, Any]:
        """Combine results from all stages into one report."""
        return {
            "data_size": self.size,
            "transform": self.processor.reduce(self.transform_results),
            "statistics": self.processor.reduce(self.stats_results),
            "shm_transform": self.processor.reduce(self.shm_results),
        }

    def run_sequential(self) -> Dict[str, Any]:
        """Same work done sequentially -- used as benchmark baseline."""
        # sqrt + scale
        t_vals = [round(math.sqrt(abs(n)) * 1.5, 4) for n in self.raw_data]
        t_sum = sum(t_vals)
        # raw statistics
        total = sum(self.raw_data)
        mean = total / len(self.raw_data)
        var = sum((x - mean) ** 2 for x in self.raw_data) / len(self.raw_data)
        # log1p + scale
        s_vals = [round(math.log1p(abs(v)) * 2.0, 4) for v in self.raw_data]
        s_sum = sum(s_vals)
        return {"transform_sum": round(t_sum, 6),
                "transform_mean": round(t_sum / len(t_vals), 6),
                "raw_mean": round(mean, 6),
                "raw_stddev": round(math.sqrt(var), 6),
                "shm_sum": round(s_sum, 6)}

# ---------- Progress monitor process ---------------------------------------

def _progress_monitor(q: Queue, total_stages: int) -> None:
    """Print progress messages from a Queue until sentinel None arrives."""
    done = 0
    while True:
        msg = q.get()
        if msg is None:
            break
        done += 1
        print(f"  [progress] stage {done}/{total_stages}: {msg}")

# ---------- Benchmark ------------------------------------------------------

def benchmark(pipeline: DataPipeline) -> Dict[str, float]:
    """Time parallel vs sequential runs and return elapsed seconds."""
    t0 = time.perf_counter()
    pipeline.transform()
    pipeline.compute_stats()
    pipeline.shm_transform()
    pipeline.aggregate_all()
    t_par = time.perf_counter() - t0

    t0 = time.perf_counter()
    pipeline.run_sequential()
    t_seq = time.perf_counter() - t0

    return {"parallel_s": round(t_par, 4), "sequential_s": round(t_seq, 4)}

# ---------- Pretty-print helper --------------------------------------------

def _fmt(d: Dict[str, Any], indent: int = 4) -> str:
    pad = " " * indent
    lines = []
    for k, v in d.items():
        if isinstance(v, dict):
            lines.append(f"{pad}{k}:")
            lines.append(_fmt(v, indent + 4))
        else:
            lines.append(f"{pad}{k}: {v}")
    return "\n".join(lines)

# ---------- Main demo ------------------------------------------------------

if __name__ == "__main__":
    DATA_SIZE = 200_000
    NUM_WORKERS = max(1, (os.cpu_count() or 2) - 1)

    print("=" * 64)
    print("  Week 6 Capstone: Parallel Data Processing Pipeline")
    print("=" * 64)
    print(f"\n  Data size : {DATA_SIZE:,} floats")
    print(f"  Workers   : {NUM_WORKERS}")
    print(f"  PID       : {os.getpid()}\n")

    # Launch a progress-monitor process that reads from a Queue
    progress_q: Queue = Queue()
    monitor = mp.Process(target=_progress_monitor, args=(progress_q, 5))
    monitor.start()

    pipeline = DataPipeline(size=DATA_SIZE, num_workers=NUM_WORKERS)

    # Stage 1 -- generate
    progress_q.put("generating synthetic data")
    pipeline.generate(seed=2025)
    print(f"  Generated {len(pipeline.raw_data):,} values "
          f"(sample: {pipeline.raw_data[:3]})")

    # Stage 2 -- parallel transform (Pool)
    progress_q.put("parallel transform (Pool.map -- sqrt+scale)")
    transform_agg = pipeline.transform()
    print("\n  -- Transform aggregate --")
    print(_fmt(transform_agg))

    # Stage 3 -- parallel statistics (Pool)
    progress_q.put("parallel statistics (Pool.map)")
    stats_agg = pipeline.compute_stats()
    print("\n  -- Statistics aggregate --")
    print(_fmt(stats_agg))

    # Stage 4 -- SharedMemory transform
    progress_q.put("SharedMemory transform (log1p+scale)")
    shm_agg = pipeline.shm_transform()
    print("\n  -- SharedMemory transform aggregate --")
    print(_fmt(shm_agg))

    # Stage 5 -- final reduce
    progress_q.put("final aggregation (reduce)")
    final = pipeline.aggregate_all()
    print("\n  -- Final aggregated report --")
    print(_fmt(final))

    # Shut down the progress monitor
    progress_q.put(None)
    monitor.join(timeout=5)

    # ---- Benchmark ---------------------------------------------------------
    print("\n" + "-" * 64)
    print("  Benchmark: parallel vs sequential")
    print("-" * 64)

    times = benchmark(pipeline)
    print(f"\n    Parallel   : {times['parallel_s']:.4f} s")
    print(f"    Sequential : {times['sequential_s']:.4f} s")
    if times["parallel_s"] > 0:
        print(f"    Speedup    : {times['sequential_s'] / times['parallel_s']:.2f}x")

    # ---- Correctness check -------------------------------------------------
    print("\n" + "-" * 64)
    print("  Correctness check (parallel vs sequential)")
    print("-" * 64)

    seq = pipeline.run_sequential()
    par_t_sum = round(sum(r["sum"] for r in pipeline.transform_results), 6)
    par_mean = round(
        sum(r["mean"] * r["count"] for r in pipeline.stats_results)
        / sum(r["count"] for r in pipeline.stats_results), 6)
    par_s_sum = round(sum(r["sum"] for r in pipeline.shm_results), 6)

    checks = [
        ("transform_sum", abs(par_t_sum - seq["transform_sum"]) < 1.0),
        ("raw_mean",      abs(par_mean - seq["raw_mean"]) < 0.01),
        ("shm_sum",       abs(par_s_sum - seq["shm_sum"]) < 1.0),
    ]
    all_ok = True
    for label, ok in checks:
        status = "PASS" if ok else "FAIL"
        if not ok:
            all_ok = False
        print(f"    {label:20s} : {status}")

    print("\n" + "=" * 64)
    print("  All checks passed." if all_ok else "  Some checks FAILED.")
    print("=" * 64)
