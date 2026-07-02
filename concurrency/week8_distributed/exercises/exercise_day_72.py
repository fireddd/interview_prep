"""
Exercise -- Day 72: Event-Driven Architecture and Message Queue Patterns

Build core event-driven components from scratch: a pub/sub broker with
wildcard subscriptions, a partitioned work queue with key-based routing,
a consumer with dead letter queue support, and an append-only event
sourcing log with replay.

Concepts covered:
    - Publish-subscribe with wildcard topic matching (fan-out)
    - Partitioned message routing by key hash (Kafka-style)
    - Retry strategies and dead letter queues for failed messages
    - Event sourcing with append-only logs and snapshot replay

All implementations use only the Python standard library.
"""

import threading, queue, time, hashlib, fnmatch
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

# ---- Quiz ----------------------------------------------------------------
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


QUIZ = [
    {"question": "1. What is the key difference between pub/sub and a work queue?",
     "options": {"A": "Pub/sub is faster than a work queue",
                 "B": "In pub/sub every subscriber gets every message; in a work queue each message goes to exactly one consumer",
                 "C": "Work queues support topics but pub/sub does not",
                 "D": "Pub/sub requires a broker but work queues do not"},
     "answer": "B",
     "explanation": "Pub/sub fans out (1 message -> N subscribers). Work queues load-balance (each message -> 1 consumer)."},
    {"question": "2. In Kafka-style partitioning, what determines which partition a message goes to?",
     "options": {"A": "The message timestamp",
                 "B": "Round-robin assignment by the broker",
                 "C": "A hash of the partition key modulo the partition count",
                 "D": "The consumer group ID"},
     "answer": "C",
     "explanation": "The partition key is hashed and the result mod N selects the partition, ensuring same key -> same partition."},
    {"question": "3. Why is ordering only guaranteed WITHIN a partition, not ACROSS partitions?",
     "options": {"A": "Partitions are on different disks and disk speeds vary",
                 "B": "Different partitions can be consumed by different consumers in parallel, so interleaving is possible",
                 "C": "Messages in different partitions have different schemas",
                 "D": "The broker randomly shuffles cross-partition messages"},
     "answer": "B",
     "explanation": "Each partition is consumed independently, so processing times vary and cross-partition order is not preserved."},
    {"question": "4. What problem does a dead letter queue solve?",
     "options": {"A": "It speeds up message processing by caching results",
                 "B": "It prevents poison messages from blocking the main queue by capturing permanently failed messages",
                 "C": "It provides encryption for sensitive messages",
                 "D": "It compresses messages to save storage space"},
     "answer": "B",
     "explanation": "Without a DLQ, a message that always fails would be retried forever, blocking all subsequent messages."},
    {"question": "5. Which real-world system supports consumer-controlled replay from any offset?",
     "options": {"A": "RabbitMQ",
                 "B": "AWS SQS",
                 "C": "Apache Kafka",
                 "D": "Redis Pub/Sub"},
     "answer": "C",
     "explanation": "Kafka stores messages in a persistent log; consumers track their own offset and can replay from any position."},
]

# ---- Shared helpers -------------------------------------------------------

@dataclass
class Event:
    topic: str
    key: Optional[str]
    payload: Any
    event_id: str = ""
    timestamp: float = 0.0

    def __post_init__(self):
        if not self.event_id:
            self.event_id = hashlib.md5(
                f"{self.topic}-{self.key}-{time.monotonic()}".encode()
            ).hexdigest()[:8]
        if not self.timestamp:
            self.timestamp = time.time()

# ---- Exercise 1: Pub/Sub with Wildcard Subscriptions ---------------------

def exercise_1_wildcard_pubsub():
    """
    Build a WildcardPubSub broker that supports glob-style topic matching.

    Requirements:
        __init__():
            self._subscribers: dict mapping pattern (str) -> list of queues
            self._lock: threading.Lock

        subscribe(pattern: str) -> queue.Queue
            Register interest in a topic pattern. The pattern may contain
            wildcards: "orders.*" matches "orders.created", "orders.shipped".
            Use fnmatch.fnmatch for matching.
            Return a queue.Queue that will receive matching events.

        publish(topic: str, payload: Any)
            Create an Event(topic=topic, key=None, payload=payload).
            Iterate ALL registered patterns. For each pattern that
            fnmatch.fnmatch(topic, pattern) matches, put the event
            into every queue subscribed to that pattern.

    Return: an instance of WildcardPubSub

    Example:
        broker = exercise_1_wildcard_pubsub()
        q = broker.subscribe("orders.*")
        broker.publish("orders.created", {"id": 1})
        event = q.get(timeout=1)
        assert event.payload == {"id": 1}
    """
    raise NotImplementedError("Complete exercise_1_wildcard_pubsub")

