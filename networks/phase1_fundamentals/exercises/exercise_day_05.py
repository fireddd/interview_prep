"""
Exercise Day 5: Network Topologies
====================================
Topics: Star, mesh, ring, fat-tree, leaf-spine architectures.
Focus on topology properties relevant to HFT: bisection bandwidth,
fault tolerance, latency, and path diversity.

Quiz Questions:

    1. In a full mesh topology with N nodes, how many links are required?
       a) N
       b) N * (N - 1) / 2
       c) N * (N - 1)
       d) 2^N

    2. What is the bisection bandwidth of a network?
       a) The maximum throughput of a single link
       b) The total bandwidth of all links in the network
       c) The minimum bandwidth across any cut that divides the network in half
       d) The bandwidth between the two most distant nodes

    3. In a leaf-spine topology, what is the maximum number of hops
       between any two servers connected to different leaf switches?
       a) 1
       b) 2
       c) 3
       d) 4

    4. Which topology provides the lowest worst-case latency between
       any two nodes (for a given number of nodes and links)?
       a) Ring
       b) Star
       c) Full mesh
       d) Bus

    5. In a fat-tree topology used in data centers, what happens to
       link bandwidth as you move toward the root?
       a) It decreases proportionally
       b) It stays the same per link but aggregate bandwidth is maintained
       c) It doubles at each level
       d) It is irrelevant since fat-trees use equal-cost multipath

    Answers: 1-b, 2-c, 3-c, 4-c, 5-b
"""

from collections import defaultdict, deque
from typing import Dict, List, Optional, Set, Tuple
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# ============================================================================
# Exercise 1: Topology Graph Class
# ============================================================================

class TopologyGraph:
    """
    Implement a graph class that can represent network topologies.

    Requirements:
    - Undirected graph with weighted edges (weight = link bandwidth in Gbps)
    - Methods: add_node, add_link, get_neighbors, get_link_bandwidth, node_count,
      link_count
    - Support building standard topologies via class methods:
      build_star(n, bandwidth) - one central switch, n leaf nodes
      build_ring(n, bandwidth) - n nodes in a ring
      build_full_mesh(n, bandwidth) - n nodes, every pair connected
    """

    def __init__(self):
        # TODO: Initialize the graph data structure
        pass

    def add_node(self, node_id: str) -> None:
        # TODO: Add a node to the topology
        pass

    def add_link(self, node_a: str, node_b: str, bandwidth: float) -> None:
        # TODO: Add a bidirectional link with given bandwidth (Gbps)
        pass

    def get_neighbors(self, node_id: str) -> List[str]:
        # TODO: Return list of neighbors for a node
        pass

    def get_link_bandwidth(self, node_a: str, node_b: str) -> Optional[float]:
        # TODO: Return bandwidth of link between two nodes, None if no link
        pass

    def node_count(self) -> int:
        # TODO: Return number of nodes
        pass

    def link_count(self) -> int:
        # TODO: Return number of undirected links
        pass

    @classmethod
    def build_star(cls, n: int, bandwidth: float = 10.0) -> "TopologyGraph":
        # TODO: Build star topology with central node "sw0" and leaves "h0".."h{n-1}"
        pass

    @classmethod
    def build_ring(cls, n: int, bandwidth: float = 10.0) -> "TopologyGraph":
        # TODO: Build ring topology with nodes "n0".."n{n-1}"
        pass

    @classmethod
    def build_full_mesh(cls, n: int, bandwidth: float = 10.0) -> "TopologyGraph":
        # TODO: Build full mesh with nodes "n0".."n{n-1}"
        pass


# ============================================================================
# Exercise 2: Full Mesh Link Calculation
# ============================================================================

def full_mesh_links(n: int) -> int:
    """
    Calculate the number of links needed for a full mesh of N nodes.

    For a full mesh, every node connects to every other node exactly once.
    Return the total number of undirected links.

    >>> full_mesh_links(2)
    1
    >>> full_mesh_links(4)
    6
    >>> full_mesh_links(10)
    45
    """
    # TODO: Implement
    pass


