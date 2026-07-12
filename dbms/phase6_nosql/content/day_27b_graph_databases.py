"""
=============================================================================
Day 27b — Graph Databases: Property Graph, Index-Free Adjacency, Traversal
=============================================================================

Probed at: Uber (driver/rider + fraud graphs), Stripe (fraud rings, linked
accounts), Meta/LinkedIn (the social graph), and any recommendations / identity-
resolution / access-control loop. The question is never "what is Neo4j" — it is
"WHEN is a graph database the right tool, and why does it beat a relational
multi-hop join?" Getting the *when* wrong (reaching for a graph DB because "there
are relationships") is the common failure; relationships alone are a foreign key.

The one thing someone who has actually run a graph DB says: the win is not "it
stores relationships" — Postgres stores relationships fine. The win is INDEX-FREE
ADJACENCY. Each node holds direct physical pointers to its edges, so following one
hop costs O(degree of that node), INDEPENDENT of how big the whole graph is. A
relational k-hop is k rounds of B-tree index lookups whose per-hop cost is
O(log N) and GROWS as the edge table grows. So a deep, variable-length traversal
(friend-of-friend-of-friend, a fraud ring) is where the graph model pulls ahead —
and the price you pay for it is that graphs SHARD BADLY (no clean partition,
supernodes, cross-partition hops mid-traversal), so you trade horizontal scale
for traversal speed.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO Neo4j, NO Cypher
parser, NO disk, NO network. We build a tiny property graph with real index-free
adjacency (each node points at its edge list), a property index for the ANCHOR
lookup, BFS traversal / shortest path / triangle detection, a relational edge-
table model that charges a B-tree descent per hop so you can watch the cost curves
DIVERGE as the graph grows, a supernode blow-up, and a partitioning demo that
counts the edges a shard boundary cuts. The cost arguments are the part examined.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THE PROPERTY-GRAPH MODEL

  NODE (vertex): an entity with a LABEL (its type, e.g. :User, :Product) and a
      bag of PROPERTIES (key/value). e.g. (:User {id:'alice', city:'NYC'}).
  EDGE (relationship): a connection with a TYPE (:FRIEND, :BOUGHT), a DIRECTION
      (src -> dst), and its own PROPERTIES (e.g. {since:2020, weight:0.9}).
  Both nodes AND edges carry properties — that is what "property graph" means, vs
  a plain graph or an RDF triple store (subject-predicate-object, the knowledge-
  graph lineage queried with SPARQL). Neo4j / Amazon Neptune / JanusGraph are
  property-graph engines.

b) INDEX-FREE ADJACENCY — the whole point

  Physically, each node stores DIRECT REFERENCES to its incident edges (an
  adjacency list of pointers). To go from a node to its neighbors you FOLLOW
  POINTERS — O(degree) — with NO index lookup and NO dependence on |V| (the total
  number of nodes). Chain that k times and a k-hop traversal costs the sum of the
  degrees you actually visit, not a function of the whole database size.

  Contrast the relational way. You model edges as a table `edge(src, dst)` with a
  B-tree index on `src`. One hop = one index lookup = O(log N) in the table size
  N. A k-hop = k rounds of index lookups, and CRUCIALLY the per-hop O(log N) cost
  RISES as N grows. Same query, bigger table, slower each hop. Index-free
  adjacency makes local traversal cost independent of global size — that is the
  structural advantage, demonstrated in Demo 3.

c) THE ANCHOR: you STILL need an index to FIND the start node

  Index-free adjacency is about traversing BETWEEN nodes you already hold, not
  about FINDING the first one. To start "friends of alice" you must first locate
  alice's node — that is an ordinary index lookup on a property (id/email). Graph
  DBs keep property indexes for exactly this. The interview trap: "index-free" does
  NOT mean "no indexes" — it means the hops are pointer-chases; the anchor is an
  index probe. A query with no usable anchor index does a full node scan (the graph
  version of a missing index).

d) QUERY LANGUAGES

  CYPHER (Neo4j, now openCypher/GQL): DECLARATIVE ASCII-art pattern matching.
      MATCH (a:User {id:'alice'})-[:FRIEND]->(b)-[:FRIEND]->(c)
      WHERE c <> a  RETURN DISTINCT c        // friends-of-friends
  GREMLIN (Apache TinkerPop): IMPERATIVE traversal steps.
      g.V().has('id','alice').out('FRIEND').out('FRIEND').dedup()
  SPARQL: for RDF triple stores / knowledge graphs. Same idea, different data model.
  You describe a PATTERN / a walk; the engine executes the traversal.

e) TRAVERSAL, NOT JOIN

  "Friends of friends" is a 2-hop traversal. In SQL it is a self-join of the edge
  table onto itself per hop (or a recursive CTE), and each extra hop multiplies the
  work; a variable-depth path (`[:FRIEND*1..5]`) is a nightmare of recursive joins.
  In a graph DB it is BFS/DFS over adjacency. Depth-first for path existence,
  breadth-first for shortest path / nearest neighbors.

f) GRAPH ALGORITHMS the engine runs natively

  Shortest path (BFS / Dijkstra / A*), PageRank (influence), community detection
  (Louvain), triangle counting and cycle detection (fraud rings), centrality.
  Running these where the data lives beats exporting the whole graph to compute.

g) SCALING — the genuinely hard part (and the honest weakness)

  Partitioning a graph well is essentially MIN-CUT, which is NP-hard, and any
  partition CUTS EDGES; a traversal that crosses a cut becomes a NETWORK hop in the
  middle of a pointer-chase — orders of magnitude slower. A SUPERNODE (a celebrity
  with 100M edges, a "USD" currency node everything links to) has enormous degree,
  so any traversal touching it fans out catastrophically and it anchors load to one
  partition. Consequences:
    - Neo4j historically scales UP (fit the graph in RAM / page cache on one big
      box) + read replicas; sharding ("Fabric"/composite DBs) came late and makes
      cross-shard traversal the caller's problem.
    - Neptune / JanusGraph partition, but pay the cross-partition traversal tax.
  This is why graph DBs are traversal-fast but do NOT scale writes like a Cassandra
  or DynamoDB — the same property (dense connectivity) that makes traversal cheap
  makes partitioning expensive.

h) STORAGE & TRANSACTIONS

  For pointer-chasing to stay fast the working set must live in the PAGE CACHE / RAM
  — a cache miss turns each hop into a disk seek, which is catastrophic for a deep
  traversal. Native graph DBs like Neo4j are ACID (unusual for "NoSQL"): a traversal
  needs a consistent view of the structure, so full transactions are kept rather
  than traded away for eventual consistency.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- The RELATIONSHIPS are the product and queries are relationship-first with
  VARIABLE / DEEP traversal (3+ hops): social graphs (mutual friends, friend-of-
  friend), recommendations ("bought X also bought", collaborative filtering),
  fraud detection (rings, shared device/card/address, money-flow cycles).
- Knowledge graphs / semantic data (entities + typed relationships), master-data
  and IDENTITY RESOLUTION (linking accounts that share attributes).
- Network & IT topology, dependency graphs, and ACCESS-CONTROL / permission graphs
  ("can principal P reach resource R through any role/group chain?").
- When you keep writing recursive CTEs or ever-deeper self-joins over the same
  relationship — that pain is the signal to switch models.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT (AND WHAT INSTEAD)
-----------------------------------------------------------------------------
- SHALLOW, FIXED relationships (a 1-2 level join, "orders for a user"). A relational
  DB with a foreign key + index is simpler, faster, and scales far better. Do NOT
  adopt a graph DB just because "there are relationships" — that is the #1 mistake.
- HIGH write throughput / massive HORIZONTAL scale over largely independent records
  -> a wide-column / KV store (Cassandra, DynamoDB). Graphs shard badly.
- AGGREGATIONS / analytics over all rows (sums, group-bys, time ranges) -> an OLAP /
  columnar warehouse (Day 30/31), not graph traversal.
- Naturally TABULAR or DOCUMENT data with no deep relationship queries -> Postgres or
  a document store; forcing it into nodes/edges adds cost for nothing.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- SUPERNODE DEGREE — the max/percentile node degree. A node whose degree explodes is
  the traversal-latency landmine and the 3am page (one hot node stalls every query
  that touches it). Cap or model around it (e.g. bucket a supernode's edges).
- PAGE-CACHE HIT RATIO — if the graph no longer fits in cache, hops become disk
  seeks and deep traversals fall off a cliff. This is the capacity signal for a
  scale-up engine.
- UNBOUNDED / DEEP TRAVERSALS — a variable-length pattern with no depth cap
  (`(a)-[:FRIEND*]->(b)`) can fan out exponentially; watch query time / expanded-
  node counts and enforce a max depth.
- ANCHORING — did the planner use a property index to find the start node, or fall
  back to a full NODE SCAN (the missing-anchor-index incident)?
- CROSS-PARTITION TRAVERSAL RATIO (distributed engines) — the fraction of hops that
  cross the network; a rising ratio means the partitioning is fighting the workload.
- WRITE / LOCK CONTENTION on hot nodes and relationship counts per type.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "You have relationships, so use a graph database, right?" (MISCONCEPTION)
   No. A relational DB with foreign keys handles relationships perfectly for
   shallow, fixed joins. A graph DB earns its keep only for MANY, VARIABLE-DEPTH,
   relationship-FIRST traversals where index-free adjacency beats repeated index
   joins. Wrong tool for a 1-2 level join.

Q: "Index-free adjacency means there are no indexes." (MISCONCEPTION)
   No. You still index properties to FIND the starting node(s); index-free
   adjacency is about the HOPS between already-located nodes being pointer-chases,
   not index lookups. No anchor index -> a full node scan.

Q: "Why does a graph DB beat a relational multi-hop join?"
   A hop in a graph is O(degree) pointer-following, independent of total graph
   size. A hop in SQL is an O(log N) B-tree lookup that gets slower as the edge
   table grows, and k hops compound it. For deep/variable traversals the graph's
   cost tracks the data you actually touch; the relational cost tracks the whole
   table. (Demo 3 shows the curves diverge as N grows.)

Q: "When would you NOT choose a graph DB?"
   Shallow fixed joins (use Postgres + FK), high-write/horizontal-scale workloads
   (graphs shard badly -> Cassandra/DynamoDB), and analytics/aggregations (use a
   columnar warehouse). And when the data isn't really relationship-first.

Q: "What's a supernode and why does it hurt?"
   A node with an enormous degree (a celebrity, a shared 'USD' node). Any traversal
   touching it fans out over all its edges, spiking latency, and it pins load to one
   partition — the reason graphs are hard to shard. Mitigate by bucketing/typing its
   edges or filtering early.

Q: "Why are graph databases hard to shard?"
   A good partition is min-cut (NP-hard), every partition cuts edges, and a cut edge
   turns an in-memory pointer hop into a network round-trip mid-traversal. Dense
   connectivity — the thing that makes traversal cheap — is exactly what makes clean
   partitioning impossible. So many graph DBs scale UP + read replicas rather than
   sharding writes.

Q: "Cypher vs Gremlin?"
   Cypher is declarative pattern-matching (you draw the shape you want, ASCII-art
   `(a)-[:R]->(b)`); Gremlin is an imperative step-by-step traversal
   (`g.V().out('R')`). Cypher reads like SQL-for-graphs; Gremlin reads like a
   fluent traversal program.

Q: "Design fraud-ring detection." / "Design recommendations."
   Fraud ring = detect CYCLES / dense subgraphs / accounts sharing device+card+
   address (triangle & community detection). Recommendations = 2-hop co-occurrence
   ((:User)-[:BOUGHT]->(:Product)<-[:BOUGHT]-(:User)) or personalized PageRank. Both
   are traversals that are painful in SQL and native in a graph DB.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
Below: a PropertyGraph with real index-free adjacency (each node points at its
edge list) and a property index for the anchor lookup; BFS k-hop, shortest path,
triangle (fraud-ring) detection, and a co-purchase recommendation pattern. A
RelationalEdges model charges a B-tree descent (~log2 N) per hop so Demo 3 can show
graph vs relational cost DIVERGE as the graph grows. Then a supernode blow-up and a
partitioning demo that counts cut (cross-shard) edges. It omits the Cypher parser,
on-disk storage/page cache, real query planning, transactions, and the network.
"""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any, Iterator, Optional


