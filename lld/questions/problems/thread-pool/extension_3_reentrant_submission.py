"""Extension 3 (Staff) — Re-entrant submission: refuse it, and say what to do instead.

The README names the hole in the Staff differentiators: "a task blocking on a future from the same
pool is thread-pool deadlock, and ... `pool_size` such tasks wedge the pool with no counter that
makes it obvious." Follow-up 4 states the rule — never block on a future from inside a pool task —
and the pool does nothing whatsoever to enforce it. Section 1 of `main` reproduces the wedge on the
unmodified `ThreadPoolExecutor`: two workers, two tasks, each waiting on work that can never be
scheduled because the only threads that could run it are the two doing the waiting.

**The tension.** There are exactly two ways out and they trade against different promises.

*Run it inline* (what `CallerRunsPolicy` does for overflow) fixes the deadlock and breaks the
headline guarantee: "at no instant do more than `pool_size` submitted callables run concurrently."
An inline nested task runs *on top of* its parent on the same worker, so a fan-out of depth d puts
`pool_size + d` callables in flight, each holding its parent's stack frame, and a self-recursive
task turns a bounded queue into an unbounded stack — `RecursionError` instead of backpressure. It
also silently reorders: the nested task jumps every task already queued. Worst, it is invisible.
The caller who wrote the deadlock gets working code and learns nothing, until the day the nested
stage is slow and the pool's concurrency bound — the entire reason a pool exists — is off by the
fan-out factor under load.

*Refuse it* keeps every existing guarantee exactly as written and turns a hang into an exception,
raised on the offending thread, at the submit that would have deadlocked, with a stack trace
pointing at the bug. That is the choice here. A pool's value proposition is a bound it actually
holds; trading the bound to rescue a caller who violated a documented rule is the wrong trade, and
"it deadlocks in production under load" is a far worse diagnostic than "it raised in the first test
run". The cost is real and is paid by the caller: fork/join inside a task no longer compiles, and
must be restructured into a pipeline across two pools, or into fire-and-forget.

So the refusal ships with the two restructurings that make it survivable:
  * `submit_detached(...)` — same pool, returns **no future**. Fire-and-forget from inside a worker
    never deadlocks, because with no handle there is nothing to block on. Refusing it too would be
    a false positive on a legitimate pattern.
  * A **second pool** for the nested stage. Detection is therefore not "same pool" but "a cycle in
    the pool dependency graph": the submitting thread's pool context is captured at submit time and
    re-established on the worker that runs the task, so `front -> nested -> front` is caught on a
    thread that never belonged to `front`. Same-pool re-entry is just the length-1 cycle.

Client contract delta:
  * `submit` gains one failure mode: `ReentrantSubmissionError`, raised when the calling thread is
    already executing a task of this pool (directly or through another pool). Like
    `ExecutorShutdownError` it is raised *instead of* returning a future — nothing is queued, no
    future exists, no counter but the new one moves.
  * It is deliberately **not** a subclass of `RejectedExecutionError`. Overload handlers retry, and
    retrying a re-entrant submission is an infinite loop against a bug that will never clear. It is
    a programming error, and it sits on its own branch of the hierarchy so nobody catches it by
    accident.
  * The check runs **before** the enqueue attempt, so a re-entrant submission never reaches the
    `RejectionPolicy`. That ordering matters: under `CallerRunsPolicy` the policy would otherwise
    have run the nested task inline on the worker — the exact guarantee break refused above,
    arrived at through the back door of a full queue.
  * New: `submit_detached(fn, *args, **kwargs) -> None` and the `reentrant_refused` counter.
  * **Unchanged**: at most `pool_size` callables run at any instant — the whole point. Futures still
    settle exactly once; shutdown, cancellation and the four rejection policies are untouched.

    python3 problems/thread-pool/extension_3_reentrant_submission.py
"""
from __future__ import annotations

import threading
from typing import Any, Callable

from solution import (
    ExecutorError,
    Future,
    FutureState,
    FutureTimeoutError,
    RejectedExecutionError,
    RejectionPolicy,
    ThreadPoolExecutor,
    Worker,
    until,
    wait_all,
)

_context = threading.local()


def _pools_here() -> tuple[Any, ...]:
    """Which pools are on this thread's call stack, outermost first."""
    return getattr(_context, "pools", ())