def mesh_cost_comparison(node_counts: List[int], cost_per_link: float) -> Dict[str, List[float]]:
    """
    Compare cabling costs for star vs ring vs full mesh topologies.

    For each node count in the list, calculate total cost for:
    - Star: N links (each leaf to center)
    - Ring: N links (circular)
    - Full mesh: N*(N-1)/2 links

    Return dict with keys "star", "ring", "full_mesh" mapping to lists of costs.

    >>> result = mesh_cost_comparison([4, 8], 100.0)
    >>> result["star"]
    [400.0, 800.0]
    >>> result["full_mesh"]
    [600.0, 2800.0]
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 3: Shortest Path in Leaf-Spine
# ============================================================================

def build_leaf_spine(num_leaves: int, num_spines: int,
                     bandwidth: float = 40.0) -> TopologyGraph:
    """
    Build a leaf-spine (Clos) topology.

    - Spine switches: "spine0", "spine1", ..., "spine{num_spines-1}"
    - Leaf switches: "leaf0", "leaf1", ..., "leaf{num_leaves-1}"
    - Every leaf connects to every spine (full bipartite between layers)
    - Each leaf has 2 hosts: "h{leaf_idx}_0" and "h{leaf_idx}_1"
      connected at 10 Gbps to their leaf switch.
    - Leaf-spine links use the given bandwidth.

    Return the populated TopologyGraph.
    """
    # TODO: Implement
    pass


def shortest_path(graph: TopologyGraph, src: str, dst: str) -> Optional[List[str]]:
    """
    Find shortest path (by hop count) between src and dst using BFS.

    Return the path as a list of node IDs from src to dst inclusive.
    Return None if no path exists.

    >>> topo = build_leaf_spine(4, 2)
    >>> path = shortest_path(topo, "h0_0", "h3_1")
    >>> len(path)  # h0_0 -> leaf0 -> spineX -> leaf3 -> h3_1
    5
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 4: Bisection Bandwidth
# ============================================================================

def bisection_bandwidth_star(n: int, link_bw: float) -> float:
    """
    Calculate bisection bandwidth for a star topology.

    A star with N leaf nodes and 1 central switch. To split the network
    in half, you must cut roughly N/2 links through the center.
    Return the minimum bandwidth across any such bisecting cut.

    For a star, the bisection bandwidth = ceil(N/2) * link_bw
    (the best bisection cuts the minimum number of links).

    Actually: for a star the minimum bisection cut always goes through
    the center. Splitting N+1 nodes into two halves of floor((N+1)/2)
    and ceil((N+1)/2) requires cutting floor((N+1)/2) links.
    The bisection bandwidth = floor((N+1)/2) * link_bw.

    Simplification for this exercise: assume we are bisecting the N leaf
    nodes only (ignore the switch as a compute node). Then:
    bisection_bw = (N // 2) * link_bw

    >>> bisection_bandwidth_star(4, 10.0)
    20.0
    >>> bisection_bandwidth_star(8, 25.0)
    100.0
    """
    # TODO: Implement
    pass


def bisection_bandwidth_full_mesh(n: int, link_bw: float) -> float:
    """
    Calculate bisection bandwidth for a full mesh topology.

    Split N nodes into two groups of N/2. Each node in group A connects
    to every node in group B. Number of cross-links = (N/2)^2.
    bisection_bw = (N/2)^2 * link_bw  (for even N)

    >>> bisection_bandwidth_full_mesh(4, 10.0)
    40.0
    >>> bisection_bandwidth_full_mesh(8, 10.0)
    160.0
    """
    # TODO: Implement
    pass


def bisection_bandwidth_ring(n: int, link_bw: float) -> float:
    """
    Calculate bisection bandwidth for a ring topology.

    A ring always has exactly 2 links crossing any bisection.
    bisection_bw = 2 * link_bw

    >>> bisection_bandwidth_ring(4, 10.0)
    20.0
    >>> bisection_bandwidth_ring(100, 10.0)
    20.0
    """
    # TODO: Implement
    pass


# ============================================================================
# Exercise 5: Link Failure and Alternative Paths
# ============================================================================

def find_all_paths(graph: TopologyGraph, src: str, dst: str,
                   max_depth: int = 10) -> List[List[str]]:
    """
    Find all simple paths from src to dst up to max_depth hops using DFS.
    Return list of paths, each path is a list of node IDs.

    >>> topo = TopologyGraph.build_ring(4)
    >>> paths = find_all_paths(topo, "n0", "n2")
    >>> len(paths)  # clockwise and counterclockwise
    2
    """
    # TODO: Implement
    pass


def simulate_link_failure(graph: TopologyGraph, node_a: str, node_b: str) -> TopologyGraph:
    """
    Return a NEW TopologyGraph with the link between node_a and node_b removed.
    The original graph must not be modified.

    If the link does not exist, return a copy of the original graph unchanged.
    """
    # TODO: Implement
    pass


