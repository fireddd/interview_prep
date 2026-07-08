"""
Day 37: The Actor Model
========================

Concurrency without shared state.  Instead of threads fighting over
locks, each actor owns its state privately and communicates via
asynchronous messages.  This is the model behind Erlang/OTP, Akka,
and Microsoft Orleans.

=============================================================================
1. WHAT IS THE ACTOR MODEL
=============================================================================

    Proposed by Carl Hewitt in 1973.  Popularized by Erlang (1986) and
    later by Akka (Scala/Java) and Microsoft Orleans (.NET).

    An ACTOR is the fundamental unit of computation.  Each actor:

      (a)  Has PRIVATE STATE -- no other actor can read or write it.
      (b)  Communicates ONLY via asynchronous messages.
      (c)  Processes messages ONE AT A TIME -- no internal concurrency.

    When an actor receives a message, it can:
      1. Send messages to other actors it knows about.
      2. Create new actors.
      3. Update its own private state.
      4. Designate how to handle the NEXT message.

    Because state is never shared, you never need locks, mutexes,
    or condition variables.  Data races are structurally impossible.

    Key insight: actors turn a SPATIAL problem (many threads accessing
    the same memory) into a TEMPORAL problem (messages arrive in
    sequence at each actor's mailbox).

    INTERVIEW: "What is the actor model?" → The actor model is a concurrency paradigm where each actor has private state and communicates only via asynchronous messages. Actors process messages one at a time, so there is no need for locks or mutexes -- data races are structurally impossible. The tradeoff is message serialization overhead and the complexity of request-response patterns compared to shared-memory models.

=============================================================================
2. ACTORS vs SHARED STATE
=============================================================================

    SHARED-STATE MODEL (threads + locks):

        ┌──────────┐   ┌──────────┐   ┌──────────┐
        │ Thread A │   │ Thread B │   │ Thread C │
        └────┬─────┘   └────┬─────┘   └────┬─────┘
             │              │              │
             ▼              ▼              ▼
        ┌──────────────────────────────────────────┐
        │        SHARED MUTABLE STATE              │
        │  (protected by locks, semaphores, etc.)  │
        └──────────────────────────────────────────┘

        - Direct memory access = fast reads
        - But: deadlocks, data races, priority inversion
        - Hard to reason about: N threads x M locks = explosion

    ACTOR MODEL (isolated state + message passing):

        ┌──────────┐      msg       ┌──────────┐
        │ Actor A  │───────────────►│ Actor B  │
        │ state: a │                │ state: b │
        │ inbox: []│◄───────────────│ inbox: []│
        └──────────┘      msg       └──────────┘
              │                           │
              │          msg              │
              ▼                           ▼
        ┌──────────┐                ┌──────────┐
        │ Actor C  │                │ Actor D  │
        │ state: c │                │ state: d │
        │ inbox: []│                │ inbox: []│
        └──────────┘                └──────────┘

        - No shared state = no locks needed
        - Each actor processes one message at a time = sequential reasoning
        - But: message serialization overhead, request-response is harder
        - Debugging: must trace message flows instead of stepping through code

    Trade-off summary:
      Shared state:  fast, tight coupling, hard correctness
      Actors:        slower per-op, loose coupling, easy correctness

    INTERVIEW: "When would you choose actors over shared state?" → Actors excel when you need fault isolation (one actor crashing does not corrupt others), when state is naturally partitioned (e.g., per-user session), or when you want to distribute across machines (messages work over the network). Shared state with locks is faster for tight, low-latency coordination where message-passing overhead is unacceptable.

=============================================================================
3. ACTOR IMPLEMENTATION WITH THREADS
=============================================================================

    The simplest Python actor: a thread + a queue.Queue inbox.

        class Actor(threading.Thread):
            def __init__(self):
                super().__init__(daemon=True)
                self.inbox = queue.Queue()

            def send(self, message):
                self.inbox.put(message)

            def run(self):
                while True:
                    msg = self.inbox.get()
                    if msg is None:        # poison pill = shutdown
                        break
                    self.handle(msg)

            def handle(self, msg):
                raise NotImplementedError

    Messages can be plain dicts, named tuples, or dataclasses.
    Using dicts: {"type": "deposit", "amount": 100}
    Using named tuples: Message = namedtuple("Message", ["type", "payload"])

    The queue.Queue is thread-safe, so no locks are needed for the
    inbox.  The actor's state is only touched inside handle(), which
    runs in a single thread -- so no locks needed for state either.

=============================================================================
4. ACTOR IMPLEMENTATION WITH ASYNCIO
=============================================================================

    Same concept, but using asyncio tasks + asyncio.Queue:

        class AsyncActor:
            def __init__(self):
                self.inbox = asyncio.Queue()

            async def send(self, message):
                await self.inbox.put(message)

            async def run(self):
                while True:
                    msg = await self.inbox.get()
                    if msg is None:
                        break
                    await self.handle(msg)

            async def handle(self, msg):
                raise NotImplementedError

    Creating an actor = asyncio.create_task(actor.run())
    Much lighter than threads: thousands of async actors on one thread.

    Async actors are especially useful for I/O-bound workloads:
    chat servers, websocket handlers, IoT device managers.

=============================================================================
5. SUPERVISION AND LET-IT-CRASH
=============================================================================

    Erlang's key insight: you CANNOT prevent all bugs.  Instead of
    defensive programming (try/except everywhere), let actors crash
    and have SUPERVISORS restart them.

    Supervisor strategies:

      ONE-FOR-ONE:
        If a child crashes, restart ONLY that child.
        Good when children are independent.

          Supervisor
          ├── Actor A  (crashed → restart A only)
          ├── Actor B  (unaffected)
          └── Actor C  (unaffected)

      ONE-FOR-ALL:
        If ANY child crashes, restart ALL children.
        Good when children depend on each other's state.

          Supervisor
          ├── Actor A  (crashed → restart A, B, C)
          ├── Actor B  (restarted)
          └── Actor C  (restarted)

    In production Erlang/Akka, supervisors form a TREE:
      - Root supervisor → child supervisors → leaf actors
      - Failures bubble up; each level decides how to handle them
      - "Let it crash" = simple actors, robust systems

    Python doesn't have a built-in supervisor, but we can sketch
    the pattern: a run loop that catches exceptions and restarts
    the actor's state to a clean initial value.

=============================================================================
6. WHEN TO USE ACTORS
=============================================================================

    GOOD FIT:
      - Stateful services (user sessions, shopping carts, game entities)
      - Per-entity concurrency (one actor per user/device/connection)
      - Event-driven architectures (each actor reacts to events)
      - Trading systems (LMAX-style matching engines from Day 65:
        one actor per order book, messages = orders)
      - Chat systems (one actor per room or per user)
      - IoT (one actor per device)

    BAD FIT:
      - Pure computation (CPU-bound math -- just use multiprocessing)
      - Tight data coupling (actors A and B constantly need each
        other's state -- message overhead dominates)
      - Strict request-response latency (each message hop adds
        queueing delay)
      - Simple scripts / single-threaded code

    Python connection: multiprocessing is essentially actor-like.
      - Each process has its own memory (private state).
      - Communication via Queue, Pipe, or Manager (messages).
      - No shared mutable state (unless you use shared memory).
    The main difference: actors are conceptual, processes are OS-level.
"""

