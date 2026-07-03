"""
=============================================================================
Capstone — Polyglot Persistence: One App, The Right Store Per Workload
=============================================================================

Probed at: Amazon, Uber, Netflix, Meta, Airbnb — the "design the storage layer
for X" system-design round. The senior signal is NOT "I'd use MongoDB for
everything" — it is "I'd route each WORKLOAD to the store whose data model and
access pattern fit, and I can justify every choice AND its cost."

This is a CLEARLY-LABELED IN-PROCESS SIMULATION that stitches together the
phase's mini-engines. There is NO real database, network, or AWS. Each store is a
small in-process model of its DATA MODEL and ACCESS PATTERN; the capstone's job
is the ROUTING + JUSTIFICATION, and it asserts that each workload lands on the
right store and behaves as designed.

-----------------------------------------------------------------------------
THE PRODUCT: "Shoply" — an e-commerce + social storefront
-----------------------------------------------------------------------------
Workloads and the store each maps to:

  WORKLOAD                         STORE            WHY (the one-liner to say)
  -------------------------------  ---------------  --------------------------------
  Orders / payments (source of     Relational       ACID, multi-row transactions,
  truth, must never be wrong)      (SQLite)         foreign keys, ad-hoc queries.
  Session + hot product cache      Redis (in-mem)   microsecond reads, TTL, evicts;
                                                     losing it just repopulates.
  Product catalog (flexible,       DynamoDB         known access patterns, huge
  nested, huge scale, get-by-id)   (KV/document)    scale, single-digit-ms point get.
  Full-text product search         Elasticsearch    inverted index + BM25 ranking;
                                                     a derived, rebuildable layer.
  App/infra metrics                Time-series      high ingest, retention +
                                   (TSDB)           downsampling, low cardinality tags.
  Social activity feed             Wide-column /    append-heavy, time-ordered,
                                   Cassandra-ish    partition-per-user, scale-out.

Golden rule: the RELATIONAL store is the SYSTEM OF RECORD for anything that must
be correct (money). Every other store is a derived, rebuildable read model or an
ephemeral accelerator — if it disagrees with the SoR, the SoR wins.
=============================================================================
"""

from __future__ import annotations

import importlib.util
import os
import sqlite3
import sys
from dataclasses import dataclass
from typing import Any, Optional


# --- Import the phase's mini-engines from ../content ------------------------
# We load them by path so the capstone reuses the SAME simulations the lessons
# built (no copy-paste), while staying stdlib-only and side-effect free.

_CONTENT = os.path.join(os.path.dirname(__file__), "..", "content")


