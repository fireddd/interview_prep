"""Day 43: Coroutine Internals -- How async/await Actually Works

Before you use asyncio, you should understand the MACHINERY that makes
it possible. The async/await syntax is not magic -- it is built on top
of generators, a feature that has been in Python since version 2.2.

This lesson peels back the layers:

    generators --> send/throw --> yield from --> __await__ --> event loop

By the end, you will have built a working event loop from scratch in
about 40 lines of code. After that, asyncio will never feel like a
black box again.

=============================================================================
1. GENERATORS AS THE FOUNDATION
=============================================================================

    A generator function uses `yield` to suspend and resume execution.
    When Python hits `yield`, it SAVES the entire call frame (local
    variables, instruction pointer, etc.) and returns control to the
    caller. When the caller calls `next(gen)`, Python RESTORES the
    frame and resumes right after the yield.

    This is the key insight: a generator can PAUSE and RESUME. That is
    exactly what a coroutine needs to do -- pause when waiting for I/O,
    resume when the result is ready.

        def counter():
            x = 0
            while True:
                yield x      # <-- execution suspends here
                x += 1       # <-- resumes here on next()

        gen = counter()
        next(gen)  # 0  (runs until first yield)
        next(gen)  # 1  (resumes after yield, increments, yields again)
        next(gen)  # 2

    The `gen.gi_frame` attribute is the actual frame object. It holds
    `f_locals` (the local variables) and `f_lasti` (the last bytecode
    instruction executed). This proves the frame is preserved between
    calls.

    ┌──────────────────────────────────────────────────────────────┐
    │                  GENERATOR LIFECYCLE                         │
    │                                                              │
    │  gen = counter()       gi_frame exists, f_lasti = -1         │
    │       │                (created but not started)             │
    │       v                                                      │
    │  next(gen) ──> runs until yield ──> returns yielded value    │
    │       │        gi_frame.f_lasti advances                     │
    │       v                                                      │
    │  next(gen) ──> resumes after yield ──> runs to next yield    │
    │       │        gi_frame.f_locals preserved!                  │
    │       v                                                      │
    │  StopIteration         gi_frame becomes None                 │
    │                        (frame released, generator exhausted) │
    └──────────────────────────────────────────────────────────────┘


=============================================================================
2. GENERATORS AS COROUTINES -- send() and throw()
=============================================================================

    Plain `next(gen)` only pulls values OUT of a generator. But what if
    we want to push values IN? That is what `gen.send(value)` does.

        value = yield expression

    When you call `gen.send(42)`, the generator resumes and the yield
    expression evaluates to 42. The generator then runs until the NEXT
    yield, where it produces a new output.

    This two-way communication turns a generator into a coroutine --
    something that can both produce and consume values.

    INTERVIEW: "How does a coroutine work under the hood in Python?" -->
    A coroutine is built on generators. When Python hits `yield` (or
    `await`), it saves the entire call frame -- local variables and
    instruction pointer -- on the heap and returns control to the caller.
    `gen.send(value)` resumes the frame and delivers a value into it.
    `async def` / `await` is syntactic sugar over `yield from` plus the
    `__await__` protocol, giving the event loop a transparent tunnel to
    suspend and resume coroutines at every I/O boundary.

    INTERVIEW: "What is the difference between yield and await?" -->
    `yield` marks a generator that produces values for iteration.
    `await` marks a coroutine that suspends to let the event loop run
    other tasks while waiting for an I/O result.  Under the hood,
    `await x` compiles to roughly `yield from x.__await__()`, but the
    type system enforces that you cannot mix the two: a generator cannot
    be awaited, and a coroutine cannot be iterated with `next()`.

    Similarly, `gen.throw(exc_type)` throws an exception INTO the
    generator at the yield point. The generator can catch it with
    try/except or let it propagate.

    Timeline of send():

        CALLER                          GENERATOR
        ------                          ---------
        gen.send(None)  ──────────────> starts running
                        <──────────────  yield "ready"   (output)
        gen.send(10)    ──────────────> val = 10, runs...
                        <──────────────  yield avg       (output)
        gen.send(20)    ──────────────> val = 20, runs...
                        <──────────────  yield avg       (output)

    NOTE: The first call MUST be send(None) or next(gen) to advance the
    generator to its first yield. You cannot send a non-None value to a
    generator that has not started yet.


=============================================================================
3. yield from -- DELEGATION
=============================================================================

    `yield from iterable` delegates iteration to a sub-generator. The
    caller communicates DIRECTLY with the sub-generator -- send() and
    throw() pass through transparently.

    Without yield from:
        def chain(a, b):
            for item in a:
                yield item       # manual delegation
            for item in b:
                yield item

    With yield from:
        def chain(a, b):
            yield from a         # automatic delegation + send/throw passthrough
            yield from b

    The critical difference: with yield from, if the caller does
    gen.send(value), the value goes straight to the inner generator.
    This creates a transparent tunnel from caller to sub-generator.

    This is EXACTLY what `await` does in async code:

        # Old style (Python 3.4):
        @asyncio.coroutine
        def fetch():
            data = yield from some_io_operation()
            return data

        # New style (Python 3.5+):
        async def fetch():
            data = await some_io_operation()
            return data

    They compile to essentially the same bytecode. `await` IS
    `yield from` with extra type checking.

    ┌──────────────────────────────────────────────────────────────┐
    │              yield from -- THE TUNNEL                       │
    │                                                              │
    │   Caller            Outer Generator       Inner Generator   │
    │   ──────            ───────────────       ───────────────   │
    │                                                              │
    │   .send(v) ──────────── yield from ─────────> receives v    │
    │                         (passthrough)                        │
    │   receives x <──────── yield from <────────── yield x       │
    │                         (passthrough)                        │
    │                                                              │
    │   .throw(e) ─────────── yield from ─────────> receives e    │
    │                         (passthrough)                        │
    │                                                              │
    │   When the inner generator returns a value (StopIteration),  │
    │   `yield from` captures it:                                  │
    │                                                              │
    │   result = yield from inner   # result = inner's return val  │
    └──────────────────────────────────────────────────────────────┘


=============================================================================
4. THE __await__ PROTOCOL
=============================================================================

    An awaitable object is anything you can use with `await`. There are
    three kinds:

        1. Coroutine objects   (from async def functions)
        2. Objects with __await__()  (returns an iterator)
        3. Old-style generator coroutines (decorated with @types.coroutine)

    When you write `await x`, Python calls `x.__await__()` and then
    does `yield from` on the resulting iterator. So:

        result = await some_awaitable

    is essentially:

        result = yield from some_awaitable.__await__()

    This means you can make ANY class awaitable by defining __await__.
    The iterator it returns controls what values get yielded back to the
    event loop. Typically, you yield a signal (like "sleep for 2 seconds")
    that the event loop interprets.

    ┌──────────────────────────────────────────────────────────────┐
    │             THE AWAITABLE PROTOCOL                           │
    │                                                              │
    │   await x                                                    │
    │     │                                                        │
    │     ├── Is x a coroutine? ──> yield from x (directly)        │
    │     │                                                        │
    │     └── Does x have __await__?                               │
    │           │                                                   │
    │           └──> iter = x.__await__()                           │
    │                yield from iter                                │
    │                                                              │
    │   Whatever the iterator yields goes to the EVENT LOOP.       │
    │   Whatever the event loop sends back becomes the result.     │
    └──────────────────────────────────────────────────────────────┘


=============================================================================
5. BUILDING A MINIMAL COROUTINE SCHEDULER FROM GENERATORS
=============================================================================

    NOTE: This section builds a coroutine scheduler using generators and
    a sleep-heap -- no sockets or I/O multiplexing involved.  Day 50
    builds a DIFFERENT kind of event loop: a socket-based event loop
    using selectors/epoll for real I/O readiness notification.  The two
    complement each other -- this one teaches cooperative scheduling,
    Day 50 teaches how the OS notifies you about I/O readiness.

    Now we put it all together. A coroutine scheduler is just:

        1. A collection of tasks (generator objects / coroutines)
        2. A scheduler that calls next()/send() on each task
        3. Logic to handle "sleep" and "I/O" requests

    When a task yields ("sleep", 2.0), the loop removes it from the
    ready queue and puts it in a "sleeping" heap, keyed by wake-up time.
    When the time arrives, the task goes back on the ready queue.

    This is, in essence, what asyncio.BaseEventLoop does internally
    (with much more sophistication for I/O multiplexing, error handling,
    cancellation, etc.).

    ┌──────────────────────────────────────────────────────────────┐
    │           COROUTINE SCHEDULER ARCHITECTURE                   │
    │                                                              │
    │  ┌────────────┐     ┌──────────────────────────────────┐     │
    │  │ Ready      │     │  Loop picks next task,            │     │
    │  │ Queue      │────>│  calls task.send(result)          │     │
    │  │ [t1,t2,t3] │     │                                   │     │
    │  └────────────┘     └──────────────┬───────────────────┘     │
    │        ^                           │                         │
    │        │                           v                         │
    │        │                   ┌───────────────┐                 │
    │        │                   │ Task yields:  │                 │
    │        │                   │ ("sleep", N)  │                 │
    │        │                   └───────┬───────┘                 │
    │        │                           │                         │
    │        │                           v                         │
    │  ┌─────┴──────┐           ┌───────────────┐                 │
    │  │ Wake up!   │           │ Sleeping Heap │                 │
    │  │ Move back  │<──────────│ (wake_time,   │                 │
    │  │ to ready   │  (when    │  task)         │                 │
    │  └────────────┘   time    └───────────────┘                 │
    │                   arrives)                                   │
    └──────────────────────────────────────────────────────────────┘


=============================================================================
6. FROM GENERATORS TO async/await
=============================================================================

    The evolution in Python:

    Python 2.2  - Generators introduced (yield)
    Python 2.5  - send()/throw() added (PEP 342) -- generators as coroutines
    Python 3.3  - yield from added (PEP 380) -- delegation
    Python 3.4  - asyncio added with @asyncio.coroutine + yield from
    Python 3.5  - async def / await syntax (PEP 492) -- native coroutines

    Why the syntax change? Because using `yield` for both "produce a
    value" (generator) and "suspend for I/O" (coroutine) was confusing.
    The `async def` / `await` keywords create a clear separation:

        - `yield` = I am a generator, I produce values
        - `await` = I am a coroutine, I suspend for a result

    The async syntax also introduced:

        async for x in aiter:
            ...
        # Sugar for calling __aiter__() / __anext__() (which are coroutines)

        async with ctx as x:
            ...
        # Sugar for calling __aenter__() / __aexit__() (which are coroutines)

    These allow iteration and context management to involve I/O without
    blocking the event loop.

    ┌──────────────────────────────────────────────────────────────┐
    │           EQUIVALENCES                                       │
    │                                                              │
    │  OLD (Python 3.4)              NEW (Python 3.5+)            │
    │  ────────────────              ─────────────────            │
    │  @asyncio.coroutine            async def f():               │
    │  def f():                          result = await g()       │
    │      result = yield from g()       return result            │
    │      return result                                          │
    │                                                              │
    │  for x in aiter:               async for x in aiter:       │
    │      yield from x.__anext__()      ...                      │
    │                                                              │
    │  yield from ctx.__aenter__()   async with ctx as x:         │
    │  try: ...                          ...                      │
    │  finally:                                                    │
    │    yield from ctx.__aexit__()                                │
    └──────────────────────────────────────────────────────────────┘
"""