def evaluate_redundancy(graph: TopologyGraph, src: str, dst: str) -> Dict:
    """
    Evaluate path redundancy between src and dst.

    Return a dict with:
    - "total_paths": number of simple paths (up to depth 10)
    - "min_hops": hop count of shortest path
    - "max_single_link_failures_survivable": the number of distinct links
      that can individually fail while still leaving at least one path.
      (Test each link on any path; count how many single-link removals
       still leave connectivity between src and dst.)
    """
    # TODO: Implement
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class TopologyGraphSolution:
    """Solution implementation of the topology graph."""

    def __init__(self):
        self.nodes: Set[str] = set()
        self.adj: Dict[str, Dict[str, float]] = defaultdict(dict)

    def add_node(self, node_id: str) -> None:
        self.nodes.add(node_id)
        if node_id not in self.adj:
            self.adj[node_id] = {}

    def add_link(self, node_a: str, node_b: str, bandwidth: float) -> None:
        self.add_node(node_a)
        self.add_node(node_b)
        self.adj[node_a][node_b] = bandwidth
        self.adj[node_b][node_a] = bandwidth

    def get_neighbors(self, node_id: str) -> List[str]:
        return list(self.adj.get(node_id, {}).keys())

    def get_link_bandwidth(self, node_a: str, node_b: str) -> Optional[float]:
        return self.adj.get(node_a, {}).get(node_b)

    def node_count(self) -> int:
        return len(self.nodes)

    def link_count(self) -> int:
        links = set()
        for a in self.adj:
            for b in self.adj[a]:
                links.add((min(a, b), max(a, b)))
        return len(links)

    @classmethod
    def build_star(cls, n: int, bandwidth: float = 10.0) -> "TopologyGraphSolution":
        g = cls()
        g.add_node("sw0")
        for i in range(n):
            g.add_link("sw0", f"h{i}", bandwidth)
        return g

    @classmethod
    def build_ring(cls, n: int, bandwidth: float = 10.0) -> "TopologyGraphSolution":
        g = cls()
        for i in range(n):
            g.add_link(f"n{i}", f"n{(i + 1) % n}", bandwidth)
        return g

    @classmethod
    def build_full_mesh(cls, n: int, bandwidth: float = 10.0) -> "TopologyGraphSolution":
        g = cls()
        for i in range(n):
            for j in range(i + 1, n):
                g.add_link(f"n{i}", f"n{j}", bandwidth)
        return g


def solution_full_mesh_links(n: int) -> int:
    return n * (n - 1) // 2


def solution_mesh_cost_comparison(
    node_counts: List[int], cost_per_link: float
) -> Dict[str, List[float]]:
    result: Dict[str, List[float]] = {"star": [], "ring": [], "full_mesh": []}
    for n in node_counts:
        result["star"].append(n * cost_per_link)
        result["ring"].append(n * cost_per_link)
        result["full_mesh"].append(n * (n - 1) / 2 * cost_per_link)
    return result


def solution_build_leaf_spine(
    num_leaves: int, num_spines: int, bandwidth: float = 40.0
) -> TopologyGraphSolution:
    g = TopologyGraphSolution()
    for s in range(num_spines):
        g.add_node(f"spine{s}")
    for lf in range(num_leaves):
        g.add_node(f"leaf{lf}")
        for s in range(num_spines):
            g.add_link(f"leaf{lf}", f"spine{s}", bandwidth)
        for h in range(2):
            g.add_link(f"leaf{lf}", f"h{lf}_{h}", 10.0)
    return g


def solution_shortest_path(
    graph: TopologyGraphSolution, src: str, dst: str
) -> Optional[List[str]]:
    if src == dst:
        return [src]
    visited = {src}
    queue: deque = deque([(src, [src])])
    while queue:
        node, path = queue.popleft()
        for neighbor in graph.get_neighbors(node):
            if neighbor == dst:
                return path + [neighbor]
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, path + [neighbor]))
    return None