import threading
import queue
import asyncio
import time
from collections import namedtuple


# =============================================================================
# DEMO 1: Threaded Actor -- Bank Account
# =============================================================================

Message = namedtuple("Message", ["type", "payload", "reply_queue"])


class ThreadedActor(threading.Thread):
    """Base class for a threaded actor."""

    def __init__(self, name="actor"):
        super().__init__(daemon=True, name=name)
        self.inbox = queue.Queue()

    def send(self, message):
        """Send a message to this actor (thread-safe, non-blocking)."""
        self.inbox.put(message)

    def run(self):
        """Main loop: dequeue and dispatch messages one at a time."""
        while True:
            msg = self.inbox.get()
            if msg is None:  # poison pill
                break
            self.handle(msg)

    def handle(self, msg):
        raise NotImplementedError


class BankAccountActor(ThreadedActor):
    """
    A bank account as an actor.  Private state (balance) is only
    modified inside handle(), which runs sequentially.  No locks.
    """

    def __init__(self, name, initial_balance=0):
        super().__init__(name=name)
        self._balance = initial_balance  # private state

    def handle(self, msg):
        if msg.type == "deposit":
            self._balance += msg.payload
            print(f"  [{self.name}] Deposited {msg.payload}, "
                  f"balance = {self._balance}")

        elif msg.type == "withdraw":
            if msg.payload > self._balance:
                print(f"  [{self.name}] REJECTED withdraw {msg.payload} "
                      f"(balance = {self._balance})")
            else:
                self._balance -= msg.payload
                print(f"  [{self.name}] Withdrew {msg.payload}, "
                      f"balance = {self._balance}")

        elif msg.type == "balance":
            print(f"  [{self.name}] Balance = {self._balance}")
            if msg.reply_queue:
                msg.reply_queue.put(self._balance)

        elif msg.type == "transfer":
            target_actor, amount = msg.payload
            if amount > self._balance:
                print(f"  [{self.name}] REJECTED transfer {amount} "
                      f"(balance = {self._balance})")
            else:
                self._balance -= amount
                target_actor.send(
                    Message("deposit", amount, None)
                )
                print(f"  [{self.name}] Transferred {amount} to "
                      f"{target_actor.name}, balance = {self._balance}")


