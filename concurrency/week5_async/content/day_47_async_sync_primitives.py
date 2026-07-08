"""Day 47: Async Synchronization Primitives

Even though asyncio runs in a single thread, you still need synchronization.
Why? Because coroutines can interleave at every `await` point. Between two
awaits, your coroutine has exclusive control, but the moment you await, the
event loop can switch to another coroutine -- and that coroutine might mutate
shared state you were counting on.

This is NOT about OS-level race conditions (those require threads). This is
about logical races: two coroutines reading and writing the same variable
with awaits in between, leading to lost updates or inconsistent state.

Key primitives (all in the asyncio module):

    asyncio.Lock
        Mutual exclusion. Only one coroutine holds it at a time.
        Others await until it is released. Use when you have a
        read-modify-await-write pattern on shared state.

    asyncio.Event
        A simple flag. Coroutines can wait for it to be set.
        Once set, ALL waiters wake up. Useful for one-shot or
        repeatable signaling between coroutines.

    asyncio.Semaphore
        Like a Lock but allows up to N concurrent holders.
        Perfect for limiting concurrency -- e.g., at most 3
        HTTP requests in flight at once.

    asyncio.Condition
        Combines a Lock with the ability to wait-and-notify.
        Coroutines can wait until a specific condition is true,
        and other coroutines can notify them when state changes.

    asyncio.Queue
        Thread-safe-style FIFO for coroutines. Supports bounded
        size with backpressure (put blocks when full, get blocks
        when empty). The backbone of producer-consumer patterns.

Important: these primitives are NOT thread-safe. They are designed
for coordinating coroutines within a single event loop. For threads,
use threading.Lock, threading.Event, etc.

    INTERVIEW: "When do you need locks in async code if it is single-threaded?" -->
    Even though asyncio runs on one thread, coroutines interleave at every
    `await` point.  If you read a variable, `await` something, then write
    back, another coroutine can mutate that variable during the await.
    This is a logical race, not an OS-level race.  You need an
    `asyncio.Lock` whenever you have a read-modify-await-write pattern
    on shared state.  Between two awaits, however, your code runs
    atomically -- no lock needed for purely synchronous sections.

    INTERVIEW: "How does asyncio.Semaphore differ from asyncio.Lock?" -->
    A Lock allows exactly one holder at a time -- mutual exclusion.  A
    Semaphore allows up to N concurrent holders, making it ideal for
    limiting concurrency (e.g., at most 10 HTTP requests in flight).
    Both are async context managers (`async with sem:`), but Semaphore
    tracks a counter rather than a boolean, decrementing on acquire and
    incrementing on release.
"""

import asyncio
import random
import time


# ---------------------------------------------------------------------------
# Shared mutable state used by the lock demo
# ---------------------------------------------------------------------------
shared_balance = 0


async def unsafe_deposit(name: str, amount: int) -> None:
    """Deposit without a lock -- demonstrates the race."""
    global shared_balance
    tmp = shared_balance
    await asyncio.sleep(0.01)          # <-- context switch happens here
    shared_balance = tmp + amount
    print(f"  {name} deposited {amount}, balance now {shared_balance}")


async def safe_deposit(name: str, amount: int, lock: asyncio.Lock) -> None:
    """Deposit with a lock -- no race."""
    global shared_balance
    async with lock:
        tmp = shared_balance
        await asyncio.sleep(0.01)      # switch point, but lock is held
        shared_balance = tmp + amount
        print(f"  {name} deposited {amount}, balance now {shared_balance}")


async def demo_async_lock() -> None:
    """Show how asyncio.Lock prevents races between await points.

    Without the lock, concurrent deposits that read-await-write will
    overwrite each other. With the lock, updates are serialized.
    """
    global shared_balance
    print("=== demo_async_lock ===\n")

    # --- Unsafe version ---
    shared_balance = 0
    print("Without lock (expect lost updates):")
    await asyncio.gather(
        unsafe_deposit("Alice", 100),
        unsafe_deposit("Bob", 100),
        unsafe_deposit("Carol", 100),
    )
    print(f"  Expected 300, got {shared_balance}\n")

    # --- Safe version ---
    shared_balance = 0
    lock = asyncio.Lock()
    print("With lock (correct):")
    await asyncio.gather(
        safe_deposit("Alice", 100, lock),
        safe_deposit("Bob", 100, lock),
        safe_deposit("Carol", 100, lock),
    )
    print(f"  Expected 300, got {shared_balance}\n")


# ---------------------------------------------------------------------------
# Semaphore demo -- limit concurrency
# ---------------------------------------------------------------------------

async def fetch_page(url: str, sem: asyncio.Semaphore) -> str:
    """Simulate fetching a URL with limited concurrency."""
    async with sem:
        print(f"  -> START  {url}  (active slots used)")
        delay = random.uniform(0.1, 0.3)
        await asyncio.sleep(delay)
        print(f"  <- DONE   {url}  ({delay:.2f}s)")
        return f"data from {url}"


async def demo_async_semaphore() -> None:
    """Use asyncio.Semaphore to allow at most N concurrent operations.

    Here we simulate 6 HTTP fetches but limit to 2 at a time.
    Watch the output -- at most 2 START messages appear before
    the corresponding DONE messages.
    """
    print("=== demo_async_semaphore ===\n")
    sem = asyncio.Semaphore(2)
    urls = [f"https://example.com/page/{i}" for i in range(6)]

    start = time.monotonic()
    results = await asyncio.gather(*(fetch_page(url, sem) for url in urls))
    elapsed = time.monotonic() - start

    print(f"\n  Fetched {len(results)} pages in {elapsed:.2f}s "
          f"(limited to 2 concurrent)\n")


