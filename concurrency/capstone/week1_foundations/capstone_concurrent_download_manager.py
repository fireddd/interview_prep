"""
Week 1 Capstone: Concurrent Download Manager

A fully implemented concurrent download manager that demonstrates all
Week 1 concurrency concepts: threads, locks, semaphores, and condition
variables.

Requirements:
    1. Accept a list of URLs to download
    2. Download concurrently using threads
    3. Limit max concurrent downloads using Semaphore
    4. Show progress (percentage complete)
    5. Handle failures with retry logic (max 3 retries)
    6. Compare sequential vs concurrent performance
    7. Thread-safe statistics tracking

Usage:
    python capstone_concurrent_download_manager.py

No external dependencies -- uses only urllib.request from the standard library.
"""

import threading
import time
import urllib.request
import urllib.error
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Thread-safe statistics tracker
# ---------------------------------------------------------------------------

class DownloadStats:
    """Collects download metrics in a thread-safe way using a Lock."""

    def __init__(self):
        self._lock = threading.Lock()
        self.total_bytes: int = 0
        self.successful: int = 0
        self.failed: int = 0
        self.retries: int = 0
        self.durations: list[float] = []

    def record_success(self, size: int, duration: float) -> None:
        with self._lock:
            self.total_bytes += size
            self.successful += 1
            self.durations.append(duration)

    def record_failure(self) -> None:
        with self._lock:
            self.failed += 1

    def record_retry(self) -> None:
        with self._lock:
            self.retries += 1

    def snapshot(self) -> dict:
        """Return a consistent snapshot of all stats."""
        with self._lock:
            avg_dur = (
                sum(self.durations) / len(self.durations)
                if self.durations
                else 0.0
            )
            return {
                "total_bytes": self.total_bytes,
                "successful": self.successful,
                "failed": self.failed,
                "retries": self.retries,
                "avg_duration": avg_dur,
            }

    def __str__(self) -> str:
        s = self.snapshot()
        return (
            f"  Successful : {s['successful']}\n"
            f"  Failed     : {s['failed']}\n"
            f"  Retries    : {s['retries']}\n"
            f"  Bytes      : {s['total_bytes']:,}\n"
            f"  Avg time   : {s['avg_duration']:.3f}s per download"
        )


# ---------------------------------------------------------------------------
# Data container for a single download task
# ---------------------------------------------------------------------------

@dataclass
class DownloadTask:
    url: str
    task_id: int
    data: bytes = field(default=b"", repr=False)
    success: bool = False
    attempts: int = 0
    error: str = ""


# ---------------------------------------------------------------------------
# Concurrent Download Manager
# ---------------------------------------------------------------------------