def demo_threaded_actors():
    """Demo: Two bank account actors communicating via messages."""
    print("=" * 60)
    print("DEMO 1: Threaded Bank Account Actors")
    print("=" * 60)

    alice = BankAccountActor("Alice", initial_balance=1000)
    bob = BankAccountActor("Bob", initial_balance=500)
    alice.start()
    bob.start()

    # Deposit and withdraw -- no locks needed!
    alice.send(Message("deposit", 200, None))
    alice.send(Message("withdraw", 50, None))
    bob.send(Message("deposit", 300, None))

    # Transfer from Alice to Bob (actor-to-actor communication)
    alice.send(Message("transfer", (bob, 150), None))

    # Wait for all messages to be processed (including the
    # transfer deposit that Alice sends to Bob internally)
    time.sleep(0.2)

    # Query balances (request-response via reply queue)
    reply = queue.Queue()
    alice.send(Message("balance", None, reply))
    alice_balance = reply.get(timeout=1)
    bob.send(Message("balance", None, reply))
    bob_balance = reply.get(timeout=1)
    print(f"\n  Final balances: Alice={alice_balance}, Bob={bob_balance}")
    print(f"  Expected:       Alice=1000, Bob=950")
    print(f"  Alice: 1000 + 200 - 50 - 150 = 1000")
    print(f"  Bob:   500 + 300 + 150 = 950")

    # Shutdown
    alice.send(None)
    bob.send(None)
    alice.join(timeout=1)
    bob.join(timeout=1)
    print()


# =============================================================================
# DEMO 2: Async Actor -- Bank Account
# =============================================================================

class AsyncActor:
    """Base class for an async actor."""

    def __init__(self, name="actor"):
        self.name = name
        self.inbox = asyncio.Queue()

    async def send(self, message):
        await self.inbox.put(message)

    async def run(self):
        while True:
            msg = await self.inbox.get()
            if msg is None:
                break
            await self.handle(msg)

    async def handle(self, msg):
        raise NotImplementedError


class AsyncBankAccount(AsyncActor):
    """Async version of the bank account actor."""

    def __init__(self, name, initial_balance=0):
        super().__init__(name=name)
        self._balance = initial_balance

    async def handle(self, msg):
        if msg["type"] == "deposit":
            self._balance += msg["amount"]
            print(f"  [{self.name}] Deposited {msg['amount']}, "
                  f"balance = {self._balance}")

        elif msg["type"] == "withdraw":
            amt = msg["amount"]
            if amt > self._balance:
                print(f"  [{self.name}] REJECTED withdraw {amt}")
            else:
                self._balance -= amt
                print(f"  [{self.name}] Withdrew {amt}, "
                      f"balance = {self._balance}")

        elif msg["type"] == "balance":
            print(f"  [{self.name}] Balance = {self._balance}")
            if msg.get("future"):
                msg["future"].set_result(self._balance)