import asyncio
import heapq
import time
import types


# ---------------------------------------------------------------------------
# Demo 1: Generators as the Foundation
# ---------------------------------------------------------------------------

def counter(start=0):
    """A simple generator that counts up forever from `start`."""
    x = start
    while True:
        yield x
        x += 1


def demo_generator_foundation() -> None:
    """Show that generators suspend/resume and preserve their frame."""
    print("=" * 60)
    print("DEMO 1: Generators as the Foundation")
    print("=" * 60)

    gen = counter(10)

    # The generator is created but not started -- gi_frame exists
    print(f"  Generator object: {gen}")
    print(f"  gi_frame exists:  {gen.gi_frame is not None}")
    print(f"  f_locals (before first next): {gen.gi_frame.f_locals}")
    print()

    # Each next() resumes from where it yielded
    val1 = next(gen)
    print(f"  next(gen) = {val1}")
    print(f"  f_locals after 1st next: {gen.gi_frame.f_locals}")
    print(f"  f_lasti (bytecode offset): {gen.gi_frame.f_lasti}")

    val2 = next(gen)
    print(f"  next(gen) = {val2}")
    print(f"  f_locals after 2nd next: {gen.gi_frame.f_locals}")
    print(f"  f_lasti (bytecode offset): {gen.gi_frame.f_lasti}")

    val3 = next(gen)
    print(f"  next(gen) = {val3}")
    print()

    # Prove the frame persists between calls -- x increments
    print("  KEY INSIGHT: the local variable 'x' is preserved across")
    print("  next() calls. The frame object lives on the heap, not the")
    print("  C stack. This is what makes suspend/resume possible.")
    print()

    # A finite generator: frame becomes None when exhausted
    def two_values():
        yield "first"
        yield "second"

    fin = two_values()
    next(fin)
    next(fin)
    try:
        next(fin)
    except StopIteration:
        print(f"  After exhaustion: gi_frame = {fin.gi_frame}")
        print("  (Frame is released -- generator is done)")
    print()


