"""
Day 24: Multithreaded Web Crawler (LeetCode 1242)

Theory: BFS crawling treats the web as a directed graph. Starting from a seed
URL we discover links and visit them level by level. Key concurrency concerns:

  - Thread-safe visited set: multiple threads check/update a shared set of
    already-seen URLs. A Lock makes the check-and-add operation atomic so no
    URL is fetched twice.
  - Work queue: queue.Queue is the BFS frontier. Workers pull URLs, fetch
    pages, extract links, and push new URLs back. The queue is thread-safe.
  - Deduplication: always deduplicate BEFORE enqueueing to keep the queue
    small and avoid wasted work.

All demos use simulated URL fetching -- no real network calls are made.

    INTERVIEW: "Design a multithreaded web crawler." → Use BFS with a
    thread-safe queue.Queue as the frontier and a Lock-protected visited set.
    Worker threads pull a URL from the queue, fetch the page, extract links,
    and enqueue only unvisited ones. Deduplication happens before enqueueing
    to keep the queue small and prevent redundant fetches.

    INTERVIEW: "How do you avoid crawling the same URL twice?" → Maintain a
    shared visited set guarded by a Lock. Before enqueueing a discovered URL,
    atomically check membership and add it inside the same critical section
    (check-and-add). This prevents the TOCTOU race where two threads could
    both find a URL absent and enqueue it simultaneously.
"""

import threading
import queue
import time
import random
from typing import Dict, List, Set, Tuple


# ---------------------------------------------------------------------------
# Simulated Web -- a small directed graph of fake pages
# ---------------------------------------------------------------------------

SIMULATED_WEB: Dict[str, List[str]] = {
    "https://example.com": [
        "https://example.com/about",
        "https://example.com/products",
        "https://example.com/blog",
    ],
    "https://example.com/about": [
        "https://example.com",
        "https://example.com/about/team",
        "https://example.com/about/history",
    ],
    "https://example.com/products": [
        "https://example.com",
        "https://example.com/products/widget-a",
        "https://example.com/products/widget-b",
        "https://example.com/products/widget-c",
    ],
    "https://example.com/blog": [
        "https://example.com",
        "https://example.com/blog/post-1",
        "https://example.com/blog/post-2",
    ],
    "https://example.com/about/team": [
        "https://example.com/about",
    ],
    "https://example.com/about/history": [
        "https://example.com/about",
        "https://example.com/blog/post-1",
    ],
    "https://example.com/products/widget-a": [
        "https://example.com/products",
    ],
    "https://example.com/products/widget-b": [
        "https://example.com/products",
        "https://example.com/products/widget-a",
    ],
    "https://example.com/products/widget-c": [
        "https://example.com/products",
    ],
    "https://example.com/blog/post-1": [
        "https://example.com/blog",
        "https://example.com/blog/post-2",
    ],
    "https://example.com/blog/post-2": [
        "https://example.com/blog",
        "https://example.com/about",
    ],
}


def simulate_fetch(url: str) -> List[str]:
    """Simulate fetching a page. Random 0.05-0.15s delay mimics latency."""
    time.sleep(random.uniform(0.05, 0.15))
    return list(SIMULATED_WEB.get(url, []))


# ---------------------------------------------------------------------------
# Demo 1: Single-Threaded (Sequential) Crawler
# ---------------------------------------------------------------------------

def demo_single_threaded_crawler() -> None:
    """Baseline sequential BFS crawler.

    Visits every reachable page one at a time. Simple and correct, but
    slow -- each fetch blocks the program while we wait for the response.
    """
    print("=" * 65)
    print("DEMO 1: Single-Threaded BFS Crawler")
    print("=" * 65)

    seed_url = "https://example.com"
    visited: Set[str] = {seed_url}
    frontier: list = [seed_url]
    crawl_order: List[str] = []

    start = time.perf_counter()

    while frontier:
        url = frontier.pop(0)  # dequeue from front (BFS)
        links = simulate_fetch(url)
        crawl_order.append(url)

        for link in links:
            if link not in visited:
                visited.add(link)
                frontier.append(link)

    elapsed = time.perf_counter() - start

    print(f"Pages crawled : {len(crawl_order)}")
    print(f"Time elapsed  : {elapsed:.3f}s")
    print("Crawl order:")
    for i, url in enumerate(crawl_order, 1):
        print(f"  {i:>2}. {url}")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Multithreaded Crawler with Shared Queue + Visited Set
# ---------------------------------------------------------------------------