# ---- Exercise 2: Partitioned Work Queue ----------------------------------

def exercise_2_partitioned_queue():
    """
    Implement a PartitionedQueue with configurable partition count
    and key-based routing.

    Requirements:
        __init__(num_partitions: int):
            self.num_partitions = num_partitions
            self.partitions: list of num_partitions queue.Queue objects

        send(key: str, value: Any) -> int
            Hash the key (use hash(key) % self.num_partitions) to pick
            a partition. Put an Event(topic="work", key=key, payload=value)
            into that partition's queue. Return the partition index.

        consume_partition(partition_id: int, timeout: float = 0.5) -> Optional[Event]
            Get the next event from the given partition.
            Return None on timeout.

        partition_sizes() -> List[int]
            Return a list of the approximate size of each partition queue.

    Return: an instance of PartitionedQueue

    Example:
        pq = exercise_2_partitioned_queue()
        p = pq.send("user-42", {"action": "click"})  # returns partition index
        event = pq.consume_partition(p, timeout=1)
        assert event.key == "user-42"
    """
    raise NotImplementedError("Complete exercise_2_partitioned_queue")

# ---- Exercise 3: Consumer with DLQ Support -------------------------------

def exercise_3_dlq_consumer():
    """
    Implement a DLQConsumer that retries failed messages and moves
    permanently failed ones to a dead letter queue.

    Requirements:
        __init__(process_fn: Callable[[Event], Any], max_retries: int = 3):
            self.process_fn = process_fn
            self.max_retries = max_retries
            self.input_queue = queue.Queue()
            self.dead_letter_queue = queue.Queue()
            self.results: list = []  (thread-safe appends via lock)
            self._lock = threading.Lock()
            self._stop = threading.Event()

        submit(event: Event):
            Put (event, 0) onto self.input_queue (event, retry_count).

        run():
            Loop until self._stop is set:
              - Get (event, retries) from input_queue (timeout=0.2).
              - Call self.process_fn(event).
              - On success: append (event.event_id, result) to self.results.
              - On exception:
                  retries += 1
                  if retries < max_retries: re-enqueue (event, retries)
                  else: put (event, str(exception)) onto dead_letter_queue.

        start() -> threading.Thread:
            Start self.run in a daemon thread. Return the thread.

        stop():
            Set self._stop.

    Return: an instance of DLQConsumer (with a process_fn that raises
            ValueError on events whose payload contains "bad", otherwise
            returns f"ok-{event.event_id}").

    Example:
        consumer = exercise_3_dlq_consumer()
        t = consumer.start()
        consumer.submit(Event(topic="t", key="k", payload="good data"))
        consumer.submit(Event(topic="t", key="k", payload="bad data"))
        time.sleep(2)
        consumer.stop(); t.join(timeout=2)
        # results should have the good event, DLQ should have the bad one
    """
    raise NotImplementedError("Complete exercise_3_dlq_consumer")

# ---- Exercise 4: Event Sourcing Log -------------------------------------

def exercise_4_event_sourcing():
    """
    Build an EventStore: an append-only event log with replay capability.

    Requirements:
        __init__():
            self._log: list of Event (append-only)
            self._lock: threading.Lock
            self._version: int = 0  (incremented on each append)

        append(topic: str, key: str, payload: Any) -> int
            Create an Event and append it to self._log.
            Increment self._version. Return the new version number.

        replay(from_version: int = 0, key_filter: Optional[str] = None) -> List[Event]
            Return events from the log starting at from_version (0-based index).
            If key_filter is provided, only include events whose key matches.
            Must NOT modify the internal log.

        snapshot(key: str, reducer: Callable[[Any, Event], Any], initial: Any) -> Any
            Replay all events for the given key and fold them through
            the reducer: state = reducer(state, event) for each event.
            Return the final state.

        current_version() -> int:
            Return self._version.

    Return: an instance of EventStore

    Example:
        store = exercise_4_event_sourcing()
        store.append("account", "acct-1", {"action": "deposit", "amount": 100})
        store.append("account", "acct-1", {"action": "withdraw", "amount": 30})
        events = store.replay(key_filter="acct-1")
        assert len(events) == 2

        def balance_reducer(balance, event):
            if event.payload["action"] == "deposit":
                return balance + event.payload["amount"]
            return balance - event.payload["amount"]
        assert store.snapshot("acct-1", balance_reducer, 0) == 70
    """
    raise NotImplementedError("Complete exercise_4_event_sourcing")

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_wildcard_pubsub():
    class WildcardPubSub:
        def __init__(self):
            self._subscribers: Dict[str, List[queue.Queue]] = defaultdict(list)
            self._lock = threading.Lock()
        def subscribe(self, pattern: str) -> queue.Queue:
            mailbox = queue.Queue()
            with self._lock:
                self._subscribers[pattern].append(mailbox)
            return mailbox
        def publish(self, topic: str, payload: Any):
            event = Event(topic=topic, key=None, payload=payload)
            with self._lock:
                for pattern, mailboxes in self._subscribers.items():
                    if fnmatch.fnmatch(topic, pattern):
                        for mb in mailboxes:
                            mb.put(event)
    return WildcardPubSub()

