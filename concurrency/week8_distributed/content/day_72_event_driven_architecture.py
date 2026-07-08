"""
Day 72: Event-Driven Architecture and Message Queue Patterns
=============================================================

Topics Covered:
    pub/sub, competing consumers, partitioned consumption,
    dead letter queues, ordering guarantees, message brokers

Event-driven architecture (EDA) flips the traditional request-response
model. Instead of service A calling service B directly, service A
emits an event ("order placed"), and any interested service reacts
to it independently. The producer has no idea who -- or how many --
consumers exist.

1. Event-Driven Architecture Overview
--------------------------------------
In request-response, the caller blocks until the callee responds.
Coupling is tight: the caller must know who to call, where it lives,
and what API it exposes. In EDA, producers fire events into a broker
and move on. Consumers subscribe to the events they care about.

    REQUEST-RESPONSE                  EVENT-DRIVEN
    +-----------+                     +-----------+
    | Service A |--request-->         | Service A |--event-->
    |           |<--response-+        |           |          +----------+
    +-----------+            |        +-----------+          |  BROKER  |
                             |                               +----+-----+
                      +-----------+                 +------+      |      +------+
                      | Service B |                 | Svc B|<-----+----->| Svc C|
                      +-----------+                 +------+             +------+

Benefits of EDA:
    - LOOSE COUPLING: producers and consumers evolve independently.
      Add a new consumer without touching the producer.
    - INDEPENDENT SCALING: a slow consumer can scale out without
      affecting the producer or other consumers.
    - TEMPORAL DECOUPLING: the producer and consumer do not need to
      be running at the same time. The broker buffers events.
    - RESILIENCE: if a consumer crashes, events are retained in the
      broker and processed when the consumer recovers.

2. Pub/Sub Pattern (Publish-Subscribe)
---------------------------------------
Publishers send messages to named topics (or channels). Subscribers
register interest in one or more topics. Every subscriber to a topic
receives every message on that topic -- this is fan-out delivery.

    Publisher                  Broker                  Subscribers
    +-------+                 +------+
    | Pub 1 |--"orders"------>|      |-------> Sub A (orders)
    +-------+                 |      |-------> Sub B (orders)
                              |      |
    +-------+                 |      |
    | Pub 2 |--"payments"---->|      |-------> Sub C (payments)
    +-------+                 +------+-------> Sub A (payments)

    Key property: every subscriber gets a COPY of the message.
    Use case: notifications, event logging, cache invalidation.

3. Competing Consumers (Work Queue)
------------------------------------
Multiple consumers share a single queue. Each message is delivered
to exactly ONE consumer -- the broker load-balances across them.

    Producer --> [ Q U E U E ] --> Consumer 1 (gets msg 1, 4, 7...)
                                --> Consumer 2 (gets msg 2, 5, 8...)
                                --> Consumer 3 (gets msg 3, 6, 9...)

    Key property: each message processed ONCE by one consumer.
    Use case: CPU-intensive tasks, order processing, image resizing.

    Difference from pub/sub:
      Pub/Sub  = fan-out   (1 message -> N consumers)
      WorkQueue = fan-in   (N messages -> spread across N consumers)

4. Partitioned Consumption (Kafka-Style)
-----------------------------------------
A topic is divided into N partitions. Each message has a partition
key (e.g., user_id). The key determines which partition receives
the message (key hash mod N). Within a consumer group, each
partition is assigned to exactly one consumer.

    Topic "orders" with 4 partitions:

    msg(user=A) --hash--> P0 ---> Consumer-0
    msg(user=B) --hash--> P1 ---> Consumer-0
    msg(user=C) --hash--> P2 ---> Consumer-1
    msg(user=D) --hash--> P3 ---> Consumer-1

    +-----------+-----------+-----------+-----------+
    |  Part 0   |  Part 1   |  Part 2   |  Part 3   |
    | user A,E  | user B,F  | user C,G  | user D,H  |
    +-----------+-----------+-----------+-----------+
         |            |           |            |
         +-----+------+           +------+-----+
               |                         |
          Consumer-0                Consumer-1

    Key guarantees:
      - Messages with the SAME key always go to the SAME partition.
      - Ordering within a partition is PRESERVED.
      - Ordering across partitions is NOT guaranteed.
      - Adding consumers (up to partition count) increases parallelism.

5. Dead Letter Queues (DLQ)
----------------------------
A dead letter queue captures messages that could not be processed
after a configurable number of retries. Without a DLQ, a "poison"
message (one that always fails) blocks the queue forever.

    Main Queue                        Consumer
    +--------+     dequeue            +-------+
    | msg A  | ------------------->   |       |---> FAIL (attempt 1)
    | msg B  |     re-enqueue         |       |---> FAIL (attempt 2)
    | msg C  |     re-enqueue         |       |---> FAIL (attempt 3 = max)
    +--------+                        +-------+
                                          |
                                          v
                                   +-----------+
                                   |    DLQ    |
                                   | (inspect, |
                                   |  alert,   |
                                   |  replay)  |
                                   +-----------+

6. Ordering Guarantees
-----------------------
    TOTAL ORDER: every consumer sees every message in the same global
    order. Simple but limits throughput to a single consumer.

    PARTIAL ORDER (per-key): messages with the same key are ordered
    relative to each other, but messages with different keys may
    interleave freely. This is the Kafka model -- it allows
    parallelism while guaranteeing per-entity consistency.

    +-----------------------------------------------------------+
    |  Guarantee    |  Throughput  |  Parallelism  |  Use case   |
    |  Total order  |  Low         |  1 consumer   |  Audit log  |
    |  Per-key      |  High        |  N consumers  |  Most apps  |
    |  No order     |  Highest     |  Unlimited    |  Analytics  |
    +-----------------------------------------------------------+

7. Real-World Systems (Conceptual)
-----------------------------------
    KAFKA: Partitioned append-only log. Persistent storage. Consumers
    can replay from any offset. Best for high-throughput event streams,
    log aggregation, change data capture.

    RABBITMQ: Traditional AMQP broker. Flexible routing (direct,
    fanout, topic, headers exchanges). Best for task queues, RPC-
    style messaging, complex routing rules.

    REDIS STREAMS: Lightweight, in-memory stream with consumer
    groups. Best for real-time analytics, lightweight event-driven
    architectures when persistence is not critical.

    SQS (AWS): Fully managed queue. At-least-once delivery with
    visibility timeout. Best for decoupling cloud microservices
    when you want zero operational burden.

    INTERVIEW: "What is event-driven architecture and when would you use it?" -->
    In EDA, producers emit events ("order placed") into a broker, and
    consumers react independently.  The producer does not know who
    consumes the event.  Benefits: loose coupling (add consumers without
    touching producers), independent scaling (slow consumers scale out),
    temporal decoupling (producer and consumer need not run simultaneously),
    and resilience (broker buffers events during consumer downtime).  Use
    it when services need to react to changes asynchronously -- e.g., an
    order service emits "order_filled" and the risk, settlement, and
    reporting services each consume it independently.

    INTERVIEW: "What is the difference between pub/sub and competing consumers?" -->
    Pub/sub is fan-out: every subscriber gets a COPY of every message.
    Use case: notifications, cache invalidation, event logging.
    Competing consumers is fan-in: multiple workers share one queue and
    each message goes to exactly ONE worker -- the broker load-balances.
    Use case: CPU-intensive task processing, order execution.  Kafka
    combines both via partitioned consumer groups: within a group, each
    partition is assigned to one consumer (competing); across groups,
    every group gets every message (pub/sub).
"""

