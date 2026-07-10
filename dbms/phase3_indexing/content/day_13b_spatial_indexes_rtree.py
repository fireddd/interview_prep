"""
=============================================================================
Day 13b — Spatial Indexes: the R-Tree (and when a geohash beats it)
=============================================================================

Probed at: Uber, Lyft, DoorDash, Google Maps, Foursquare, Esri — and anywhere
`WHERE ST_DWithin(...)` shows up in a query plan.

Every index in Days 10-13 orders keys on ONE axis. That is exactly what a
spatial query cannot use. "Find the restaurants in this rectangle" has no single
sort order: a B+ tree on longitude finds a vertical strip and then scans most of
the planet to filter by latitude. You need a structure whose keys are REGIONS,
not points on a line.

The R-tree is the answer that databases actually shipped — PostGIS/GiST, Oracle
Spatial, SQLite's R*Tree module, MySQL SPATIAL indexes. It is a B+ tree whose
keys are MINIMUM BOUNDING RECTANGLES (MBRs).

This is a CLEARLY-LABELED IN-PROCESS SIMULATION: a real, working R-tree in
memory, with quadratic split and best-first nearest-neighbour search. There are
no disk pages, no WAL, no concurrency. The tree is real; the storage engine
around it is not.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
STRUCTURE. Height-balanced, all leaves at the same depth, just like a B+ tree.
Every entry is a pair (MBR, pointer):

    internal entry : (MBR covering the whole child subtree, -> child node)
    leaf entry     : (MBR of the object itself,             -> the object)

Each node holds between `m` and `M` entries (m <= M/2), sized so a node fits one
disk page. The root is exempt from `m` and needs only 2 entries (or 1 object, if
it is also a leaf). A parent's MBR is exactly the union of its children's MBRs.

THE ONE PROPERTY THAT MAKES IT DIFFERENT FROM EVERY OTHER TREE: sibling MBRs MAY
OVERLAP. A k-d tree or quadtree partitions space into disjoint cells; an R-tree
groups OBJECTS, and a rectangle tight around a group of objects can overlap the
rectangle around a neighbouring group. That is what makes insertion cheap and
the tree balanced — and it is also the R-tree's central weakness, because a
query point inside two overlapping MBRs must descend BOTH subtrees. Minimizing
overlap is what every split heuristic is really trying to do.

SEARCH (range / intersection / containment) — all the same recursive shape:

    search(node, Q):
        for (mbr, ptr) in node:
            if not mbr.intersects(Q): continue        # PRUNE the whole subtree
            if node is leaf: test the object's exact geometry
            else:            recurse into ptr

Note the two-step: the MBR test is a cheap FILTER; the exact geometry test is
the REFINEMENT. Real GIS engines call this filter-and-refine, because comparing
two 400-vertex polygons is orders of magnitude costlier than comparing two
rectangles. Containment queries ("fully inside Q") use the same descent — you
still recurse on INTERSECTION, because a subtree that merely overlaps Q may
still hold objects entirely within Q — and only the leaf test changes.

INSERT.
    1. ChooseLeaf: descend from the root, at each level picking the entry whose
       MBR needs the LEAST ENLARGEMENT to swallow the new rectangle; break ties
       by smallest area. (Least enlargement keeps MBRs tight; smallest area
       keeps them from becoming everything's favourite parent.)
    2. Insert into the leaf. Widen every ancestor MBR on the way back up.
    3. If the leaf now holds M+1 entries, SPLIT it into two nodes and push a new
       entry into the parent — which may split in turn, all the way up. If the
       root splits, make a new root: the tree grows by one level, from the top,
       so it stays balanced.

SPLIT. Distribute M+1 entries into two groups minimizing the total area (and
overlap) of the two resulting MBRs. The choice of heuristic is the whole
literature:

    LINEAR     O(M)      pick the two most separated entries as seeds, then
                         assign the rest in one pass. Fast, sloppy MBRs.
    QUADRATIC  O(M^2)    seeds = the pair that would waste the most area if put
                         together; then repeatedly assign the entry with the
                         strongest preference. Guttman's default; what we implement.
    EXHAUSTIVE O(2^M)    try every partition. Optimal, useless.
    R*-TREE    O(M logM) minimize overlap, area AND margin, plus FORCED REINSERT:
                         on overflow, first re-insert the 30% of entries farthest
                         from the node's centre instead of splitting. This is the
                         variant you actually want; PostGIS and SQLite ship it.

DELETE.
    1. Find the leaf, remove the entry.
    2. CondenseTree: walk up; if a node now has fewer than `m` entries, remove it
       from its parent entirely and hold its entries aside as ORPHANS.
    3. RE-INSERT the orphans from the root (not "merge with a sibling", as a
       B+ tree would). Reinsertion is what lets the tree re-cluster: the orphans
       find better homes than a mechanical merge would give them.
    4. If the root is an internal node with a single child, that child becomes
       the root — the tree shrinks by a level.

NEAREST NEIGHBOUR (best-first / branch-and-bound). Keep a priority queue of
nodes ordered by MINDIST — the shortest possible distance from the query point
to any point inside that MBR (0 if the point is inside it). Pop the closest
thing; if it's an internal node, push its children; if it's an object, it is the
next-nearest neighbour, because nothing left in the queue can be closer. This is
Dijkstra's shape, and it is optimal: it visits only nodes whose MBR is closer
than the true answer.

    mindist(p, R) = sum over each dimension d of
                        max(0, R.low[d] - p[d], p[d] - R.high[d]) ^ 2

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Genuinely 2-D/3-D EXTENTS, not just points: polygons, road segments, bounding
  boxes, "which delivery zones intersect this new construction area?" A geohash
  indexes a point; an R-tree indexes a shape.
- Range, intersection, containment and k-NN over data that CHANGES. Insert and
  delete are O(log n)-ish and keep the tree balanced.
- When you want ONE index to serve all four query shapes, inside a real database
  (PostGIS GiST, SQLite R*Tree) with transactions and a query planner.
- Low-to-moderate dimensionality. R-trees degrade badly past ~10 dimensions
  (every MBR overlaps every other one); for high-dimensional vectors you want
  HNSW/IVF, not an R-tree.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT
-----------------------------------------------------------------------------
- POINT data with a huge, churning write rate — the Uber case. Every driver
  moves every 4 seconds; an R-tree delete+reinsert per update, plus the write
  contention on shared upper nodes, is the wrong shape. Snap points to a GEOHASH
  / S2 / H3 cell id and you have a plain 1-D key you can put in any B+ tree, LSM
  tree, or Redis sorted set. Cell prefixes are range scans; neighbours are the
  8 surrounding cells. That is why `lld/phase9_distributed_lld/day_84` and the
  ride-hailing case study use geohash, not this.
- Static data you can pre-build and never touch: a packed/STR-bulk-loaded R-tree
  or a k-d tree will beat an incrementally-built R-tree, with zero overlap.
- Extremely skewed data: overlap explodes, every query descends many branches,
  and you approach a full scan with extra pointer chasing.
- 1-D data. That's a B+ tree. Obviously — but people do reach for the spatial
  index because the column is called `location`.

The honest summary: R-tree for SHAPES and mixed query types inside a database;
space-filling-curve cell ids (geohash/S2/H3) for POINTS at scale in a KV store.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- NODE OVERLAP and coverage (dead space). Rising overlap is the tell that your
  index is degrading toward a scan; it is the spatial equivalent of index bloat.
- Nodes visited per query vs. objects returned — the selectivity ratio. If a
  100-result query touches 10,000 nodes, the tree is not pruning.
- Tree height and page fill factor (are nodes half empty after many deletes?).
- In Postgres: `EXPLAIN (ANALYZE, BUFFERS)` on the GiST scan — check for a Bitmap
  Heap Scan with a high `Rows Removed by Filter`, which means the MBR filter is
  passing candidates the exact geometry test then rejects. That's overlap.
- Planner sanity: an out-of-date `ANALYZE` makes Postgres pick a seq scan over
  the GiST index for a selective query.

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Why can't a B+ tree answer 'points within this box'?"
   A B+ tree totally orders keys on one axis. A 2-D box is a constraint on two
   axes at once, and no single ordering makes both contiguous. You'd index one
   axis, scan the resulting strip, and filter — O(n) in the worst case. Spatial
   structures either group objects into bounding regions (R-tree) or map 2-D to
   1-D along a space-filling curve (geohash/S2/H3) so that nearby points get
   nearby keys.

Q: "What's the one structural property of an R-tree that surprises people?"
   Sibling MBRs OVERLAP. It's not a space partition, it's an object grouping. So
   a point query may have to descend several subtrees — unlike a B+ tree, where
   exactly one child can contain the key. Every split algorithm (quadratic, R*)
   exists to keep that overlap small.

Q: "How does k-NN work on an R-tree?"
   Best-first search. Priority queue keyed by MINDIST (the closest any point in
   that MBR could possibly be). Pop the head; internal node -> push its children;
   object -> it is the next nearest, since every remaining candidate has a
   larger lower bound. It's provably optimal in nodes visited.

Q: "Uber wants nearby drivers. R-tree?"
   No — for moving POINTS at that write rate I'd use S2/H3 cell ids. Each driver
   update is a single-key write, the cell id is a plain sortable key, "nearby" is
   the cell plus its ring of neighbours, and you shard by cell prefix. R-trees
   shine for static-ish SHAPES and mixed range/containment/k-NN queries inside a
   database. I'd use an R-tree for the geofences (zones/polygons) and cell ids
   for the drivers.

Q: "Why does deletion re-insert instead of merging with a sibling?"
   A B+ tree's keys are 1-D, so a sibling is genuinely adjacent and merging is
   free. An R-tree's underflowing node holds objects that may belong under a
   completely different parent now. Re-inserting them from the root lets them
   re-cluster and keeps MBRs tight. Merging would just cement bad grouping.

Q: "R-tree vs quadtree vs k-d tree?"
   Quadtree/k-d tree partition SPACE into disjoint cells: no overlap, but they
   are unbalanced under skew and awkward to page onto disk. R-tree groups
   OBJECTS: always balanced, page-friendly, handles extents rather than points —
   at the cost of overlap. That's why disk-based databases picked the R-tree and
   in-memory/static workloads often pick the other two.

=============================================================================
SIMULATION (a real R-tree; not a real storage engine)
=============================================================================
Below: `Rect` with area/union/enlargement/intersects/contains/mindist; an
`RTree` with least-enlargement ChooseLeaf, Guttman QUADRATIC split, delete with
CondenseTree + orphan reinsertion, range/containment queries, and best-first
k-NN. Demos verify height balance, that queries prune (nodes visited << nodes
total), that k-NN agrees with brute force, and that overlap forces multi-branch
descent.
"""

