"""
Exercise -- Day 24: Multithreaded Web Crawler
==============================================

Build a multithreaded crawler that fetches pages concurrently, avoids
revisiting URLs with thread-safe deduplication, and respects max depth.
We simulate network requests so no real HTTP traffic is generated.

---------------------------------------------------------------------
QUIZ -- 5 Multiple Choice Questions
---------------------------------------------------------------------
Q1: Why is a web crawler a good fit for multithreading despite the GIL?
    a) Crawling is CPU-bound and the GIL is released during computation
    b) Network I/O releases the GIL, so threads can wait concurrently
    c) Python threads bypass the GIL entirely for HTTP calls
    d) The GIL only applies to the main thread

Q2: Without synchronization, what happens when threads share a "visited" set?
    a) The set will raise a TypeError
    b) Two threads may both see a URL as unvisited and crawl it twice
    c) The interpreter will deadlock automatically
    d) Nothing -- Python sets are fully thread-safe for compound operations

Q3: Which approach best limits concurrent requests to N?
    a) time.sleep(1/N) in each thread
    b) A threading.Semaphore initialized to N
    c) Setting sys.setrecursionlimit(N)
    d) Using exactly N global variables

Q4: What is "crawl depth"?
    a) The total number of pages discovered
    b) The number of hops from the start URL to the current page
    c) The size in bytes of the largest page
    d) The number of threads currently running

Q5: Which Python structure is safest for multithreaded work distribution?
    a) collections.deque  b) list  c) queue.Queue  d) dict

ANSWERS: Q1=b, Q2=b, Q3=b, Q4=b, Q5=c
"""

import threading, time, random, queue
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Set, Tuple

# -- Simulated web: a graph of pages with links --------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

SIMULATED_WEB: Dict[str, List[str]] = {
    "https://example.com": ["https://example.com/about",
                            "https://example.com/products",
                            "https://example.com/blog"],
    "https://example.com/about": ["https://example.com",
                                  "https://example.com/about/team",
                                  "https://example.com/about/history"],
    "https://example.com/products": ["https://example.com",
                                     "https://example.com/products/widget",
                                     "https://example.com/products/gadget"],
    "https://example.com/blog": ["https://example.com",
                                 "https://example.com/blog/post-1",
                                 "https://example.com/blog/post-2"],
    "https://example.com/about/team": ["https://example.com/about"],
    "https://example.com/about/history": ["https://example.com/about",
                                          "https://example.com/products"],
    "https://example.com/products/widget": ["https://example.com/products"],
    "https://example.com/products/gadget": ["https://example.com/products"],
    "https://example.com/blog/post-1": ["https://example.com/blog",
                                        "https://example.com/blog/post-2"],
    "https://example.com/blog/post-2": ["https://example.com/blog",
                                        "https://example.com/blog/post-1"],
}

def simulated_fetch(url: str) -> Tuple[str, List[str]]:
    """Simulate fetching a page; returns (content, links)."""
    time.sleep(random.uniform(0.05, 0.15))
    return f"<html><title>{url}</title></html>", SIMULATED_WEB.get(url, [])

# =====================================================================
# EXERCISE 1: ThreadedCrawler class
# Build a crawler using ThreadPoolExecutor. Store fetched content in
# self.results (dict url->content). Use simulated_fetch(). Must be
# thread-safe when writing results.
# =====================================================================
class ThreadedCrawler:
    def __init__(self, start_url: str, max_workers: int = 4):
        self.start_url = start_url
        self.max_workers = max_workers
        self.results: Dict[str, str] = {}
        # TODO: add lock / visited set

    def crawl(self) -> Dict[str, str]:
        # TODO: use ThreadPoolExecutor + queue for BFS traversal
        pass

# =====================================================================
# EXERCISE 2: Thread-safe URL deduplication
# add_if_new(url) -> True if newly added, False if already present.
# __len__ returns current size.  Must be safe from multiple threads.
# =====================================================================
class SafeURLSet:
    def __init__(self):
        pass  # TODO: set + lock

    def add_if_new(self, url: str) -> bool:
        pass  # TODO

    def __len__(self) -> int:
        pass  # TODO