import threading
import time
import queue
import hashlib
import random
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


# ---------------------------------------------------------------------------
# Core data structures
# ---------------------------------------------------------------------------

@dataclass
class Event:
    """Represents an event in the system."""
    topic: str
    key: Optional[str]     # partition key (e.g., user_id)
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


# ---------------------------------------------------------------------------
# DEMO 1: In-Memory Pub/Sub Broker
# ---------------------------------------------------------------------------

def demo_pub_sub():
    """Demonstrates the pub/sub pattern with multiple subscribers
    each receiving every message on their subscribed topics."""

    print("=" * 60)
    print("DEMO 1: Pub/Sub Pattern (Fan-Out)")
    print("=" * 60)

    class PubSubBroker:
        """Thread-safe publish-subscribe broker."""

        def __init__(self):
            self._subscribers: Dict[str, List[queue.Queue]] = defaultdict(list)
            self._lock = threading.Lock()

        def subscribe(self, topic: str) -> queue.Queue:
            """Subscribe to a topic. Returns a queue that will receive messages."""
            mailbox = queue.Queue()
            with self._lock:
                self._subscribers[topic].append(mailbox)
            return mailbox

        def publish(self, topic: str, message: Any):
            """Publish a message to all subscribers of a topic."""
            with self._lock:
                subscribers = list(self._subscribers.get(topic, []))
            for mailbox in subscribers:
                mailbox.put(Event(topic=topic, key=None, payload=message))

    broker = PubSubBroker()
    received = defaultdict(list)
    lock = threading.Lock()

    def subscriber_worker(name: str, mailbox: queue.Queue, stop_event: threading.Event):
        """Continuously reads messages from the mailbox."""
        while not stop_event.is_set():
            try:
                event = mailbox.get(timeout=0.2)
                with lock:
                    received[name].append(event.payload)
                print(f"  [{name}] received on '{event.topic}': {event.payload}")
            except queue.Empty:
                continue

    stop = threading.Event()

    # Two subscribers to "orders", one to "payments"
    orders_q1 = broker.subscribe("orders")
    orders_q2 = broker.subscribe("orders")
    payments_q = broker.subscribe("payments")

    threads = [
        threading.Thread(target=subscriber_worker, args=("OrderLogger", orders_q1, stop), daemon=True),
        threading.Thread(target=subscriber_worker, args=("Inventory", orders_q2, stop), daemon=True),
        threading.Thread(target=subscriber_worker, args=("Billing", payments_q, stop), daemon=True),
    ]
    for t in threads:
        t.start()

    # Publish events
    broker.publish("orders", {"order_id": 1, "item": "laptop", "qty": 1})
    broker.publish("orders", {"order_id": 2, "item": "mouse", "qty": 3})
    broker.publish("payments", {"order_id": 1, "amount": 999.99})
    broker.publish("orders", {"order_id": 3, "item": "keyboard", "qty": 2})

    time.sleep(0.5)
    stop.set()
    for t in threads:
        t.join(timeout=1)

    print("\n  -- Summary --")
    for name, msgs in sorted(received.items()):
        print(f"    {name}: received {len(msgs)} message(s)")
    print(f"    Both OrderLogger and Inventory got all 3 order events (fan-out)")
    print()