class ReentrantSubmissionError(ExecutorError):
    """A pool task tried to submit into a pool it is already running under.

    Not a `RejectedExecutionError`: that means "over capacity, try later", and this never clears.
    """


class _Contextual:
    """Wraps a callable so the submitter's pool context follows the work to its worker.

    Without this, detection could only see the current thread, which catches `pool -> pool` and
    misses `front -> nested -> front` — the same deadlock one hop further out.
    """

    __slots__ = ("fn", "context")

    def __init__(self, fn: Callable[..., Any], context: tuple[Any, ...]) -> None:
        self.fn = fn
        self.context = context

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        if not isinstance(threading.current_thread(), Worker):
            # A `CallerRunsPolicy` execution on the submitter's own thread: that thread holds no
            # worker, so blocking on a nested future there is safe. Do not claim it as pool context.
            return self.fn(*args, **kwargs)
        previous = _pools_here()
        _context.pools = self.context
        try:
            return self.fn(*args, **kwargs)
        finally:
            _context.pools = previous

    def __getattr__(self, item: str) -> Any:
        # Keeps extensions 1 and 2 composable: they read `shed_class` / `priority` off `task.fn`.
        return getattr(self.fn, item)


class ReentrancyGuardedPool(ThreadPoolExecutor):
    """`ThreadPoolExecutor` that refuses submissions which would close a wait-for cycle.

    Subclassed rather than wrapped for one reason: the guard must sit inside `submit` itself.
    A wrapper's `submit` can be bypassed by anything holding the inner executor — including
    `DiscardOldestPolicy`, which calls back into `executor.try_enqueue`.
    """

    def __init__(
        self,
        pool_size: int = 4,
        queue_capacity: int = 16,
        rejection_policy: RejectionPolicy | None = None,
        name: str = "guarded",
        **kwargs: Any,
    ) -> None:
        self.label = name
        self.reentrant_refused = 0  # the counter the README says does not exist
        super().__init__(pool_size, queue_capacity, rejection_policy, name=name, **kwargs)

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Future[Any]:
        context = _pools_here()
        if self in context:
            self.reentrant_refused += 1
            chain = " -> ".join(getattr(p, "label", "?") for p in context)
            raise ReentrantSubmissionError(
                f"re-entrant submit into pool {self.label!r} from {chain}: waiting on the result "
                f"would deadlock. Use submit_detached(), or a separate pool for this stage.")
        return super().submit(_Contextual(fn, context + (self,)), *args, **kwargs)

    def submit_detached(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        """Fire-and-forget into this pool. Legal from inside a worker; hands back no future.

        Overload still behaves normally — the rejection policy runs, and `AbortPolicy` still
        raises. What you cannot do is wait, which is precisely what made the cycle.
        """
        ThreadPoolExecutor.submit(self, _Contextual(fn, _pools_here() + (self,)), *args, **kwargs)


def main() -> None:
    # --- 1. the deadlock, on the unmodified pool ---------------------------
    print("== The wedge this exists to prevent ==")
    plain = ThreadPoolExecutor(pool_size=2, queue_capacity=8, name="plain")
    release = threading.Event()          # keeps the nested tasks unfinishable while we assert
    nested_futures: list[Future[int]] = []

    def leaf(n: int) -> int:
        release.wait(1.0)
        return n * 2

    def fork_and_join(n: int) -> int:
        # The textbook fan-out. On a pool of 2, two of these own every worker.
        nested = plain.submit(leaf, n)
        nested_futures.append(nested)
        return nested.result(timeout=0.25)  # an unbounded wait here never returns

    pinned = [plain.submit(fork_and_join, n) for n in (1, 2)]
    assert until(lambda: len(nested_futures) == 2, timeout=1.0), "both parents should be running"
    assert plain.active_workers == 2, "both workers are alive — and both are blocked"
    assert plain.queue_size == 2, plain.queue_size
    assert all(f.state is FutureState.PENDING for f in nested_futures), \
        "two runnable tasks queued, zero threads left to run them: that is the wedge"
    wait_all(pinned, timeout=2.0)
    for future in pinned:
        assert isinstance(future.exception(timeout=1.0), FutureTimeoutError), future.state
    assert plain.stats.failed == 2, plain.stats
    print("  2 workers, 2 fork/join tasks: 2 runnable tasks queued with 0 threads to run them; "
          "both parents failed with FutureTimeoutError")
    print("  the 0.25s timeout is the only reason this demo ended — result() would wait for ever")
    release.set()
    plain.shutdown_now(timeout=2.0)

    # --- 2. the same code, refused at the point of the bug -----------------
    print("== Guarded: the hang becomes an exception on the offending thread ==")
    guarded = ReentrancyGuardedPool(pool_size=2, queue_capacity=8, name="guarded")

    def fork_and_join_guarded(n: int) -> int:
        return guarded.submit(lambda: n * 2).result(timeout=0.25)

    caught = guarded.submit(fork_and_join_guarded, 21)
    error = caught.exception(timeout=1.0)
    assert isinstance(error, ReentrantSubmissionError), type(error)
    assert caught.state is FutureState.FAILED
    assert guarded.reentrant_refused == 1, guarded.reentrant_refused
    assert guarded.queue_size == 0, "the refused task was never queued"
    print(f"  {error}")

    # Refusal is not a rejection: an overload handler that retries must not catch this.
    assert not isinstance(error, RejectedExecutionError)

    # The pool is untouched: same workers, same bound, still serving.
    assert guarded.active_workers == 2
    assert guarded.submit(lambda: 4 * 2).result(timeout=1.0) == 8
    print(f"  pool still healthy: workers={guarded.active_workers}, "
          f"refused={guarded.reentrant_refused}, submitted={guarded.stats.submitted}")

    # --- 3. restructuring #1: fire-and-forget is still legal ---------------
    done = threading.Event()
    side: list[int] = []

    def emit(n: int) -> str:
        guarded.submit_detached(lambda: (side.append(n * 10), done.set()))
        return "handed off"

    assert guarded.submit(emit, 7).result(timeout=1.0) == "handed off"
    assert done.wait(1.0), "the detached task must still run"
    assert side == [70], side
    assert guarded.reentrant_refused == 1, "fire-and-forget is not a false positive"
    print(f"  submit_detached from inside a worker ran fine: side={side} (no future to block on)")
    guarded.shutdown(wait=True, timeout=2.0)

    # --- 4. restructuring #2: a second pool for the nested stage -----------
    print("== Restructured as a pipeline across two pools, the fan-out works ==")
    front = ReentrancyGuardedPool(pool_size=1, queue_capacity=8, name="front")
    nested = ReentrancyGuardedPool(pool_size=2, queue_capacity=8, name="nested")

    def parse(doc: str) -> str:
        # Blocking on a *different* pool's future is safe: no cycle, so the work can be scheduled.
        return nested.submit(str.upper, doc).result(timeout=1.0)

    parsed = front.map(parse, ["ab", "cd", "ef"])
    wait_all(parsed, timeout=3.0)
    assert [f.result() for f in parsed] == ["AB", "CD", "EF"], [f.state for f in parsed]
    assert front.reentrant_refused == 0 and nested.reentrant_refused == 0
    print(f"  front(1) -> nested(2): {[f.result() for f in parsed]}")

    # --- 5. the length-2 cycle, caught on a thread that never joined it ----
    print("== A cycle through a second pool is the same deadlock, one hop out ==")

    def bounce_back(word: str) -> int:
        return front.submit(len, word).result(timeout=0.25)  # front is on this thread's context

    def stage(word: str) -> int:
        return nested.submit(bounce_back, word).result(timeout=1.0)

    cyclic = front.submit(stage, "abcd")
    cycle_error = cyclic.exception(timeout=2.0)
    assert isinstance(cycle_error, ReentrantSubmissionError), type(cycle_error)
    assert front.reentrant_refused == 1, front.reentrant_refused
    assert "front -> nested" in str(cycle_error), str(cycle_error)
    print(f"  {cycle_error}")

    # Proof the propagated context is doing the work: the refusal happened on a *nested* worker,
    # which has no thread of its own in `front`. A per-thread check alone would have missed it.
    assert nested.reentrant_refused == 0, "the refusal belongs to front, not nested"

    # And the guarded pools survive their own cycle detection.
    assert front.submit(len, "xyz").result(timeout=1.0) == 3
    assert nested.submit(str.lower, "QQ").result(timeout=1.0) == "qq"
    front.shutdown(wait=True, timeout=2.0)
    nested.shutdown(wait=True, timeout=2.0)
    assert front.stats.failed == 1 and nested.stats.failed == 1, (front.stats, nested.stats)
    print(f"  refusals: front={front.reentrant_refused} nested={nested.reentrant_refused}; "
          f"both pools drained cleanly")

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
