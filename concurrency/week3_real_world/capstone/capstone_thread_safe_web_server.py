"""
Week 3 Capstone: Mini Multithreaded Web Server
===============================================

A fully functional HTTP server built from raw sockets, integrating every
concurrency pattern from Week 3:

  - Custom Thread Pool          (Day 15) -- fixed worker threads handle requests
  - Blocking Queue              (Day 16) -- connection queue with back-pressure
  - Token Bucket Rate Limiter   (Day 17) -- per-IP request throttling
  - Thread-Safe Singleton       (Day 18) -- server configuration object
  - Thread-Safe LRU Cache       (Day 19) -- caches HTTP responses
  - Thread-Safe Logger          (Day 21) -- structured, buffered logging

Run:
    python capstone_thread_safe_web_server.py

Then open a browser to http://localhost:8080 or use curl:
    curl http://localhost:8080/
    curl http://localhost:8080/stats
    curl http://localhost:8080/slow
    curl http://localhost:8080/hello?name=World

The server runs for a configurable duration, then prints aggregate statistics.
"""

import socket
import threading
import time
import collections
import queue
import sys
from datetime import datetime
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# Configuration -- Thread-Safe Singleton (Day 18)
# ---------------------------------------------------------------------------

class SingletonMeta(type):
    """Metaclass that enforces exactly one instance via double-checked locking."""
    _instances: dict = {}
    _lock = threading.Lock()

    def __call__(cls, *args, **kwargs):
        if cls not in cls._instances:
            with cls._lock:
                if cls not in cls._instances:
                    instance = super().__call__(*args, **kwargs)
                    cls._instances[cls] = instance
        return cls._instances[cls]