# ---------------------------------------------------------------------------
# DEMO 2: Competing Consumers (Work Queue)
# ---------------------------------------------------------------------------

def demo_competing_consumers():
    """Demonstrates competing consumers where each message goes to
    exactly one consumer for load balancing."""

    print("=" * 60)
    print("DEMO 2: Competing Consumers (Work Queue)")
    print("=" * 60)

    work_queue = queue.Queue()
    processed_by = {}
    lock = threading.Lock()
    stop = threading.Event()

    def consumer(name: str):
        """Worker that competes for tasks from the shared queue."""
        while not stop.is_set():
            try:
                task_id, payload = work_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            # Simulate processing
            time.sleep(random.uniform(0.02, 0.08))
            with lock:
                processed_by[task_id] = name
            print(f"  [{name}] processed task-{task_id}: {payload}")
            work_queue.task_done()

    # Start 3 competing consumers
    workers = []
    for i in range(3):
        t = threading.Thread(target=consumer, args=(f"Worker-{i}",), daemon=True)
        t.start()
        workers.append(t)

    # Produce 12 tasks
    for i in range(12):
        work_queue.put((i, f"job-{i}"))
    print(f"  Submitted 12 tasks to work queue\n")

    work_queue.join()
    stop.set()

    # Show distribution
    from collections import Counter
    distribution = Counter(processed_by.values())
    print(f"\n  -- Distribution Across Workers --")
    for worker_name, count in sorted(distribution.items()):
        bar = "#" * count
        print(f"    {worker_name}: {count} tasks {bar}")
    print(f"    Total: {sum(distribution.values())} tasks (each processed exactly once)")
    print()


# ---------------------------------------------------------------------------
# DEMO 3: Partitioned Consumption (Kafka-Style)
# ---------------------------------------------------------------------------

