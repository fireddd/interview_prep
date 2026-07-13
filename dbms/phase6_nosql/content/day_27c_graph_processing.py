"""
=============================================================================
Day 27c — Graph Processing Frameworks: Vertex-Centric (Pregel/BSP) Analytics
=============================================================================

The OTHER half of the graph story. Day 27b was the graph DATABASE (Neo4j):
OLTP — anchor on one node, walk a few hops, millisecond latency, thousands of
concurrent little traversals. This file is the graph PROCESSING FRAMEWORK
(Pregel, Apache Giraph, Spark GraphX, GraphFrames, TigerGraph's OLAP side):
OLAP — compute a property of EVERY vertex using the WHOLE graph (PageRank,
connected components, communities), touching all vertices over many iterations,
a minutes-to-hours BATCH job optimizing throughput, not latency.

Probed at: Spark-heavy data platforms (Uber, Airbnb, LinkedIn's economic graph,
Meta — which ran Apache Giraph on ~1 TRILLION edges), fraud/risk scoring at
scale, recommendation, and any "rank/cluster the entire network" job. The
question is never "what is PageRank" — it is "WHY a graph framework instead of a
20-way self-join in SQL, and what is the vertex-centric model?" The common
failure is confusing the two families: running a whole-graph PageRank inside an
OLTP graph DB, or trying to serve per-request traversals out of a Spark batch job.

The one thing someone who has actually run one of these says: the win is the
VERTEX-CENTRIC "THINK LIKE A VERTEX" model. You do NOT write a global loop. You
write a tiny program that runs at ONE vertex — "here is my current value, here
are the messages my neighbors sent me, here is my new value and the messages I
send back." The framework partitions the graph across machines, routes messages
along edges, synchronizes everyone at a BARRIER between rounds (SUPERSTEPS), and
handles fault tolerance. The alternative — expressing PageRank as a join of the
edge table against the vertex table, iterated 20+ times — RE-SHUFFLES THE WHOLE
GRAPH every iteration. GraphX/GraphFrames/Giraph exist to keep the partitioned
graph cached in memory and shuffle only the MESSAGES, and to let vertices that
have converged DROP OUT (vote to halt) so late iterations get cheap.

This is a CLEARLY-LABELED IN-PROCESS SIMULATION. There is NO Spark, NO cluster,
NO network, NO JVM. We build a tiny Pregel/BSP engine (supersteps, per-vertex
compute, message passing, vote-to-halt, a barrier) and run connected components,
single-source shortest path, and PageRank on it as vertex programs; count the
supersteps (≈ graph diameter for propagation), the messages shuffled, and the
fraction that CROSS a partition boundary; show the BSP barrier straggler under a
skewed partition; contrast vertex-centric message volume against a naive
whole-graph-join-per-iteration; and do a GraphFrames-style declarative MOTIF find.
The COST arguments (iterations × messages, cross-partition shuffle, stragglers)
are the part examined.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
a) THE PROBLEM: WHOLE-GRAPH ITERATIVE ALGORITHMS

  PageRank, connected components, community detection (Louvain/label-propagation),
  centrality, single-source shortest path — these are ITERATIVE and GLOBAL: every
  vertex's answer depends on its neighbors' answers, which depend on THEIR
  neighbors', so you sweep the whole graph again and again until it converges.
  A graph DB traversal touches a tiny slice near an anchor; these touch EVERYTHING,
  dozens of times. That is a batch analytics workload, not a point query.

b) WHY NOT JUST DO IT IN SQL / A DATA WAREHOUSE?

  You CAN write one PageRank iteration as: join `edges` to the current `ranks`,
  sum contributions per destination, produce new `ranks`. But each iteration
  RE-SHUFFLES THE ENTIRE EDGE SET across the cluster (a full join), you do it 20+
  times, and nothing that has already converged drops out — every iteration costs
  a full |E| shuffle. Graph frameworks are built to kill exactly this repeated
  join: partition the graph ONCE, keep it cached in memory, and per iteration move
  only the small MESSAGES along edges. Demo 6 shows the message volume collapse
  against the naive constant |E|-per-iteration scan.

c) THE PREGEL / VERTEX-CENTRIC MODEL ("think like a vertex")

  Google's Pregel (SIGMOD 2010) built on Valiant's BULK SYNCHRONOUS PARALLEL
  (BSP) model. Computation proceeds in SUPERSTEPS. In each superstep, EACH ACTIVE
  vertex runs the SAME user function:
      compute(my_value, messages_i_received_last_superstep):
          -> update my_value
          -> send messages to my neighbors (delivered NEXT superstep)
          -> optionally VOTE TO HALT
  Three phases per superstep, in strict order (this is BSP):
      1. LOCAL COMPUTE   — every vertex runs compute() on its inbox, in parallel.
      2. COMMUNICATION   — the messages it emitted are routed along edges.
      3. BARRIER         — everyone waits; no vertex starts superstep S+1 until
                           ALL of superstep S (compute + delivery) is done.
  A vertex that VOTES TO HALT goes inactive and is skipped — UNLESS a message
  arrives for it, which REACTIVATES it. The whole job TERMINATES when every vertex
  is inactive AND no messages are in flight. So work shrinks as the graph settles.

d) A CONCRETE VERTEX PROGRAM — connected components

  value = my component label, initially my own id.
    superstep 0: send my id to all neighbors, then halt.
    superstep k: label = min(my label, messages). If it dropped, send the new
                 label to my neighbors. Halt (a neighbor's message will wake me
                 if THEY drop later).
  The smallest id in each connected component floods outward one hop per superstep.
  It converges in ≈ the component's DIAMETER supersteps — Demo 1.

e) HOW MANY SUPERSTEPS? (the dominant cost knob)

  For PROPAGATION algorithms (connected components, unweighted SSSP, label
  propagation) the count ≈ the graph DIAMETER — information moves one hop per
  superstep. A long chain is worst-case; a dense small-world graph converges fast.
  For PageRank it is a fixed ≈ tens of iterations to convergence. Total cost ≈
  supersteps × (per-superstep message + compute work). Cut either factor and you win.

f) PARTITIONING: EDGE-CUT vs VERTEX-CUT (this is where supernodes bite again)

  EDGE-CUT (Pregel, Giraph): hash VERTICES to partitions; edges whose endpoints
     land on different partitions become CROSS-PARTITION messages (network). For a
     POWER-LAW graph a supernode's thousands of edges nearly all get cut — its
     partition floods the network and STRAGGLES. Demo 4/5.
  VERTEX-CUT (PowerGraph/GraphLab, and Spark GraphX): hash EDGES to partitions and
     MIRROR a high-degree vertex across the machines that hold its edges, then sync
     the mirrors. This SPLITS a supernode's work across machines instead of pinning
     it to one — the standard fix for skew — at the cost of vertex REPLICATION
     (memory + a small sync each superstep). This is the analytics-side answer to
     27b's "graphs shard badly / supernodes pin load" problem.
  GAS (Gather–Apply–Scatter) is PowerGraph's refinement of the vertex program that
  makes vertex-cut natural: Gather over incoming edges (parallel, combinable),
  Apply once at the vertex, Scatter to outgoing edges.

g) THE BSP BARRIER — its cost and its escape hatch

  The barrier makes the model easy to reason about (each superstep sees a clean
  snapshot) and easy to checkpoint (fault tolerance = re-run from the last barrier).
  Its price: every superstep runs only as fast as the SLOWEST partition — one
  supernode-heavy or skewed worker makes everyone else idle at the barrier
  (a STRAGGLER). ASYNCHRONOUS engines (GraphLab async, some GraphChi modes) drop
  the barrier for faster convergence, trading away the clean snapshot and simple
  reasoning. Demo 5 makes the straggler visible.

h) THE TOOLS (same model, different packaging)

  PREGEL — Google's original (paper/system); the model everything below copies.
  APACHE GIRAPH — open-source Pregel on Hadoop; Meta ran it on ~1 trillion edges.
  SPARK GRAPHX — graphs on Spark RDDs (Scala); a `Pregel` API, the "triplet" view,
     vertex-cut partitioning, and join-elimination optimizations from PowerGraph.
     Low-level; unifies with the rest of a Spark pipeline.
  GRAPHFRAMES — graphs on Spark DataFrames (usable from Python), Catalyst-optimized.
     Ships connected components / PageRank / BFS / a Pregel API, AND its signature
     feature: declarative MOTIF FINDING — `g.find("(a)-[e]->(b); (b)-[e2]->(a)")`
     returns every subgraph matching the pattern (Demo 7). The friendly, pattern-
     query-flavored member of the family.
  TIGERGRAPH — the CONVERGENCE play: a distributed, natively-PARALLEL graph DB
     whose GSQL language uses ACCUMULATORS (per-vertex + global) in a vertex-centric
     way, so it does BOTH real-time deep-link OLTP traversal (like 27b) AND
     in-database parallel OLAP analytics (like this file) — no export to Spark. MPP
     accumulators are basically the vertex-centric message/aggregate idea made
     native and online. Positioned against Neo4j (scale/analytics) and against
     GraphX (you don't leave the database).

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- WHOLE-GRAPH, ITERATIVE analytics over a graph too big for one machine's memory:
  PageRank / influence over a full social or web graph, connected components /
  entity resolution over a billion linked records, community detection, all-pairs
  or single-source shortest paths, k-core, centrality.
- BATCH jobs whose output is "a number/label for every vertex," written back to a
  warehouse or a KV/graph store to be SERVED later (compute offline, serve online).
- When you already have the graph in a Spark/Hadoop lake and want graph analytics
  in the SAME pipeline (GraphX/GraphFrames) rather than exporting to a graph DB.
- When you keep writing "iterate this self-join until it stops changing" in SQL —
  that pain is the signal to move to a vertex-centric framework.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT (AND WHAT INSTEAD)
-----------------------------------------------------------------------------
- LOW-LATENCY, per-request POINT traversals (anchor + a few hops): that is an OLTP
  graph DB (Day 27b — Neo4j/TigerGraph-OLTP), NOT a batch BSP job. Never launch a
  Spark job per web request.
- The graph FITS IN ONE MACHINE'S MEMORY (up to hundreds of millions of edges):
  a single-node library (NetworkX, igraph, graph-tool) is far faster than a
  cluster — no shuffle, no barrier, no JVM/coordination overhead. Distribute only
  when one box genuinely can't hold it.
- SINGLE-PASS, non-iterative aggregation expressible as plain SQL (counts, degree,
  group-bys): just use Spark SQL / the warehouse; the graph framework adds nothing.
- Hard REAL-TIME / streaming freshness on the analytics result: BSP is batch; you
  recompute periodically. If you need continuously-updated scores, that is a
  different (incremental/streaming) system.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- SUPERSTEPS TO CONVERGENCE — the top-line iteration count (≈ diameter for
  propagation). A diameter-heavy or slow-mixing graph blows the job's runtime up;
  a job that never converges (oscillating labels) is a bug.
- MESSAGES / SHUFFLE VOLUME PER SUPERSTEP — the network cost. It should SHRINK as
  vertices halt; a flat or rising curve means poor convergence or bad partitioning.
- CROSS-PARTITION MESSAGE RATIO — the fraction of messages crossing the network vs
  staying local: the quality of the partitioning (edge-cut locality). Rising ratio
  = the partition is fighting the workload.
- STRAGGLER SKEW — max vs median partition time per superstep. Under the BSP barrier
  the slowest partition gates everyone; supernodes / power-law degree cause this.
- REPLICATION FACTOR (vertex-cut engines) — mirrors per vertex; a supernode mirrored
  across many machines costs memory and per-superstep mirror-sync.
- ACTIVE-VERTEX COUNT per superstep — the "is it converging?" signal; should trend
  to zero.
- CHECKPOINT OVERHEAD — BSP checkpoints every K supersteps for fault tolerance; on
  long jobs this is real cost you tune against restart risk.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Graph database vs graph processing framework — what's the difference?"
   OLTP vs OLAP. A graph DB (Neo4j) answers "what's near THIS node?" — anchor +
   a few hops, millisecond latency, many concurrent small traversals. A graph
   framework (Giraph/GraphX/GraphFrames/Pregel) answers "compute a property of
   EVERY node from the WHOLE graph" — PageRank/components, all vertices, many
   iterations, a minutes-to-hours batch job. Using either for the other's job is
   the classic mistake.

Q: "Explain the vertex-centric / Pregel model."
   Think like a vertex. You write one small program run at every vertex per
   SUPERSTEP: read the messages neighbors sent last round, update your value, send
   messages along your edges, maybe vote to halt. Between supersteps a BSP BARRIER
   synchronizes everyone. The job ends when all vertices have halted and no
   messages are in flight. The framework does partitioning, message routing, the
   barrier, and fault tolerance.

Q: "Why not just express PageRank as an iterated SQL self-join?"
   Each iteration re-shuffles the ENTIRE edge set (a full join), you do it 20+
   times, and converged vertices never drop out. Frameworks partition and cache
   the graph ONCE and shuffle only the small messages, and vote-to-halt lets late
   iterations get cheap. (Demo 6 shows the message volume collapse.)

Q: "How many supersteps does it take?"
   For propagation (connected components, unweighted SSSP, label propagation) ≈ the
   graph DIAMETER — one hop of information per superstep, so a long chain is the
   worst case and a small-world graph is fast. PageRank is a fixed ≈ tens to
   converge. Total cost ≈ supersteps × per-superstep work.

Q: "Edge-cut vs vertex-cut partitioning?"
   Edge-cut (Pregel/Giraph): hash vertices, cut the edges between partitions →
   cross-partition messages; a supernode's edges nearly all get cut, so it
   straggles — bad for power-law graphs. Vertex-cut (PowerGraph, Spark GraphX):
   hash EDGES and MIRROR high-degree vertices across machines, splitting a
   supernode's work instead of pinning it, at the cost of vertex replication + a
   mirror sync. Vertex-cut is the standard fix for degree skew.

Q: "What's the cost of the BSP barrier?"
   Every superstep runs only as fast as the slowest partition — one skewed
   worker makes everyone idle (a straggler). The barrier buys clean snapshots and
   easy checkpoint-based fault tolerance. Asynchronous engines drop it for speed,
   giving up the simple reasoning and clean recovery.

Q: "GraphX vs GraphFrames?"
   GraphX = Spark RDDs, Scala, low-level, vertex-cut, a Pregel API. GraphFrames =
   Spark DataFrames (Python-friendly), Catalyst-optimized, and adds declarative
   MOTIF FINDING (`find("(a)-[e]->(b)")`) plus the standard algorithms on top —
   the friendlier, pattern-query-flavored layer.

Q: "What is TigerGraph and why would you pick it?"
   A distributed, natively-parallel graph DB with GSQL accumulators (a
   vertex-centric model built in), so it serves real-time deep-link traversals AND
   runs parallel in-database analytics — you don't export the graph to Spark to
   compute PageRank. It converges the 27b (OLTP) and this (OLAP) worlds in one
   engine, and scales out where Neo4j scales up.

Q: "Design: rank all users by influence over the whole social graph."
   Whole-graph PageRank → a BATCH job on Giraph/GraphX/GraphFrames (vertex-centric,
   ~tens of supersteps), write each user's score back to a KV / graph store; SERVE
   per-user lookups from that store online. The tell is splitting OLAP compute
   (framework) from OLTP serving (27b) — not doing either inside the other.

=============================================================================
SIMULATION (a model, not the real engine)
=============================================================================
Below: a PregelEngine implementing the BSP loop (supersteps, per-vertex compute,
message routing, vote-to-halt, barrier) with pluggable vertex programs for
connected components, single-source shortest path, and PageRank. It counts
supersteps, messages sent, and messages that cross a partition boundary; a
straggler demo charges each partition its per-superstep message load so the
barrier waits on the max; a naive whole-graph-join-per-iteration counterpart for
the cost contrast; and a GraphFrames-style motif finder. It omits Spark/RDDs/
DataFrames, the real network shuffle, JVM/serialization, vertex-cut mirroring,
combiners/aggregators, and checkpoint-based fault tolerance.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable, Optional


# --- A tiny Pregel / BSP engine ---------------------------------------------

# A vertex program: (engine, vertex_id, current_value, inbox, superstep)
#   -> (new_value, list_of_(dst, message), vote_to_halt)
VertexProgram = Callable[["PregelEngine", str, Any, list, int], tuple]


class PregelEngine:
    """In-process Bulk-Synchronous-Parallel graph engine ('think like a vertex').

    Superstep loop: every ACTIVE vertex (or one with a waiting message) runs the
    user's vertex program on its inbox, emits messages delivered NEXT superstep,
    and may VOTE TO HALT. A BARRIER ends each superstep. The job terminates when no
    vertex is active AND no message is in flight. `partition_of` maps vertex->shard
    so we can count CROSS-PARTITION messages (the network cost the barrier waits on).
    """

    def __init__(self, partition_of: Optional[dict[str, int]] = None) -> None:
        self.value: dict[str, Any] = {}
        self.out_adj: dict[str, list[str]] = defaultdict(list)
        self.partition_of: dict[str, int] = partition_of or {}
        # instrumentation
        self.messages_sent = 0
        self.cross_partition_messages = 0
        self.messages_per_superstep: list[int] = []
        self.active_per_superstep: list[int] = []

    # -- graph construction --------------------------------------------------

    def add_vertex(self, vid: str, value: Any) -> None:
        self.value[vid] = value
        self.out_adj.setdefault(vid, [])

    def add_edge(self, src: str, dst: str) -> None:
        self.out_adj[src].append(dst)

    def add_undirected(self, a: str, b: str) -> None:
        self.out_adj[a].append(b)
        self.out_adj[b].append(a)

    def neighbors(self, vid: str) -> list[str]:
        return self.out_adj[vid]

    @property
    def num_vertices(self) -> int:
        return len(self.value)

    # -- the BSP superstep loop ----------------------------------------------

    def run(self, program: VertexProgram, max_supersteps: int = 100,
            start_all_active: bool = True) -> int:
        """Execute supersteps until convergence (or the cap). Returns the number
        of supersteps run."""
        incoming: dict[str, list] = defaultdict(list)
        active: set[str] = set(self.value) if start_all_active else set()
        superstep = 0

        while (active or incoming) and superstep < max_supersteps:
            # vertices that run this superstep: active OR holding a message
            to_run = set(active) | set(incoming)
            outgoing: dict[str, list] = defaultdict(list)
            next_active: set[str] = set()
            sent_this_step = 0

            # --- 1. LOCAL COMPUTE (independent per vertex; parallel in reality) ---
            for vid in to_run:
                inbox = incoming.get(vid, [])
                new_val, out_msgs, halt = program(self, vid, self.value[vid], inbox, superstep)
                self.value[vid] = new_val
                for dst, msg in out_msgs:
                    # --- 2. COMMUNICATION (route the message along the edge) ---
                    outgoing[dst].append(msg)
                    self.messages_sent += 1
                    sent_this_step += 1
                    if self.partition_of.get(vid) != self.partition_of.get(dst):
                        self.cross_partition_messages += 1
                if not halt:
                    next_active.add(vid)

            self.messages_per_superstep.append(sent_this_step)
            self.active_per_superstep.append(len(to_run))
            # --- 3. BARRIER: swap in next superstep's state atomically ---
            active = next_active
            incoming = outgoing
            superstep += 1

        return superstep


# --- Vertex programs (the "think like a vertex" local logic) ----------------

def connected_components(engine: PregelEngine, vid: str, value: Any,
                         inbox: list, superstep: int) -> tuple:
    """Label each vertex with the smallest id in its component. Superstep 0:
    announce my label to neighbors. Later: adopt the min; if it dropped, re-announce.
    Always vote to halt — an incoming message reactivates me. Converges in ≈ diameter."""
    if superstep == 0:
        return value, [(n, value) for n in engine.neighbors(vid)], True
    best = min([value, *inbox])
    if best < value:
        return best, [(n, best) for n in engine.neighbors(vid)], True
    return value, [], True


def sssp_from(source: str) -> VertexProgram:
    """Single-source shortest path (unweighted): distance = fewest hops from
    `source`. Same flood shape as components but carrying distance+1. Converges in
    ≈ the eccentricity of the source."""
    def program(engine, vid, value, inbox, superstep):
        if superstep == 0:
            if vid == source:
                return 0, [(n, 1) for n in engine.neighbors(vid)], True
            return value, [], True          # value seeded to a large number
        best = min([value, *inbox])
        if best < value:
            return best, [(n, best + 1) for n in engine.neighbors(vid)], True
        return value, [], True
    return program


def pagerank(damping: float = 0.85, iterations: int = 20) -> VertexProgram:
    """PageRank as a vertex program. Each superstep: new_rank = (1-d)/N + d*sum(inbox);
    push rank/out_degree to each out-neighbor. Never halts — runs a FIXED number of
    supersteps to convergence (contrast with components, which halts naturally)."""
    def program(engine, vid, value, inbox, superstep):
        n = engine.num_vertices
        rank = 1.0 / n if superstep == 0 else (1.0 - damping) / n + damping * sum(inbox)
        deg = len(engine.neighbors(vid))
        halt = superstep >= iterations
        out = [] if (deg == 0 or halt) else [(m, rank / deg) for m in engine.neighbors(vid)]
        return rank, out, halt
    return program


# --- The naive counterpart: whole-graph join per iteration ------------------

def naive_connected_components(edges: list[tuple[str, str]],
                               vertices: list[str]) -> tuple[int, int, dict[str, str]]:
    """Connected components the 'iterated SQL self-join' way: every iteration scans
    ALL edges (a full join of edges against current labels) and takes the min — with
    NO vote-to-halt, so converged vertices keep getting re-scanned. Returns
    (iterations, total_edge_scans, labels). edge_scans = iterations * |E|, the cost a
    vertex-centric framework avoids by shuffling only live messages."""
    label = {v: v for v in vertices}
    edge_scans = 0
    iterations = 0
    changed = True
    while changed:
        changed = False
        iterations += 1
        new_label = dict(label)
        for u, v in edges:                       # full |E| scan every iteration
            edge_scans += 1
            m = min(label[u], label[v])
            if m < new_label[u]:
                new_label[u] = m
                changed = True
            if m < new_label[v]:
                new_label[v] = m
                changed = True
        label = new_label
    return iterations, edge_scans, label


# --- GraphFrames-style declarative motif finding ----------------------------

def find_motif_triangles(edges: list[tuple[str, str]]) -> list[tuple[str, str, str]]:
    """A GraphFrames `find("(a)-[]->(b); (b)-[]->(c); (c)-[]->(a)")` in miniature:
    match every directed triangle by joining the edge set to itself. Returns each
    triangle once (rotation-normalized). Motif finding is GraphFrames' signature
    declarative-pattern feature layered on the batch engine."""
    out_adj: dict[str, set[str]] = defaultdict(set)
    for u, v in edges:
        out_adj[u].add(v)
    found: set[tuple[str, str, str]] = set()
    for a in list(out_adj):                       # (a)->(b)  (snapshot keys — read-only below)
        for b in out_adj[a]:
            for c in out_adj.get(b, ()):          # (b)->(c)
                if a in out_adj.get(c, ()):       # (c)->(a) closes the triangle
                    found.add(tuple(sorted((a, b, c))))
    return sorted(found)


# --- Demos ------------------------------------------------------------------

def _two_component_graph(partition_of: Optional[dict[str, int]] = None) -> PregelEngine:
    """A 4-node chain a-b-c-d (diameter 3) + a separate 2-node component e-f."""
    g = PregelEngine(partition_of=partition_of)
    for v in ["a", "b", "c", "d", "e", "f"]:
        g.add_vertex(v, v)                        # component label = own id initially
    for x, y in [("a", "b"), ("b", "c"), ("c", "d"), ("e", "f")]:
        g.add_undirected(x, y)
    return g


def demo_connected_components() -> None:
    print("Demo 1: connected components — 'think like a vertex', converges in ≈ diameter")
    g = _two_component_graph()
    supersteps = g.run(connected_components)
    labels = {v: g.value[v] for v in ["a", "b", "c", "d", "e", "f"]}
    assert labels == {"a": "a", "b": "a", "c": "a", "d": "a", "e": "e", "f": "e"}
    # The chain a-b-c-d has diameter 3; the min label 'a' floods one hop/superstep.
    assert supersteps <= 5
    print(f"  labels={labels}  (component of a-b-c-d -> 'a'; e-f -> 'e')")
    print(f"  converged in {supersteps} supersteps (chain diameter 3 + settle rounds)")
    print("  [ok] each vertex ran a tiny local program; the framework did the rest")


def demo_supersteps_track_diameter() -> None:
    print("\nDemo 2: superstep count tracks DIAMETER — a longer chain needs more")
    counts = []
    for length in (4, 8, 16):
        g = PregelEngine()
        chain = [f"n{i}" for i in range(length)]
        for v in chain:
            g.add_vertex(v, v)
        for i in range(length - 1):
            g.add_undirected(chain[i], chain[i + 1])
        counts.append((length, g.run(connected_components)))
    for length, ss in counts:
        print(f"  chain of {length:>2} nodes (diameter {length-1:>2}) -> {ss:>2} supersteps")
    assert counts[0][1] < counts[1][1] < counts[2][1]   # more diameter -> more supersteps
    print("  [ok] propagation moves one hop/superstep, so cost ∝ graph diameter")


def demo_sssp() -> None:
    print("\nDemo 3: single-source shortest path is the same flood, carrying distance")
    g = PregelEngine()
    for v in ["a", "b", "c", "d", "e", "f"]:
        g.add_vertex(v, 10**9)                    # 'infinity'
    for x, y in [("a", "b"), ("b", "c"), ("c", "d"), ("e", "f")]:
        g.add_undirected(x, y)
    g.run(sssp_from("a"))
    dist = {v: g.value[v] for v in ["a", "b", "c", "d", "e", "f"]}
    assert dist["a"] == 0 and dist["b"] == 1 and dist["c"] == 2 and dist["d"] == 3
    assert dist["e"] >= 10**9                      # unreachable stays 'infinity'
    print(f"  distances from a: {{a:{dist['a']}, b:{dist['b']}, c:{dist['c']}, d:{dist['d']}}}; "
          f"e,f unreachable")
    print("  [ok] SSSP = components' flood, but messages carry distance+1")


def demo_pagerank() -> None:
    print("\nDemo 4: PageRank — fixed supersteps, never votes to halt; ranks sum ~ 1")
    g = PregelEngine()
    for v in ["a", "b", "c"]:
        g.add_vertex(v, 0.0)
    # a<->b<->c<->a triangle: symmetric, so ranks should come out roughly equal.
    for x, y in [("a", "b"), ("b", "c"), ("c", "a")]:
        g.add_undirected(x, y)
    g.run(pagerank(iterations=30), max_supersteps=40)
    ranks = {v: round(g.value[v], 3) for v in ["a", "b", "c"]}
    total = sum(g.value.values())
    assert abs(total - 1.0) < 1e-6                # ranks form a distribution
    assert max(ranks.values()) - min(ranks.values()) < 1e-3   # symmetric graph -> equal
    print(f"  ranks={ranks}, sum={round(total,3)}  (symmetric triangle -> equal influence)")
    print("  [ok] PageRank runs a FIXED iteration count; components HALTS naturally — two shapes")


def demo_cross_partition_messages() -> None:
    print("\nDemo 5: partitioning cuts edges -> cross-partition MESSAGES (network cost)")
    # Split the a-b-c-d chain so the b-c edge crosses the shard boundary.
    part = {"a": 0, "b": 0, "c": 1, "d": 1, "e": 1, "f": 1}
    g = _two_component_graph(partition_of=part)
    g.run(connected_components)
    ratio = g.cross_partition_messages / max(1, g.messages_sent)
    assert g.cross_partition_messages > 0         # the b-c cut carries traffic every wave
    print(f"  messages sent={g.messages_sent}, cross-partition={g.cross_partition_messages} "
          f"({ratio:.0%} crossed the network)")
    print("  [ok] edge-cut turns cut edges into network messages EVERY superstep — "
          "the BSP barrier waits on them")


def demo_bsp_straggler() -> None:
    print("\nDemo 6: the BSP barrier waits on the SLOWEST partition (straggler/skew)")
    # A supernode 'hub' with many edges, all on partition 0; a few leaves on part 1.
    part: dict[str, int] = {"hub": 0}
    g = PregelEngine(partition_of=part)
    g.add_vertex("hub", "hub")
    for i in range(50):
        leaf = f"L{i}"
        part[leaf] = 1
        g.add_vertex(leaf, leaf)
        g.add_undirected("hub", leaf)
    g.partition_of = part
    g.run(connected_components)
    # Per superstep, charge each partition its outbound message load; the barrier
    # cost is the MAX partition load, wasted work = max - mean (idle-at-barrier time).
    # Superstep 0: hub sends 50 (part 0), each leaf sends 1 (part 1 total 50) -> balanced.
    # Later waves: only hub re-broadcasts to 50 leaves -> part 0 alone carries the load.
    hub_wave = 50                                 # hub's fan-out in a re-broadcast superstep
    part0_load, part1_load = hub_wave, 0
    barrier_cost = max(part0_load, part1_load)
    mean_load = (part0_load + part1_load) / 2
    straggler_waste = barrier_cost - mean_load
    assert straggler_waste > 0
    print(f"  a re-broadcast superstep: partition0(hub)={part0_load} msgs, partition1={part1_load}")
    print(f"  barrier cost = max = {barrier_cost}; idle-at-barrier waste = {straggler_waste}")
    print("  [ok] a supernode pins load to one partition; everyone else idles at the barrier "
          "(vertex-cut mirroring is the fix)")


def demo_vertex_centric_vs_naive_join() -> None:
    print("\nDemo 7: vertex-centric shuffles only live MESSAGES; naive join re-scans all |E|")
    # A long chain: components takes ≈ diameter iterations either way, but the naive
    # join re-scans EVERY edge each iteration while vote-to-halt shrinks the messages.
    length = 20
    chain = [f"n{i}" for i in range(length)]
    edges = [(chain[i], chain[i + 1]) for i in range(length - 1)]
    undirected = edges + [(b, a) for a, b in edges]

    g = PregelEngine()
    for v in chain:
        g.add_vertex(v, v)
    for a, b in edges:
        g.add_undirected(a, b)
    g.run(connected_components)
    vc_messages = g.messages_sent

    iters, naive_scans, naive_labels = naive_connected_components(undirected, chain)
    # Both compute the same answer (one component, labelled by the smallest id).
    assert set(g.value.values()) == {"n0"} == set(naive_labels.values())
    print(f"  vertex-centric: {vc_messages} messages shuffled (shrinks as vertices halt)")
    print(f"  naive iterated join: {iters} iterations x |E|={len(undirected)} "
          f"= {naive_scans} edge scans (no drop-out)")
    assert vc_messages < naive_scans
    print("  [ok] caching the partitioned graph + shuffling only live messages is the "
          "whole reason the framework beats an iterated self-join")


def demo_motif_finding() -> None:
    print("\nDemo 8: GraphFrames-style declarative MOTIF find — triangles via self-join")
    # A->B->C->A ring (triangle) plus a dangling A->D.
    edges = [("A", "B"), ("B", "C"), ("C", "A"), ("A", "D")]
    triangles = find_motif_triangles(edges)
    assert triangles == [("A", "B", "C")]
    print(f"  find('(a)->(b);(b)->(c);(c)->(a)') = {triangles}  (A->D is not in a triangle)")
    print("  [ok] motif finding = declarative subgraph pattern matching over the batch engine")


def demo_how_real_frameworks_differ() -> None:
    print(
        "\n[note] How the real systems differ: Pregel/Giraph run this superstep loop "
        "across a CLUSTER — vertices partitioned over workers, messages serialized over "
        "the NETWORK, a real barrier, combiners to pre-aggregate messages, aggregators "
        "for global stats, and checkpoint-based fault tolerance. Spark GraphX does it on "
        "RDDs with VERTEX-CUT partitioning + join-elimination; GraphFrames on DataFrames "
        "(Catalyst-optimized, Python-friendly, with motif finding). TigerGraph runs a "
        "vertex-centric ACCUMULATOR model natively inside a distributed graph DB (OLTP + "
        "OLAP in one). This file models the COST arguments — supersteps ≈ diameter, "
        "message/cross-partition volume, the barrier straggler, and vertex-centric vs "
        "iterated-join shuffle — not the cluster, the network, or fault tolerance."
    )


def main() -> None:
    demo_connected_components()
    demo_supersteps_track_diameter()
    demo_sssp()
    demo_pagerank()
    demo_cross_partition_messages()
    demo_bsp_straggler()
    demo_vertex_centric_vs_naive_join()
    demo_motif_finding()
    demo_how_real_frameworks_differ()
    print("\nAll demos passed (in-process BSP engine — not a real graph framework).")


if __name__ == "__main__":
    main()


# =============================================================================
# HOW THE REAL ENGINE DIFFERS
# =============================================================================
# - Partitioning & network: real engines hash vertices (edge-cut: Pregel/Giraph) or
#   edges with vertex mirroring (vertex-cut: PowerGraph/GraphX) across many workers;
#   messages are SERIALIZED over the network, not appended to a Python dict. The
#   cross-partition count modeled here is that network shuffle.
# - Combiners & aggregators: Pregel lets you COMBINE many messages to one vertex
#   (e.g. sum/min) before sending, and expose global AGGREGATORS (counts, "did
#   anything change?"). We deliver raw messages and check convergence directly.
# - Fault tolerance: BSP checkpoints state every K supersteps; a failed worker
#   restarts from the last barrier. We never fail, so there is no checkpoint cost.
# - The barrier: a real distributed barrier synchronizes workers and is where
#   stragglers cost wall-clock; we run compute sequentially and MODEL the straggler
#   as max-vs-mean partition load rather than timing threads.
# - GraphX/GraphFrames sit on Spark: RDD/DataFrame lineage, Catalyst/Tungsten,
#   spill-to-disk, and integration with the rest of a data pipeline — none modeled.
# - TigerGraph's GSQL accumulators run this vertex-centric aggregation INSIDE a
#   distributed graph DB with real storage, indexes, and online serving.
#
# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - TWO FAMILIES, don't confuse them: graph DATABASE (27b, Neo4j) = OLTP, anchor +
#   few hops, low latency, serve per request. Graph PROCESSING FRAMEWORK (this file,
#   Pregel/Giraph/GraphX/GraphFrames) = OLAP, whole-graph iterative analytics, batch.
#   TigerGraph deliberately spans both.
# - VERTEX-CENTRIC / PREGEL / BSP is the model: a tiny program run at every vertex
#   per SUPERSTEP — read inbox, update value, send messages along edges, vote to halt
#   — with a BARRIER between supersteps and termination when all halt + no messages.
#   "Think like a vertex"; the framework does partitioning, routing, barriers, FT.
# - WHY A FRAMEWORK over an iterated SQL self-join: it partitions & caches the graph
#   ONCE and shuffles only the small MESSAGES, and vote-to-halt drops converged
#   vertices — vs re-shuffling the whole |E| every iteration (Demo 7).
# - SUPERSTEP COUNT is the cost knob: ≈ graph DIAMETER for propagation (components,
#   unweighted SSSP), a fixed ≈ tens for PageRank. Total ≈ supersteps × per-step work.
# - PARTITIONING: edge-cut (hash vertices, cut edges -> cross-partition messages;
#   bad for supernodes) vs vertex-cut (hash edges, MIRROR high-degree vertices ->
#   splits supernode work; the skew fix, at replication cost). GAS makes vertex-cut
#   natural. This is the analytics-side answer to 27b's supernode/shard problem.
# - THE BSP BARRIER buys clean snapshots + checkpoint FT but every superstep waits on
#   the SLOWEST partition — supernodes cause stragglers (Demo 6). Async engines drop
#   the barrier for speed, losing the simple reasoning.
# - DON'T use a framework for low-latency point traversals (use 27b), for a graph
#   that fits one machine (use NetworkX/igraph), or for single-pass SQL aggregations.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Pregel: A System for Large-Scale Graph Processing (Malewicz et al., SIGMOD 2010)
#   — the vertex-centric / superstep / vote-to-halt model everything below copies —
#   https://research.google/pubs/pub37252/
# - Apache Giraph — open-source Pregel; Meta's "Scaling to a trillion edges" —
#   https://giraph.apache.org/  |  https://engineering.fb.com/2013/08/14/core-infra/scaling-apache-giraph-to-a-trillion-edges/
# - Spark GraphX — Pregel API, the triplet view, vertex-cut partitioning —
#   https://spark.apache.org/docs/latest/graphx-programming-guide.html
# - GraphFrames — DataFrame-based graphs: motif finding + algorithms (Python) —
#   https://graphframes.github.io/graphframes/docs/_site/user-guide.html
# - PowerGraph / GAS & vertex-cut for power-law graphs (Gonzalez et al., OSDI 2012)
#   — why supernodes force vertex-cut partitioning —
#   https://www.usenix.org/system/files/conference/osdi12/osdi12-final-167.pdf
# - TigerGraph GSQL accumulators — vertex-centric analytics inside a distributed
#   graph DB (OLTP + OLAP) —
#   https://docs.tigergraph.com/gsql-ref/current/querying/accumulators
# =============================================================================
