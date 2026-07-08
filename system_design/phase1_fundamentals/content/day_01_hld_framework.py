"""
=============================================================================
Day 1 — The HLD Interview Framework (the 7-step method)
=============================================================================

Probed at: Uber, DE Shaw, Amazon, Google, Meta — every senior system-design loop.

A system-design round is not a memory test; it's a test of whether you can drive
an ambiguous, open-ended problem to a defensible design under time pressure
WITHOUT flailing. The single biggest failure mode is jumping straight to boxes
and arrows ("I'll put a load balancer here...") before pinning down what you're
even building. The fix is a repeatable SCRIPT you run every time, so the
structure is muscle memory and your brain is free for the hard tradeoffs.

This file encodes that script as a runnable `DesignFrame`: seven steps you fill
in, in order, for a sample system (a URL shortener), then print as a clean,
interview-ready frame. It is an IN-PROCESS MODEL of the *method*, not of any
real service — the point is the walk, not a running shortener.

-----------------------------------------------------------------------------
THE 7 STEPS (say them out loud at the start; it buys you credibility + time)
-----------------------------------------------------------------------------
  1. FUNCTIONAL REQUIREMENTS   — what the system DOES (the features/verbs).
  2. NON-FUNCTIONAL REQS       — how well: scale, latency, availability,
                                 consistency, durability, cost. The "-ilities".
  3. CAPACITY ESTIMATION       — back-of-envelope QPS, storage, bandwidth. This
                                 sizes every later decision (cache? shard? CDN?).
  4. API DESIGN                — the contract: a handful of endpoints, the read
                                 and write paths made concrete.
  5. DATA MODEL                — entities, keys, and the ACCESS PATTERNS that
                                 pick your storage (SQL vs KV vs blob vs search).
  6. HIGH-LEVEL DESIGN         — the boxes and arrows: client → LB → service →
                                 cache → DB, plus async paths. One clean diagram.
  7. DEEP DIVE & BOTTLENECKS   — pick the 1–2 hardest parts and go deep; name the
                                 bottleneck, the failure mode, and the mitigation.

    ┌─ narrow the problem ─┐   ┌──── size it ────┐   ┌─── draw + defend ───┐
    (1) funcs → (2) non-funcs → (3) estimate → (4) API → (5) data → (6) HLD → (7) deep dive
        WHAT          HOW WELL       HOW BIG      CONTRACT   STORAGE    PICTURE    THE HARD PART

-----------------------------------------------------------------------------
WHY THIS ORDER (the gotcha each step defuses)
-----------------------------------------------------------------------------
- Requirements FIRST because scope is the trap: an unbounded problem is
  un-answerable, so you cut it down with the interviewer ("in-scope: create +
  redirect; out-of-scope: analytics, custom domains"). This is collaboration,
  and they are grading it.
- Estimation BEFORE architecture because numbers pick the architecture. "100 QPS"
  and "1M QPS" are different systems. If you don't know read:write ratio and data
  size, you can't justify a cache, a CDN, or sharding — you're just guessing.
- API + data model BEFORE the diagram because the access patterns (read-heavy?
  point lookups? range scans?) decide the storage, and the storage shapes the
  boxes. Drawing first and back-filling storage is how you paint yourself into a
  corner.
- Deep dive LAST and only on 1–2 things, because breadth-first-then-focus is how
  senior engineers actually work. Trying to go deep on everything runs out the
  clock with nothing finished.

-----------------------------------------------------------------------------
TIME BUDGET (a 45-min round)
-----------------------------------------------------------------------------
   5 min  requirements (functional + non-functional), agree on scope
   5 min  capacity estimation (QPS, storage, bandwidth)
   5 min  API + data model
  10 min  high-level design (draw it, talk the request path)
  15 min  deep dive on the 1–2 hardest parts + bottlenecks
   5 min  wrap: recap tradeoffs, what you'd do with more time
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


# --- The frame: one dataclass per step, composed into the 7-step walk --------

@dataclass
class Requirements:
    """Steps 1 & 2: what the system does, and how well it must do it."""
    functional: list[str] = field(default_factory=list)      # the verbs
    out_of_scope: list[str] = field(default_factory=list)    # scope you CUT
    non_functional: dict[str, str] = field(default_factory=dict)  # the -ilities


@dataclass
class Estimate:
    """Step 3: the sized-up numbers that justify every later choice."""
    read_qps: float
    write_qps: float
    storage_5yr_bytes: int
    notes: list[str] = field(default_factory=list)

    @property
    def read_write_ratio(self) -> float:
        return self.read_qps / self.write_qps if self.write_qps else float("inf")


@dataclass
class Endpoint:
    """Step 4: one line of the API contract."""
    method: str
    path: str
    purpose: str


@dataclass
class Entity:
    """Step 5: one stored entity + the access pattern that shapes its storage."""
    name: str
    key: str
    fields: list[str]
    access_pattern: str
    store: str            # the storage choice justified by the access pattern


@dataclass
class DeepDive:
    """Step 7: a hard part named with its bottleneck and mitigation."""
    topic: str
    bottleneck: str
    mitigation: str


class DesignFrame:
    """The 7-step interview method as a fillable, printable structure.

    You construct it step by step (mirroring how you'd talk in the room), then
    `render()` prints a clean frame. Import it and inspect any step for tests.
    This models the METHOD; it does not run a real service.
    """

    STEP_NAMES = (
        "Functional requirements",
        "Non-functional requirements",
        "Capacity estimation",
        "API design",
        "Data model",
        "High-level design",
        "Deep dive & bottlenecks",
    )

    def __init__(self, system: str):
        self.system = system
        self.requirements = Requirements()
        self.estimate: Estimate | None = None
        self.api: list[Endpoint] = []
        self.data_model: list[Entity] = []
        self.hld_components: list[str] = []
        self.request_path: str = ""
        self.deep_dives: list[DeepDive] = []

    # -- step setters (fluent so the walk reads top-to-bottom) ---------------

    def step1_functional(self, in_scope: list[str], out_of_scope: list[str]):
        self.requirements.functional = in_scope
        self.requirements.out_of_scope = out_of_scope
        return self

    def step2_non_functional(self, **kv: str):
        self.requirements.non_functional = dict(kv)
        return self

    def step3_estimate(self, estimate: Estimate):
        self.estimate = estimate
        return self

    def step4_api(self, *endpoints: Endpoint):
        self.api.extend(endpoints)
        return self

    def step5_data_model(self, *entities: Entity):
        self.data_model.extend(entities)
        return self

    def step6_hld(self, components: list[str], request_path: str):
        self.hld_components = components
        self.request_path = request_path
        return self

    def step7_deep_dive(self, *dives: DeepDive):
        self.deep_dives.extend(dives)
        return self

    # -- completeness check (a real interview self-check) --------------------

    def missing_steps(self) -> list[str]:
        """Which of the 7 steps are still empty — your 'did I skip a step?'."""
        done = [
            bool(self.requirements.functional),
            bool(self.requirements.non_functional),
            self.estimate is not None,
            bool(self.api),
            bool(self.data_model),
            bool(self.hld_components),
            bool(self.deep_dives),
        ]
        return [name for name, ok in zip(self.STEP_NAMES, done) if not ok]

    def is_complete(self) -> bool:
        return not self.missing_steps()

    # -- render --------------------------------------------------------------

    def render(self) -> str:
        L: list[str] = []
        L.append(f"DESIGN FRAME — {self.system}")
        L.append("=" * 70)

        L.append("\n[1] FUNCTIONAL REQUIREMENTS (what it does)")
        for f in self.requirements.functional:
            L.append(f"    + {f}")
        L.append("    Out of scope (say this out loud to bound the problem):")
        for f in self.requirements.out_of_scope:
            L.append(f"    - {f}")

        L.append("\n[2] NON-FUNCTIONAL REQUIREMENTS (how well)")
        for k, v in self.requirements.non_functional.items():
            L.append(f"    {k:<14}: {v}")

        L.append("\n[3] CAPACITY ESTIMATION (how big)")
        e = self.estimate
        assert e is not None, "estimate must be filled before render"
        L.append(f"    read QPS      : {e.read_qps:,.0f}")
        L.append(f"    write QPS     : {e.write_qps:,.0f}")
        L.append(f"    read:write    : {e.read_write_ratio:,.0f} : 1")
        L.append(f"    storage (5yr) : {_human_bytes(e.storage_5yr_bytes)}")
        for n in e.notes:
            L.append(f"    note: {n}")

        L.append("\n[4] API DESIGN (the contract)")
        for ep in self.api:
            L.append(f"    {ep.method:<6} {ep.path:<28} {ep.purpose}")

        L.append("\n[5] DATA MODEL (entities + access pattern -> storage)")
        for ent in self.data_model:
            L.append(f"    {ent.name} (key={ent.key})  ->  {ent.store}")
            L.append(f"        fields: {', '.join(ent.fields)}")
            L.append(f"        access: {ent.access_pattern}")

        L.append("\n[6] HIGH-LEVEL DESIGN (boxes & arrows)")
        for c in self.hld_components:
            L.append(f"    - {c}")
        L.append(f"    request path: {self.request_path}")

        L.append("\n[7] DEEP DIVE & BOTTLENECKS (the hard part)")
        for d in self.deep_dives:
            L.append(f"    * {d.topic}")
            L.append(f"        bottleneck : {d.bottleneck}")
            L.append(f"        mitigation : {d.mitigation}")

        L.append("\n" + "=" * 70)
        L.append("frame complete: " + ("YES" if self.is_complete() else "NO"))
        return "\n".join(L)


def _human_bytes(n: int) -> str:
    """Powers-of-two humanization (KB/MB/GB/TB) for readable storage sizes."""
    step = 1024.0
    val = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if val < step or unit == "PB":
            return f"{val:,.1f} {unit}"
        val /= step
    return f"{val:,.1f} PB"


# --- The worked example: a URL shortener walked through all 7 steps ----------

def build_url_shortener_frame() -> DesignFrame:
    """Fill a DesignFrame for a TinyURL-style shortener (the canonical warm-up).

    Deterministic and importable — the numbers are a defensible estimate, not a
    live measurement, so tests can assert the frame's shape and content.
    """
    frame = DesignFrame("URL Shortener (TinyURL)")

    frame.step1_functional(
        in_scope=[
            "POST a long URL, get back a short code",
            "GET a short code -> 301 redirect to the long URL",
            "optional custom alias",
        ],
        out_of_scope=[
            "click analytics dashboards",
            "user accounts / auth",
            "link expiry policies (mention, then defer)",
        ],
    )

    frame.step2_non_functional(
        scale="100M new URLs / month",
        latency="redirect p99 < 100 ms (it's on the user's critical path)",
        availability="99.9% (a dead redirect breaks every embedded link)",
        consistency="eventual is fine for reads; code allocation must be unique",
        read_heavy="~100:1 reads:writes — cache + CDN the redirect",
    )

    # Estimation (see day_02 for the arithmetic): 100M/mo writes, 100:1 reads.
    writes_per_sec = 100_000_000 / (30 * 86_400)          # ~38.6 wps
    reads_per_sec = writes_per_sec * 100                   # ~3,858 rps
    # 5-year rows * ~500 bytes/row.
    rows_5yr = 100_000_000 * 12 * 5
    storage = rows_5yr * 500
    frame.step3_estimate(Estimate(
        read_qps=reads_per_sec,
        write_qps=writes_per_sec,
        storage_5yr_bytes=storage,
        notes=[
            "read-heavy -> the redirect must be a cache hit, not a DB read",
            "6-char base62 code = 62^6 ~= 56B codes, ample for 6B rows/5yr",
        ],
    ))

    frame.step4_api(
        Endpoint("POST", "/urls", "body {long_url, alias?} -> {short_code}"),
        Endpoint("GET", "/{short_code}", "301 redirect to the long URL"),
    )

    frame.step5_data_model(
        Entity(
            name="UrlMapping",
            key="short_code (PK)",
            fields=["short_code", "long_url", "created_at", "creator_id?"],
            access_pattern="point lookup by short_code on every redirect (hot)",
            store="key-value store (e.g. DynamoDB/Redis) — no joins, point reads",
        ),
    )

    frame.step6_hld(
        components=[
            "CDN / edge cache for hot redirects (short codes are cacheable)",
            "L7 load balancer -> stateless redirect service (scale horizontally)",
            "KV store keyed by short_code (partitioned by code)",
            "code-generation service (counter+base62 or hash) for uniqueness",
            "write-through cache so a fresh code is hot immediately",
        ],
        request_path=(
            "GET /{code}: CDN -> LB -> service -> cache hit -> 301 "
            "(DB only on cache miss)"
        ),
    )

    frame.step7_deep_dive(
        DeepDive(
            topic="Unique short-code generation without collisions at 40 wps",
            bottleneck="two writers minting the same code = a lost/overwritten URL",
            mitigation=(
                "range-partitioned counter (each app server leases a block of "
                "ids) base62-encoded — no coordination on the hot path, no "
                "collision check needed; hashing needs a collision retry loop"
            ),
        ),
        DeepDive(
            topic="Redirect read path at ~3.9K rps and growing",
            bottleneck="every redirect hitting the DB would need a large DB tier",
            mitigation=(
                "codes are immutable + read-heavy -> cache-aside in Redis and "
                "push the hottest to a CDN; DB sees only cold misses"
            ),
        ),
    )

    return frame


# --- Demos -------------------------------------------------------------------

def demo_seven_steps_named() -> None:
    print("Demo 1: the 7 steps, in the order you run them")
    for i, name in enumerate(DesignFrame.STEP_NAMES, start=1):
        print(f"    {i}. {name}")
    assert len(DesignFrame.STEP_NAMES) == 7


def demo_incomplete_frame_is_caught() -> None:
    print("\nDemo 2: the frame flags a skipped step (your in-room self-check)")
    partial = DesignFrame("Half-baked design")
    partial.step1_functional(["do a thing"], ["everything else"])
    missing = partial.missing_steps()
    print(f"    filled only step 1 -> still missing {len(missing)} steps:")
    for m in missing:
        print(f"        - {m}")
    assert not partial.is_complete()
    assert "Capacity estimation" in missing


def demo_full_walk() -> None:
    print("\nDemo 3: a complete 7-step walk for a URL shortener\n")
    frame = build_url_shortener_frame()
    assert frame.is_complete(), frame.missing_steps()
    print(frame.render())


def demo_estimation_drives_architecture() -> None:
    print("\nDemo 4: the numbers (step 3) justify the architecture (step 6)")
    frame = build_url_shortener_frame()
    e = frame.estimate
    assert e is not None
    # Read-heavy by ~100x is exactly why the design leads with a cache/CDN.
    assert e.read_write_ratio >= 50
    leads_with_cache = any("cache" in c.lower() or "cdn" in c.lower()
                           for c in frame.hld_components[:2])
    print(f"    read:write = {e.read_write_ratio:,.0f}:1  ->  design leads with "
          f"a cache/CDN? {leads_with_cache}")
    assert leads_with_cache


def main() -> None:
    demo_seven_steps_named()
    demo_incomplete_frame_is_caught()
    demo_full_walk()
    demo_estimation_drives_architecture()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Run the SAME 7-step script every time: (1) functional reqs, (2) non-
#   functional reqs, (3) capacity estimation, (4) API, (5) data model, (6) high-
#   level design, (7) deep dive & bottlenecks. Structure is muscle memory so your
#   brain is free for tradeoffs.
# - Requirements FIRST: an unbounded problem is un-answerable. Explicitly state
#   what's out of scope — bounding the problem with the interviewer is graded.
# - Estimation BEFORE architecture: numbers pick the design. Read:write ratio and
#   data size decide whether you need a cache, a CDN, or sharding — don't guess.
# - API + data model BEFORE the diagram: access patterns (point lookup vs range
#   scan, read- vs write-heavy) choose the storage, and storage shapes the boxes.
# - Deep dive LAST, on only 1–2 hard parts: name the bottleneck AND its failure
#   mode AND the mitigation. Breadth-first, then focus — never go deep on all.
# - The `missing_steps()` check mirrors the in-room discipline: if you can't fill
#   a step, you skipped a conversation you needed to have.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - HelloInterview, "The Delivery Framework" — a step-by-step structure for
#   driving an HLD round (requirements -> estimation -> API -> data model ->
#   HLD -> deep dive), the same walk this file encodes —
#   https://www.hellointerview.com/learn/system-design/in-a-hurry/delivery
# =============================================================================