def demo_partitioned_consumption():
    """Demonstrates Kafka-style partitioned consumption with partition
    key routing and per-partition ordering guarantees."""

    print("=" * 60)
    print("DEMO 3: Partitioned Consumption (Kafka-Style)")
    print("=" * 60)

    class PartitionedTopic:
        """A topic divided into N partitions. Messages are routed to
        partitions by hashing the partition key."""

        def __init__(self, name: str, num_partitions: int):
            self.name = name
            self.num_partitions = num_partitions
            self.partitions: List[queue.Queue] = [
                queue.Queue() for _ in range(num_partitions)
            ]

        def send(self, key: str, value: Any):
            """Route a message to a partition based on its key."""
            partition_id = hash(key) % self.num_partitions
            event = Event(topic=self.name, key=key, payload=value)
            self.partitions[partition_id].put(event)
            return partition_id

    class ConsumerGroup:
        """A group of consumers. Each partition is assigned to exactly
        one consumer in the group."""

        def __init__(self, topic: PartitionedTopic, num_consumers: int):
            self.topic = topic
            self.num_consumers = num_consumers
            self.consumed: Dict[str, List] = defaultdict(list)
            self._lock = threading.Lock()
            self._stop = threading.Event()
            self._threads: List[threading.Thread] = []

            # Assign partitions to consumers (round-robin)
            self.assignments: Dict[int, List[int]] = defaultdict(list)
            for p_idx in range(topic.num_partitions):
                consumer_idx = p_idx % num_consumers
                self.assignments[consumer_idx].append(p_idx)

            print(f"  Partition assignments:")
            for c_idx, parts in sorted(self.assignments.items()):
                print(f"    Consumer-{c_idx} -> partitions {parts}")
            print()

        def start(self):
            for c_idx in range(self.num_consumers):
                t = threading.Thread(
                    target=self._consumer_loop,
                    args=(c_idx,),
                    daemon=True,
                )
                t.start()
                self._threads.append(t)

        def stop(self):
            self._stop.set()
            for t in self._threads:
                t.join(timeout=1)

        def _consumer_loop(self, consumer_idx: int):
            assigned_partitions = self.assignments[consumer_idx]
            while not self._stop.is_set():
                for p_idx in assigned_partitions:
                    try:
                        event = self.topic.partitions[p_idx].get_nowait()
                    except queue.Empty:
                        continue
                    with self._lock:
                        self.consumed[f"Consumer-{consumer_idx}"].append(
                            (p_idx, event.key, event.payload)
                        )
                    print(f"  [Consumer-{consumer_idx}] partition={p_idx} "
                          f"key={event.key} -> {event.payload}")
                time.sleep(0.01)

    # Create a topic with 4 partitions
    topic = PartitionedTopic("user-events", num_partitions=4)

    # 2 consumers in the group
    group = ConsumerGroup(topic, num_consumers=2)
    group.start()

    # Produce events for different users
    users = ["alice", "bob", "charlie", "diana", "alice", "bob",
             "alice", "charlie", "diana", "bob"]
    actions = ["login", "view", "click", "purchase", "logout",
               "view", "click", "login", "view", "purchase"]

    print(f"  Producing {len(users)} events...\n")
    partition_log = defaultdict(list)
    for user, action in zip(users, actions):
        p = topic.send(key=user, value={"user": user, "action": action})
        partition_log[user].append(p)

    time.sleep(0.5)
    group.stop()

    # Show that same user always goes to same partition
    print(f"\n  -- Partition Routing by Key --")
    for user in sorted(set(users)):
        parts = partition_log[user]
        print(f"    user={user} -> partition {parts[0]} "
              f"(consistent: {len(set(parts)) == 1})")
    print()


# ---------------------------------------------------------------------------
# DEMO 4: Dead Letter Queue
# ---------------------------------------------------------------------------