# --- The property graph (index-free adjacency) ------------------------------

@dataclass
class Edge:
    """A directed, typed relationship with its own properties."""
    type: str
    dst: str
    props: dict[str, Any] = field(default_factory=dict)


class PropertyGraph:
    """Nodes with labels+properties and directed typed edges.

    INDEX-FREE ADJACENCY: `out[node]` / `inc[node]` ARE the node's direct edge
    lists — traversing to neighbors follows these references in O(degree), with no
    index lookup and no dependence on the total node count. `pointer_hops` counts
    each adjacency reference we follow, i.e. the traversal work.

    A separate `_prop_index` exists ONLY for the ANCHOR lookup (find the start node
    by a property); traversal never touches it.
    """

    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.out: dict[str, list[Edge]] = defaultdict(list)
        self.inc: dict[str, list[Edge]] = defaultdict(list)
        self._prop_index: dict[tuple[str, Any], set[str]] = defaultdict(set)
        self.pointer_hops = 0          # adjacency references followed (traversal cost)
        self.anchor_probes = 0         # property-index lookups (finding start nodes)

    # -- writes --------------------------------------------------------------

    def add_node(self, node_id: str, label: str, **props: Any) -> None:
        self.nodes[node_id] = {"label": label, **props}
        for k, v in props.items():
            self._prop_index[(k, v)].add(node_id)

    def add_edge(self, src: str, etype: str, dst: str, **props: Any) -> None:
        self.out[src].append(Edge(etype, dst, props))
        self.inc[dst].append(Edge(etype, src, props))   # back-reference for reverse walks

    # -- the ANCHOR lookup (uses an index, NOT adjacency) --------------------

    def find_by(self, prop: str, value: Any) -> set[str]:
        """Locate start nodes by a property. This is an index probe — the part
        index-free adjacency does NOT help with."""
        self.anchor_probes += 1
        return set(self._prop_index.get((prop, value), set()))

    # -- traversal (index-free: pure pointer-chasing) ------------------------

    def neighbors(self, node_id: str, etype: Optional[str] = None,
                  direction: str = "out") -> Iterator[str]:
        """Follow the node's own edge list — O(degree), independent of |V|."""
        edges = self.out[node_id] if direction == "out" else self.inc[node_id]
        for e in edges:
            self.pointer_hops += 1
            if etype is None or e.type == etype:
                yield e.dst

    def k_hop(self, start: str, etype: str, k: int, direction: str = "out") -> set[str]:
        """BFS to depth k over one relationship type. 'Friends within k hops'."""
        seen = {start}
        frontier = {start}
        for _ in range(k):
            nxt: set[str] = set()
            for n in frontier:
                for m in self.neighbors(n, etype, direction):
                    if m not in seen:
                        seen.add(m)
                        nxt.add(m)
            frontier = nxt
        return seen - {start}

    def shortest_path(self, a: str, b: str, etype: Optional[str] = None) -> Optional[list[str]]:
        """BFS shortest path a->b (fewest hops); None if unreachable."""
        if a == b:
            return [a]
        prev: dict[str, str] = {a: a}
        q: deque[str] = deque([a])
        while q:
            n = q.popleft()
            for m in self.neighbors(n, etype):
                if m not in prev:
                    prev[m] = n
                    if m == b:
                        path = [b]
                        while path[-1] != a:
                            path.append(prev[path[-1]])
                        return list(reversed(path))
                    q.append(m)
        return None

    def triangles_through(self, start: str, etype: str) -> list[tuple[str, str, str]]:
        """Directed 3-cycles start->x->y->start (a fraud-ring / mutual-triad
        primitive). Returns sorted, de-duplicated triangles."""
        found: set[tuple[str, str, str]] = set()
        for x in list(self.neighbors(start, etype)):
            for y in list(self.neighbors(x, etype)):
                if y == start:
                    continue
                if start in set(self.neighbors(y, etype)):
                    found.add((start, x, y))
        return sorted(found)

    def co_purchase(self, user: str) -> dict[str, int]:
        """Recommendation pattern: (user)-[:BOUGHT]->(p)<-[:BOUGHT]-(other)
        -[:BOUGHT]->(rec). Score rec by how many co-buyers reached it. A 2-hop
        traversal that is a painful self-join in SQL."""
        mine = set(self.neighbors(user, "BOUGHT"))
        scores: dict[str, int] = defaultdict(int)
        for p in mine:
            for other in self.neighbors(p, "BOUGHT", direction="inc"):
                if other == user:
                    continue
                for rec in self.neighbors(other, "BOUGHT"):
                    if rec not in mine:
                        scores[rec] += 1
        return dict(scores)


