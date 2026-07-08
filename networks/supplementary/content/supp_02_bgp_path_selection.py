"""
===============================================================================
SUPPLEMENTARY 2 — BGP PATH SELECTION DEEP DIVE
===============================================================================

Gap filled: Phase 3 Day 21 (OSPF & BGP Overview — was overview level)
Asked at: Jump Trading, Citadel Securities, Two Sigma

Day 21 covers BGP at a high level. HFT interviews at Jump and Citadel go
deeper: they ask you to walk through the full path selection algorithm,
explain LOCAL_PREF for primary/backup exchange links, and understand BGP
convergence time implications.

=============================================================================
SECTION 1: BGP PATH SELECTION ALGORITHM
=============================================================================

When a BGP router receives multiple routes to the same prefix, it picks
the "best" using a strict tiebreaker sequence. The FIRST criterion that
breaks the tie wins — later criteria are never evaluated.

    Step | Criterion                    | Higher/Lower wins | HFT Notes
    -----|------------------------------|-------------------|--------------------
      1  | Highest Weight (Cisco-only)  | Higher            | Vendor-specific
      2  | Highest LOCAL_PREF           | Higher            | Primary vs backup
      3  | Locally originated           | Local             | Rare in HFT
      4  | Shortest AS_PATH             | Shorter           | Prepending makes longer
      5  | Lowest ORIGIN type           | IGP < EGP < ?     | Usually same
      6  | Lowest MED                   | Lower             | Inbound influence
      7  | eBGP over iBGP               | eBGP              | External preferred
      8  | Lowest IGP metric to next-hop| Lower             | Interior cost
      9  | Oldest eBGP route            | Older             | Stability
     10  | Lowest Router ID             | Lower             | Final tiebreaker
     11  | Lowest neighbor IP           | Lower             | Absolute last resort

INTERVIEW: "Walk through BGP path selection."
    Start with LOCAL_PREF (most commonly used by operators), then AS_PATH
    length, then MED, then eBGP vs iBGP, then IGP metric, then router ID.
    In practice, steps 1-3 resolve 90% of decisions. The key insight for
    HFT: LOCAL_PREF is how you control primary vs backup exchange links.

=============================================================================
SECTION 2: LOCAL_PREF — PRIMARY VS BACKUP LINKS
=============================================================================

LOCAL_PREF is set by the LOCAL router (not learned from peers). It controls
outbound traffic path selection within your AS.

    Exchange                    Your Colocation
    +--------+                  +------------------+
    |        |=== Primary =====>| Router A         |
    |  CME   |   LOCAL_PREF=200 | (preferred path) |
    |  Match |                  |                  |
    |  Engine|=== Backup ======>| Router B         |
    |        |   LOCAL_PREF=100 | (standby)        |
    +--------+                  +------------------+

    - All traffic flows via Router A (LOCAL_PREF 200 > 100)
    - If primary fails → BFD detects in 30ms → BGP withdraws
    - Backup route (LOCAL_PREF=100) becomes best → traffic shifts

    Setting LOCAL_PREF in route-map (Cisco-style):
      route-map PRIMARY permit 10
        set local-preference 200
      route-map BACKUP permit 10
        set local-preference 100

INTERVIEW: "How does LOCAL_PREF affect exchange link preference?"
    LOCAL_PREF is the primary knob for controlling which path outbound
    traffic takes. Higher LOCAL_PREF wins. We set 200 on primary exchange
    links and 100 on backups. On failure, BFD triggers BGP to withdraw
    the primary route, making the backup (LP=100) the best path.

=============================================================================
SECTION 3: MED — INFLUENCING INBOUND TRAFFIC
=============================================================================

MED (Multi-Exit Discriminator) influences how a NEIGHBOR routes traffic
TO you when there are multiple entry points.

    Your AS (65001)              Peer AS (65002)
    +-------------------+       +-------------------+
    |                   |       |                   |
    |  Router A --------|=======|-------- Router X  |
    |  (advertise       |  MED  |  "Use link to A   |
    |   MED=10)         |  =10  |   for this prefix"|
    |                   |       |                   |
    |  Router B --------|=======|-------- Router Y  |
    |  (advertise       |  MED  |                   |
    |   MED=100)        |  =100 |                   |
    +-------------------+       +-------------------+

    - Lower MED is preferred → peer sends traffic via Router A
    - MED is "advisory" — the peer can ignore it
    - MED comparison only applies between routes from the SAME neighbor AS

=============================================================================
SECTION 4: AS PATH PREPENDING
=============================================================================

AS path prepending makes a route look "longer" (more hops) to de-prefer it.
Used to influence INBOUND traffic from the internet at large.

    Normal:     65001 → 65002 → 65003    (AS_PATH length = 3)
    Prepended:  65001 65001 65001 → 65002 → 65003  (length = 5)

    The prepended path appears 5 hops away instead of 3, so BGP's
    "shortest AS_PATH" rule (step 4) prefers the non-prepended path.

    HFT context: Prepending is used on backup internet links or secondary
    exchange connections to ensure traffic normally flows via the primary.

INTERVIEW: "What is AS path prepending?"
    Adding your own AS number multiple times to the AS_PATH attribute to
    artificially lengthen it. Remote BGP routers see a longer path and
    prefer shorter alternatives. It's a blunt instrument — affects ALL
    remote routers, unlike MED which only affects direct peers.

=============================================================================
SECTION 5: BGP COMMUNITIES
=============================================================================

Communities are tags attached to routes that signal policy to peers.

    Well-known communities:
      NO_EXPORT (0xFFFFFF01)  — Don't advertise outside the local AS
      NO_ADVERTISE (0xFFFFFF02) — Don't advertise to ANY peer
      NO_EXPORT_SUBCONFED     — Don't export outside confederation

    Custom communities (AS:value format):
      65001:100 — "This is a primary route"
      65001:200 — "This is a backup route"
      65001:666 — "Blackhole this prefix" (DDoS mitigation)

    HFT use: Tag exchange routes with communities to apply consistent
    policy across the network. "All routes tagged 65001:100 get
    LOCAL_PREF=200" — one rule handles all primary links.

=============================================================================
SECTION 6: BGP CONVERGENCE AND HFT IMPACT
=============================================================================

BGP convergence after a failure:

    Phase              | Time (default) | Time (with BFD)
    -------------------|----------------|----------------
    Failure detection  | 90s (hold)     | 30ms (BFD)
    Route withdrawal   | ~1s            | ~1s
    Best path recomp   | ~1s            | ~1s
    FIB update         | ~10ms          | ~10ms
    Total              | ~92s           | ~2s

    Why convergence matters for HFT:
    - 92 seconds of lost exchange connectivity = catastrophic
    - Even 2 seconds is painful (thousands of missed market updates)
    - Some firms pre-program both paths and do application-level failover
      in <1ms, using BFD as the trigger signal
"""

