"""
Exercise — Day 1: The HLD Interview Framework (the 7-step method)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Practice the SCRIPT, not a system. You are handed a design prompt ("design a
pastebin") and must produce a filled 7-step frame: functional requirements,
non-functional requirements, capacity estimation, API, data model, high-level
design, and a deep-dive on the hardest part. The skill under test is running the
steps IN ORDER and not skipping one.

Below is a stub `PastebinFrame` you fill in. The reference solution follows, and
`tests()` asserts the reference produces a complete, well-ordered frame.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What are the 7 steps of the HLD framework, in order?
Q2. Why do you do capacity estimation BEFORE high-level design, not after?
Q3. Why explicitly state what is OUT of scope, and when in the interview?
Q4. In the deep-dive step, why only pick 1-2 topics instead of covering
    everything you can think of?
Q5. Your data model shows every read is a point-lookup by id and the workload is
    100:1 read-heavy. What does that tell you to put in the high-level design,
    and why?

--- ANSWERS ---
A1. (1) Functional requirements, (2) Non-functional requirements, (3) Capacity
    estimation, (4) API design, (5) Data model, (6) High-level design, (7) Deep
    dive & bottlenecks.
A2. Because the numbers pick the architecture. "100 QPS" and "1M QPS" are
    different systems; read:write ratio and data size decide whether you need a
    cache, CDN, or sharding. Drawing first forces you to guess, then rework.
A3. To BOUND an otherwise unbounded problem so it's answerable in the time given,
    and to show collaborative scoping — which is graded. Do it early, right after
    (or while) listing functional requirements.
A4. Time is finite; going a little deep on everything finishes nothing. Senior
    engineers work breadth-first then focus on the 1-2 riskiest/hardest parts and
    name the bottleneck, failure mode, and mitigation for each.
A5. Lead with a cache (and possibly a CDN): immutable, read-heavy, point-lookup
    data is the textbook case for caching so the hot path is a cache hit and the
    DB only serves cold misses.

=============================================================================
YOUR IMPLEMENTATION (fill in the stubs)
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Frame:
    """A minimal 7-step frame you populate for the pastebin prompt."""
    functional: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)
    non_functional: dict[str, str] = field(default_factory=dict)
    read_qps: float = 0.0
    write_qps: float = 0.0
    storage_bytes: int = 0
    api: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    hld_components: list[str] = field(default_factory=list)
    deep_dives: list[str] = field(default_factory=list)


def build_pastebin_frame() -> Frame:
    """Fill a 7-step Frame for a pastebin (paste text, get a short link to read).

    TODO(you): populate ALL seven steps. Estimation assumptions: 10M new pastes/
    day, 100:1 read:write, ~10 KB/paste, 5-year retention.
    """
    raise NotImplementedError


def missing_steps(frame: Frame) -> list[str]:
    """Return the names of any of the 7 steps left empty (your self-check).

    TODO(you): check each of the 7 buckets and return the names of empty ones.
    """
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_pastebin_frame() -> Frame:
    f = Frame()

    # (1) Functional requirements — the verbs.
    f.functional = [
        "create a paste (text + optional syntax/expiry) -> short link",
        "read a paste by its short link",
        "optional: paste expires after a TTL",
    ]
    # bound the problem
    f.out_of_scope = [
        "user accounts / auth",
        "editing an existing paste",
        "full-text search across pastes",
    ]

    # (2) Non-functional requirements — the -ilities.
    f.non_functional = {
        "scale": "10M new pastes/day",
        "latency": "read p99 < 200 ms",
        "availability": "99.9% for reads",
        "consistency": "eventual reads OK; link must be unique",
        "read_heavy": "~100:1 reads:writes",
    }

    # (3) Capacity estimation — daily / 86,400.
    writes = 10_000_000 / 86_400            # ~116 wps
    reads = writes * 100                    # ~11,574 rps
    f.write_qps = writes
    f.read_qps = reads
    # 10M/day * 10 KB * 365 * 5 years.
    f.storage_bytes = int(10_000_000 * 10 * 1024 * 365 * 5)

    # (4) API — the contract.
    f.api = [
        "POST /pastes {content, ttl?} -> {id}",
        "GET  /pastes/{id} -> {content}",
    ]

    # (5) Data model — access pattern picks the store.
    f.entities = [
        "Paste(id PK, content, created_at, expires_at?) "
        "-> blob store for content + KV for metadata (point lookup by id)",
    ]

    # (6) High-level design — read-heavy + immutable => lead with a cache/CDN.
    f.hld_components = [
        "CDN / cache in front of reads (pastes are immutable + read-heavy)",
        "L7 load balancer -> stateless paste service",
        "KV store for metadata keyed by id; blob store for large content",
        "id generator (base62 counter) for unique short links",
    ]

    # (7) Deep dive — the hard part, with bottleneck + mitigation.
    f.deep_dives = [
        "unique id generation at ~116 wps without collisions: partitioned "
        "counter + base62 (no hot-path coordination, no collision check)",
        "read path at ~11.6K rps: cache-aside; DB/blob only on cold miss",
    ]
    return f


def _ref_missing_steps(frame: Frame) -> list[str]:
    checks = [
        ("Functional requirements", bool(frame.functional)),
        ("Non-functional requirements", bool(frame.non_functional)),
        ("Capacity estimation", frame.read_qps > 0 or frame.write_qps > 0),
        ("API design", bool(frame.api)),
        ("Data model", bool(frame.entities)),
        ("High-level design", bool(frame.hld_components)),
        ("Deep dive & bottlenecks", bool(frame.deep_dives)),
    ]
    return [name for name, ok in checks if not ok]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    frame = _ref_pastebin_frame()

    # All 7 steps filled -> nothing missing.
    assert _ref_missing_steps(frame) == [], _ref_missing_steps(frame)

    # Estimation is internally consistent (100:1 read-heavy).
    assert abs(frame.read_qps / frame.write_qps - 100) < 1e-6
    assert abs(frame.write_qps - 10_000_000 / 86_400) < 1e-6

    # Read-heavy + immutable => the design must LEAD with a cache/CDN.
    assert "cache" in frame.hld_components[0].lower() \
        or "cdn" in frame.hld_components[0].lower()

    # The self-check actually catches a skipped step.
    half = Frame(functional=["do a thing"])
    missing = _ref_missing_steps(half)
    assert "Capacity estimation" in missing
    assert "Deep dive & bottlenecks" in missing
    assert len(missing) == 6


if __name__ == "__main__":
    tests()
    print("All tests passed.")