# --- The relational counterpart: an edge table with a B-tree index ----------

class RelationalEdges:
    """Relationships as a SQL `edge(src, dst)` table with a B-tree index on src.

    Each hop is an INDEX LOOKUP charged ~log2(N) key comparisons, where N is the
    whole edge-table size — so the per-hop cost RISES as the table grows, unlike the
    graph's pointer-chase. `compares` accumulates that modeled B-tree work.
    """

    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []          # (src, type, dst)
        self._by_src: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self.index_probes = 0
        self.compares = 0

    def add(self, src: str, etype: str, dst: str) -> None:
        self.rows.append((src, etype, dst))
        self._by_src[src].append((etype, dst))

    def _btree_cost(self) -> int:
        return max(1, int(math.log2(len(self.rows) + 1)))    # descent depth ~ log N

    def neighbors(self, node: str, etype: str) -> list[str]:
        self.index_probes += 1
        self.compares += self._btree_cost()                  # one B-tree descent per hop
        return [d for (t, d) in self._by_src.get(node, []) if t == etype]

    def k_hop(self, start: str, etype: str, k: int) -> set[str]:
        seen = {start}
        frontier = {start}
        for _ in range(k):
            nxt: set[str] = set()
            for n in frontier:
                for m in self.neighbors(n, etype):
                    if m not in seen:
                        seen.add(m)
                        nxt.add(m)
            frontier = nxt
        return seen - {start}


