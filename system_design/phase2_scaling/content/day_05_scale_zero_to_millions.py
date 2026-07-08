"""
=============================================================================
Day 5 — Scaling From Zero to Millions of Users
=============================================================================

Probed at: Uber, Amazon, Meta, Airbnb, and nearly every senior SWE loop.

This is the canonical "walk me through how you'd scale it" narrative. The
interviewer is NOT looking for exotic tech — they want to see that you can
evolve an architecture ONE bottleneck at a time and, at every step, say
exactly WHERE STATE LIVES. State is the thing that resists scaling: you can
clone stateless boxes for free, but every piece of durable/session state is a
coordination problem.

We model each stage as a small in-process "capacity vs architecture" object.
Each stage has a rough capacity (requests it can serve before it tips over)
and a description of where state lives. `main()` walks the ladder and asserts
that capacity strictly increases while the app tier becomes and stays
stateless — the two properties the story is actually about.

    THE LADDER (memorize this shape)
    --------------------------------
    Stage 0  single box:      [ app + db on one machine ]
    Stage 1  split tiers:     [ app ] --> [ db ]
    Stage 2  clone app:       [ app ][ app ] --LB--> [ db ]   (sessions?!)
    Stage 3  session store:   [ app ][ app ] --> [ session store ] + [ db ]
    Stage 4  read replicas:   [ app... ] --> [ db primary ] --> [ replicas ]
    Stage 5  cache:           [ app... ] --> [ cache ] --> [ db primary/replicas ]
    Stage 6  shard + CDN:     CDN edge + [ app... ] --> [ cache ] --> [ shard0 | shard1 | ...]

-----------------------------------------------------------------------------
WHERE STATE LIVES AT EACH STEP (this is the whole lesson)
-----------------------------------------------------------------------------
- Stage 0: EVERYTHING on one box. App memory holds sessions; disk holds the DB.
  One machine's failure loses both. Scales only vertically (bigger box).
- Stage 1: Split app and DB onto separate machines. Now you can scale them
  INDEPENDENTLY. State: DB on the DB box; sessions still in app memory.
- Stage 2: Put a load balancer in front and clone the app tier. THE TRAP:
  if sessions live in app memory, user hits app#2 and is "logged out". This
  is why "make the app tier STATELESS" is the recurring refrain.
- Stage 3: Move session state OUT of the app into a shared store (Redis) or
  a signed token (JWT). App tier is now truly stateless => clone freely.
- Stage 4: The DB is now the bottleneck (reads dominate most systems). Add
  READ REPLICAS; writes go to the primary, reads fan out to replicas. State:
  primary is the source of truth; replicas are eventually consistent copies.
- Stage 5: Even replicas cost. Put a CACHE (Redis/Memcached) in front for hot
  keys. State: cache holds a fast, possibly-stale COPY; DB stays truth.
- Stage 6: One DB can't hold the write volume or the data. SHARD by a
  partition key (writes now scale horizontally) and push static assets to a
  CDN at the edge. State: partitioned across shards; the edge caches bytes.

-----------------------------------------------------------------------------
THE GOTCHA THEY'RE TESTING
-----------------------------------------------------------------------------
Candidates jump straight to "microservices and Kafka." The signal an
interviewer wants is DISCIPLINE: identify the current bottleneck, apply the
smallest change that removes it, and name the new state/consistency problem it
introduces (sticky sessions, replication lag, cache invalidation, cross-shard
queries). Scaling is a sequence of trades, not a pile of buzzwords.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Stage:
    """One rung on the scaling ladder — a tiny capacity/architecture model.

    `capacity_rps` is a deliberately rough, illustrative number for the
    request rate this shape can serve before its narrated bottleneck tips it
    over. `app_tier_stateless` is the property the whole story hinges on.
    `state_location` names where durable/session state lives at this rung.
    """
    number: int
    name: str
    capacity_rps: int
    app_tier_stateless: bool
    state_location: str
    bottleneck_removed: str
    new_problem: str


def build_ladder() -> list[Stage]:
    """Return the canonical zero-to-millions ladder as ordered Stage models.

    Deterministic and importable so tests can assert the invariants the
    interview story is really about (capacity grows; app tier goes stateless
    and stays that way once you move sessions out).
    """
    return [
        Stage(
            number=0, name="Single box (app + DB together)",
            capacity_rps=100, app_tier_stateless=False,
            state_location="app process memory (sessions) + local disk (DB)",
            bottleneck_removed="none — the starting point",
            new_problem="one machine; failure loses everything; vertical-only",
        ),
        Stage(
            number=1, name="Split app and DB tiers",
            capacity_rps=500, app_tier_stateless=False,
            state_location="DB on its own box; sessions still in app memory",
            bottleneck_removed="app and DB fighting for the same CPU/RAM/disk",
            new_problem="a network hop appears; still a single app + single DB",
        ),
        Stage(
            number=2, name="Load balancer + cloned app tier",
            capacity_rps=2_000, app_tier_stateless=False,
            state_location="sessions STILL in per-app memory (the trap)",
            bottleneck_removed="single app box CPU",
            new_problem="sticky-session bug: user bounced to app#2 is logged out",
        ),
        Stage(
            number=3, name="Externalize session state (stateless app tier)",
            capacity_rps=5_000, app_tier_stateless=True,
            state_location="shared session store (Redis) or signed JWT; DB truth",
            bottleneck_removed="session affinity — app tier now clones freely",
            new_problem="reads now hammer the single DB primary",
        ),
        Stage(
            number=4, name="Read replicas",
            capacity_rps=20_000, app_tier_stateless=True,
            state_location="primary = source of truth; replicas = eventual copies",
            bottleneck_removed="read load on the single DB",
            new_problem="replication lag => read-your-writes can go stale",
        ),
        Stage(
            number=5, name="Cache layer for hot data",
            capacity_rps=80_000, app_tier_stateless=True,
            state_location="cache holds a fast, possibly-stale COPY; DB truth",
            bottleneck_removed="repeated reads of hot keys hitting the DB",
            new_problem="cache invalidation + stampede on expiry",
        ),
        Stage(
            number=6, name="Shard the DB + push assets to a CDN",
            capacity_rps=500_000, app_tier_stateless=True,
            state_location="data partitioned across shards; edge caches bytes",
            bottleneck_removed="single-primary write ceiling and static egress",
            new_problem="cross-shard queries + partition-key choice are forever",
        ),
    ]


def capacity_after(stage_number: int, ladder: list[Stage] | None = None) -> int:
    """Importable helper: capacity (rough RPS) once you've reached `stage_number`.

    Pure function over the ladder model — handy in tests.
    """
    ladder = ladder or build_ladder()
    for stage in ladder:
        if stage.number == stage_number:
            return stage.capacity_rps
    raise ValueError(f"no such stage: {stage_number}")


# --- A tiny simulation of the STAGE-2 sticky-session trap --------------------

@dataclass
class _InMemoryApp:
    """An app box that keeps sessions in LOCAL memory (the anti-pattern)."""
    name: str
    sessions: dict[str, str] = field(default_factory=dict)

    def login(self, user: str, token: str) -> None:
        self.sessions[token] = user

    def whoami(self, token: str) -> str | None:
        return self.sessions.get(token)


class _SharedSessionStore:
    """Stage-3 fix: one store all app boxes read/write (models Redis)."""

    def __init__(self) -> None:
        self._sessions: dict[str, str] = {}

    def login(self, user: str, token: str) -> None:
        self._sessions[token] = user

    def whoami(self, token: str) -> str | None:
        return self._sessions.get(token)


def demo_ladder_invariants() -> None:
    """Capacity strictly increases; app tier goes stateless at stage 3 and stays."""
    ladder = build_ladder()
    print("Stage | Capacity (RPS) | Stateless app | Where state lives")
    print("------+----------------+---------------+------------------------------")
    for s in ladder:
        print(f"  {s.number}   | {s.capacity_rps:>13,} | "
              f"{'yes' if s.app_tier_stateless else 'NO ':>13} | {s.state_location}")

    # Capacity must grow at every rung — each change removes a real bottleneck.
    caps = [s.capacity_rps for s in ladder]
    assert caps == sorted(caps) and len(set(caps)) == len(caps), caps

    # The app tier is stateful until we externalize sessions (stage 3), then
    # it stays stateless for every rung after. That monotonic flip is the story.
    flipped_at = next(s.number for s in ladder if s.app_tier_stateless)
    assert flipped_at == 3, flipped_at
    assert all(s.app_tier_stateless for s in ladder if s.number >= 3)
    print(f"[ok] capacity grows monotonically; app tier goes stateless at stage {flipped_at}")


def demo_sticky_session_trap() -> None:
    """Show the concrete bug: local sessions break behind a load balancer."""
    app1, app2 = _InMemoryApp("app1"), _InMemoryApp("app2")

    # User logs in — the LB happened to route them to app1.
    app1.login("alice", token="tok-123")
    assert app1.whoami("tok-123") == "alice"

    # Next request round-robins to app2, which never saw the login => logged out.
    assert app2.whoami("tok-123") is None
    print("[ok] stage-2 trap: session on app1 is invisible to app2 (logged out)")

    # Stage-3 fix: a shared store makes any app box able to resolve the session.
    store = _SharedSessionStore()
    store.login("alice", token="tok-123")           # whichever box handled login
    assert store.whoami("tok-123") == "alice"       # app1 can read it
    assert store.whoami("tok-123") == "alice"       # app2 reads the SAME store
    print("[ok] stage-3 fix: shared session store => app tier is stateless")


def demo_read_write_split() -> None:
    """Model a read-heavy workload served by a primary + N replicas.

    Writes must hit the primary (source of truth); reads spread over replicas.
    We just show the arithmetic that motivates replicas: with a 20:1 read:write
    ratio, replicas absorb the overwhelming majority of the traffic.
    """
    reads, writes = 20_000, 1_000
    replicas = 4
    per_replica_reads = reads / replicas
    # The primary only carries writes (+ replication fan-out), not the read flood.
    assert per_replica_reads < reads          # each replica sees a fraction
    assert per_replica_reads == 5_000
    print(f"[ok] read/write split: {reads} reads over {replicas} replicas "
          f"= {per_replica_reads:.0f}/replica; primary carries {writes} writes")


def main() -> None:
    print("=== Day 5: Scale 0 -> millions — the capacity/architecture ladder ===\n")
    demo_ladder_invariants()
    print()
    demo_sticky_session_trap()
    print()
    demo_read_write_split()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Scale one bottleneck at a time: single box -> split tiers -> LB + cloned app
#   -> externalize sessions -> read replicas -> cache -> shard + CDN. Each rung
#   removes ONE limit and introduces ONE new problem; name both.
# - "Make the app tier STATELESS" is the load-bearing move. Once sessions live in
#   a shared store (Redis) or a signed token, you can clone app boxes for free
#   behind a load balancer. Local session memory is the classic sticky-session bug.
# - Know WHERE STATE LIVES at every step: app memory, session store, DB primary,
#   eventually-consistent replicas, cache copy, sharded partitions, CDN edge.
#   State is what resists horizontal scaling.
# - Reads dominate most systems, so replicas come before sharding. Replicas buy
#   read throughput at the cost of replication lag (stale reads / read-your-writes).
# - Caching buys the next order of magnitude but adds invalidation and stampede
#   problems (Day 7). Sharding is last because the partition-key choice is nearly
#   irreversible and reintroduces cross-partition queries (Day 9).
# - Vertical scaling (bigger box) is the quick first lever but caps out and is a
#   single point of failure; horizontal scaling (more boxes) is the endgame and
#   is only cheap for STATELESS tiers.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - AWS, "Scaling on AWS (Part 4): >One Million Users" — the same
#   one-bottleneck-at-a-time ladder (multi-AZ, load balancing, read replicas,
#   cache, CDN) walked in prose —
#   https://aws.amazon.com/blogs/startups/scaling-on-aws-part-4-one-million-users/
# - AWS re:Invent 2023, "Scaling on AWS for the first 10 million users"
#   (slides) — the canonical zero-to-millions scaling deck, stage by stage —
#   https://d1.awsstatic.com/events/Summits/reinvent2023/ARC206_Scaling-on-AWS-for-the-first-10-million-users.pdf
# =============================================================================