async def _async_demo():
    """Inner async demo runner."""
    alice = AsyncBankAccount("Alice-async", initial_balance=1000)
    bob = AsyncBankAccount("Bob-async", initial_balance=500)

    # Start actors as tasks -- this is like spawning actors
    task_a = asyncio.create_task(alice.run())
    task_b = asyncio.create_task(bob.run())

    # Send messages
    await alice.send({"type": "deposit", "amount": 200})
    await alice.send({"type": "withdraw", "amount": 50})
    await bob.send({"type": "deposit", "amount": 300})

    # Let messages process before querying
    await asyncio.sleep(0)

    # Request-response with a Future
    loop = asyncio.get_event_loop()
    fut_a = loop.create_future()
    fut_b = loop.create_future()
    await alice.send({"type": "balance", "future": fut_a})
    await bob.send({"type": "balance", "future": fut_b})

    balance_a = await fut_a
    balance_b = await fut_b
    print(f"\n  Final: Alice={balance_a}, Bob={balance_b}")
    print(f"  Expected: Alice=1150, Bob=800")
    print(f"  Alice: 1000 + 200 - 50 = 1150")
    print(f"  Bob:   500 + 300 = 800")

    # Shutdown actors
    await alice.send(None)
    await bob.send(None)
    await task_a
    await task_b


def demo_async_actors():
    """Demo: Async bank account actors."""
    print("=" * 60)
    print("DEMO 2: Async Bank Account Actors")
    print("=" * 60)
    asyncio.run(_async_demo())
    print()


# =============================================================================
# DEMO 3: Supervision / Let-It-Crash
# =============================================================================

class UnreliableWorker(ThreadedActor):
    """An actor that crashes on every 3rd message."""

    def __init__(self, name):
        super().__init__(name=name)
        self._count = 0

    def handle(self, msg):
        self._count += 1
        if self._count % 3 == 0:
            raise RuntimeError(
                f"[{self.name}] Simulated crash on message #{self._count}: "
                f"{msg}"
            )
        print(f"  [{self.name}] Processed message #{self._count}: {msg}")


class Supervisor(threading.Thread):
    """
    One-for-one supervisor: if the worker crashes, restart it.
    Demonstrates the let-it-crash philosophy.
    """

    def __init__(self, worker_class, worker_name, max_restarts=3):
        super().__init__(daemon=True)
        self.worker_class = worker_class
        self.worker_name = worker_name
        self.max_restarts = max_restarts
        self.inbox = queue.Queue()  # supervisor's own inbox
        self.restart_count = 0
        self._worker = None

    def send(self, message):
        """Send a message to the supervised worker (via supervisor)."""
        self.inbox.put(message)

    def _start_worker(self):
        """Create and start a fresh worker instance."""
        self._worker = self.worker_class(self.worker_name)
        # Override the worker's run to catch crashes
        original_handle = self._worker.handle

        crash_event = threading.Event()
        crash_info = [None]

        def safe_handle(msg):
            try:
                original_handle(msg)
            except Exception as e:
                crash_info[0] = e
                crash_event.set()

        self._worker.handle = safe_handle
        self._worker._crash_event = crash_event
        self._worker._crash_info = crash_info
        self._worker.start()
        return crash_event, crash_info

    def run(self):
        crash_event, crash_info = self._start_worker()

        while True:
            msg = self.inbox.get()
            if msg is None:
                self._worker.send(None)
                self._worker.join(timeout=1)
                break

            self._worker.send(msg)
            # Give the worker a moment to process
            time.sleep(0.01)

            # Check if worker crashed
            if crash_event.is_set():
                self.restart_count += 1
                print(f"  [Supervisor] Worker crashed: {crash_info[0]}")
                if self.restart_count > self.max_restarts:
                    print(f"  [Supervisor] Max restarts ({self.max_restarts}) "
                          f"exceeded.  Giving up.")
                    break
                print(f"  [Supervisor] Restarting worker "
                      f"(restart #{self.restart_count})")
                self._worker.send(None)  # stop old worker
                self._worker.join(timeout=1)
                crash_event, crash_info = self._start_worker()


def demo_supervision():
    """Demo: Supervisor restarts a crashing actor."""
    print("=" * 60)
    print("DEMO 3: Supervision / Let-It-Crash")
    print("=" * 60)

    sup = Supervisor(UnreliableWorker, "Fragile-Worker", max_restarts=3)
    sup.start()

    # Send 8 messages -- worker crashes on every 3rd
    for i in range(8):
        sup.send(f"task-{i}")
        time.sleep(0.05)

    sup.send(None)  # shutdown
    sup.join(timeout=2)

    print(f"\n  Supervisor restarted worker {sup.restart_count} time(s)")
    print(f"  In Erlang, this would be automatic and much more robust.")
    print()


# =============================================================================
# DEMO 4: Actor vs Shared State Comparison
# =============================================================================