# --- Partitioning: why sharding a graph cuts edges --------------------------

def partition_cut(graph: PropertyGraph, shard_of: dict[str, int]) -> tuple[int, int]:
    """Return (cut_edges, total_edges): a cut edge has endpoints on different
    shards, so traversing it is a NETWORK hop. A well-connected graph cuts many
    edges under ANY balanced partition — the reason graphs shard badly."""
    total = cut = 0
    for src, edges in graph.out.items():
        for e in edges:
            total += 1
            if shard_of.get(src) != shard_of.get(e.dst):
                cut += 1
    return cut, total


# --- Demos ------------------------------------------------------------------

def _social_graph() -> PropertyGraph:
    """alice-bob-carol-dave friendship chain + a couple of cross links."""
    g = PropertyGraph()
    for u, city in [("alice", "NYC"), ("bob", "NYC"), ("carol", "SF"),
                    ("dave", "SF"), ("erin", "LA")]:
        g.add_node(u, "User", id=u, city=city)
    for a, b in [("alice", "bob"), ("bob", "carol"), ("carol", "dave"),
                 ("alice", "erin"), ("erin", "carol")]:
        g.add_edge(a, "FRIEND", b)
        g.add_edge(b, "FRIEND", a)          # undirected friendship = both directions
    return g