def solution_2_partitioned_queue():
    class PartitionedQueue:
        def __init__(self, num_partitions: int):
            self.num_partitions = num_partitions
            self.partitions: List[queue.Queue] = [
                queue.Queue() for _ in range(num_partitions)
            ]
        def send(self, key: str, value: Any) -> int:
            p = hash(key) % self.num_partitions
            self.partitions[p].put(
                Event(topic="work", key=key, payload=value)
            )
            return p
        def consume_partition(self, partition_id: int,
                              timeout: float = 0.5) -> Optional[Event]:
            try:
                return self.partitions[partition_id].get(timeout=timeout)
            except queue.Empty:
                return None
        def partition_sizes(self) -> List[int]:
            return [p.qsize() for p in self.partitions]
    return PartitionedQueue(num_partitions=4)

def solution_3_dlq_consumer():
    def process_fn(event: Event) -> str:
        if "bad" in str(event.payload):
            raise ValueError(f"Cannot process: {event.payload}")
        return f"ok-{event.event_id}"

    class DLQConsumer:
        def __init__(self, fn: Callable, max_retries: int = 3):
            self.process_fn = fn
            self.max_retries = max_retries
            self.input_queue: queue.Queue = queue.Queue()
            self.dead_letter_queue: queue.Queue = queue.Queue()
            self.results: List[Tuple[str, Any]] = []
            self._lock = threading.Lock()
            self._stop = threading.Event()
        def submit(self, event: Event):
            self.input_queue.put((event, 0))
        def run(self):
            while not self._stop.is_set():
                try:
                    event, retries = self.input_queue.get(timeout=0.2)
                except queue.Empty:
                    continue
                try:
                    result = self.process_fn(event)
                    with self._lock:
                        self.results.append((event.event_id, result))
                except Exception as exc:
                    retries += 1
                    if retries < self.max_retries:
                        self.input_queue.put((event, retries))
                    else:
                        self.dead_letter_queue.put((event, str(exc)))
        def start(self) -> threading.Thread:
            t = threading.Thread(target=self.run, daemon=True)
            t.start()
            return t
        def stop(self):
            self._stop.set()
    return DLQConsumer(process_fn)

def solution_4_event_sourcing():
    class EventStore:
        def __init__(self):
            self._log: List[Event] = []
            self._lock = threading.Lock()
            self._version: int = 0
        def append(self, topic: str, key: str, payload: Any) -> int:
            event = Event(topic=topic, key=key, payload=payload)
            with self._lock:
                self._log.append(event)
                self._version += 1
                return self._version
        def replay(self, from_version: int = 0,
                   key_filter: Optional[str] = None) -> List[Event]:
            with self._lock:
                events = self._log[from_version:]
            if key_filter is not None:
                events = [e for e in events if e.key == key_filter]
            return events
        def snapshot(self, key: str, reducer: Callable[[Any, Event], Any],
                     initial: Any) -> Any:
            events = self.replay(key_filter=key)
            state = initial
            for event in events:
                state = reducer(state, event)
            return state
        def current_version(self) -> int:
            with self._lock:
                return self._version
    return EventStore()

# ===========================================================================
# Main
# ===========================================================================