class ServerConfig(metaclass=SingletonMeta):
    """
    Global server configuration.  Created once, read from every worker
    thread without locking (immutable after __init__).
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8080,
        pool_size: int = 4,
        queue_capacity: int = 32,
        rate_limit_capacity: int = 5,
        rate_limit_refill: float = 2.0,
        cache_capacity: int = 64,
        run_duration: float = 30.0,
    ):
        self.host = host
        self.port = port
        self.pool_size = pool_size
        self.queue_capacity = queue_capacity
        self.rate_limit_capacity = rate_limit_capacity
        self.rate_limit_refill = rate_limit_refill
        self.cache_capacity = cache_capacity
        self.run_duration = run_duration


# ---------------------------------------------------------------------------
# Thread-Safe Logger (Day 21) -- buffered, structured
# ---------------------------------------------------------------------------

class ThreadSafeLogger:
    """
    Collects log messages into a buffer protected by a Lock.  A daemon
    thread flushes the buffer to stdout every flush_interval seconds.
    """

    def __init__(self, flush_interval: float = 0.5):
        self._lock = threading.Lock()
        self._buffer: list[str] = []
        self._flush_interval = flush_interval
        self._stop = threading.Event()
        self._flusher = threading.Thread(
            target=self._flush_loop, daemon=True, name="LogFlusher"
        )
        self._flusher.start()

    def log(self, level: str, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        thread = threading.current_thread().name
        line = f"  [{ts}] [{thread:>14s}] {level:>5s}  {message}"
        with self._lock:
            self._buffer.append(line)

    def info(self, message: str) -> None:
        self.log("INFO", message)

    def warn(self, message: str) -> None:
        self.log("WARN", message)

    def error(self, message: str) -> None:
        self.log("ERROR", message)

    def flush(self) -> None:
        with self._lock:
            lines = self._buffer[:]
            self._buffer.clear()
        for line in lines:
            print(line, flush=True)

    def _flush_loop(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(timeout=self._flush_interval)
            self.flush()

    def shutdown(self) -> None:
        self._stop.set()
        self._flusher.join(timeout=2.0)
        self.flush()


# ---------------------------------------------------------------------------
# Thread-Safe LRU Cache (Day 19)
# ---------------------------------------------------------------------------

class ThreadSafeLRUCache:
    """
    Fixed-size key-value cache with LRU eviction.  All public methods
    are guarded by a Lock so concurrent workers never corrupt the
    internal OrderedDict.
    """

    def __init__(self, capacity: int):
        self._capacity = capacity
        self._cache: OrderedDict[str, str] = OrderedDict()
        self._lock = threading.Lock()
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> Optional[str]:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                self._hits += 1
                return self._cache[key]
            self._misses += 1
            return None

    def put(self, key: str, value: str) -> None:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = value
            if len(self._cache) > self._capacity:
                self._cache.popitem(last=False)

    def stats(self) -> tuple[int, int, int]:
        """Return (size, hits, misses)."""
        with self._lock:
            return len(self._cache), self._hits, self._misses


# ---------------------------------------------------------------------------
# Token Bucket Rate Limiter -- per IP (Day 17)
# ---------------------------------------------------------------------------

class PerIPRateLimiter:
    """
    Maintains an independent token bucket for each client IP.  The outer
    dict is protected by a Lock; bucket refill is computed lazily.
    """

    def __init__(self, capacity: int, refill_rate: float):
        self._capacity = capacity
        self._refill_rate = refill_rate
        self._lock = threading.Lock()
        # ip -> (tokens, last_refill_time)
        self._buckets: dict[str, list] = {}
        self._rejected = 0

    def allow(self, ip: str) -> bool:
        now = time.monotonic()
        with self._lock:
            if ip not in self._buckets:
                self._buckets[ip] = [self._capacity, now]

            bucket = self._buckets[ip]
            elapsed = now - bucket[1]
            bucket[0] = min(self._capacity, bucket[0] + elapsed * self._refill_rate)
            bucket[1] = now

            if bucket[0] >= 1.0:
                bucket[0] -= 1.0
                return True
            self._rejected += 1
            return False

    @property
    def total_rejected(self) -> int:
        with self._lock:
            return self._rejected


# ---------------------------------------------------------------------------
# Blocking Queue (Day 16) -- bounded connection queue
# ---------------------------------------------------------------------------

class ConnectionQueue:
    """
    Thin wrapper around queue.Queue that adds statistics tracking.
    Workers call get() which blocks until a connection is available.
    The listener calls put() which blocks if the queue is full (back-pressure).
    """

    def __init__(self, capacity: int):
        self._queue: queue.Queue[tuple[socket.socket, tuple[str, int]]] = (
            queue.Queue(maxsize=capacity)
        )
        self._total_enqueued = 0
        self._total_dropped = 0
        self._lock = threading.Lock()

    def put(self, conn: socket.socket, addr: tuple[str, int]) -> bool:
        try:
            self._queue.put((conn, addr), block=False)
            with self._lock:
                self._total_enqueued += 1
            return True
        except queue.Full:
            conn.close()
            with self._lock:
                self._total_dropped += 1
            return False

    def get(self, timeout: float = 1.0):
        return self._queue.get(timeout=timeout)

    def stats(self) -> tuple[int, int]:
        with self._lock:
            return self._total_enqueued, self._total_dropped


# ---------------------------------------------------------------------------
# HTTP Request Parsing and Response Building
# ---------------------------------------------------------------------------

@dataclass
class HTTPRequest:
    method: str = "GET"
    path: str = "/"
    query: dict = field(default_factory=dict)
    headers: dict = field(default_factory=dict)
    client_ip: str = ""


def parse_request(raw: str, client_ip: str) -> Optional[HTTPRequest]:
    """Parse a raw HTTP request string into an HTTPRequest object."""
    try:
        lines = raw.split("\r\n")
        if not lines:
            return None
        parts = lines[0].split(" ")
        if len(parts) < 2:
            return None

        method = parts[0]
        full_path = parts[1]

        path = full_path.split("?")[0]
        query: dict[str, str] = {}
        if "?" in full_path:
            qs = full_path.split("?", 1)[1]
            for pair in qs.split("&"):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    query[k] = v

        headers: dict[str, str] = {}
        for line in lines[1:]:
            if ": " in line:
                k, v = line.split(": ", 1)
                headers[k.lower()] = v

        return HTTPRequest(
            method=method, path=path, query=query,
            headers=headers, client_ip=client_ip,
        )
    except Exception:
        return None


def build_response(status: int, body: str, content_type: str = "text/html") -> bytes:
    """Build a complete HTTP/1.1 response."""
    reason = {200: "OK", 404: "Not Found", 429: "Too Many Requests", 500: "Error"}
    status_line = f"HTTP/1.1 {status} {reason.get(status, 'Unknown')}"
    headers = (
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body.encode())}\r\n"
        f"Connection: close\r\n"
        f"Server: Week3Capstone/1.0\r\n"
    )
    return f"{status_line}\r\n{headers}\r\n{body}".encode()


# ---------------------------------------------------------------------------
# Server Statistics (thread-safe)
# ---------------------------------------------------------------------------

class ServerStats:
    """Collects request metrics from all worker threads."""

    def __init__(self):
        self._lock = threading.Lock()
        self._total_requests = 0
        self._status_counts: dict[int, int] = {}
        self._path_counts: dict[str, int] = {}
        self._total_time = 0.0

    def record(self, path: str, status: int, duration: float) -> None:
        with self._lock:
            self._total_requests += 1
            self._status_counts[status] = self._status_counts.get(status, 0) + 1
            self._path_counts[path] = self._path_counts.get(path, 0) + 1
            self._total_time += duration

    def snapshot(self) -> dict:
        with self._lock:
            avg = (
                self._total_time / self._total_requests
                if self._total_requests > 0
                else 0.0
            )
            return {
                "total": self._total_requests,
                "statuses": dict(self._status_counts),
                "paths": dict(self._path_counts),
                "avg_ms": avg * 1000,
            }


# ---------------------------------------------------------------------------
# Request Router -- generates response body for each path
# ---------------------------------------------------------------------------

class RequestRouter:
    """Maps URL paths to handler functions."""

    def __init__(self, stats: ServerStats, cache: ThreadSafeLRUCache,
                 rate_limiter: PerIPRateLimiter, conn_queue: ConnectionQueue):
        self._stats = stats
        self._cache = cache
        self._rate_limiter = rate_limiter
        self._conn_queue = conn_queue

    def handle(self, req: HTTPRequest) -> tuple[int, str]:
        """Return (status_code, body_html) for the given request."""
        if req.path == "/":
            return 200, self._index_page()
        elif req.path == "/hello":
            name = req.query.get("name", "Stranger")
            return 200, f"<h1>Hello, {name}!</h1><p>Served by {threading.current_thread().name}</p>"
        elif req.path == "/slow":
            time.sleep(0.5)
            return 200, "<h1>Slow response</h1><p>Took ~500ms of simulated work.</p>"
        elif req.path == "/stats":
            return 200, self._stats_page()
        elif req.path == "/health":
            return 200, '{"status":"ok"}'
        else:
            return 404, "<h1>404 Not Found</h1>"

    def _index_page(self) -> str:
        return (
            "<h1>Week 3 Capstone -- Multithreaded Web Server</h1>"
            "<ul>"
            "<li><a href='/hello?name=World'>/hello?name=World</a></li>"
            "<li><a href='/slow'>/slow</a> -- 500ms simulated latency</li>"
            "<li><a href='/stats'>/stats</a> -- live server statistics</li>"
            "<li><a href='/health'>/health</a> -- health check</li>"
            "<li><a href='/missing'>/missing</a> -- triggers 404</li>"
            "</ul>"
            "<p>Concurrency patterns: Thread Pool, Blocking Queue, "
            "Rate Limiter, LRU Cache, Singleton Config, Thread-Safe Logger</p>"
        )

    def _stats_page(self) -> str:
        snap = self._stats.snapshot()
        c_size, c_hits, c_misses = self._cache.stats()
        enq, drop = self._conn_queue.stats()
        cfg = ServerConfig()
        lines = [
            "<h1>Server Statistics</h1>",
            "<pre>",
            f"  Pool size        : {cfg.pool_size} workers",
            f"  Total requests   : {snap['total']}",
            f"  Avg response     : {snap['avg_ms']:.2f} ms",
            f"  Status codes     : {snap['statuses']}",
            f"  Path hits        : {snap['paths']}",
            f"  Cache size/cap   : {c_size}/{cfg.cache_capacity}",
            f"  Cache hits       : {c_hits}",
            f"  Cache misses     : {c_misses}",
            f"  Queue enqueued   : {enq}",
            f"  Queue dropped    : {drop}",
            f"  Rate-limited     : {self._rate_limiter.total_rejected}",
            "</pre>",
        ]
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Custom Thread Pool (Day 15) -- workers pull connections from the queue
# ---------------------------------------------------------------------------

class WorkerThread(threading.Thread):
    """
    A long-lived worker that loops pulling connections from the blocking
    queue, parsing the HTTP request, checking the rate limiter and cache,
    then sending a response.
    """

    def __init__(self, worker_id: int, conn_queue: ConnectionQueue,
                 router: RequestRouter, rate_limiter: PerIPRateLimiter,
                 cache: ThreadSafeLRUCache, stats: ServerStats,
                 logger: ThreadSafeLogger, stop_event: threading.Event):
        super().__init__(name=f"Worker-{worker_id}", daemon=True)
        self._conn_queue = conn_queue
        self._router = router
        self._rate_limiter = rate_limiter
        self._cache = cache
        self._stats = stats
        self._logger = logger
        self._stop = stop_event

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                conn, addr = self._conn_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            self._handle_connection(conn, addr)

    def _handle_connection(self, conn: socket.socket, addr: tuple[str, int]) -> None:
        client_ip = addr[0]
        start = time.perf_counter()
        try:
            conn.settimeout(2.0)
            raw = conn.recv(4096).decode("utf-8", errors="replace")
            if not raw:
                return

            req = parse_request(raw, client_ip)
            if req is None:
                resp = build_response(400, "<h1>400 Bad Request</h1>")
                conn.sendall(resp)
                self._stats.record("/bad", 400, time.perf_counter() - start)
                return

            # Rate limiting check
            if not self._rate_limiter.allow(client_ip):
                resp = build_response(429, "<h1>429 Too Many Requests</h1>")
                conn.sendall(resp)
                elapsed = time.perf_counter() - start
                self._stats.record(req.path, 429, elapsed)
                self._logger.warn(f"Rate limited {client_ip} on {req.path}")
                return

            # Try the cache first
            cache_key = f"{req.method}:{req.path}:{sorted(req.query.items())}"
            cached_body = self._cache.get(cache_key)

            if cached_body is not None:
                resp = build_response(200, cached_body)
                conn.sendall(resp)
                elapsed = time.perf_counter() - start
                self._stats.record(req.path, 200, elapsed)
                self._logger.info(
                    f"{client_ip} {req.method} {req.path} -> 200 (cached) "
                    f"{elapsed*1000:.1f}ms"
                )
                return

            # Route the request
            status, body = self._router.handle(req)

            # Cache successful GET responses (skip /stats -- it changes)
            if status == 200 and req.method == "GET" and req.path != "/stats":
                self._cache.put(cache_key, body)

            resp = build_response(status, body)
            conn.sendall(resp)
            elapsed = time.perf_counter() - start
            self._stats.record(req.path, status, elapsed)
            self._logger.info(
                f"{client_ip} {req.method} {req.path} -> {status} "
                f"{elapsed*1000:.1f}ms"
            )

        except (ConnectionResetError, BrokenPipeError, OSError) as exc:
            self._logger.error(f"Connection error from {client_ip}: {exc}")
        finally:
            try:
                conn.close()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Server -- listener thread + thread pool orchestration
# ---------------------------------------------------------------------------

class MultiThreadedServer:
    """
    Binds a TCP socket and accepts connections in the main loop, pushing
    them into a ConnectionQueue.  A pool of WorkerThreads drains the
    queue and serves requests.
    """

    def __init__(self):
        self._cfg = ServerConfig()
        self._stop = threading.Event()
        self._logger = ThreadSafeLogger(flush_interval=0.4)
        self._stats = ServerStats()
        self._cache = ThreadSafeLRUCache(self._cfg.cache_capacity)
        self._rate_limiter = PerIPRateLimiter(
            self._cfg.rate_limit_capacity, self._cfg.rate_limit_refill
        )
        self._conn_queue = ConnectionQueue(self._cfg.queue_capacity)
        self._router = RequestRouter(
            self._stats, self._cache, self._rate_limiter, self._conn_queue
        )
        self._workers: list[WorkerThread] = []
        self._server_socket: Optional[socket.socket] = None

    def _create_workers(self) -> None:
        for i in range(self._cfg.pool_size):
            w = WorkerThread(
                worker_id=i,
                conn_queue=self._conn_queue,
                router=self._router,
                rate_limiter=self._rate_limiter,
                cache=self._cache,
                stats=self._stats,
                logger=self._logger,
                stop_event=self._stop,
            )
            self._workers.append(w)

    def _accept_loop(self) -> None:
        """Accept incoming connections and push them into the blocking queue."""
        self._server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_socket.settimeout(0.5)
        self._server_socket.bind((self._cfg.host, self._cfg.port))
        self._server_socket.listen(self._cfg.queue_capacity)

        self._logger.info(
            f"Listening on {self._cfg.host}:{self._cfg.port} "
            f"(pool={self._cfg.pool_size}, queue={self._cfg.queue_capacity})"
        )

        while not self._stop.is_set():
            try:
                conn, addr = self._server_socket.accept()
                accepted = self._conn_queue.put(conn, addr)
                if not accepted:
                    self._logger.warn(f"Queue full -- dropped connection from {addr}")
            except socket.timeout:
                continue
            except OSError:
                break

    def run(self) -> None:
        cfg = self._cfg
        print("=" * 62)
        print("  MINI MULTITHREADED WEB SERVER  (Week 3 Capstone)")
        print("=" * 62)
        print(f"  Host           : {cfg.host}:{cfg.port}")
        print(f"  Thread pool    : {cfg.pool_size} workers")
        print(f"  Queue capacity : {cfg.queue_capacity}")
        print(f"  Rate limit     : {cfg.rate_limit_capacity} req burst, "
              f"{cfg.rate_limit_refill}/s refill per IP")
        print(f"  LRU cache      : {cfg.cache_capacity} entries")
        print(f"  Run duration   : {cfg.run_duration}s")
        print("=" * 62)
        print(f"  Open http://{cfg.host}:{cfg.port}/ in a browser")
        print("=" * 62)
        print()

        # Start worker pool
        self._create_workers()
        for w in self._workers:
            w.start()

        # Start accept loop in a separate thread
        acceptor = threading.Thread(
            target=self._accept_loop, name="Acceptor", daemon=True
        )
        acceptor.start()

        # Run for the configured duration (or until Ctrl+C)
        try:
            self._stop.wait(timeout=cfg.run_duration)
        except KeyboardInterrupt:
            print("\n  Interrupted by user.")

        self._shutdown()

    def _shutdown(self) -> None:
        print("\n  Shutting down...")
        self._stop.set()

        if self._server_socket:
            try:
                self._server_socket.close()
            except OSError:
                pass

        for w in self._workers:
            w.join(timeout=2.0)

        self._logger.shutdown()
        self._print_report()

    def _print_report(self) -> None:
        snap = self._stats.snapshot()
        c_size, c_hits, c_misses = self._cache.stats()
        enq, drop = self._conn_queue.stats()

        print()
        print("=" * 62)
        print("  FINAL SERVER REPORT")
        print("=" * 62)
        print(f"  Total requests served  : {snap['total']}")
        print(f"  Avg response time      : {snap['avg_ms']:.2f} ms")
        print(f"  Status code breakdown  : {snap['statuses']}")
        print(f"  Path hit counts        : {snap['paths']}")
        print()
        print(f"  [Thread Pool]")
        print(f"    Workers              : {self._cfg.pool_size}")
        alive = sum(1 for w in self._workers if w.is_alive())
        print(f"    Still alive at exit  : {alive}")
        print()
        print(f"  [Blocking Queue]")
        print(f"    Connections enqueued : {enq}")
        print(f"    Connections dropped  : {drop}")
        print()
        print(f"  [LRU Cache]")
        print(f"    Entries              : {c_size}/{self._cfg.cache_capacity}")
        print(f"    Hits / Misses        : {c_hits} / {c_misses}")
        hit_rate = c_hits / (c_hits + c_misses) * 100 if (c_hits + c_misses) else 0
        print(f"    Hit rate             : {hit_rate:.1f}%")
        print()
        print(f"  [Rate Limiter]")
        print(f"    Rejected requests    : {self._rate_limiter.total_rejected}")
        print()
        print(f"  [Singleton Config]")
        cfg2 = ServerConfig()
        print(f"    Same instance?       : {cfg2 is self._cfg}")
        print("=" * 62)

        # Concepts summary
        print()
        print("--- Week 3 Concepts Demonstrated ---")
        print("  [Thread Pool]       Fixed workers drain a shared connection queue")
        print("  [Blocking Queue]    queue.Queue with back-pressure on full")
        print("  [Rate Limiter]      Per-IP token bucket prevents abuse")
        print("  [LRU Cache]         Lock-protected OrderedDict caches responses")
        print("  [Singleton]         Double-checked locking metaclass for config")
        print("  [Logger]            Buffered, lock-protected structured logging")
        print("=" * 62)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    # Parse a simple --port flag for convenience
    port = 8080
    duration = 30.0
    for i, arg in enumerate(sys.argv[1:], 1):
        if arg == "--port" and i < len(sys.argv) - 1:
            port = int(sys.argv[i + 1])
        if arg == "--duration" and i < len(sys.argv) - 1:
            duration = float(sys.argv[i + 1])

    # Create the singleton config (first call initializes it)
    ServerConfig(port=port, run_duration=duration)

    server = MultiThreadedServer()
    server.run()


if __name__ == "__main__":
    main()