def _load(module_name: str, filename: str):
    path = os.path.abspath(os.path.join(_CONTENT, filename))
    spec = importlib.util.spec_from_file_location(module_name, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[module_name] = mod        # register so dataclass type-resolution works
    spec.loader.exec_module(mod)          # importing runs no demos (guarded main)
    return mod


redis_mod = _load("_p6_redis", "day_24_redis.py")
dynamo_mod = _load("_p6_dynamo", "day_26_dynamodb.py")
es_mod = _load("_p6_es", "day_29_elasticsearch.py")
tsdb_mod = _load("_p6_tsdb", "day_28_timeseries.py")
taxonomy_mod = _load("_p6_taxonomy", "day_23_nosql_taxonomy.py")
cass_mod = _load("_p6_cassandra", "day_25_aerospike_cassandra.py")


# --- The polyglot data layer: one facade, many stores -----------------------

@dataclass
class StoreChoice:
    """A routing decision + the justification you'd say in the interview."""
    workload: str
    store: str
    reason: str


class ShoplyDataLayer:
    """Facade that wires each workload to the right store and records WHY.

    This is the deliverable: a single object where every read/write is routed to
    the store whose model fits, with the reasoning captured for review.
    """

    def __init__(self) -> None:
        self.choices: list[StoreChoice] = []

        # 1) SYSTEM OF RECORD: orders/payments -> relational (real sqlite3, ACID).
        self.sql = sqlite3.connect(":memory:")
        self.sql.execute("PRAGMA foreign_keys = ON")
        self.sql.executescript(
            """
            CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY,
                customer_id INTEGER NOT NULL,
                total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
                status TEXT NOT NULL,
                FOREIGN KEY (customer_id) REFERENCES customers(id)
            );
            """
        )
        self._record("orders & payments (source of truth)", "Relational (SQLite)",
                     "ACID multi-row transactions, FK integrity, ad-hoc SQL — money "
                     "must be correct, so this is the system of record.")

        # 2) CACHE / SESSIONS -> Redis (in-memory, TTL, eviction).
        self.clock = redis_mod.FakeClock(1000.0)
        self.cache = redis_mod.MiniRedis(clock=self.clock, maxkeys=1000,
                                         policy="allkeys-lru")
        self._record("session + hot product cache", "Redis (in-memory)",
                     "microsecond point reads with TTL and LRU eviction; it is an "
                     "accelerator — if lost, we just repopulate from the SoR.")

        # 3) CATALOG -> DynamoDB (KV/document, PK+SK, huge scale, get-by-id).
        self.catalog = dynamo_mod.DynamoTable(pk_name="PK", sk_name="SK")
        self._record("product catalog (get-by-id at scale)", "DynamoDB (KV/document)",
                     "known access pattern (get product by id, list by category via "
                     "GSI), single-digit-ms point gets, scales horizontally.")

        # 4) SEARCH -> Elasticsearch (inverted index + BM25), a derived layer.
        self.search = es_mod.InvertedIndex()
        self._record("full-text product search", "Elasticsearch (search)",
                     "inverted index + BM25 relevance ranking; a derived, "
                     "rebuildable read model indexed FROM the catalog/SoR.")

        # 5) METRICS -> time-series DB (retention + downsampling).
        self.metrics = tsdb_mod.TSDB(clock=tsdb_mod.FakeClock(0.0))
        self._record("app & infra metrics", "Time-series DB",
                     "high-ingest, append-only, time-ordered; first-class retention "
                     "and downsampling with low-cardinality tags.")

        # 6) SOCIAL FEED -> wide-column (append-heavy, partition-per-user).
        self.feed = cass_mod.QuorumCluster(n=3)
        self._record("social activity feed", "Wide-column (Cassandra-ish)",
                     "append-heavy, time-ordered, partition-per-user with tunable "
                     "consistency; scales writes horizontally.")

    def _record(self, workload: str, store: str, reason: str) -> None:
        self.choices.append(StoreChoice(workload, store, reason))

    # -- workload 1: place an order (transactional, SoR) ---------------------

    def create_customer(self, cid: int, name: str) -> None:
        self.sql.execute("INSERT INTO customers (id, name) VALUES (?, ?)", (cid, name))
        self.sql.commit()

    def place_order(self, order_id: int, customer_id: int, total_cents: int) -> None:
        """A money operation: runs in the relational SoR with ACID guarantees.

        The FK to customers means we CANNOT create an order for a missing
        customer — referential integrity a NoSQL KV store would not give us.
        """
        with self.sql:                       # transaction: commit or rollback
            self.sql.execute(
                "INSERT INTO orders (id, customer_id, total_cents, status) "
                "VALUES (?, ?, ?, 'PAID')",
                (order_id, customer_id, total_cents),
            )

    def order_status(self, order_id: int) -> Optional[str]:
        row = self.sql.execute("SELECT status FROM orders WHERE id = ?",
                               (order_id,)).fetchone()
        return row[0] if row else None

    # -- workload 2: cache-aside product read --------------------------------

    def get_product_cached(self, product_id: str) -> tuple[dict, bool]:
        """Read a product via cache-aside: hit Redis, else load from the catalog
        (DynamoDB) and populate the cache with a TTL. Returns (product, was_hit)."""
        def loader(_key: str) -> dict:
            item = self.catalog.get_item(f"PRODUCT#{product_id}", "META")
            assert item is not None, f"unknown product {product_id}"
            return item
        return redis_mod.cache_aside_get(self.cache, f"product:{product_id}",
                                         loader, ttl=300)

    # -- workload 3: catalog writes (also fan out to search) -----------------

    def add_product(self, product_id: str, name: str, category: str,
                    price_cents: int, description: str) -> None:
        """Write to the catalog (SoR-for-catalog) AND index into search.

        The dual-write models a CDC pipeline: the catalog is authoritative; the
        search index is derived and can be rebuilt from the catalog at any time.
        """
        self.catalog.put_item({
            "PK": f"PRODUCT#{product_id}", "SK": "META",
            "name": name, "category": category, "price_cents": price_cents,
        })
        self.search.index({
            "id": product_id, "text": f"{name} {description}",
            "category": category, "price_cents": price_cents,
        })

    def search_products(self, query: str, top_k: int = 5) -> list[dict]:
        return self.search.search_docs(query, top_k=top_k)

    # -- workload 4: record a metric -----------------------------------------

    def record_metric(self, measurement: str, tags: dict, value: float,
                      ts: float) -> None:
        self.metrics.write(measurement, tags, value, ts=ts)

    # -- workload 5: append to a user's feed ---------------------------------

    def append_feed(self, user_id: str, event: str) -> None:
        # partition-per-user: the key IS the user, appends are time-ordered.
        q = cass_mod.QuorumCluster.quorum(self.feed.n)
        self.feed.write(f"feed:{user_id}", event, w=q)

    def read_feed(self, user_id: str) -> Optional[str]:
        q = cass_mod.QuorumCluster.quorum(self.feed.n)
        return self.feed.read(f"feed:{user_id}", r=q)


# --- Demos: prove each workload lands on the right store, behaves right ------

def demo_routing_is_justified() -> None:
    print("Demo 1: every workload is routed to a store WITH a justification")
    app = ShoplyDataLayer()
    assert len(app.choices) == 6
    for c in app.choices:
        print(f"  {c.workload:34s} -> {c.store}")
        assert c.reason and len(c.reason) > 20        # a real justification exists
    # And the routing agrees with the Day-23 recommender for the sharp cases.
    W = taxonomy_mod.Workload
    assert taxonomy_mod.recommend_store(
        W("orders", needs_multi_row_txn=True)).family_key == "relational"
    assert taxonomy_mod.recommend_store(
        W("search", primary_access="full_text")).family_key == "search"
    assert taxonomy_mod.recommend_store(
        W("cache", ephemeral=True, latency_sensitive=True)).family_key == "in_memory"
    print("  [ok] 6 workloads routed; matches the Day-23 recommender on key cases")


def demo_orders_are_transactional() -> None:
    print("\nDemo 2: orders live in the relational SoR (ACID + FK integrity)")
    app = ShoplyDataLayer()
    app.create_customer(1, "alice")
    app.place_order(order_id=1001, customer_id=1, total_cents=2599)
    assert app.order_status(1001) == "PAID"
    # An order for a NON-EXISTENT customer is REJECTED by the foreign key — the
    # kind of invariant you would NOT get from a bare KV store.
    rejected = False
    try:
        app.place_order(order_id=1002, customer_id=999, total_cents=100)
    except sqlite3.IntegrityError:
        rejected = True
    assert rejected
    print("  order 1001 PAID; order for missing customer REJECTED by FK")
    print("  [ok] money-grade correctness stays in the ACID system of record")


def demo_cache_aside_over_catalog() -> None:
    print("\nDemo 3: product reads use Redis cache-aside over the DynamoDB catalog")
    app = ShoplyDataLayer()
    app.add_product("p1", "Red Shoes", "footwear", 4999, "comfortable running shoes")
    p_miss, hit1 = app.get_product_cached("p1")   # MISS -> load from catalog
    p_hit, hit2 = app.get_product_cached("p1")    # HIT  -> served from Redis
    assert hit1 is False and hit2 is True
    assert p_miss["name"] == "Red Shoes" == p_hit["name"]
    print("  1st read = miss (from DynamoDB), 2nd read = hit (from Redis)")
    print("  [ok] hot path served from RAM; catalog hit only on the cold miss")


def demo_search_layer() -> None:
    print("\nDemo 4: search is a derived Elasticsearch layer over the catalog")
    app = ShoplyDataLayer()
    app.add_product("p1", "Red Running Shoes", "footwear", 4999, "lightweight trainers")
    app.add_product("p2", "Blue Sandals", "footwear", 2999, "summer beach sandals")
    app.add_product("p3", "Running Watch", "electronics", 19999, "gps fitness tracker")
    hits = app.search_products("running", top_k=5)
    ids = {h["id"] for h in hits}
    # Both the shoes and the watch mention 'running' -> both returned, ranked.
    assert ids == {"p1", "p3"}, ids
    print(f"  query 'running' -> {sorted(ids)} (BM25-ranked from the search layer)")
    print("  [ok] search never touches the SoR; it is indexed FROM the catalog")


def demo_metrics_lifecycle() -> None:
    print("\nDemo 5: metrics go to the time-series store with retention")
    app = ShoplyDataLayer()
    for t in range(10):
        app.record_metric("checkout.latency_ms", {"region": "us"}, float(50 + t), ts=float(t))
    # Downsample per-5s buckets (dashboard resolution).
    rolled = app.metrics.downsample("checkout.latency_ms", {"region": "us"},
                                    bucket=5.0, agg="mean")
    assert len(rolled) == 2                       # [0,5) and [5,10)
    # Advance the clock and age out old raw points.
    app.metrics._clock.advance(9)
    dropped = app.metrics.enforce_retention(retention_seconds=5.0)
    assert dropped > 0
    print(f"  10 points -> {len(rolled)} downsampled buckets; retention evicted {dropped}")
    print("  [ok] high-ingest metrics with rollups + auto-eviction, not a SQL table")


def demo_feed_append() -> None:
    print("\nDemo 6: social feed uses the wide-column, partition-per-user store")
    app = ShoplyDataLayer()
    app.append_feed("alice", "posted a photo")
    app.append_feed("alice", "liked a comment")   # latest write wins by ts
    assert app.read_feed("alice") == "liked a comment"
    assert app.read_feed("bob") is None           # independent partition, empty
    print("  alice's latest feed event read via quorum; bob's partition independent")
    print("  [ok] append-heavy feed scales per-user without touching the SoR")


def demo_end_to_end_purchase() -> None:
    print("\nDemo 7: end-to-end — one user action touches FOUR stores correctly")
    app = ShoplyDataLayer()
    app.create_customer(1, "alice")
    app.add_product("p1", "Red Shoes", "footwear", 4999, "running shoes")
    # 1) search finds the product (Elasticsearch)
    found = app.search_products("shoes")[0]["id"]
    # 2) product detail read is cached (Redis over DynamoDB)
    product, _ = app.get_product_cached(found)
    # 3) purchase is transactional (relational SoR)
    app.place_order(order_id=5001, customer_id=1, total_cents=product["price_cents"])
    # 4) the action is recorded to the feed (wide-column) and metrics (TSDB)
    app.append_feed("alice", f"bought {product['name']}")
    app.record_metric("orders.count", {"region": "us"}, 1.0, ts=1.0)
    assert app.order_status(5001) == "PAID"
    assert app.read_feed("alice").startswith("bought")
    print("  search -> cached read -> ACID order -> feed + metric, all consistent")
    print("  [ok] polyglot layer routes ONE workflow across the right 4 stores")


def main() -> None:
    demo_routing_is_justified()
    demo_orders_are_transactional()
    demo_cache_aside_over_catalog()
    demo_search_layer()
    demo_metrics_lifecycle()
    demo_feed_append()
    demo_end_to_end_purchase()
    print("\nAll capstone demos passed (in-process polyglot simulation — no real DBs).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Polyglot persistence = route each WORKLOAD to the store whose data model and
#   access pattern fit, and justify every choice AND its cost. "One database for
#   everything" is the junior answer; "the right store per workload" is senior.
# - Keep ONE system of record (here: relational, for orders/money) with ACID and
#   integrity. Everything else — cache, search, metrics, feed — is a derived,
#   rebuildable read model or an ephemeral accelerator. On disagreement, the SoR
#   wins and you rebuild the derived store.
# - The seams are the design: cache-aside from Redis over the DynamoDB catalog,
#   a CDC-style dual-write that indexes the catalog INTO Elasticsearch, metrics
#   fanned to a time-series DB, feed appends to a wide-column partition-per-user.
# - This matches the Day-23 recommender: multi-row txn -> relational, full_text ->
#   search, ephemeral+latency -> in-memory, append/timeseries -> TSDB/wide-column.
#   The routing rules are the reusable, testable artifact.
# - The cost side you must name: dual writes/CDC create eventual consistency
#   between the SoR and derived stores; more stores means more operational
#   surface. You accept that complexity ONLY where one store genuinely can't serve
#   the workload — otherwise a single Postgres is the cheaper, correct default.
# =============================================================================
