"""
Exercise -- Day 37: The Actor Model
=====================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_69.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Which of the following is NOT a property of an actor?
    A) An actor has private state that no other actor can access directly
    B) An actor communicates with other actors via asynchronous messages
    C) An actor can process multiple messages concurrently for throughput
    D) An actor can create new actors in response to a message

Q2: What is the main advantage of the actor model over shared-state
    concurrency with locks?
    A) Actors are always faster than threads with locks
    B) Data races are structurally impossible because state is never shared
    C) Actors use less memory than threads
    D) Actors don't need a message queue

Q3: In Erlang's supervision model, what does a "one-for-all" restart
    strategy mean?
    A) One supervisor watches all actors in the entire system
    B) If any supervised child crashes, ALL sibling children are restarted
    C) All actors are restarted when the system boots
    D) One actor handles all types of messages

Q4: Why is the request-response pattern harder in the actor model
    compared to shared-state concurrency?
    A) Actors cannot return values at all
    B) Each actor runs on a separate machine so responses are lost
    C) The caller must send a message and wait for an asynchronous reply
       (e.g., via a future or reply queue), adding complexity
    D) The actor model does not support bidirectional communication

Q5: Which Python module is structurally closest to the actor model?
    A) threading (threads share the same address space)
    B) asyncio (all coroutines share the same memory)
    C) multiprocessing (separate memory per process, communicate via queues)
    D) concurrent.futures (abstracts over threads and processes)

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  Actors process messages ONE AT A TIME.  No internal concurrency.
        This sequential processing is what eliminates data races.
Q2 = B  The whole point: no shared mutable state means no data races
        by construction.  Actors are not necessarily faster (often
        slower due to message overhead), but correctness is easier.
Q3 = B  One-for-all: if any child crashes, the supervisor restarts
        all children.  Used when children have interdependent state.
Q4 = C  In shared state, you call a function and get a return value.
        With actors, you must send a message, then separately receive
        the reply -- this is fundamentally asynchronous.
Q5 = C  multiprocessing gives each process its own address space
        (private state) and communication happens via Queues or Pipes
        (message passing).  This is structurally actor-like.
"""

import threading
import queue
import asyncio
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# Base Actor class (provided -- use this in your exercises)
# =============================================================================

class ThreadedActor(threading.Thread):
    """Base threaded actor with an inbox queue."""

    def __init__(self, name="actor"):
        super().__init__(daemon=True, name=name)
        self.inbox = queue.Queue()

    def send(self, message):
        self.inbox.put(message)

    def run(self):
        while True:
            msg = self.inbox.get()
            if msg is None:  # poison pill
                break
            self.handle(msg)

    def handle(self, msg):
        raise NotImplementedError


# =============================================================================
# EXERCISE 1: Word-Count Actor
# =============================================================================
def exercise_1_word_count_actor():
    """
    TODO:
    Build a WordCountActor (subclass of ThreadedActor) that maintains a
    private dictionary mapping words to their counts.

    The actor handles two message types (use dicts for messages):

      {"type": "count", "text": "some text here"}
        - Split text on whitespace, convert to lowercase
        - Increment the count for each word in the private dict

      {"type": "query", "word": "hello", "reply": <queue.Queue>}
        - Look up the word (lowercase) in the dict
        - Put the count (int, 0 if not found) into the reply queue

    Steps:
      1. Create the actor and start it
      2. Send these texts (as "count" messages):
         - "the cat sat on the mat"
         - "the dog sat on the log"
         - "the cat and the dog"
      3. Query the counts for: "the", "cat", "dog", "sat", "fish"
      4. Shut down the actor (send None)

    Return: dict mapping each queried word to its count
            Expected: {"the": 6, "cat": 2, "dog": 2, "sat": 2, "fish": 0}
    """
    pass


# =============================================================================
# EXERCISE 2: Async Actor Ring
# =============================================================================
def exercise_2_async_actor_ring():
    """
    TODO:
    Build an async actor ring: N actors arranged in a circle.

    Each RingActor:
      - Knows its name and its "next" actor (set after creation)
      - Handles messages: {"token": int, "ttl": int}
      - When it receives a token:
          * If ttl <= 0: print that the token has completed its journey
            and set a done_event (asyncio.Event)
          * Otherwise: print its name and the token value, decrement ttl,
            and forward the message to the next actor

    Steps:
      1. Create 5 RingActors: A -> B -> C -> D -> E -> A (circular)
      2. Inject a token with ttl=12 into actor A
      3. The token should travel around the ring, visiting 12 actors
         before stopping (completing 2+ full rounds)
      4. Use asyncio.run() to drive the event loop

    Print output should show the token moving through the ring.
    Return: the name of the actor where the token stopped
    """
    pass