def demo_anchor_then_traverse() -> None:
    print("Demo 1: an INDEX finds the start node; ADJACENCY does the hops")
    g = _social_graph()
    # Anchor: locate alice by a property -> an index probe (not adjacency).
    start = g.find_by("id", "alice")
    assert start == {"alice"} and g.anchor_probes == 1
    # Traverse: alice's direct friends -> pointer-chase over her edge list.
    before = g.pointer_hops
    friends = set(g.neighbors("alice", "FRIEND"))
    assert friends == {"bob", "erin"}
    assert g.pointer_hops - before == 2      # exactly alice's out-degree
    print(f"  found start via 1 index probe; 2 friends via {g.pointer_hops - before} "
          f"pointer hops (= alice's degree)")
    print("  [ok] index-free adjacency = the HOPS are pointer-chases; the ANCHOR is an index")


def demo_k_hop_friends() -> None:
    print("\nDemo 2: friend suggestions = 2-hop reach MINUS direct friends")
    g = _social_graph()
    within2 = g.k_hop("alice", "FRIEND", 2)       # everyone within 2 hops (incl. direct)
    direct = set(g.neighbors("alice", "FRIEND"))  # alice's 1-hop friends
    suggestions = within2 - direct                # the NEW people 2 hops away
    assert "carol" in suggestions and "bob" not in suggestions  # bob is already a friend
    within3 = g.k_hop("alice", "FRIEND", 3)
    assert "dave" in within3                       # dave is 3 hops away
    print(f"  within 2 hops={sorted(within2)}; minus direct friends -> suggest {sorted(suggestions)}")
    print("  [ok] a k-hop is BFS over adjacency — a recursive self-join in SQL")