# ---------------------------------------------------------------------------
# Demo 2: Generators as Coroutines -- send() and throw()
# ---------------------------------------------------------------------------

def running_average():
    """A coroutine that receives values via send() and yields the running average.

    Usage:
        avg = running_average()
        next(avg)          # prime the coroutine (advance to first yield)
        avg.send(10)       # -> 10.0
        avg.send(20)       # -> 15.0
        avg.send(30)       # -> 20.0
    """
    total = 0.0
    count = 0
    average = None
    while True:
        value = yield average       # receive a value, yield the current average
        total += value
        count += 1
        average = total / count


def accumulator():
    """A coroutine that accumulates values and returns the sum on close.

    Demonstrates throw() -- when GeneratorExit is raised (via .close()),
    we catch it and print the final sum before stopping.
    """
    total = 0
    try:
        while True:
            value = yield total
            total += value
    except GeneratorExit:
        print(f"    [accumulator] Closing with final total: {total}")
        # Do NOT yield after GeneratorExit -- just return


def demo_send_throw() -> None:
    """Demonstrate two-way communication with generators via send/throw."""
    print("=" * 60)
    print("DEMO 2: Generators as Coroutines -- send() and throw()")
    print("=" * 60)

    # --- send() demo ---
    print("  --- Running Average via send() ---")
    avg = running_average()
    next(avg)                       # prime the coroutine

    for value in [10, 20, 30, 15, 25]:
        result = avg.send(value)
        print(f"    send({value:2d}) -> average = {result:.1f}")
    print()

    # --- throw() demo ---
    print("  --- throw() to inject an exception ---")
    avg2 = running_average()
    next(avg2)
    avg2.send(100)
    try:
        avg2.throw(ValueError("bad data!"))
    except ValueError as e:
        print(f"    throw(ValueError) propagated back to caller: {e}")
    print()

    # --- close() demo (triggers GeneratorExit) ---
    print("  --- close() triggers GeneratorExit ---")
    acc = accumulator()
    next(acc)                       # prime
    acc.send(10)
    acc.send(20)
    acc.send(30)
    acc.close()                     # triggers GeneratorExit inside the generator
    print()

    print("  KEY INSIGHT: send() lets the caller push data INTO the generator.")
    print("  This is the precursor to `await` -- the event loop sends results")
    print("  back into coroutines when I/O completes.")
    print()