def solution_bisection_bandwidth_star(n: int, link_bw: float) -> float:
    return (n // 2) * link_bw


def solution_bisection_bandwidth_full_mesh(n: int, link_bw: float) -> float:
    half = n // 2
    return half * half * link_bw


def solution_bisection_bandwidth_ring(n: int, link_bw: float) -> float:
    return 2 * link_bw


def solution_find_all_paths(
    graph: TopologyGraphSolution, src: str, dst: str, max_depth: int = 10
) -> List[List[str]]:
    results: List[List[str]] = []

    def dfs(current: str, path: List[str], visited: Set[str]):
        if len(path) > max_depth + 1:
            return
        if current == dst:
            results.append(list(path))
            return
        for neighbor in graph.get_neighbors(current):
            if neighbor not in visited:
                visited.add(neighbor)
                path.append(neighbor)
                dfs(neighbor, path, visited)
                path.pop()
                visited.discard(neighbor)

    dfs(src, [src], {src})
    return results


def solution_simulate_link_failure(
    graph: TopologyGraphSolution, node_a: str, node_b: str
) -> TopologyGraphSolution:
    new_graph = TopologyGraphSolution()
    for node in graph.nodes:
        new_graph.add_node(node)
    for a in graph.adj:
        for b, bw in graph.adj[a].items():
            if a < b:
                if (a == node_a and b == node_b) or (a == node_b and b == node_a):
                    continue
                new_graph.add_link(a, b, bw)
    return new_graph


def solution_evaluate_redundancy(
    graph: TopologyGraphSolution, src: str, dst: str
) -> Dict:
    all_paths = solution_find_all_paths(graph, src, dst)
    total_paths = len(all_paths)
    min_hops = min(len(p) - 1 for p in all_paths) if all_paths else -1

    # Collect all links that appear on any path
    links_on_paths: Set[Tuple[str, str]] = set()
    for path in all_paths:
        for i in range(len(path) - 1):
            a, b = path[i], path[i + 1]
            links_on_paths.add((min(a, b), max(a, b)))

    survivable = 0
    for a, b in links_on_paths:
        failed_graph = solution_simulate_link_failure(graph, a, b)
        remaining = solution_find_all_paths(failed_graph, src, dst)
        if len(remaining) > 0:
            survivable += 1

    return {
        "total_paths": total_paths,
        "min_hops": min_hops,
        "max_single_link_failures_survivable": survivable,
    }


# ============================================================================
# Main: run solutions and verify
# ============================================================================

if __name__ == "__main__":
    print("=== Day 5 Solutions: Network Topologies ===\n")

    # Exercise 1: Topology graph
    star = TopologyGraphSolution.build_star(4)
    print(f"Star(4): {star.node_count()} nodes, {star.link_count()} links")
    ring = TopologyGraphSolution.build_ring(6)
    print(f"Ring(6): {ring.node_count()} nodes, {ring.link_count()} links")
    mesh = TopologyGraphSolution.build_full_mesh(5)
    print(f"Mesh(5): {mesh.node_count()} nodes, {mesh.link_count()} links")

    # Exercise 2: Full mesh links
    for n in [2, 4, 8, 16]:
        print(f"Full mesh links for {n} nodes: {solution_full_mesh_links(n)}")
    costs = solution_mesh_cost_comparison([4, 8, 16], 500.0)
    print(f"Cost comparison (4,8,16 nodes @ $500/link): {costs}")

    # Exercise 3: Leaf-spine shortest path
    ls = solution_build_leaf_spine(4, 2)
    print(f"\nLeaf-spine(4 leaves, 2 spines): {ls.node_count()} nodes, {ls.link_count()} links")
    path = solution_shortest_path(ls, "h0_0", "h3_1")
    print(f"Shortest path h0_0 -> h3_1: {path} ({len(path) - 1} hops)")
    path2 = solution_shortest_path(ls, "h0_0", "h0_1")
    print(f"Shortest path h0_0 -> h0_1: {path2} ({len(path2) - 1} hops)")

    # Exercise 4: Bisection bandwidth
    print(f"\nBisection BW star(8, 10Gbps): {solution_bisection_bandwidth_star(8, 10.0)} Gbps")
    print(f"Bisection BW mesh(8, 10Gbps): {solution_bisection_bandwidth_full_mesh(8, 10.0)} Gbps")
    print(f"Bisection BW ring(8, 10Gbps): {solution_bisection_bandwidth_ring(8, 10.0)} Gbps")

    # Exercise 5: Link failure and redundancy
    print("\n--- Redundancy Analysis ---")
    ring6 = TopologyGraphSolution.build_ring(6)
    red_ring = solution_evaluate_redundancy(ring6, "n0", "n3")
    print(f"Ring(6) n0->n3: {red_ring}")

    mesh4 = TopologyGraphSolution.build_full_mesh(4)
    red_mesh = solution_evaluate_redundancy(mesh4, "n0", "n3")
    print(f"Mesh(4) n0->n3: {red_mesh}")

    ls_red = solution_evaluate_redundancy(ls, "h0_0", "h3_1")
    print(f"Leaf-spine h0_0->h3_1: {ls_red}")