def demo_dead_letter_queue():
    """Demonstrates a consumer with retry logic and a dead letter queue
    for messages that fail after N retries."""

    print("=" * 60)
    print("DEMO 4: Dead Letter Queue (DLQ)")
    print("=" * 60)

    main_queue = queue.Queue()
    dead_letter = queue.Queue()
    results = queue.Queue()
    stop = threading.Event()

    MAX_RETRIES = 3
    attempt_tracker: Dict[str, int] = {}
    tracker_lock = threading.Lock()

    def process_message(msg_id: str, payload: dict) -> str:
        """Processing function that fails on certain messages."""
        if payload.get("poison"):
            raise ValueError(f"Cannot process poison message {msg_id}")
        if payload.get("flaky"):
            with tracker_lock:
                attempt_tracker[msg_id] = attempt_tracker.get(msg_id, 0) + 1
                attempt = attempt_tracker[msg_id]
            if attempt < 3:
                raise RuntimeError(f"Transient failure on attempt {attempt}")
        time.sleep(0.02)
        return f"processed-{msg_id}"

    def consumer_with_dlq():
        while not stop.is_set():
            try:
                msg_id, payload, retries = main_queue.get(timeout=0.2)
            except queue.Empty:
                continue

            try:
                result = process_message(msg_id, payload)
                results.put((msg_id, result))
                print(f"  [Consumer] {msg_id}: SUCCESS (attempt {retries + 1})")
            except Exception as exc:
                retries += 1
                if retries < MAX_RETRIES:
                    backoff = 0.03 * (2 ** (retries - 1))
                    print(f"  [Consumer] {msg_id}: FAIL attempt {retries}, "
                          f"retry in {backoff:.2f}s")
                    time.sleep(backoff)
                    main_queue.put((msg_id, payload, retries))
                else:
                    print(f"  [Consumer] {msg_id}: EXHAUSTED {MAX_RETRIES} retries "
                          f"-> DLQ ({exc})")
                    dead_letter.put((msg_id, payload, str(exc)))
            finally:
                main_queue.task_done()

    t = threading.Thread(target=consumer_with_dlq, daemon=True)
    t.start()

    # Submit messages: normal, flaky (recovers), and poison (always fails)
    messages = [
        ("msg-1", {"data": "normal_order", "poison": False}),
        ("msg-2", {"data": "flaky_payment", "flaky": True}),
        ("msg-3", {"data": "poison_pill", "poison": True}),
        ("msg-4", {"data": "another_normal", "poison": False}),
    ]
    for msg_id, payload in messages:
        main_queue.put((msg_id, payload, 0))
    print(f"  Submitted {len(messages)} messages "
          f"(2 normal, 1 flaky, 1 poison)\n")

    main_queue.join()
    stop.set()
    t.join(timeout=2)

    print(f"\n  -- Results --")
    successes = []
    while not results.empty():
        successes.append(results.get())
    for msg_id, result in sorted(successes):
        print(f"    SUCCESS: {msg_id} -> {result}")

    print(f"  -- Dead Letter Queue --")
    dlq_items = []
    while not dead_letter.empty():
        dlq_items.append(dead_letter.get())
    for msg_id, payload, error in dlq_items:
        print(f"    DLQ: {msg_id} -> {error}")
    print(f"    Total in DLQ: {len(dlq_items)}")
    print()


# ---------------------------------------------------------------------------
# DEMO 5: Ordering Guarantees (Partitioned Per-Key Order)
# ---------------------------------------------------------------------------

def demo_ordering_guarantees():
    """Shows how partitioned consumption preserves per-key ordering
    while allowing parallel processing across different keys."""

    print("=" * 60)
    print("DEMO 5: Ordering Guarantees (Per-Key vs Cross-Key)")
    print("=" * 60)

    NUM_PARTITIONS = 3
    partitions: List[queue.Queue] = [queue.Queue() for _ in range(NUM_PARTITIONS)]
    consumed_order: Dict[str, List[int]] = defaultdict(list)
    lock = threading.Lock()
    stop = threading.Event()

    def partition_for_key(key: str) -> int:
        return hash(key) % NUM_PARTITIONS

    def partition_consumer(partition_id: int):
        """Processes messages from one partition in strict FIFO order."""
        while not stop.is_set():
            try:
                key, seq = partitions[partition_id].get(timeout=0.2)
            except queue.Empty:
                continue
            # Simulate variable processing time
            time.sleep(random.uniform(0.01, 0.04))
            with lock:
                consumed_order[key].append(seq)
            partitions[partition_id].task_done()

    # Start one consumer per partition (parallel processing)
    consumers = []
    for i in range(NUM_PARTITIONS):
        t = threading.Thread(target=partition_consumer, args=(i,), daemon=True)
        t.start()
        consumers.append(t)

    # Produce sequenced events for three users
    users_sequences = {
        "user-A": list(range(1, 6)),  # 1,2,3,4,5
        "user-B": list(range(1, 6)),
        "user-C": list(range(1, 6)),
    }

    print(f"  Producing 5 sequenced events for each of 3 users...\n")
    for seq_num in range(1, 6):
        for user, sequences in users_sequences.items():
            p = partition_for_key(user)
            partitions[p].put((user, seq_num))

    # Wait for all messages to be processed
    for p in partitions:
        p.join()
    stop.set()

    # Verify per-key ordering
    print(f"  -- Per-Key Order Verification --")
    all_ordered = True
    for user in sorted(consumed_order.keys()):
        order = consumed_order[user]
        is_ordered = order == sorted(order)
        status = "PRESERVED" if is_ordered else "BROKEN"
        all_ordered = all_ordered and is_ordered
        print(f"    {user}: {order} -> order {status}")

    print(f"\n  Per-key ordering preserved: {all_ordered}")
    print(f"  Cross-key interleaving: allowed (different partitions "
          f"processed in parallel)")
    print()