# ---------------------------------------------------------------------------
# Demo 3: yield from -- Delegation
# ---------------------------------------------------------------------------

def sub_generator(label, n):
    """A sub-generator that yields n values and returns a summary."""
    total = 0
    for i in range(n):
        received = yield f"{label}: yielding {i}"
        if received is not None:
            total += received
            print(f"    {label}: received {received} via send()")
    return f"{label} done, received total={total}"


def outer_generator():
    """Delegates to sub-generators via yield from.

    The return value of `yield from` is the sub-generator's return value
    (captured from StopIteration.value).
    """
    print("    outer: delegating to sub_A")
    result_a = yield from sub_generator("sub_A", 3)
    print(f"    outer: sub_A returned: {result_a}")

    print("    outer: delegating to sub_B")
    result_b = yield from sub_generator("sub_B", 2)
    print(f"    outer: sub_B returned: {result_b}")

    return f"outer complete: [{result_a}] [{result_b}]"


def demo_yield_from() -> None:
    """Demonstrate yield from delegation with send() passthrough."""
    print("=" * 60)
    print("DEMO 3: yield from -- Delegation")
    print("=" * 60)

    gen = outer_generator()

    # Drive the outer generator -- send() passes through to the sub-generator
    value = next(gen)
    print(f"  Received: {value}")

    try:
        i = 1
        while True:
            value = gen.send(i * 10)
            print(f"  Received: {value}")
            i += 1
    except StopIteration as e:
        print(f"  Final return value: {e.value}")
    print()

    print("  KEY INSIGHT: yield from creates a transparent tunnel.")
    print("  The caller's send() goes directly to the inner generator.")
    print("  This is exactly how `await` passes control through a chain")
    print("  of coroutines down to the lowest-level I/O operation.")
    print()