# =====================================================================
# EXERCISE 3: Depth-limited crawler
# Start URL is depth 0. Links on that page are depth 1, etc.
# Uses SafeURLSet for dedup. crawl() returns dict url->(content, depth).
# =====================================================================
class DepthLimitedCrawler:
    def __init__(self, start_url: str, max_depth: int = 2,
                 max_workers: int = 4):
        self.start_url = start_url
        self.max_depth = max_depth
        self.max_workers = max_workers
        # TODO: results dict, SafeURLSet, lock

    def crawl(self) -> Dict[str, Tuple[str, int]]:
        pass  # TODO: BFS with depth tracking

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
class ThreadedCrawlerSolution:
    def __init__(self, start_url: str, max_workers: int = 4):
        self.start_url, self.max_workers = start_url, max_workers
        self.results: Dict[str, str] = {}
        self.visited: Set[str] = set()
        self.lock = threading.Lock()

    def crawl(self) -> Dict[str, str]:
        q = queue.Queue()
        q.put(self.start_url)
        self.visited.add(self.start_url)
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            while not q.empty():
                futures = {}
                for _ in range(min(q.qsize(), self.max_workers)):
                    if q.empty():
                        break
                    url = q.get()
                    futures[pool.submit(simulated_fetch, url)] = url
                for f in as_completed(futures):
                    url = futures[f]
                    content, links = f.result()
                    with self.lock:
                        self.results[url] = content
                        for link in links:
                            if link not in self.visited:
                                self.visited.add(link)
                                q.put(link)
        return self.results

class SafeURLSetSolution:
    def __init__(self):
        self._set: Set[str] = set()
        self._lock = threading.Lock()

    def add_if_new(self, url: str) -> bool:
        with self._lock:
            if url in self._set:
                return False
            self._set.add(url)
            return True

    def __len__(self) -> int:
        with self._lock:
            return len(self._set)

class DepthLimitedCrawlerSolution:
    def __init__(self, start_url: str, max_depth: int = 2,
                 max_workers: int = 4):
        self.start_url, self.max_depth = start_url, max_depth
        self.max_workers = max_workers
        self.results: Dict[str, Tuple[str, int]] = {}
        self.seen = SafeURLSetSolution()
        self.lock = threading.Lock()

    def crawl(self) -> Dict[str, Tuple[str, int]]:
        wq: queue.Queue[Tuple[str, int]] = queue.Queue()
        wq.put((self.start_url, 0))
        self.seen.add_if_new(self.start_url)
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            while not wq.empty():
                futures: Dict = {}
                for _ in range(min(wq.qsize(), self.max_workers)):
                    if wq.empty():
                        break
                    url, depth = wq.get()
                    futures[pool.submit(simulated_fetch, url)] = (url, depth)
                for f in as_completed(futures):
                    url, depth = futures[f]
                    content, links = f.result()
                    with self.lock:
                        self.results[url] = (content, depth)
                    if depth < self.max_depth:
                        for link in links:
                            if self.seen.add_if_new(link):
                                wq.put((link, depth + 1))
        return self.results

# -- Verification --------------------------------------------------------
def main():
    print("=" * 55)
    print("Exercise 1: ThreadedCrawler")
    print("=" * 55)
    r = ThreadedCrawlerSolution("https://example.com").crawl()
    print(f"Crawled {len(r)} pages:")
    for u in sorted(r):
        print(f"  {u}")
    assert len(r) == len(SIMULATED_WEB)
    print("PASSED\n")

    print("=" * 55)
    print("Exercise 2: SafeURLSet")
    print("=" * 55)
    s = SafeURLSetSolution()
    assert s.add_if_new("https://a.com") is True
    assert s.add_if_new("https://a.com") is False
    assert len(s) == 1
    # Race test: 10 threads try to add the same URL simultaneously
    wins = {"n": 0}
    barrier, lk = threading.Barrier(10), threading.Lock()
    def race():
        barrier.wait()
        if s.add_if_new("https://race.com"):
            with lk:
                wins["n"] += 1
    ts = [threading.Thread(target=race) for _ in range(10)]
    for t in ts: t.start()
    for t in ts: t.join()
    assert wins["n"] == 1, f"Expected 1 winner, got {wins['n']}"
    print("Thread-safety verified: exactly 1 of 10 threads won the add")
    print("PASSED\n")

    print("=" * 55)
    print("Exercise 3: DepthLimitedCrawler")
    print("=" * 55)
    for md in (0, 1, 2):
        dr = DepthLimitedCrawlerSolution("https://example.com",
                                         max_depth=md).crawl()
        deepest = max((d for _, d in dr.values()), default=-1)
        print(f"  max_depth={md}: {len(dr)} pages, deepest={deepest}")
        assert deepest <= md
    print("PASSED\n")
    print("All exercises verified successfully.")

if __name__ == "__main__":
    main()