def demo_actor_vs_shared_state():
    """
    Demo: Compare a shared-state counter (with lock) vs an actor-based
    counter.  Both get 10,000 increments from 4 threads/senders.
    """
    print("=" * 60)
    print("DEMO 4: Actor vs Shared State Comparison")
    print("=" * 60)

    NUM_INCREMENTS = 10_000
    NUM_WORKERS = 4
    TOTAL = NUM_INCREMENTS * NUM_WORKERS

    # --- Shared state with lock ---
    lock = threading.Lock()
    shared_counter = [0]

    def shared_worker():
        for _ in range(NUM_INCREMENTS):
            with lock:
                shared_counter[0] += 1

    t0 = time.perf_counter()
    threads = [threading.Thread(target=shared_worker)
               for _ in range(NUM_WORKERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    shared_ms = (time.perf_counter() - t0) * 1000

    # --- Actor-based counter ---
    class CounterActor(ThreadedActor):
        def __init__(self):
            super().__init__(name="counter")
            self.count = 0
            self.done_event = threading.Event()
            self.expected = 0

        def handle(self, msg):
            if msg["type"] == "increment":
                self.count += 1
                if self.count >= self.expected:
                    self.done_event.set()
            elif msg["type"] == "get":
                msg["reply"].put(self.count)

    counter = CounterActor()
    counter.expected = TOTAL
    counter.start()

    t0 = time.perf_counter()

    def actor_worker():
        for _ in range(NUM_INCREMENTS):
            counter.send({"type": "increment"})

    threads = [threading.Thread(target=actor_worker)
               for _ in range(NUM_WORKERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Wait for all messages to be processed
    counter.done_event.wait(timeout=5)
    actor_ms = (time.perf_counter() - t0) * 1000

    reply_q = queue.Queue()
    counter.send({"type": "get", "reply": reply_q})
    actor_count = reply_q.get(timeout=1)
    counter.send(None)
    counter.join(timeout=1)

    print(f"  Shared state (lock):  {shared_ms:7.1f} ms  "
          f"count={shared_counter[0]} (expected {TOTAL})")
    print(f"  Actor (message queue): {actor_ms:7.1f} ms  "
          f"count={actor_count} (expected {TOTAL})")
    print(f"\n  Both are correct (no data races).")
    print(f"  Actor is typically slower due to message queue overhead,")
    print(f"  but the actor code never uses a lock -- correctness is")
    print(f"  guaranteed by structure, not discipline.")
    print()


# =============================================================================
# DEMO 5: Multiprocessing as Actors (Conceptual)
# =============================================================================

def demo_multiprocessing_parallel():
    """
    Demo: Show that Python's multiprocessing is structurally similar
    to the actor model -- separate memory, communicate via queues.
    """
    print("=" * 60)
    print("DEMO 5: multiprocessing as Actors (Conceptual)")
    print("=" * 60)
    print("""
  Python's multiprocessing module is essentially actor-like:

    ACTOR MODEL                      MULTIPROCESSING
    -----------                      ---------------
    Actor                            Process
    Private state                    Separate address space
    Inbox (message queue)            multiprocessing.Queue / Pipe
    send(message)                    queue.put(message)
    handle(message)                  while True: msg = queue.get()
    Create new actor                 Process(target=...).start()
    Supervision                      (manual -- check exitcode, restart)

  The main difference:
    - Actors are a *conceptual* model (can be threads, coroutines, etc.)
    - Processes are an *OS-level* mechanism (separate memory space)
    - Processes have higher overhead (fork/spawn, IPC serialization)
    - But processes bypass the GIL entirely (true parallelism)

  In practice, if you're using multiprocessing with Queues, you're
  already doing actor-model programming without calling it that.
""")


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("  Day 69: The Actor Model -- Demos")
    print("*" * 60)
    print()

    demo_threaded_actors()
    demo_async_actors()
    demo_supervision()
    demo_actor_vs_shared_state()
    demo_multiprocessing_parallel()

    print("*" * 60)
    print("  All demos complete.")
    print("*" * 60)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Carl Hewitt — "Actor Model of Computation" -- the original formalism
#   https://arxiv.org/abs/1008.1459
# - Akka docs: Introduction to Actors — mailboxes and message passing at
#   production scale
#   https://doc.akka.io/libraries/akka-core/current/typed/actors.html
# - Python docs: queue — the mailbox primitive for a thread-based Python actor
#   https://docs.python.org/3/library/queue.html
# =============================================================================