# ---------------------------------------------------------------------------
# Demo 4: The __await__ Protocol
# ---------------------------------------------------------------------------

class DelayedValue:
    """A custom awaitable that simulates a delayed value.

    Implements __await__() which yields a 'sleep' request to the event
    loop. A real event loop would interpret this and schedule a wake-up.
    For this demo, we use it with asyncio by yielding from asyncio.sleep.
    """

    def __init__(self, value, delay):
        self.value = value
        self.delay = delay

    def __await__(self):
        # Yield control to the event loop via asyncio.sleep's iterator.
        # This is what "suspends" the coroutine.
        yield from asyncio.sleep(self.delay).__await__()
        # When resumed, return the value.
        return self.value

    def __repr__(self):
        return f"DelayedValue({self.value!r}, delay={self.delay})"


async def use_delayed_value():
    """Use our custom awaitable in an async function."""
    print("    Waiting for delayed value...")
    result = await DelayedValue("hello from __await__!", 0.3)
    print(f"    Got: {result}")
    return result


def demo_await_protocol() -> None:
    """Show that __await__ makes any class usable with `await`."""
    print("=" * 60)
    print("DEMO 4: The __await__ Protocol")
    print("=" * 60)

    # Show what __await__ returns
    dv = DelayedValue(42, 1.0)
    print(f"  Object: {dv}")
    print(f"  Has __await__: {hasattr(dv, '__await__')}")
    print(f"  __await__() returns an iterator: {type(dv.__await__())}")
    print()

    # Run it with asyncio to prove it works with `await`
    print("  Running with asyncio:")
    result = asyncio.run(use_delayed_value())
    print(f"  Result: {result}")
    print()

    # Show the equivalence: await x == yield from x.__await__()
    print("  Under the hood:")
    print("    await DelayedValue(42, 1.0)")
    print("  is equivalent to:")
    print("    yield from DelayedValue(42, 1.0).__await__()")
    print()
    print("  Whatever __await__() yields goes to the event loop.")
    print("  Whatever the loop sends back becomes the await result.")
    print()


# ---------------------------------------------------------------------------
# Demo 5: Building a Mini Event Loop from Scratch
# ---------------------------------------------------------------------------

# --- Coroutine primitives for our mini loop ---

def mini_sleep(seconds):
    """A 'coroutine' for our mini event loop. Yields a sleep request."""
    # The yield sends a request to the event loop: "wake me up in N seconds"
    # The loop will call task.send(None) when the time arrives.
    yield ("sleep", seconds)


def mini_spawn(coro):
    """A 'coroutine' for our mini event loop. Yields a spawn request."""
    yield ("spawn", coro)


def mini_event_loop(initial_tasks):
    """A minimal cooperative scheduler built on generators.

    This is the conceptual core of asyncio in ~40 lines.
    Each task is a generator. The loop:
      1. Picks a ready task
      2. Calls task.send(result) to resume it
      3. Interprets what the task yields (sleep request, spawn, etc.)
      4. Repeats until all tasks are done
    """
    ready = list(initial_tasks)     # tasks ready to run
    sleeping = []                   # heap of (wake_time, task_id, task)
    task_id = 0                     # unique ID for heap stability
    results = {}                    # stores each task's send-back value

    while ready or sleeping:
        # --- Move any tasks whose sleep has expired to the ready queue ---
        while sleeping and sleeping[0][0] <= time.monotonic():
            _, _, task = heapq.heappop(sleeping)
            ready.append(task)

        if not ready:
            # Nothing ready -- sleep until the next wake-up
            if sleeping:
                wait = sleeping[0][0] - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                _, _, task = heapq.heappop(sleeping)
                ready.append(task)
            continue

        # --- Run one ready task ---
        task = ready.pop(0)
        try:
            # Resume the task. It runs until the next yield.
            request = task.send(None)

            if request[0] == "sleep":
                # Task wants to sleep -- schedule wake-up
                wake_time = time.monotonic() + request[1]
                heapq.heappush(sleeping, (wake_time, task_id, task))
                task_id += 1

            elif request[0] == "spawn":
                # Task wants to spawn a new task
                ready.append(request[1])
                # Put the spawning task back on the ready queue too
                ready.append(task)

            else:
                print(f"  [loop] Unknown request: {request}")
                ready.append(task)

        except StopIteration:
            # Task finished normally
            pass