import struct
import collections

# =============================================================================
# Demo 1: BGP Path Selection Simulator
# =============================================================================

BGPRoute = collections.namedtuple("BGPRoute", [
    "prefix", "next_hop", "local_pref", "as_path", "origin",
    "med", "ebgp", "igp_cost", "age_sec", "router_id", "label",
])


def select_best_path(routes):
    """Implement BGP best path selection algorithm."""
    if not routes:
        return None, []

    candidates = list(routes)
    reasons = []

    # Step 1: Highest LOCAL_PREF
    max_lp = max(r.local_pref for r in candidates)
    filtered = [r for r in candidates if r.local_pref == max_lp]
    if len(filtered) < len(candidates):
        reasons.append(f"LOCAL_PREF={max_lp} (eliminated {len(candidates)-len(filtered)} routes)")
        candidates = filtered
    if len(candidates) == 1:
        return candidates[0], reasons

    # Step 2: Shortest AS_PATH
    min_path = min(len(r.as_path) for r in candidates)
    filtered = [r for r in candidates if len(r.as_path) == min_path]
    if len(filtered) < len(candidates):
        reasons.append(f"AS_PATH length={min_path} (eliminated {len(candidates)-len(filtered)})")
        candidates = filtered
    if len(candidates) == 1:
        return candidates[0], reasons

    # Step 3: Lowest ORIGIN (IGP=0 < EGP=1 < INCOMPLETE=2)
    origin_map = {"igp": 0, "egp": 1, "incomplete": 2}
    min_origin = min(origin_map.get(r.origin, 2) for r in candidates)
    filtered = [r for r in candidates if origin_map.get(r.origin, 2) == min_origin]
    if len(filtered) < len(candidates):
        reasons.append(f"ORIGIN={min_origin}")
        candidates = filtered
    if len(candidates) == 1:
        return candidates[0], reasons

    # Step 4: Lowest MED (only among routes from same neighbor AS)
    min_med = min(r.med for r in candidates)
    filtered = [r for r in candidates if r.med == min_med]
    if len(filtered) < len(candidates):
        reasons.append(f"MED={min_med} (eliminated {len(candidates)-len(filtered)})")
        candidates = filtered
    if len(candidates) == 1:
        return candidates[0], reasons

    # Step 5: eBGP over iBGP
    ebgp_routes = [r for r in candidates if r.ebgp]
    if ebgp_routes and len(ebgp_routes) < len(candidates):
        reasons.append("eBGP preferred over iBGP")
        candidates = ebgp_routes
    if len(candidates) == 1:
        return candidates[0], reasons

    # Step 6: Lowest IGP cost to next-hop
    min_igp = min(r.igp_cost for r in candidates)
    filtered = [r for r in candidates if r.igp_cost == min_igp]
    if len(filtered) < len(candidates):
        reasons.append(f"IGP cost={min_igp}")
        candidates = filtered
    if len(candidates) == 1:
        return candidates[0], reasons

    # Step 7: Oldest route (highest age)
    max_age = max(r.age_sec for r in candidates)
    filtered = [r for r in candidates if r.age_sec == max_age]
    if len(filtered) < len(candidates):
        reasons.append(f"Oldest route (age={max_age}s)")
        candidates = filtered
    if len(candidates) == 1:
        return candidates[0], reasons

    # Step 8: Lowest Router ID
    min_rid = min(r.router_id for r in candidates)
    filtered = [r for r in candidates if r.router_id == min_rid]
    reasons.append(f"Lowest Router ID={min_rid}")
    return filtered[0], reasons