from __future__ import annotations

import heapq
import itertools
import math
from dataclasses import dataclass, field
from typing import Iterator, Optional


# =============================================================================
# Geometry
# =============================================================================
@dataclass(frozen=True)
class Rect:
    """An axis-aligned rectangle [xlo, xhi] x [ylo, yhi]. A point is a degenerate
    rectangle with xlo == xhi and ylo == yhi, which is why one structure indexes
    both points and shapes."""
    xlo: float
    ylo: float
    xhi: float
    yhi: float

    def __post_init__(self) -> None:
        if self.xlo > self.xhi or self.ylo > self.yhi:
            raise ValueError(f"inverted rect: {self}")

    @staticmethod
    def point(x: float, y: float) -> "Rect":
        return Rect(x, y, x, y)

    @property
    def area(self) -> float:
        return (self.xhi - self.xlo) * (self.yhi - self.ylo)

    def union(self, other: "Rect") -> "Rect":
        return Rect(min(self.xlo, other.xlo), min(self.ylo, other.ylo),
                    max(self.xhi, other.xhi), max(self.yhi, other.yhi))

    def enlargement(self, other: "Rect") -> float:
        """Extra area this rect must gain to swallow `other`. ChooseLeaf's metric."""
        return self.union(other).area - self.area

    def intersects(self, other: "Rect") -> bool:
        return not (other.xlo > self.xhi or other.xhi < self.xlo or
                    other.ylo > self.yhi or other.yhi < self.ylo)

    def contains(self, other: "Rect") -> bool:
        """True iff `other` lies entirely inside self (containment queries)."""
        return (self.xlo <= other.xlo and self.xhi >= other.xhi and
                self.ylo <= other.ylo and self.yhi >= other.yhi)

    def mindist(self, px: float, py: float) -> float:
        """Squared shortest distance from point (px,py) to anywhere in this rect.

        Zero if the point is inside. This is the lower bound that makes
        best-first k-NN correct: nothing in this subtree can be nearer.
        """
        dx = max(self.xlo - px, 0.0, px - self.xhi)
        dy = max(self.ylo - py, 0.0, py - self.yhi)
        return dx * dx + dy * dy