def demo_multithreaded_crawler() -> None:
    """Multithreaded BFS crawler using a shared queue and visited set.

    Key pattern -- atomic deduplication:
        with visited_lock:
            if url not in visited:
                visited.add(url)
                work_queue.put(url)

    This prevents two threads from both seeing a URL as unvisited and
    fetching it twice.
    """
    print("=" * 65)
    print("DEMO 2: Multithreaded BFS Crawler (4 workers)")
    print("=" * 65)

    seed_url = "https://example.com"
    num_workers = 4

    visited: Set[str] = {seed_url}
    visited_lock = threading.Lock()
    work_queue: queue.Queue = queue.Queue()
    crawl_results: List[Tuple[str, str]] = []  # (url, thread_name)
    results_lock = threading.Lock()
    done_event = threading.Event()

    work_queue.put(seed_url)

    def worker():
        while not done_event.is_set():
            try:
                url = work_queue.get(timeout=0.3)
            except queue.Empty:
                continue

            thread_name = threading.current_thread().name
            links = simulate_fetch(url)

            with results_lock:
                crawl_results.append((url, thread_name))

            # Enqueue newly discovered links (atomic check-and-add)
            for link in links:
                with visited_lock:
                    if link not in visited:
                        visited.add(link)
                        work_queue.put(link)

            work_queue.task_done()

    start = time.perf_counter()

    threads = []
    for i in range(num_workers):
        t = threading.Thread(target=worker, name=f"Crawler-{i}", daemon=True)
        t.start()
        threads.append(t)

    # join() blocks until every enqueued item has a matching task_done()
    work_queue.join()
    done_event.set()
    for t in threads:
        t.join(timeout=2.0)

    elapsed = time.perf_counter() - start

    print(f"Pages crawled : {len(crawl_results)}")
    print(f"Workers       : {num_workers}")
    print(f"Time elapsed  : {elapsed:.3f}s")
    print("Crawl results (url -> thread):")
    for i, (url, tname) in enumerate(crawl_results, 1):
        print(f"  {i:>2}. [{tname:>9}] {url}")

    # Verify no duplicates
    crawled_urls = [url for url, _ in crawl_results]
    assert len(crawled_urls) == len(set(crawled_urls)), "Duplicate crawl!"
    print(f"\nDeduplication check: PASSED (no duplicates)")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Depth-Limited Crawler
# ---------------------------------------------------------------------------

def demo_crawler_with_depth() -> None:
    """Multithreaded BFS crawler that limits crawl depth.

      depth 0 = seed URL only
      depth 1 = seed + pages directly linked from seed
      depth 2 = above + pages linked from depth-1 pages

    Each queue item is a (url, depth) tuple. Workers enqueue discovered
    links at depth+1 and silently drop anything beyond max_depth.
    """
    print("=" * 65)
    print("DEMO 3: Depth-Limited Multithreaded Crawler")
    print("=" * 65)

    seed_url = "https://example.com"
    num_workers = 4

    for max_depth in (1, 2):
        print(f"\n--- max_depth = {max_depth} ---")

        visited: Set[str] = {seed_url}
        visited_lock = threading.Lock()
        work_queue: queue.Queue = queue.Queue()
        results: List[Tuple[str, int, str]] = []
        results_lock = threading.Lock()
        done_event = threading.Event()

        work_queue.put((seed_url, 0))

        def make_worker(md=max_depth):
            def depth_worker():
                while not done_event.is_set():
                    try:
                        url, depth = work_queue.get(timeout=0.3)
                    except queue.Empty:
                        continue

                    thread_name = threading.current_thread().name
                    links = simulate_fetch(url)

                    with results_lock:
                        results.append((url, depth, thread_name))

                    if depth < md:
                        for link in links:
                            with visited_lock:
                                if link not in visited:
                                    visited.add(link)
                                    work_queue.put((link, depth + 1))

                    work_queue.task_done()
            return depth_worker

        start = time.perf_counter()
        threads = []
        worker_fn = make_worker(max_depth)
        for i in range(num_workers):
            t = threading.Thread(
                target=worker_fn, name=f"Depth-{i}", daemon=True
            )
            t.start()
            threads.append(t)

        work_queue.join()
        done_event.set()
        for t in threads:
            t.join(timeout=2.0)

        elapsed = time.perf_counter() - start

        print(f"Pages crawled : {len(results)}")
        print(f"Time elapsed  : {elapsed:.3f}s")
        print("Crawl results:")
        for i, (url, depth, tname) in enumerate(results, 1):
            print(f"  {i:>2}. [depth={depth}] [{tname:>7}] {url}")

        # Show pages beyond the depth limit
        all_reachable = set(SIMULATED_WEB.keys())
        crawled = {url for url, _, _ in results}
        skipped = all_reachable - crawled
        if skipped:
            print(f"  Skipped ({len(skipped)} pages beyond depth {max_depth}):")
            for url in sorted(skipped):
                print(f"       {url}")
    print()


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

def print_summary() -> None:
    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
1. BFS CRAWLING -- treat the web as a directed graph. A queue gives
   breadth-first traversal, visiting pages closest to the seed first.

2. THREAD-SAFE VISITED SET -- the check-and-add must be atomic (use a
   Lock). Without this, two threads can both decide a URL is new and
   fetch it twice.

3. WORK QUEUE -- queue.Queue is thread-safe. Use task_done()/join()
   to detect when all work is finished.

4. DEDUPLICATE BEFORE ENQUEUEING -- keeps the queue small and avoids
   wasted fetches. The lock around visited makes this safe.

5. DEPTH LIMITING -- attach metadata (depth) to each queue item so
   workers know when to stop following links.

6. TERMINATION -- queue.join() blocks until every item has a matching
   task_done(). Then signal workers to exit via an Event.
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demo_single_threaded_crawler()
    demo_multithreaded_crawler()
    demo_crawler_with_depth()
    print_summary()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs — queue — the thread-safe BFS frontier that crawler workers
#   push to and pull from — https://docs.python.org/3/library/queue.html
# - Python docs — ThreadPoolExecutor — an alternative way to fan out
#   concurrent fetches across worker threads —
#   https://docs.python.org/3/library/concurrent.futures.html#threadpoolexecutor
# =============================================================================