# --- Example tasks for the mini event loop ---

def task_printer(name, count, delay):
    """A task that prints a message `count` times with delays."""
    for i in range(count):
        print(f"    [{name}] step {i + 1}/{count}")
        yield from mini_sleep(delay)
    print(f"    [{name}] DONE")


def task_spawner():
    """A task that dynamically spawns another task at runtime."""
    print("    [spawner] I will spawn a new task...")
    yield from mini_sleep(0.1)
    print("    [spawner] Spawning 'late_arrival'")
    yield from mini_spawn(task_printer("late_arrival", 3, 0.15))
    print("    [spawner] Spawn request sent, continuing my work...")
    yield from mini_sleep(0.2)
    print("    [spawner] DONE")


def demo_mini_event_loop() -> None:
    """Run multiple generator-based coroutines on our mini event loop."""
    print("=" * 60)
    print("DEMO 5: Mini Event Loop from Scratch")
    print("=" * 60)
    print()
    print("  Running 3 tasks concurrently on our custom event loop:")
    print("  (no asyncio, no threads -- just generators and a while loop)")
    print()

    tasks = [
        task_printer("alpha", 4, 0.2),
        task_printer("beta",  3, 0.3),
        task_printer("gamma", 2, 0.5),
    ]

    t0 = time.perf_counter()
    mini_event_loop(tasks)
    elapsed = time.perf_counter() - t0

    print()
    print(f"  Total elapsed: {elapsed:.2f}s")
    print("  (If sequential, it would be 0.8 + 0.9 + 1.0 = 2.7s)")
    print("  (Concurrent: limited by the longest, ~1.0s)")
    print()
    print("  KEY INSIGHT: This is the essence of asyncio.")
    print("  Tasks yield control voluntarily. The loop decides who runs next.")
    print("  No threads, no OS scheduler -- just cooperative multitasking.")
    print()


# ---------------------------------------------------------------------------
# Demo 6: From Generators to async/await
# ---------------------------------------------------------------------------

# --- Old-style coroutine (Python 3.4 era) ---

@types.coroutine
def old_style_sleep(seconds):
    """Emulate asyncio.sleep using the old yield-from style.

    @types.coroutine marks this generator as a coroutine so it can be
    used with `await`. Without this decorator, `await` would reject it.
    """
    yield from asyncio.sleep(seconds).__await__()


@types.coroutine
def old_style_fetch(label, delay):
    """Old-style coroutine using yield from."""
    print(f"    [old-style] {label}: starting")
    yield from old_style_sleep(delay)
    print(f"    [old-style] {label}: done after {delay}s")
    return f"{label}_result"


# --- New-style coroutine (Python 3.5+ era) ---

async def new_style_fetch(label, delay):
    """New-style coroutine using async/await. Identical behavior."""
    print(f"    [new-style] {label}: starting")
    await asyncio.sleep(delay)
    print(f"    [new-style] {label}: done after {delay}s")
    return f"{label}_result"


# --- async for demo ---

class AsyncCounter:
    """An async iterable that counts from 0 to n-1 with a delay.

    Implements __aiter__ and __anext__ so it can be used with `async for`.
    """

    def __init__(self, n, delay=0.1):
        self.n = n
        self.delay = delay
        self.current = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.current >= self.n:
            raise StopAsyncIteration
        await asyncio.sleep(self.delay)
        value = self.current
        self.current += 1
        return value


# --- async with demo ---