def demo_path_selection():
    """Demo: BGP path selection with multiple routes."""
    print("=" * 60)
    print("Demo 1: BGP Path Selection Simulator")
    print("=" * 60)

    # Scenario 1: LOCAL_PREF decides (primary vs backup)
    print("\n  --- Scenario 1: Primary vs Backup (LOCAL_PREF) ---")
    routes = [
        BGPRoute("10.0.0.0/24", "192.168.1.1", 200, [65001, 65002], "igp",
                 0, True, 10, 3600, "1.1.1.1", "Primary (CME via fiber)"),
        BGPRoute("10.0.0.0/24", "192.168.2.1", 100, [65001, 65002], "igp",
                 0, True, 10, 7200, "2.2.2.2", "Backup (CME via microwave)"),
    ]
    best, reasons = select_best_path(routes)
    print(f"  Routes: {len(routes)}")
    for r in routes:
        marker = " <<<" if r is best else ""
        print(f"    {r.label}: LP={r.local_pref}, AS_PATH={r.as_path}{marker}")
    print(f"  Decision: {' → '.join(reasons)}")
    print(f"  Winner: {best.label}")

    # Scenario 2: AS_PATH length decides
    print("\n  --- Scenario 2: AS_PATH Length ---")
    routes = [
        BGPRoute("10.0.0.0/24", "192.168.1.1", 100, [65001, 65002, 65003], "igp",
                 0, True, 10, 3600, "1.1.1.1", "Route A (3 hops)"),
        BGPRoute("10.0.0.0/24", "192.168.2.1", 100, [65001, 65002], "igp",
                 0, True, 10, 3600, "2.2.2.2", "Route B (2 hops)"),
        BGPRoute("10.0.0.0/24", "192.168.3.1", 100,
                 [65001, 65001, 65001, 65002, 65003], "igp",
                 0, True, 10, 3600, "3.3.3.3", "Route C (prepended, 5 hops)"),
    ]
    best, reasons = select_best_path(routes)
    print(f"  Routes: {len(routes)}")
    for r in routes:
        marker = " <<<" if r is best else ""
        print(f"    {r.label}: LP={r.local_pref}, path_len={len(r.as_path)}{marker}")
    print(f"  Decision: {' → '.join(reasons)}")
    print(f"  Winner: {best.label}")

    # Scenario 3: MED tiebreaker
    print("\n  --- Scenario 3: MED Tiebreaker ---")
    routes = [
        BGPRoute("10.0.0.0/24", "192.168.1.1", 100, [65002], "igp",
                 100, True, 10, 3600, "1.1.1.1", "Route A (MED=100)"),
        BGPRoute("10.0.0.0/24", "192.168.2.1", 100, [65002], "igp",
                 10, True, 10, 3600, "2.2.2.2", "Route B (MED=10)"),
    ]
    best, reasons = select_best_path(routes)
    print(f"  Routes: {len(routes)}")
    for r in routes:
        marker = " <<<" if r is best else ""
        print(f"    {r.label}: LP={r.local_pref}, MED={r.med}{marker}")
    print(f"  Decision: {' → '.join(reasons)}")
    print(f"  Winner: {best.label}")


# =============================================================================
# Demo 2: Failover Scenario — Primary Link Fails
# =============================================================================