def bounding_box(rects: list[Rect]) -> Rect:
    """The MBR of a group — a parent entry's key is exactly this."""
    if not rects:
        raise ValueError("no rects")
    box = rects[0]
    for r in rects[1:]:
        box = box.union(r)
    return box


# =============================================================================
# Tree
# =============================================================================
@dataclass
class Entry:
    """(MBR, pointer). `child` for internal nodes, `obj` for leaf nodes."""
    rect: Rect
    child: Optional["Node"] = None
    obj: Optional[object] = None


@dataclass
class Node:
    leaf: bool
    entries: list[Entry] = field(default_factory=list)

    def mbr(self) -> Rect:
        return bounding_box([e.rect for e in self.entries])


def _pick_seeds(entries: list[Entry]) -> tuple[int, int]:
    """Quadratic PickSeeds: the pair that would waste the most area together.

    `d = area(union(i,j)) - area(i) - area(j)` is the dead space you'd create by
    putting i and j in the same group. Take the worst such pair and force them
    apart — they become the two group seeds.
    """
    worst, pair = -math.inf, (0, 1)
    for i, j in itertools.combinations(range(len(entries)), 2):
        ri, rj = entries[i].rect, entries[j].rect
        d = ri.union(rj).area - ri.area - rj.area
        if d > worst:
            worst, pair = d, (i, j)
    return pair