# ---------------------------------------------------------------------------
# Event demo -- signal between coroutines
# ---------------------------------------------------------------------------

async def waiter(name: str, event: asyncio.Event) -> None:
    """Wait until the event is set, then proceed."""
    print(f"  {name}: waiting for the signal...")
    await event.wait()
    print(f"  {name}: signal received, proceeding!")


async def setter(event: asyncio.Event, delay: float) -> None:
    """Set the event after a delay, waking all waiters."""
    print(f"  Setter: will fire event in {delay}s...")
    await asyncio.sleep(delay)
    event.set()
    print(f"  Setter: event fired!")


async def demo_async_event() -> None:
    """Show how asyncio.Event lets coroutines wait for a signal.

    Multiple waiters block on event.wait(). When the setter calls
    event.set(), ALL waiters wake up simultaneously.
    """
    print("=== demo_async_event ===\n")
    event = asyncio.Event()

    await asyncio.gather(
        waiter("Worker-A", event),
        waiter("Worker-B", event),
        waiter("Worker-C", event),
        setter(event, delay=0.3),
    )
    print()


# ---------------------------------------------------------------------------
# Queue demo -- producer-consumer
# ---------------------------------------------------------------------------

async def producer(queue: asyncio.Queue, producer_id: int, count: int) -> None:
    """Produce items and put them on the queue."""
    for i in range(count):
        item = f"item-{producer_id}-{i}"
        await queue.put(item)
        print(f"  Producer-{producer_id}: put {item}  (qsize={queue.qsize()})")
        await asyncio.sleep(random.uniform(0.05, 0.15))

    print(f"  Producer-{producer_id}: finished producing")


async def consumer(queue: asyncio.Queue, consumer_id: int,
                   shutdown: asyncio.Event) -> None:
    """Consume items from the queue until shutdown is signalled."""
    while True:
        try:
            item = await asyncio.wait_for(queue.get(), timeout=0.3)
            print(f"  Consumer-{consumer_id}: processing {item}")
            await asyncio.sleep(random.uniform(0.05, 0.1))
            queue.task_done()
        except asyncio.TimeoutError:
            if shutdown.is_set() and queue.empty():
                print(f"  Consumer-{consumer_id}: shutting down")
                return


async def demo_async_queue() -> None:
    """Producer-consumer pattern with asyncio.Queue.

    Two producers generate items into a bounded queue (maxsize=4).
    When the queue is full, producers block on put() -- this is
    backpressure. Two consumers pull items off and process them.
    After producers finish, we signal shutdown so consumers exit.
    """
    print("=== demo_async_queue ===\n")
    queue: asyncio.Queue = asyncio.Queue(maxsize=4)
    shutdown = asyncio.Event()

    producers = [
        asyncio.create_task(producer(queue, pid, count=3))
        for pid in range(2)
    ]
    consumers = [
        asyncio.create_task(consumer(queue, cid, shutdown))
        for cid in range(2)
    ]

    # Wait for all producers to finish
    await asyncio.gather(*producers)
    # Wait for the queue to be fully processed
    await queue.join()
    # Signal consumers to shut down
    shutdown.set()
    await asyncio.gather(*consumers)

    print(f"\n  All items produced and consumed.\n")


# ---------------------------------------------------------------------------
# Bonus: Condition demo -- wait for a specific predicate
# ---------------------------------------------------------------------------

async def demo_async_condition() -> None:
    """Show asyncio.Condition for predicate-based waiting.

    A Condition wraps a Lock and adds wait/notify. The waiter
    re-checks its predicate each time it is notified, guarding
    against spurious wakeups.
    """
    print("=== demo_async_condition (bonus) ===\n")
    condition = asyncio.Condition()
    inventory = {"widgets": 0}

    async def restock():
        for batch in [3, 5, 2]:
            await asyncio.sleep(0.15)
            async with condition:
                inventory["widgets"] += batch
                print(f"  Restocked {batch} widgets "
                      f"(total: {inventory['widgets']})")
                condition.notify_all()

    async def order(name: str, needed: int):
        async with condition:
            await condition.wait_for(
                lambda: inventory["widgets"] >= needed
            )
            inventory["widgets"] -= needed
            print(f"  {name} took {needed} widgets "
                  f"(remaining: {inventory['widgets']})")

    await asyncio.gather(
        restock(),
        order("Order-A", 2),
        order("Order-B", 5),
        order("Order-C", 8),
    )
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def _main() -> None:
    await demo_async_lock()
    await demo_async_semaphore()
    await demo_async_event()
    await demo_async_queue()
    await demo_async_condition()

    print("=" * 50)
    print("Key takeaways:")
    print("  - asyncio is single-threaded, but races happen at await points.")
    print("  - asyncio.Lock serializes access across awaits.")
    print("  - asyncio.Semaphore caps concurrency to N.")
    print("  - asyncio.Event broadcasts a signal to all waiters.")
    print("  - asyncio.Queue provides backpressure-aware producer-consumer.")
    print("  - asyncio.Condition enables predicate-based wait/notify.")
    print("  - None of these are thread-safe -- use threading.* for threads.")


if __name__ == "__main__":
    asyncio.run(_main())

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: asyncio synchronization — Lock, Event, Condition, Semaphore,
#   and Barrier
#   https://docs.python.org/3/library/asyncio-sync.html
# - Python docs: asyncio.Lock — mutual exclusion across await points in one
#   thread
#   https://docs.python.org/3/library/asyncio-sync.html#asyncio.Lock
# - Python docs: asyncio.Semaphore — bound concurrency -- a natural rate
#   limiter
#   https://docs.python.org/3/library/asyncio-sync.html#asyncio.Semaphore
# =============================================================================