def demo_graph_vs_relational_cost_diverges() -> None:
    print("\nDemo 3: graph hop cost is size-INDEPENDENT; relational hop cost grows with N")

    def build_pair(extra_unrelated_edges: int):
        g = PropertyGraph()
        r = RelationalEdges()
        chain = ["n0", "n1", "n2", "n3"]          # the query touches this 3-hop chain
        for i in range(len(chain) - 1):
            g.add_edge(chain[i], "LINK", chain[i + 1])
            r.add(chain[i], "LINK", chain[i + 1])
        # Pad the graph/table with unrelated edges -> grows N (the table) but NOT the
        # local neighborhood the query walks.
        for j in range(extra_unrelated_edges):
            g.add_edge(f"x{j}", "LINK", f"y{j}")
            r.add(f"x{j}", "LINK", f"y{j}")
        return g, r

    results = []
    for n in (10, 10_000):
        g, r = build_pair(n)
        g.pointer_hops = 0
        g.k_hop("n0", "LINK", 3)                  # same local 3-hop walk both times
        r.k_hop("n0", "LINK", 3)
        results.append((n, g.pointer_hops, r.compares))
        print(f"  table≈{n:>6} edges | graph pointer_hops={g.pointer_hops:>2} "
              f"| relational modeled B-tree compares={r.compares:>2}")

    (_, hops_small, cmp_small), (_, hops_big, cmp_big) = results
    assert hops_small == hops_big                 # graph: identical work regardless of N
    assert cmp_big > cmp_small                    # relational: per-hop log(N) cost rose
    print("  [ok] index-free adjacency keeps local traversal cost flat as the graph "
          "grows; the relational per-hop index cost climbs with the table")


def demo_shortest_path() -> None:
    print("\nDemo 4: shortest path is BFS over relationships")
    g = _social_graph()
    path = g.shortest_path("alice", "dave", "FRIEND")
    # alice-erin-carol-dave (len 4) is shorter/equal vs alice-bob-carol-dave.
    assert path is not None and path[0] == "alice" and path[-1] == "dave"
    assert len(path) == 4
    assert g.shortest_path("alice", "nobody", "FRIEND") is None
    print(f"  shortest alice->dave = {path} ({len(path)-1} hops); unreachable -> None")
    print("  [ok] 'degrees of separation' / friend suggestions = BFS on the graph")