def quadratic_split(entries: list[Entry], m: int) -> tuple[list[Entry], list[Entry]]:
    """Guttman's quadratic split. Returns two groups, each with >= m entries.

    Repeatedly take the entry with the STRONGEST preference (largest difference
    in enlargement between the two groups) and give it to the group it prefers.
    The forced-assignment tail is what guarantees the minimum fill `m`.
    """
    i, j = _pick_seeds(entries)
    g1, g2 = [entries[i]], [entries[j]]
    mbr1, mbr2 = entries[i].rect, entries[j].rect
    rest = [e for k, e in enumerate(entries) if k not in (i, j)]

    while rest:
        # If one group would otherwise fall below the minimum fill, dump the
        # remainder into it. (Guttman's step QS3.)
        if len(g1) + len(rest) == m:
            g1.extend(rest)
            break
        if len(g2) + len(rest) == m:
            g2.extend(rest)
            break

        best_idx, best_pref, best_group = 0, -math.inf, 1
        for k, e in enumerate(rest):
            d1 = mbr1.enlargement(e.rect)
            d2 = mbr2.enlargement(e.rect)
            pref = abs(d1 - d2)
            if pref > best_pref:
                best_pref = pref
                best_idx = k
                if d1 != d2:
                    best_group = 1 if d1 < d2 else 2
                else:                       # tie-break: smaller area, then fewer entries
                    if mbr1.area != mbr2.area:
                        best_group = 1 if mbr1.area < mbr2.area else 2
                    else:
                        best_group = 1 if len(g1) <= len(g2) else 2

        e = rest.pop(best_idx)
        if best_group == 1:
            g1.append(e); mbr1 = mbr1.union(e.rect)
        else:
            g2.append(e); mbr2 = mbr2.union(e.rect)

    return g1, g2