if __name__ == "__main__":
    # Quiz
    print("=" * 60, "\nQUIZ\n" + "=" * 60)
    for q in QUIZ:
        print(f"\n{q['question']}")
        for k, v in q["options"].items():
            print(f"  {k}. {v}")
        print(f"  --> {q['answer']}: {q['explanation']}")

    # Exercise 1 -- Wildcard Pub/Sub
    print("\n" + "=" * 60, "\nExercise 1 -- Wildcard Pub/Sub\n" + "=" * 60)
    broker = solution_1_wildcard_pubsub()
    q_orders = broker.subscribe("orders.*")
    q_all = broker.subscribe("*")
    q_exact = broker.subscribe("orders.created")
    broker.publish("orders.created", {"id": 1})
    broker.publish("orders.shipped", {"id": 2})
    broker.publish("payments.received", {"id": 1, "amount": 100})
    time.sleep(0.1)
    orders_msgs = []
    while not q_orders.empty():
        orders_msgs.append(q_orders.get())
    all_msgs = []
    while not q_all.empty():
        all_msgs.append(q_all.get())
    exact_msgs = []
    while not q_exact.empty():
        exact_msgs.append(q_exact.get())
    assert len(orders_msgs) == 2, f"Expected 2 orders.* msgs, got {len(orders_msgs)}"
    assert len(all_msgs) == 3, f"Expected 3 *.* msgs, got {len(all_msgs)}"
    assert len(exact_msgs) == 1, f"Expected 1 exact msg, got {len(exact_msgs)}"
    print(f"'orders.*' received {len(orders_msgs)} messages -- OK")
    print(f"'*' received {len(all_msgs)} messages -- OK")
    print(f"'orders.created' received {len(exact_msgs)} message -- OK")

    # Exercise 2 -- Partitioned Queue
    print("\n" + "=" * 60, "\nExercise 2 -- Partitioned Queue\n" + "=" * 60)
    pq = solution_2_partitioned_queue()
    keys = ["alice", "bob", "charlie", "alice", "bob", "diana"]
    partitions_used = {}
    for k in keys:
        p = pq.send(k, {"user": k, "action": "click"})
        if k not in partitions_used:
            partitions_used[k] = p
        assert partitions_used[k] == p, f"Key {k} routed inconsistently"
    print(f"Sent {len(keys)} messages across {pq.num_partitions} partitions")
    print(f"Partition sizes: {pq.partition_sizes()}")
    for k, p in sorted(partitions_used.items()):
        print(f"  {k} -> partition {p}")
    # Drain one partition
    p_alice = partitions_used["alice"]
    alice_events = []
    while True:
        ev = pq.consume_partition(p_alice, timeout=0.1)
        if ev is None:
            break
        if ev.key == "alice":
            alice_events.append(ev)
    assert len(alice_events) == 2
    print(f"Consumed {len(alice_events)} alice events from partition {p_alice} -- OK")

    # Exercise 3 -- DLQ Consumer
    print("\n" + "=" * 60, "\nExercise 3 -- DLQ Consumer\n" + "=" * 60)
    consumer = solution_3_dlq_consumer()
    t = consumer.start()
    consumer.submit(Event(topic="t", key="k1", payload="good data"))
    consumer.submit(Event(topic="t", key="k2", payload="also good"))
    consumer.submit(Event(topic="t", key="k3", payload="bad data here"))
    consumer.submit(Event(topic="t", key="k4", payload="really bad stuff"))
    time.sleep(2)
    consumer.stop()
    t.join(timeout=2)
    assert len(consumer.results) == 2, f"Expected 2 results, got {len(consumer.results)}"
    dlq_count = consumer.dead_letter_queue.qsize()
    assert dlq_count == 2, f"Expected 2 in DLQ, got {dlq_count}"
    print(f"Successful: {len(consumer.results)} -- OK")
    print(f"Dead letter queue: {dlq_count} -- OK")

    # Exercise 4 -- Event Sourcing
    print("\n" + "=" * 60, "\nExercise 4 -- Event Sourcing Log\n" + "=" * 60)
    store = solution_4_event_sourcing()
    v1 = store.append("account", "acct-1", {"action": "deposit", "amount": 100})
    v2 = store.append("account", "acct-1", {"action": "deposit", "amount": 50})
    v3 = store.append("account", "acct-2", {"action": "deposit", "amount": 200})
    v4 = store.append("account", "acct-1", {"action": "withdraw", "amount": 30})
    assert store.current_version() == 4
    print(f"Appended 4 events, version={store.current_version()} -- OK")

    all_events = store.replay()
    assert len(all_events) == 4
    acct1_events = store.replay(key_filter="acct-1")
    assert len(acct1_events) == 3
    partial = store.replay(from_version=2)
    assert len(partial) == 2
    print(f"replay(all)={len(all_events)}, replay(acct-1)={len(acct1_events)}, "
          f"replay(from_version=2)={len(partial)} -- OK")

    def balance_reducer(balance, event):
        if event.payload["action"] == "deposit":
            return balance + event.payload["amount"]
        return balance - event.payload["amount"]

    balance1 = store.snapshot("acct-1", balance_reducer, 0)
    balance2 = store.snapshot("acct-2", balance_reducer, 0)
    assert balance1 == 120, f"Expected 120, got {balance1}"
    assert balance2 == 200, f"Expected 200, got {balance2}"
    print(f"acct-1 balance: {balance1} (100+50-30) -- OK")
    print(f"acct-2 balance: {balance2} -- OK")

    print("\nAll exercises verified successfully.")