def demo_fraud_ring_triangle() -> None:
    print("\nDemo 5: a fraud ring is a cycle — detect a directed triangle")
    g = PropertyGraph()
    for acct in ["A", "B", "C", "D"]:
        g.add_node(acct, "Account", id=acct)
    # A -> B -> C -> A is a money-movement ring; D is a normal leaf.
    for s, d in [("A", "B"), ("B", "C"), ("C", "A"), ("A", "D")]:
        g.add_edge(s, "PAID", d)
    tris = g.triangles_through("A", "PAID")
    assert tris == [("A", "B", "C")]
    print(f"  triangle through A: {tris}  (A->B->C->A ring; A->D is not part of a cycle)")
    print("  [ok] rings/dense subgraphs = cycle & community detection, native to a graph DB")


def demo_recommendation_pattern() -> None:
    print("\nDemo 6: recommendation = 2-hop co-purchase pattern")
    g = PropertyGraph()
    for u in ["alice", "bob", "carol"]:
        g.add_node(u, "User", id=u)
    for p in ["book", "pen", "lamp", "mug"]:
        g.add_node(p, "Product", id=p)
    # alice & bob both bought book+pen; bob also bought lamp; carol bought mug.
    for u, prod in [("alice", "book"), ("alice", "pen"),
                    ("bob", "book"), ("bob", "pen"), ("bob", "lamp"),
                    ("carol", "mug")]:
        g.add_edge(u, "BOUGHT", prod)
    recs = g.co_purchase("alice")
    # bob co-bought book+pen with alice and also bought lamp -> lamp recommended.
    assert recs.get("lamp", 0) >= 1 and "mug" not in recs and "book" not in recs
    print(f"  recommendations for alice: {recs}  (lamp via co-buyer bob; mug never reached)")
    print("  [ok] (user)-[:BOUGHT]->(p)<-[:BOUGHT]-(other)-[:BOUGHT]->(rec) — a hard SQL self-join")


def demo_supernode_blowup() -> None:
    print("\nDemo 7: a supernode makes any traversal through it fan out")
    g = PropertyGraph()
    g.add_node("hub", "Currency", id="USD")
    for i in range(1000):                         # 1000 accounts all link to USD
        g.add_node(f"acct{i}", "Account", id=f"acct{i}")
        g.add_edge(f"acct{i}", "IN", "hub")
        g.add_edge("hub", "IN", f"acct{i}")
    g.pointer_hops = 0
    _ = set(g.neighbors("hub", "IN"))             # one hop off the supernode...
    assert g.pointer_hops == 1000                 # ...touches all 1000 edges
    print(f"  a single hop off the 'USD' supernode follows {g.pointer_hops} edges")
    print("  [ok] supernodes spike traversal latency and pin load — model/bucket their edges")


def demo_partitioning_cuts_edges() -> None:
    print("\nDemo 8: sharding a graph cuts edges (why graphs shard badly)")
    g = _social_graph()
    # Any balanced 2-way split of a connected friendship graph cuts several edges.
    shard_of = {u: (0 if u in {"alice", "bob", "erin"} else 1) for u in g.nodes}
    cut, total = partition_cut(g, shard_of)
    assert cut > 0                                # some friendships cross the boundary
    print(f"  2-shard split: {cut}/{total} directed edges cross the boundary "
          f"(each = a NETWORK hop mid-traversal)")
    print("  [ok] a good cut is min-cut (NP-hard); dense connectivity forces cross-shard hops")


def demo_how_real_graphdb_differs() -> None:
    print(
        "\n[note] How the real system differs: Neo4j stores nodes/relationships as "
        "fixed-size records with direct file offsets (true index-free adjacency on "
        "disk), keeps the working set in a page cache, runs a Cypher planner over "
        "real property/label indexes, and is fully ACID. Neptune/JanusGraph "
        "partition across machines and pay cross-partition traversal costs; graph "
        "algorithm libraries (GDS) run PageRank/community detection in place. This "
        "file models the index-free-adjacency COST ARGUMENT (flat local traversal "
        "vs a growing relational per-hop index cost), supernodes, and partition cuts "
        "— the parts an interview examines — not storage, the planner, or the network."
    )