# =============================================================================
# EXERCISE 3: Supervised Actor
# =============================================================================
def exercise_3_supervised_actor():
    """
    TODO:
    Build a supervisor that automatically restarts a crashing worker.

    CrashyActor (provided behavior):
      - Maintains a counter (private state, starts at 0)
      - On each "tick" message: increments counter
      - Crashes (raises exception) when counter hits a multiple of 4
      - On "get_count" message: puts the counter into a reply queue

    SimpleSupervisor:
      - Manages one CrashyActor instance
      - When the actor crashes, it:
          1. Logs the crash
          2. Creates a NEW actor instance (state resets to 0)
          3. Continues forwarding messages to the new instance
      - Tracks total restart count
      - Stops after max_restarts (e.g., 5)

    Steps:
      1. Create the supervisor with max_restarts=5
      2. Send 20 "tick" messages through the supervisor
      3. After all messages, query the actor's counter
      4. Shut down

    Return: dict {"restarts": int, "final_count": int,
                  "messages_sent": 20}

    Hint: The supervisor should wrap the actor's handle() method in a
    try/except, similar to Demo 3 in the content file.
    """
    pass


# =============================================================================
# EXERCISE 4: Shared-State to Actor Conversion
# =============================================================================
def exercise_4_shared_to_actor():
    """
    TODO:
    Convert a shared-state counter to an actor-based counter and compare.

    Part A -- Shared-State Counter (given, fill in the blanks):
      - 4 threads, each incrementing a shared counter 50_000 times
      - Use a threading.Lock to protect the counter
      - Time the operation

    Part B -- Actor-Based Counter:
      - Build a CounterActor that handles:
          {"type": "increment"}  -> increments internal counter
          {"type": "get", "reply": <queue.Queue>}  -> returns count
      - 4 threads each send 50_000 "increment" messages to the actor
      - Time the operation (including waiting for all messages to process)

    Compare:
      - Both should produce count = 200_000 (4 * 50_000)
      - Report timing for each approach

    Return: dict {"shared_count": int, "shared_ms": float,
                  "actor_count": int, "actor_ms": float}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_word_count_actor():
    class WordCountActor(ThreadedActor):
        def __init__(self):
            super().__init__(name="word-counter")
            self._counts = {}  # private state

        def handle(self, msg):
            if msg["type"] == "count":
                for word in msg["text"].lower().split():
                    self._counts[word] = self._counts.get(word, 0) + 1
            elif msg["type"] == "query":
                word = msg["word"].lower()
                count = self._counts.get(word, 0)
                msg["reply"].put(count)

    actor = WordCountActor()
    actor.start()

    # Send texts
    texts = [
        "the cat sat on the mat",
        "the dog sat on the log",
        "the cat and the dog",
    ]
    for text in texts:
        actor.send({"type": "count", "text": text})

    # Query words
    query_words = ["the", "cat", "dog", "sat", "fish"]
    results = {}
    for word in query_words:
        reply = queue.Queue()
        actor.send({"type": "query", "word": word, "reply": reply})
        results[word] = reply.get(timeout=1)

    actor.send(None)
    actor.join(timeout=1)

    print(f"[Solution 1] Word counts: {results}")
    print(f"  Expected: the=6, cat=2, dog=2, sat=2, fish=0")
    return results


def solution_2_async_actor_ring():
    class RingActor:
        def __init__(self, name):
            self.name = name
            self.inbox = asyncio.Queue()
            self.next_actor = None
            self.stopped_here = False

        async def send(self, msg):
            await self.inbox.put(msg)

        async def run(self, done_event):
            while True:
                msg = await self.inbox.get()
                if msg is None:
                    break
                if msg["ttl"] <= 0:
                    print(f"  [{self.name}] Token {msg['token']} "
                          f"completed its journey here!")
                    self.stopped_here = True
                    done_event.set()
                else:
                    print(f"  [{self.name}] Passing token {msg['token']} "
                          f"(ttl={msg['ttl']})")
                    await self.next_actor.send({
                        "token": msg["token"],
                        "ttl": msg["ttl"] - 1,
                    })

    async def _run():
        done = asyncio.Event()

        # Create 5 actors
        names = ["A", "B", "C", "D", "E"]
        actors = [RingActor(n) for n in names]

        # Wire the ring: A->B->C->D->E->A
        for i in range(len(actors)):
            actors[i].next_actor = actors[(i + 1) % len(actors)]

        # Start all actors
        tasks = [asyncio.create_task(a.run(done)) for a in actors]

        # Inject token at actor A with ttl=12
        await actors[0].send({"token": 42, "ttl": 12})

        # Wait for token to finish
        await asyncio.wait_for(done.wait(), timeout=5)

        # Find where it stopped
        stopped_at = None
        for a in actors:
            if a.stopped_here:
                stopped_at = a.name

        # Shutdown all actors
        for a in actors:
            await a.send(None)
        await asyncio.gather(*tasks)

        return stopped_at

    result = asyncio.run(_run())
    print(f"\n  [Solution 2] Token stopped at actor: {result}")
    print(f"  (ttl=12, ring size=5: A->B->C->D->E->A->B->C->D->E->A->B->C)")
    print(f"  Expected: actor C (index 12 % 5 = 2 -> C)")
    return result


def solution_3_supervised_actor():
    class CrashyActor(ThreadedActor):
        def __init__(self):
            super().__init__(name="crashy")
            self._count = 0
            self._crash_event = threading.Event()
            self._crash_error = [None]

        def handle(self, msg):
            try:
                if msg["type"] == "tick":
                    self._count += 1
                    if self._count % 4 == 0:
                        raise RuntimeError(
                            f"Crash at count={self._count}"
                        )
                    print(f"  [crashy] tick -> count={self._count}")
                elif msg["type"] == "get_count":
                    msg["reply"].put(self._count)
            except Exception as e:
                self._crash_error[0] = e
                self._crash_event.set()
                print(f"  [crashy] CRASHED: {e}")

    class SimpleSupervisor:
        def __init__(self, max_restarts=5):
            self.max_restarts = max_restarts
            self.restart_count = 0
            self._worker = None

        def _start_worker(self):
            self._worker = CrashyActor()
            self._worker.start()

        def start(self):
            self._start_worker()

        def send(self, msg):
            self._worker.send(msg)
            # Give it time to process
            time.sleep(0.01)
            # Check if crashed
            if self._worker._crash_event.is_set():
                self.restart_count += 1
                print(f"  [supervisor] Restarting "
                      f"(#{self.restart_count}): "
                      f"{self._worker._crash_error[0]}")
                if self.restart_count > self.max_restarts:
                    print(f"  [supervisor] Max restarts exceeded!")
                    return False
                self._worker.send(None)
                self._worker.join(timeout=1)
                self._start_worker()
            return True

        def shutdown(self):
            self._worker.send(None)
            self._worker.join(timeout=1)

    sup = SimpleSupervisor(max_restarts=5)
    sup.start()

    messages_sent = 20
    for i in range(messages_sent):
        ok = sup.send({"type": "tick"})
        if not ok:
            break

    # Query final count
    reply = queue.Queue()
    sup.send({"type": "get_count", "reply": reply})
    final_count = reply.get(timeout=1)

    sup.shutdown()

    result = {
        "restarts": sup.restart_count,
        "final_count": final_count,
        "messages_sent": messages_sent,
    }
    print(f"\n  [Solution 3] Restarts: {sup.restart_count}, "
          f"Final count: {final_count}")
    print(f"  The actor's counter resets on each restart because the")
    print(f"  supervisor creates a fresh instance (clean state).")
    return result


def solution_4_shared_to_actor():
    NUM_INCREMENTS = 50_000
    NUM_WORKERS = 4
    TOTAL = NUM_INCREMENTS * NUM_WORKERS

    # --- Part A: Shared state with lock ---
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

    # --- Part B: Actor-based counter ---
    class CounterActor(ThreadedActor):
        def __init__(self):
            super().__init__(name="counter")
            self._count = 0
            self._target = 0
            self._done = threading.Event()

        def handle(self, msg):
            if msg["type"] == "increment":
                self._count += 1
                if self._count >= self._target:
                    self._done.set()
            elif msg["type"] == "get":
                msg["reply"].put(self._count)

    counter = CounterActor()
    counter._target = TOTAL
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

    counter._done.wait(timeout=10)
    actor_ms = (time.perf_counter() - t0) * 1000

    reply = queue.Queue()
    counter.send({"type": "get", "reply": reply})
    actor_count = reply.get(timeout=1)
    counter.send(None)
    counter.join(timeout=1)

    result = {
        "shared_count": shared_counter[0],
        "shared_ms": round(shared_ms, 1),
        "actor_count": actor_count,
        "actor_ms": round(actor_ms, 1),
    }

    print(f"[Solution 4] Shared State vs Actor Counter:")
    print(f"  Shared (lock): {shared_ms:7.1f} ms  count={shared_counter[0]}")
    print(f"  Actor (queue): {actor_ms:7.1f} ms  count={actor_count}")
    print(f"  Expected count for both: {TOTAL}")
    print(f"\n  The actor approach is typically slower because each increment")
    print(f"  requires putting a dict into a queue and dequeuing it.  But")
    print(f"  the actor code has ZERO locks -- correctness is guaranteed")
    print(f"  by the single-threaded message processing loop.")
    return result


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 69 Exercises -- The Actor Model")
    print("=" * 60)

    print("\n--- Solution 1: Word-Count Actor ---")
    solution_1_word_count_actor()

    print("\n--- Solution 2: Async Actor Ring ---")
    solution_2_async_actor_ring()

    print("\n--- Solution 3: Supervised Actor ---")
    solution_3_supervised_actor()

    print("\n--- Solution 4: Shared-State to Actor Conversion ---")
    solution_4_shared_to_actor()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