# ---------------------------------------------------------------------------
# DEMO 6: Real-World Systems Comparison (Printed Summary)
# ---------------------------------------------------------------------------

def demo_real_world_comparison():
    """Prints a conceptual comparison of real-world message broker systems."""

    print("=" * 60)
    print("DEMO 6: Real-World Message Brokers (Comparison)")
    print("=" * 60)

    systems = [
        {
            "name": "Apache Kafka",
            "model": "Partitioned append-only log",
            "persistence": "Disk (configurable retention)",
            "ordering": "Per-partition",
            "replay": "Yes (consumer controls offset)",
            "best_for": "High-throughput streaming, log aggregation, CDC",
        },
        {
            "name": "RabbitMQ",
            "model": "AMQP broker with exchanges and queues",
            "persistence": "Optional (durable queues)",
            "ordering": "Per-queue",
            "replay": "No (messages deleted after ack)",
            "best_for": "Task queues, RPC, complex routing rules",
        },
        {
            "name": "Redis Streams",
            "model": "In-memory stream with consumer groups",
            "persistence": "RDB/AOF snapshots",
            "ordering": "Per-stream",
            "replay": "Yes (by stream ID)",
            "best_for": "Real-time analytics, lightweight event systems",
        },
        {
            "name": "AWS SQS",
            "model": "Managed queue (Standard or FIFO)",
            "persistence": "Managed by AWS",
            "ordering": "FIFO variant only",
            "replay": "No (visibility timeout, then delete)",
            "best_for": "Cloud microservice decoupling, zero ops",
        },
    ]

    for sys in systems:
        print(f"\n  {sys['name']}")
        print(f"  {'-' * len(sys['name'])}")
        print(f"    Model:       {sys['model']}")
        print(f"    Persistence: {sys['persistence']}")
        print(f"    Ordering:    {sys['ordering']}")
        print(f"    Replay:      {sys['replay']}")
        print(f"    Best for:    {sys['best_for']}")

    print(f"""
  Decision Guide:
    Need replay / event sourcing?          -> Kafka
    Need complex routing (topic, headers)? -> RabbitMQ
    Need lightweight + low latency?        -> Redis Streams
    Want managed + zero ops?               -> SQS
    Need strict global ordering?           -> Kafka (1 partition) or SQS FIFO
    Need high fan-out?                     -> Kafka or RabbitMQ (fanout exchange)
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 60)
    print("DAY 72: EVENT-DRIVEN ARCHITECTURE AND MESSAGE QUEUE PATTERNS")
    print("*" * 60)
    print()

    demo_pub_sub()
    demo_competing_consumers()
    demo_partitioned_consumption()
    demo_dead_letter_queue()
    demo_ordering_guarantees()
    demo_real_world_comparison()

    print("=" * 60)
    print("KEY TAKEAWAYS")
    print("=" * 60)
    print("""
    1. EVENT-DRIVEN ARCHITECTURE decouples producers from consumers.
       Producers emit events; consumers react independently.

    2. PUB/SUB fans out every message to every subscriber on a topic.
       Use for notifications, logging, cache invalidation.

    3. COMPETING CONSUMERS share a queue so each message is processed
       by exactly one worker. Use for load-balanced task processing.

    4. PARTITIONED CONSUMPTION (Kafka-style) routes messages by key
       to specific partitions. Same key = same partition = ordered.
       Different keys can be processed in parallel.

    5. DEAD LETTER QUEUES capture messages that fail after max
       retries, preventing poison messages from blocking the queue.

    6. ORDERING is a spectrum: total order (one consumer, low
       throughput) vs per-key order (parallel, high throughput).

    7. Choose your broker based on your needs: Kafka for streams,
       RabbitMQ for routing, Redis Streams for simplicity, SQS
       for managed infrastructure.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Martin Fowler, "What do you mean by Event-Driven?" — untangles event
#   notification, event-carried state transfer, event sourcing, and CQRS —
#   https://martinfowler.com/articles/201701-event-driven.html
# - Apache Kafka, "Design" documentation — the partitioned commit log,
#   consumer groups, and the ordering vs parallelism trade-off —
#   https://kafka.apache.org/documentation/#design
# - Jay Kreps (Confluent), "It's Okay to Store Data in Apache Kafka" — why
#   the log is a first-class source of truth and how event streams replace
#   request-response coupling —
#   https://www.confluent.io/blog/okay-store-data-apache-kafka/
# =============================================================================