def main() -> None:
    demo_anchor_then_traverse()
    demo_k_hop_friends()
    demo_graph_vs_relational_cost_diverges()
    demo_shortest_path()
    demo_fraud_ring_triangle()
    demo_recommendation_pattern()
    demo_supernode_blowup()
    demo_partitioning_cuts_edges()
    demo_how_real_graphdb_differs()
    print("\nAll demos passed (in-process property graph — not a real graph engine).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINE DIFFERS
# =============================================================================
# - Neo4j stores each node and relationship as a fixed-size record; a node record
#   points at the head of its relationship chain and each relationship record links
#   to the next — index-free adjacency as physical file offsets, not the Python
#   lists modeled here. Traversal is pointer-following through the page cache.
# - Finding start nodes uses real LABEL/PROPERTY indexes (B-tree, or full-text);
#   "index-free" applies to the hops, not the anchor. A query with no usable anchor
#   index does a full label scan.
# - Cypher/Gremlin are executed by a cost-based planner that picks anchor indexes,
#   expansion order, and join strategy; we hard-code BFS/DFS.
# - Distribution: Neo4j scales up + read replicas (Fabric/composite for sharding);
#   Neptune/JanusGraph partition and eat cross-partition traversal cost. Real graph-
#   algorithm libraries run PageRank / Louvain / shortest-path in the engine.
# - Native graph DBs are ACID; the relational cost model here is a deliberate
#   caricature (a flat log2(N) per hop) to make the index-free-adjacency argument
#   visible, not a benchmark.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - PROPERTY GRAPH = nodes (label + properties) and directed, typed edges (also with
#   properties). Neo4j / Neptune / JanusGraph. RDF triple stores + SPARQL are the
#   knowledge-graph cousin.
# - INDEX-FREE ADJACENCY is the whole point: a hop is an O(degree) pointer-chase,
#   INDEPENDENT of total graph size, so deep/variable traversals stay cheap. A
#   relational hop is an O(log N) index lookup that grows with the edge table — k
#   hops compound it. That divergence (Demo 3) is why graph DBs win multi-hop.
# - "Index-free" does NOT mean "no indexes": you still index a property to FIND the
#   start node (the anchor). No anchor index -> a full node scan.
# - Cypher = declarative ASCII-art pattern matching; Gremlin = imperative traversal
#   steps. You describe a walk/pattern; the engine traverses.
# - USE IT for relationship-first, variable-depth traversals: social (friend-of-
#   friend), recommendations (co-purchase 2-hop), fraud (rings/cycles/shared
#   attributes), knowledge graphs, permission/reachability. DON'T use it for shallow
#   fixed joins (Postgres + FK), high-write horizontal scale (Cassandra/DynamoDB), or
#   analytics (columnar/OLAP).
# - The honest weakness is SCALE: partitioning is min-cut (NP-hard), every cut edge
#   becomes a network hop mid-traversal, and SUPERNODES fan out and pin load — so
#   graph DBs trade horizontal write-scale for traversal speed and often scale UP.
#   The 3am pages: a supernode's degree, an unbounded-depth traversal, and the graph
#   spilling out of the page cache.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Neo4j — Graph database concepts (property graph model: nodes, relationships,
#   labels, properties) —
#   https://neo4j.com/docs/getting-started/graph-database/
# - Neo4j — Native graph advantage / index-free adjacency (why pointer-chasing
#   beats index joins for traversal) —
#   https://neo4j.com/blog/native-vs-non-native-graph-technology/
# - openCypher / Cypher query language (declarative MATCH pattern syntax) —
#   https://neo4j.com/docs/cypher-manual/current/introduction/
# - Apache TinkerPop — Gremlin traversal language (the imperative alternative) —
#   https://tinkerpop.apache.org/docs/current/reference/#traversal
# - Amazon Neptune vs Neo4j / distribution & the supernode + sharding problem —
#   https://docs.aws.amazon.com/neptune/latest/userguide/intro.html
# =============================================================================