class RTree:
    """A working R-tree. `max_entries` (M) is the page fanout; `min_entries` (m)
    is the minimum fill, conventionally M//2."""

    def __init__(self, max_entries: int = 4, min_entries: Optional[int] = None):
        if max_entries < 2:
            raise ValueError("M must be >= 2")
        self.M = max_entries
        self.m = min_entries if min_entries is not None else max(1, max_entries // 2)
        if self.m > self.M // 2 and self.M > 2:
            raise ValueError("m must be <= M/2")
        self.root = Node(leaf=True)
        self.size = 0
        self.nodes_visited = 0            # instrumentation for the pruning demos

    # -- insert --------------------------------------------------------------
    def insert(self, rect: Rect, obj: object) -> None:
        split = self._insert(self.root, Entry(rect, obj=obj))
        if split is not None:
            left, right = split
            self.root = Node(leaf=False, entries=[
                Entry(left.mbr(), child=left), Entry(right.mbr(), child=right)])
        self.size += 1

    def _insert(self, node: Node, entry: Entry) -> Optional[tuple[Node, Node]]:
        if node.leaf:
            node.entries.append(entry)
        else:
            idx = self._choose_subtree(node, entry.rect)
            child = node.entries[idx].child
            assert child is not None
            split = self._insert(child, entry)
            # Widen the ancestor MBR on the way back up — the invariant.
            node.entries[idx].rect = child.mbr()
            if split is not None:
                left, right = split
                node.entries[idx] = Entry(left.mbr(), child=left)
                node.entries.append(Entry(right.mbr(), child=right))

        if len(node.entries) > self.M:
            g1, g2 = quadratic_split(node.entries, self.m)
            return Node(node.leaf, g1), Node(node.leaf, g2)
        return None

    def _choose_subtree(self, node: Node, rect: Rect) -> int:
        """Least enlargement; ties broken by smallest area."""
        best, best_key = 0, (math.inf, math.inf)
        for i, e in enumerate(node.entries):
            key = (e.rect.enlargement(rect), e.rect.area)
            if key < best_key:
                best, best_key = i, key
        return best

    # -- queries -------------------------------------------------------------
    def search(self, query: Rect) -> list[object]:
        """Range / intersection query: every object whose MBR meets `query`."""
        self.nodes_visited = 0
        out: list[object] = []
        self._search(self.root, query, out)
        return out

    def _search(self, node: Node, query: Rect, out: list[object]) -> None:
        self.nodes_visited += 1
        for e in node.entries:
            if not e.rect.intersects(query):
                continue                     # prune the entire subtree
            if node.leaf:
                out.append(e.obj)            # (refinement against exact geometry
            else:                            #  would go here in a real GIS)
                assert e.child is not None
                self._search(e.child, query, out)

    def contained_in(self, query: Rect) -> list[object]:
        """Containment query: objects lying ENTIRELY inside `query`.

        Note we still DESCEND on intersection — a subtree that merely overlaps
        `query` can still hold objects fully inside it. Only the leaf test is
        stricter. Confusing these two is a classic bug.
        """
        self.nodes_visited = 0
        out: list[object] = []
        self._contained(self.root, query, out)
        return out

    def _contained(self, node: Node, query: Rect, out: list[object]) -> None:
        self.nodes_visited += 1
        for e in node.entries:
            if not e.rect.intersects(query):
                continue
            if node.leaf:
                if query.contains(e.rect):
                    out.append(e.obj)
            else:
                assert e.child is not None
                self._contained(e.child, query, out)

    def nearest(self, px: float, py: float, k: int = 1) -> list[tuple[float, object]]:
        """Best-first k-NN. Returns [(distance, obj)] ascending.

        The heap holds both internal nodes and objects, keyed by MINDIST. Popping
        an OBJECT means no unexplored MBR can be closer, so it is the next
        nearest neighbour. Optimal in nodes visited.
        """
        self.nodes_visited = 0
        counter = itertools.count()          # tie-break; objects are not orderable
        heap: list[tuple[float, int, bool, object]] = [
            (self.root.mbr().mindist(px, py), next(counter), False, self.root)
        ] if self.root.entries else []
        out: list[tuple[float, object]] = []

        while heap and len(out) < k:
            dist, _, is_obj, item = heapq.heappop(heap)
            if is_obj:
                out.append((math.sqrt(dist), item))
                continue
            node: Node = item                # type: ignore[assignment]
            self.nodes_visited += 1
            for e in node.entries:
                d = e.rect.mindist(px, py)
                if node.leaf:
                    heapq.heappush(heap, (d, next(counter), True, e.obj))
                else:
                    heapq.heappush(heap, (d, next(counter), False, e.child))
        return out

    # -- delete --------------------------------------------------------------
    def delete(self, rect: Rect, obj: object) -> bool:
        orphans: list[Entry] = []
        removed = self._delete(self.root, rect, obj, orphans)
        if not removed:
            return False
        self.size -= 1

        # Root shrinks when an internal root is left with a single child.
        while (not self.root.leaf) and len(self.root.entries) == 1:
            child = self.root.entries[0].child
            assert child is not None
            self.root = child
        if not self.root.entries and not self.root.leaf:
            self.root = Node(leaf=True)

        # Re-insert orphaned leaf entries from the root so they re-cluster.
        for e in orphans:
            self.size -= 1                   # insert() will bump it back
            self.insert(e.rect, e.obj)
        return True

    def _delete(self, node: Node, rect: Rect, obj: object,
                orphans: list[Entry]) -> bool:
        if node.leaf:
            for i, e in enumerate(node.entries):
                if e.obj == obj and e.rect == rect:
                    node.entries.pop(i)
                    return True
            return False

        for i, e in enumerate(node.entries):
            if not e.rect.intersects(rect):
                continue                     # cannot be under here
            assert e.child is not None
            if self._delete(e.child, rect, obj, orphans):
                child = e.child
                # Every non-root node must keep >= m entries. `child` is never the
                # root, so an underflow here always means: evict it.
                if len(child.entries) < self.m:
                    # CondenseTree: evict the underfull node, hold its leaves aside.
                    node.entries.pop(i)
                    orphans.extend(_collect_leaf_entries(child))
                else:
                    e.rect = child.mbr()     # tighten the ancestor MBR
                return True
        return False

    # -- introspection -------------------------------------------------------
    def height(self) -> int:
        h, node = 1, self.root
        while not node.leaf:
            node = node.entries[0].child      # type: ignore[assignment]
            h += 1
        return h

    def leaf_depths(self) -> list[int]:
        """Every leaf must be at the same depth — the balance invariant."""
        depths: list[int] = []

        def walk(n: Node, d: int) -> None:
            if n.leaf:
                depths.append(d)
                return
            for e in n.entries:
                assert e.child is not None
                walk(e.child, d + 1)

        walk(self.root, 1)
        return depths

    def all_nodes(self) -> Iterator[Node]:
        stack = [self.root]
        while stack:
            n = stack.pop()
            yield n
            if not n.leaf:
                stack.extend(e.child for e in n.entries if e.child)  # type: ignore

    def total_overlap(self) -> float:
        """Sum of pairwise sibling MBR overlap area. The health metric."""
        total = 0.0
        for n in self.all_nodes():
            if n.leaf:
                continue
            for a, b in itertools.combinations(n.entries, 2):
                if a.rect.intersects(b.rect):
                    ov = Rect(max(a.rect.xlo, b.rect.xlo), max(a.rect.ylo, b.rect.ylo),
                              min(a.rect.xhi, b.rect.xhi), min(a.rect.yhi, b.rect.yhi))
                    total += ov.area
        return total


def _collect_leaf_entries(node: Node) -> list[Entry]:
    """Flatten a subtree to its leaf entries (for reinsertion after underflow)."""
    if node.leaf:
        return list(node.entries)
    out: list[Entry] = []
    for e in node.entries:
        assert e.child is not None
        out.extend(_collect_leaf_entries(e.child))
    return out


# =============================================================================
# Demos
# =============================================================================
def _grid_tree(n: int = 8, M: int = 4) -> RTree:
    """An n x n grid of unit-square 'restaurants', deterministic."""
    t = RTree(max_entries=M)
    for i in range(n):
        for j in range(n):
            t.insert(Rect(i, j, i + 0.5, j + 0.5), f"r{i},{j}")
    return t


def demo_tree_stays_height_balanced() -> None:
    t = _grid_tree()
    depths = set(t.leaf_depths())
    assert len(depths) == 1, f"leaves at different depths: {depths}"
    assert t.size == 64
    print(f"[ok] R-tree balanced: 64 objects, height {t.height()}, "
          f"all {len(t.leaf_depths())} leaves at depth {depths.pop()}")


def demo_parent_mbr_covers_children() -> None:
    """The structural invariant every operation must preserve."""
    t = _grid_tree()
    for node in t.all_nodes():
        if node.leaf:
            continue
        for e in node.entries:
            assert e.child is not None
            assert e.rect == e.child.mbr(), "parent entry MBR must equal child MBR"
    print("[ok] invariant: every parent entry's MBR is exactly the union of its "
          "child's entries")


def demo_range_query_prunes() -> None:
    """The point of the index: touch a handful of nodes, not all of them."""
    t = _grid_tree()
    total_nodes = sum(1 for _ in t.all_nodes())
    hits = t.search(Rect(0, 0, 2.2, 2.2))
    expected = {f"r{i},{j}" for i in range(3) for j in range(3)}
    assert set(hits) == expected, sorted(set(hits) ^ expected)
    assert t.nodes_visited < total_nodes, "query must prune subtrees"
    print(f"[ok] range query: {len(hits)} hits, visited {t.nodes_visited}/"
          f"{total_nodes} nodes (pruned the rest by MBR test)")


def demo_containment_is_stricter_than_intersection() -> None:
    """Same descent, different leaf test — and the results genuinely differ."""
    t = RTree(max_entries=4)
    t.insert(Rect(0, 0, 10, 10), "big_plot")       # straddles the query border
    t.insert(Rect(1, 1, 2, 2), "small_plot")       # entirely inside
    q = Rect(0, 0, 5, 5)

    hit = t.search(q)
    inside = t.contained_in(q)
    assert set(hit) == {"big_plot", "small_plot"}  # both OVERLAP the query
    assert set(inside) == {"small_plot"}           # only one is CONTAINED
    print("[ok] intersection returns 2 plots, containment returns 1 — the "
          "descent is identical, only the leaf predicate changes")


def demo_nearest_neighbour_matches_brute_force() -> None:
    t = _grid_tree()
    px, py = 3.3, 5.7

    def brute(k: int) -> list[tuple[float, str]]:
        cand = []
        for i in range(8):
            for j in range(8):
                r = Rect(i, j, i + 0.5, j + 0.5)
                cand.append((math.sqrt(r.mindist(px, py)), f"r{i},{j}"))
        cand.sort()
        return cand[:k]

    got = t.nearest(px, py, k=3)
    want = brute(3)
    assert [round(d, 9) for d, _ in got] == [round(d, 9) for d, _ in want], (got, want)
    total_nodes = sum(1 for _ in t.all_nodes())
    assert t.nodes_visited < total_nodes
    print(f"[ok] best-first 3-NN agrees with brute force {[o for _, o in got]}, "
          f"visiting {t.nodes_visited}/{total_nodes} nodes")


def demo_point_inside_mbr_has_zero_mindist() -> None:
    r = Rect(0, 0, 10, 10)
    assert r.mindist(5, 5) == 0.0            # inside -> lower bound is 0
    assert r.mindist(13, 5) == 9.0           # 3 units right -> 3^2
    assert r.mindist(13, 14) == 9.0 + 16.0   # diagonal -> 3^2 + 4^2
    print("[ok] mindist: 0 inside the MBR, squared axis gaps outside — the lower "
          "bound that makes branch-and-bound correct")


def demo_overlap_forces_multibranch_descent() -> None:
    """The R-tree's defining weakness, made visible.

    A road network: four horizontal streets and four vertical streets, each
    spanning the whole map. Every road is long and thin, so ANY group of roads
    has an enormous, nearly map-sized MBR — and sibling MBRs overlap massively.
    Now query an empty city block. No road is there, yet every subtree's MBR
    claims the block might be inside it, so the search visits the ENTIRE tree to
    return zero rows. A quadtree, whose cells are disjoint, would prune it.

    This is the shape of a real R-tree pathology: long/skewed geometries.
    """
    t = RTree(max_entries=4)
    for i in range(0, 10, 3):
        t.insert(Rect(0, i, 10, i + 0.4), f"road_h{i}")     # east-west streets
    for j in range(0, 10, 3):
        t.insert(Rect(j, 0, j + 0.4, 10), f"road_v{j}")     # north-south streets

    overlap = t.total_overlap()
    assert overlap > 0, "long thin geometries must produce overlapping MBRs"
    total_nodes = sum(1 for _ in t.all_nodes())

    found = t.search(Rect(1.45, 1.45, 1.55, 1.55))          # an empty city block
    assert found == [], found
    # Zero results, and yet we touched every node in the index.
    assert t.nodes_visited == total_nodes, (t.nodes_visited, total_nodes)
    print(f"[ok] overlap: sibling MBRs overlap by area {overlap:.1f}; a query "
          f"over an EMPTY block returns 0 rows after visiting {t.nodes_visited}/"
          f"{total_nodes} nodes — the whole tree. This is why R* minimizes "
          f"overlap, and why disjoint-cell structures (quadtree/geohash) win on "
          f"skewed data.")


def demo_delete_underflow_reinserts_and_shrinks() -> None:
    t = _grid_tree(n=4, M=4)                 # 16 objects
    assert t.size == 16
    h_before = t.height()

    for i in range(4):
        for j in range(4):
            if not (i == 0 and j == 0):
                assert t.delete(Rect(i, j, i + 0.5, j + 0.5), f"r{i},{j}")

    assert t.size == 1, t.size
    assert t.search(Rect(0, 0, 0.6, 0.6)) == ["r0,0"]
    assert t.height() <= h_before, "tree must shrink, never grow, on delete"
    assert set(t.leaf_depths()) == {t.height()}, "still balanced after deletes"
    print(f"[ok] delete: 15 removals -> condense + reinsert orphans; height "
          f"{h_before} -> {t.height()}, survivor still found, tree still balanced")


def demo_quadratic_split_separates_distant_seeds() -> None:
    """PickSeeds must pull the two most wasteful entries apart."""
    entries = [
        Entry(Rect(0, 0, 1, 1), obj="bottom_left"),
        Entry(Rect(9, 9, 10, 10), obj="top_right"),
        Entry(Rect(0, 0, 1.2, 1.2), obj="near_bl"),
        Entry(Rect(8.8, 8.8, 10, 10), obj="near_tr"),
    ]
    g1, g2 = quadratic_split(entries, m=1)
    names1 = {e.obj for e in g1}
    names2 = {e.obj for e in g2}
    assert {"bottom_left", "near_bl"} in (names1, names2), (names1, names2)
    assert {"top_right", "near_tr"} in (names1, names2), (names1, names2)
    # And the split is genuinely better than lumping everything together.
    combined = bounding_box([e.rect for e in entries]).area
    split_area = bounding_box([e.rect for e in g1]).area + \
        bounding_box([e.rect for e in g2]).area
    assert split_area < combined
    print(f"[ok] quadratic split: clusters separated; total MBR area "
          f"{combined:.1f} -> {split_area:.1f}")


def demo_how_real_rtrees_differ() -> None:
    print(
        "[note] How the real system differs: a production R-tree is a DISK "
        "structure — each node is one page, sized so M is ~50-200 entries, with "
        "a buffer pool, WAL and page-level locking underneath. PostGIS/SQLite "
        "ship the R*-variant (forced reinsert on first overflow; split minimizes "
        "overlap, area AND margin), which yields far less overlap than Guttman's "
        "quadratic split used here. Real engines also FILTER on the MBR and then "
        "REFINE against the exact polygon geometry; we stop at the MBR. Bulk "
        "loading (STR packing) builds a near-optimal tree in one pass. This file "
        "models the algorithms, not the storage engine."
    )


def main() -> None:
    demo_tree_stays_height_balanced()
    demo_parent_mbr_covers_children()
    demo_range_query_prunes()
    demo_containment_is_stricter_than_intersection()
    demo_nearest_neighbour_matches_brute_force()
    demo_point_inside_mbr_has_zero_mindist()
    demo_overlap_forces_multibranch_descent()
    demo_delete_underflow_reinserts_and_shrinks()
    demo_quadratic_split_separates_distant_seeds()
    demo_how_real_rtrees_differ()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A B+ tree orders keys on ONE axis, so it cannot answer a 2-D box query
#   without scanning a strip. An R-tree indexes REGIONS: every entry is
#   (minimum bounding rectangle -> child subtree or object), all leaves at the
#   same depth.
# - Sibling MBRs OVERLAP. That is the structural difference from quadtrees/k-d
#   trees (which partition space disjointly), it is why insertion stays cheap and
#   the tree stays balanced, and it is why a query may descend several subtrees.
#   Every split heuristic — linear, quadratic, R* — is an attempt to shrink it.
# - Insert = ChooseLeaf by LEAST ENLARGEMENT (ties: smallest area), split on
#   overflow, propagate upward; the root splits and the tree grows from the TOP,
#   which is what keeps it balanced. Delete = remove, and on underflow evict the
#   node and RE-INSERT its orphans from the root so they re-cluster.
# - k-NN is best-first branch-and-bound on MINDIST (the closest any point in an
#   MBR could be; 0 inside). Pop an object off the heap and it is provably the
#   next nearest neighbour. Range, intersection and containment share one descent
#   (recurse on INTERSECTION) and differ only in the leaf predicate.
# - Reach for an R-tree for SHAPES and mixed range/containment/k-NN inside a
#   database (PostGIS GiST, SQLite R*Tree). For high-churn POINTS at scale —
#   moving drivers — map to a geohash/S2/H3 cell id and use an ordinary 1-D
#   index; that turns "nearby" into a cell plus its neighbour ring.
# - Watch node overlap and nodes-visited-per-result. Rising overlap is spatial
#   index bloat: the tree stops pruning and degrades toward a scan.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Guttman, "R-Trees: A Dynamic Index Structure for Spatial Searching"
#   (SIGMOD 1984) — the original: ChooseLeaf, linear/quadratic split, CondenseTree —
#   http://www-db.deis.unibo.it/courses/SI-LS/papers/Gut84.pdf
# - Beckmann et al., "The R*-tree: An Efficient and Robust Access Method for
#   Points and Rectangles" (SIGMOD 1990) — overlap/margin minimization and
#   forced reinsert; what real engines implement —
#   https://dl.acm.org/doi/10.1145/93597.98741
# - Roussopoulos, Kelley & Vincent, "Nearest Neighbor Queries" (SIGMOD 1995) —
#   MINDIST/MINMAXDIST and the branch-and-bound k-NN search used above —
#   https://dl.acm.org/doi/10.1145/223784.223794
# - PostGIS docs — GiST indexes, filter-and-refine, and operator classes; the
#   R-tree as you will actually meet it in a query plan —
#   https://postgis.net/workshops/postgis-intro/indexing.html
# - Uber Engineering, "H3: A Hexagonal Hierarchical Spatial Index" — the
#   cell-id alternative for high-churn point data, and why they chose it —
#   https://www.uber.com/blog/h3/
# =============================================================================