class DownloadManager:
    """
    Manages concurrent downloads with:
      - Threading for parallelism
      - A Semaphore to cap the number of simultaneous downloads
      - A Condition variable to signal progress updates
      - A Lock inside DownloadStats for safe metric collection
    """

    MAX_RETRIES = 3
    REQUEST_TIMEOUT = 10  # seconds

    def __init__(self, urls: list[str], max_concurrent: int = 4):
        self.urls = urls
        self.max_concurrent = max_concurrent

        # Semaphore -- limits how many threads download at once
        self._semaphore = threading.Semaphore(max_concurrent)

        # Condition variable -- used to notify the progress reporter
        self._progress_cond = threading.Condition()
        self._completed_count = 0

        self.stats = DownloadStats()
        self.tasks: list[DownloadTask] = []

    # -- single-URL download (called inside a worker thread) ----------------

    def _download_one(self, task: DownloadTask) -> None:
        """Download a single URL with retry logic, respecting the semaphore."""
        while task.attempts < self.MAX_RETRIES:
            task.attempts += 1
            if task.attempts > 1:
                self.stats.record_retry()

            # Acquire a semaphore slot before hitting the network
            self._semaphore.acquire()
            try:
                start = time.perf_counter()
                req = urllib.request.Request(task.url, headers={
                    "User-Agent": "CapstoneDownloadManager/1.0",
                })
                with urllib.request.urlopen(req, timeout=self.REQUEST_TIMEOUT) as resp:
                    task.data = resp.read()
                elapsed = time.perf_counter() - start

                task.success = True
                self.stats.record_success(len(task.data), elapsed)
                break  # success -- no more retries
            except (urllib.error.URLError, OSError, TimeoutError) as exc:
                task.error = str(exc)
            finally:
                self._semaphore.release()

            # Brief back-off before retrying
            if task.attempts < self.MAX_RETRIES:
                time.sleep(0.3 * task.attempts)

        if not task.success:
            self.stats.record_failure()

        # Notify progress reporter via the condition variable
        with self._progress_cond:
            self._completed_count += 1
            self._progress_cond.notify()

    # -- progress reporter (runs in its own thread) -------------------------

    def _progress_reporter(self, total: int) -> None:
        """Wait on the condition variable and print progress each time a
        download finishes."""
        with self._progress_cond:
            while self._completed_count < total:
                self._progress_cond.wait()
                pct = self._completed_count / total * 100
                bar_len = 30
                filled = int(bar_len * self._completed_count // total)
                bar = "#" * filled + "-" * (bar_len - filled)
                print(
                    f"\r  Progress: [{bar}] {pct:5.1f}%  "
                    f"({self._completed_count}/{total})",
                    end="",
                    flush=True,
                )
        print()  # newline after the bar completes

    # -- public entry points ------------------------------------------------

    def run_concurrent(self) -> float:
        """Download all URLs concurrently. Returns wall-clock time."""
        self.tasks = [
            DownloadTask(url=url, task_id=i)
            for i, url in enumerate(self.urls)
        ]
        self._completed_count = 0
        total = len(self.tasks)

        print(f"\n  Starting concurrent downloads ({total} URLs, "
              f"max {self.max_concurrent} at a time) ...")

        # Launch the progress-reporter thread
        progress_thread = threading.Thread(
            target=self._progress_reporter,
            args=(total,),
            daemon=True,
        )

        # Launch a worker thread per task
        workers: list[threading.Thread] = []
        for task in self.tasks:
            t = threading.Thread(target=self._download_one, args=(task,))
            workers.append(t)

        start = time.perf_counter()
        progress_thread.start()
        for t in workers:
            t.start()
        for t in workers:
            t.join()
        progress_thread.join(timeout=2)
        elapsed = time.perf_counter() - start

        return elapsed

    def run_sequential(self) -> float:
        """Download all URLs one at a time. Returns wall-clock time."""
        self.tasks = [
            DownloadTask(url=url, task_id=i)
            for i, url in enumerate(self.urls)
        ]
        self._completed_count = 0
        total = len(self.tasks)

        print(f"\n  Starting sequential downloads ({total} URLs) ...")

        start = time.perf_counter()
        for task in self.tasks:
            task.attempts += 1
            try:
                t0 = time.perf_counter()
                req = urllib.request.Request(task.url, headers={
                    "User-Agent": "CapstoneDownloadManager/1.0",
                })
                with urllib.request.urlopen(req, timeout=self.REQUEST_TIMEOUT) as resp:
                    task.data = resp.read()
                dur = time.perf_counter() - t0
                task.success = True
                self.stats.record_success(len(task.data), dur)
            except (urllib.error.URLError, OSError, TimeoutError) as exc:
                task.error = str(exc)
                self.stats.record_failure()

            self._completed_count += 1
            pct = self._completed_count / total * 100
            filled = int(30 * self._completed_count // total)
            bar = "#" * filled + "-" * (30 - filled)
            print(
                f"\r  Progress: [{bar}] {pct:5.1f}%  "
                f"({self._completed_count}/{total})",
                end="",
                flush=True,
            )
        print()
        elapsed = time.perf_counter() - start
        return elapsed


# ---------------------------------------------------------------------------
# Demo helpers
# ---------------------------------------------------------------------------

DEMO_URLS = [
    # httpbin.org /delay/{n} waits n seconds then responds with JSON
    "https://httpbin.org/delay/1",
    "https://httpbin.org/delay/1",
    "https://httpbin.org/delay/1",
    "https://httpbin.org/delay/1",
    "https://httpbin.org/delay/1",
    "https://httpbin.org/delay/1",
    # A couple of fast endpoints for variety
    "https://httpbin.org/get",
    "https://httpbin.org/ip",
    "https://httpbin.org/headers",
    "https://httpbin.org/user-agent",
]


def demo_sequential() -> tuple[float, DownloadStats]:
    """Run all downloads sequentially and return (elapsed, stats)."""
    mgr = DownloadManager(DEMO_URLS, max_concurrent=1)
    elapsed = mgr.run_sequential()
    return elapsed, mgr.stats


def demo_concurrent(max_concurrent: int = 4) -> tuple[float, DownloadStats]:
    """Run all downloads concurrently and return (elapsed, stats)."""
    mgr = DownloadManager(DEMO_URLS, max_concurrent=max_concurrent)
    elapsed = mgr.run_concurrent()
    return elapsed, mgr.stats


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    print("=" * 62)
    print("  Week 1 Capstone: Concurrent Download Manager")
    print("=" * 62)

    # --- Sequential run ---
    print("\n--- Sequential Downloads ---")
    seq_time, seq_stats = demo_sequential()
    print(f"\n  Sequential wall time: {seq_time:.2f}s")
    print(seq_stats)

    # --- Concurrent run ---
    print("\n--- Concurrent Downloads ---")
    con_time, con_stats = demo_concurrent(max_concurrent=4)
    print(f"\n  Concurrent wall time: {con_time:.2f}s")
    print(con_stats)

    # --- Comparison ---
    print("\n--- Performance Comparison ---")
    if con_time > 0:
        speedup = seq_time / con_time
    else:
        speedup = float("inf")
    print(f"  Sequential : {seq_time:.2f}s")
    print(f"  Concurrent : {con_time:.2f}s")
    print(f"  Speedup    : {speedup:.2f}x")

    # --- Concepts demonstrated ---
    print("\n--- Week 1 Concepts Demonstrated ---")
    print("  [Threads]              One thread per download task")
    print("  [Lock]                 DownloadStats uses a Lock for safe updates")
    print("  [Semaphore]            Caps simultaneous downloads to max_concurrent")
    print("  [Condition Variable]   Progress reporter waits/notifies on completion")
    print("=" * 62)


if __name__ == "__main__":
    main()