class AsyncTimer:
    """An async context manager that times its block.

    Implements __aenter__ and __aexit__ so it can be used with `async with`.
    """

    def __init__(self, label):
        self.label = label
        self.start = None

    async def __aenter__(self):
        self.start = time.perf_counter()
        print(f"    [AsyncTimer] {self.label}: entering")
        await asyncio.sleep(0)  # simulate async setup
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        elapsed = time.perf_counter() - self.start
        print(f"    [AsyncTimer] {self.label}: exiting (elapsed={elapsed:.3f}s)")
        return False  # do not suppress exceptions


async def demo_async_sugar():
    """Show async for and async with."""
    print("  --- async for (calls __aiter__/__anext__) ---")
    values = []
    async for i in AsyncCounter(5, delay=0.05):
        values.append(i)
    print(f"    Collected: {values}")
    print()

    print("  --- async with (calls __aenter__/__aexit__) ---")
    async with AsyncTimer("my_block") as timer:
        await asyncio.sleep(0.2)
        print(f"    Inside the block (label={timer.label})")
    print()


def demo_generator_to_async() -> None:
    """Show the equivalence between old-style and new-style coroutines."""
    print("=" * 60)
    print("DEMO 6: From Generators to async/await")
    print("=" * 60)

    # --- Old style vs New style ---
    print("  --- Old style (@types.coroutine + yield from) ---")

    async def old_main():
        results = await asyncio.gather(
            old_style_fetch("A", 0.2),
            old_style_fetch("B", 0.3),
        )
        return results

    t0 = time.perf_counter()
    results_old = asyncio.run(old_main())
    elapsed_old = time.perf_counter() - t0
    print(f"    Results: {results_old}  (elapsed: {elapsed_old:.2f}s)")
    print()

    print("  --- New style (async def + await) ---")

    async def new_main():
        results = await asyncio.gather(
            new_style_fetch("A", 0.2),
            new_style_fetch("B", 0.3),
        )
        return results

    t0 = time.perf_counter()
    results_new = asyncio.run(new_main())
    elapsed_new = time.perf_counter() - t0
    print(f"    Results: {results_new}  (elapsed: {elapsed_new:.2f}s)")
    print()

    print("  Both produce the same result with the same timing.")
    print("  async/await is syntactic sugar over yield from + __await__.")
    print()

    # --- async for / async with ---
    print("  --- Async Sugar: async for, async with ---")
    asyncio.run(demo_async_sugar())

    print("  async for x in obj:")
    print("    -> calls obj.__aiter__() to get an async iterator")
    print("    -> repeatedly calls await obj.__anext__() until StopAsyncIteration")
    print()
    print("  async with obj as x:")
    print("    -> calls await obj.__aenter__() on entry")
    print("    -> calls await obj.__aexit__() on exit (even if exception)")
    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    demo_generator_foundation()
    demo_send_throw()
    demo_yield_from()
    demo_await_protocol()
    demo_mini_event_loop()
    demo_generator_to_async()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
  1. Generators can suspend and resume because their frame object lives
     on the heap. This is the foundation of all coroutine machinery.

  2. gen.send(value) pushes data INTO a generator at the yield point.
     gen.throw(exc) injects an exception. This two-way communication
     turns generators into coroutines.

  3. yield from creates a transparent tunnel between caller and
     sub-generator. send() and throw() pass through automatically.
     This is the predecessor of `await`.

  4. The __await__ protocol: any object with __await__() returning an
     iterator is awaitable. `await x` is `yield from x.__await__()`.

  5. An event loop is just a scheduler that calls send()/next() on
     generator-coroutines and interprets their yield requests (sleep,
     spawn, I/O). This is the core of asyncio.

  6. async def / await (PEP 492) replaced @coroutine / yield from for
     clarity: yield = generator, await = coroutine. async for and
     async with extend this to iteration and context management.
""")

# =============================================================================
# FURTHER READING
# =============================================================================
# - PEP 492 — async/await syntax and the coroutine protocol
#   https://peps.python.org/pep-0492/
# - PEP 380 — yield from -- the delegation primitive coroutines build on
#   https://peps.python.org/pep-0380/
# - David Beazley — "A Curious Course on Coroutines and Concurrency"
#   https://www.dabeaz.com/coroutines/
# - David Beazley — "Fear and Awaiting in Async" -- await internals
#   https://www.youtube.com/watch?v=E-1Y4kSsAFc
# =============================================================================