def demo_failover_scenario():
    """Simulate BGP failover when primary exchange link fails."""
    print("\n" + "=" * 60)
    print("Demo 2: BGP Failover — Primary Link Failure")
    print("=" * 60)

    events = []

    # Initial state: two routes, primary preferred
    primary = BGPRoute("10.0.0.0/24", "192.168.1.1", 200,
                       [65002], "igp", 0, True, 10, 3600, "1.1.1.1",
                       "Primary")
    backup = BGPRoute("10.0.0.0/24", "192.168.2.1", 100,
                      [65002], "igp", 0, True, 20, 7200, "2.2.2.2",
                      "Backup")

    rib = [primary, backup]
    best, _ = select_best_path(rib)
    events.append((0, f"RIB has {len(rib)} routes. Best: {best.label} (LP={best.local_pref})"))
    events.append((0, "All traffic → Primary link"))

    # Link failure at t=1000ms
    events.append((1000, "*** PRIMARY LINK FAILURE ***"))

    # BFD detection
    events.append((1030, "BFD: 3 packets missed → session Down"))
    events.append((1030, "BFD notifies BGP: primary neighbor unreachable"))

    # BGP processes withdrawal
    events.append((1031, "BGP: Withdrawing primary route from RIB"))
    rib = [backup]
    best, _ = select_best_path(rib)
    events.append((1032, f"BGP: Best path recalculated → {best.label} (LP={best.local_pref})"))
    events.append((1035, "FIB updated. Traffic → Backup link"))
    events.append((1035, "Total failover: 35ms"))

    print()
    for t, msg in events:
        print(f"  [t={t:5d}ms] {msg}")

    # Without BFD comparison
    print(f"\n  Without BFD (BGP hold=90s): failover at t=91,000ms")
    print(f"  With BFD (10ms×3):          failover at t=1,035ms")
    print(f"  Improvement: {91_000 / 35:.0f}x faster")


# =============================================================================
# Demo 3: AS Path Prepending Calculator
# =============================================================================

def demo_prepending():
    """Show how prepending affects path selection across the internet."""
    print("\n" + "=" * 60)
    print("Demo 3: AS Path Prepending Effects")
    print("=" * 60)

    my_as = 65001
    print(f"\n  Your AS: {my_as}")
    print(f"  Prefix: 10.0.0.0/24 advertised via two upstreams\n")

    for prepend_count in range(5):
        as_path = [my_as] * (1 + prepend_count) + [65002]
        path_str = " ".join(str(a) for a in as_path)
        preferred = "<<<  PREFERRED" if prepend_count == 0 else ""
        print(f"  Prepend ×{prepend_count}: [{path_str}] "
              f"(length={len(as_path)}) {preferred}")

    print(f"\n  Rule: Remote routers prefer the SHORTEST AS_PATH.")
    print(f"  Prepending your own AS makes the path appear longer.")
    print(f"  Use on backup links to ensure traffic uses the primary.")


# =============================================================================
# Key Takeaways
# =============================================================================

KEY_TAKEAWAYS = """
KEY TAKEAWAYS
=============

1. BGP path selection is a strict tiebreaker: LOCAL_PREF → AS_PATH length
   → ORIGIN → MED → eBGP/iBGP → IGP cost → age → Router ID.

2. LOCAL_PREF is the primary tool for controlling outbound path preference.
   Set higher (200) on primary exchange links, lower (100) on backups.

3. MED influences inbound traffic from direct peers (lower is preferred).

4. AS path prepending makes a route look longer to de-prefer it globally.

5. BGP communities are tags for signaling policy (NO_EXPORT, blackhole, etc.).

6. BGP convergence without BFD: ~90 seconds. With BFD: ~2 seconds.
   Application-level failover can be even faster (<1ms).

7. In HFT interviews, you'll be asked to design dual-homed exchange
   connectivity. The answer involves LOCAL_PREF, BFD, and pre-configured
   backup sessions.
"""


if __name__ == "__main__":
    demo_path_selection()
    demo_failover_scenario()
    demo_prepending()
    print("\n" + KEY_TAKEAWAYS)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Cisco — BGP Best Path Selection Algorithm (the full ordered
#   tiebreaker: weight, LOCAL_PREF, AS_PATH, ORIGIN, MED, eBGP/iBGP,
#   IGP metric, router ID) —
#   https://www.cisco.com/c/en/us/support/docs/ip/border-gateway-protocol-bgp/13753-25.html
# - RFC 4271 — A Border Gateway Protocol 4 (BGP-4); Section 9.1
#   defines the decision process and route selection —
#   https://www.rfc-editor.org/rfc/rfc4271
# =============================================================================
