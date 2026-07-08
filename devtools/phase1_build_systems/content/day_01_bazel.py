"""
=============================================================================
Day 01 — Bazel: Hermetic, Content-Addressed Builds for the Monorepo
=============================================================================

Probed at: Google (Bazel's origin, "Blaze"), Uber, Stripe, Databricks, Pinterest,
Two Sigma — anywhere with a large monorepo. The interview idea: "your CI rebuilds
everything on every commit and takes 40 minutes; how does a build system make an
incremental change rebuild in seconds — CORRECTLY?" The answer is a BUILD GRAPH +
CONTENT-ADDRESSED CACHING + HERMETICITY, and Bazel is the canonical example.

This file SIMULATES the core mechanism in one Python process. There is no real
Bazel, no compiler, no sandbox. A "target" is a node in a DAG; an "action" is a
function of its inputs; the CACHE is a dict keyed by a hash of (inputs + command).
The point is to make incremental rebuild, cache hits, and hermeticity concrete
and testable — not to run real Bazel.

-----------------------------------------------------------------------------
1. HOW IT WORKS
-----------------------------------------------------------------------------
You declare TARGETS in BUILD files: each target names its SOURCES, its DEPS (other
targets), and how to build it. Bazel builds the ACTION GRAPH — a DAG where an edge
means "depends on the output of". To build a target it builds its deps first
(topological order), then runs the target's action.

The magic is the CACHE KEY. Bazel hashes EVERYTHING that can affect an action's
output: the content of every input file, the command line, the toolchain, the
declared env — into one digest. If that digest is already in the cache, Bazel
skips the action and reuses the cached output. This is CONTENT addressing: it's
the bytes that matter, not a timestamp (contrast Make, Day 02).

  //app:server  depends on  //lib:auth , //lib:util
       digest = hash( sources + hash(//lib:auth output) + hash(//lib:util output)
                      + compiler version + flags )

Because a target's key includes its deps' output digests, a change RIPPLES: edit
lib/auth.py -> //lib:auth's digest changes -> //app:server's key changes -> both
rebuild; //lib:util is untouched -> its digest is stable -> cache hit, skipped.

HERMETICITY is what makes the cache trustworthy. An action may read ONLY its
declared inputs (Bazel sandboxes it) and must be DETERMINISTIC — same inputs,
same output. If an action secretly reads the system clock, a file outside its
inputs, or the network, the cache key no longer captures everything and you get
WRONG incremental builds. Hermetic + deterministic => the digest fully describes
the output => caching (and REMOTE caching) is safe.

REMOTE CACHE / REMOTE EXECUTION: since the key is a content digest, a cache can be
SHARED across the team and CI. Your teammate (or CI) already built //lib:auth at
that exact digest? You download the output instead of compiling. Remote EXECUTION
goes further: ship the action to a worker farm and run thousands in parallel.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Large MONOREPO with many languages/targets and shared libraries: one build
  graph, correct incrementality, shared remote cache -> fast CI at scale.
- Builds you need to be REPRODUCIBLE and cacheable across machines/CI.
- Polyglot builds where you want one tool (Bazel) over per-language toolchains.
- Huge test suites: Bazel runs only tests AFFECTED by a change (test target deps).

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest — this is tested)
-----------------------------------------------------------------------------
- A small single-language project: `go build` / `cargo` / a Makefile is far less
  overhead. Bazel's power (hermeticity, BUILD files for everything) is a tax you
  only recoup at scale.
- A team that can't invest in maintaining BUILD files and toolchain rules — Bazel
  has a real learning curve and migration cost.
- Ecosystems with a dominant, well-integrated native tool where Bazel fights the
  grain (e.g. some JS/Python-native workflows) unless you're already all-in.
- When your builds AREN'T hermetic and you can't make them so — Bazel's guarantees
  evaporate if actions read undeclared inputs.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR  (the "is the build system healthy" signals)
-----------------------------------------------------------------------------
- CACHE HIT RATE (local + remote): the headline number. A drop means something is
  breaking determinism (a non-hermetic action, a volatile input like a timestamp
  baked into outputs) — CI times climb even though code barely changed.
- P50/P95 BUILD TIME and CRITICAL PATH length: the longest dependency chain caps
  how fast a build can go no matter how many cores/remote workers you add.
- REMOTE EXECUTION queue time & worker utilization: builds stall when the farm is
  saturated.
- % of actions run vs cached per build; number of targets rebuilt per 1-line change
  (a spike means over-broad deps — bad target granularity).
- Flaky test rate (non-deterministic tests poison the cache and erode trust).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING  (the exact questions + crisp answers)
-----------------------------------------------------------------------------
Q: "How does Bazel know what to rebuild after a one-line change?"
A: It hashes each action's inputs (file CONTENT + command + toolchain) into a
   digest. The changed file's target gets a new digest; that ripples to everything
   that depends on it via the DAG; unaffected targets keep their digest and hit
   the cache. Content-addressed, not timestamp-based.

Q: "What is hermeticity and why does it matter?"
A: An action may read only its DECLARED inputs and must be deterministic. That's
   what makes the digest a COMPLETE description of the output — so caching and
   remote caching are correct. A non-hermetic action (reads the clock/network)
   breaks the cache and produces wrong incremental builds.

Q: "Why can Bazel share a cache across the whole team?"
A: Cache keys are content digests, not paths/times. If CI already built target X
   at digest D, your local build at the same D downloads the output instead of
   rebuilding — the same reason remote execution works.

Q: "Bazel vs Make in one line?"
A: Make triggers on file TIMESTAMPS (mtime); Bazel triggers on CONTENT digests and
   sandboxes actions. Make is simpler; Bazel is correct and cacheable at scale.

Q: "When would you NOT introduce Bazel?"
A: A small single-language repo — the BUILD-file and toolchain overhead outweighs
   the incrementality win until you're at monorepo scale.
=============================================================================
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real Bazel)
# =============================================================================
# A Target is a DAG node with sources + deps + a "command". The build hashes each
# target's (source content + deps' output digests + command) into a cache key; a
# key already in the cache means SKIP (cache hit). We record which targets were
# actually built vs served from cache, so incrementality is observable.


@dataclass
class Target:
    name: str
    sources: dict           # filename -> content (the bytes that matter)
    deps: list              # names of other targets
    command: str = "compile"


class Workspace:
    """A build graph + a content-addressed action cache."""

    def __init__(self):
        self.targets: dict[str, Target] = {}
        self.cache: dict[str, str] = {}       # cache key -> output digest
        self.built_this_run: list[str] = []   # targets whose action actually ran
        self.cache_hits: list[str] = []       # targets served from cache

    def add(self, target: Target) -> None:
        self.targets[target.name] = target

    # -- the cache key: content of inputs + deps' digests + command ----------

    def _digest(self, name: str, dep_digests: dict) -> str:
        t = self.targets[name]
        h = hashlib.sha256()
        h.update(t.command.encode())
        for fn in sorted(t.sources):                      # input CONTENT, sorted
            h.update(fn.encode())
            h.update(str(t.sources[fn]).encode())
        for dep in sorted(t.deps):                        # deps' OUTPUT digests
            h.update(dep.encode())
            h.update(dep_digests[dep].encode())
        return h.hexdigest()

    def build(self, name: str, _digests: dict | None = None) -> str:
        """Build a target (deps first), using the cache. Returns its output digest.
        Records whether each target ran or hit the cache."""
        digests = {} if _digests is None else _digests
        if name in digests:
            return digests[name]
        t = self.targets[name]
        for dep in t.deps:                                # topological: deps first
            self.build(dep, digests)
        key = self._digest(name, digests)
        if key in self.cache:                             # CACHE HIT -> skip action
            self.cache_hits.append(name)
            digests[name] = self.cache[key]
            return self.cache[key]
        # CACHE MISS -> "run the action": output digest is a function of the key.
        output = hashlib.sha256(("out:" + key).encode()).hexdigest()
        self.cache[key] = output
        self.built_this_run.append(name)
        digests[name] = output
        return output

    def reset_run(self) -> None:
        self.built_this_run = []
        self.cache_hits = []


def sample_workspace() -> Workspace:
    """//app:server -> {//lib:auth, //lib:util}; //lib:auth -> //lib:base."""
    ws = Workspace()
    ws.add(Target("//lib:base", {"base.py": "v1"}, deps=[]))
    ws.add(Target("//lib:auth", {"auth.py": "v1"}, deps=["//lib:base"]))
    ws.add(Target("//lib:util", {"util.py": "v1"}, deps=[]))
    ws.add(Target("//app:server", {"server.py": "v1"}, deps=["//lib:auth", "//lib:util"]))
    return ws


# --- Demos ------------------------------------------------------------------

def demo_cold_then_warm() -> None:
    print("Demo 1: cold build runs every action; a no-change rebuild is all cache")
    ws = sample_workspace()
    ws.build("//app:server")
    cold = sorted(ws.built_this_run)
    print(f"  cold build ran: {cold}")
    assert len(cold) == 4 and not ws.cache_hits
    # Rebuild with NO changes: everything hits the cache.
    ws.reset_run()
    ws.build("//app:server")
    print(f"  no-change rebuild: built={ws.built_this_run}, "
          f"cache_hits={sorted(ws.cache_hits)}")
    assert ws.built_this_run == [] and len(ws.cache_hits) == 4
    print("  [ok] content-addressed cache => zero work when nothing changed")


def demo_incremental_ripple() -> None:
    print("\nDemo 2: a one-line change rebuilds only the affected chain")
    ws = sample_workspace()
    ws.build("//app:server")                              # warm the cache
    ws.reset_run()
    # Edit lib/auth.py. //lib:auth changes -> ripples to //app:server.
    # //lib:util and //lib:base are untouched -> cache hits.
    ws.targets["//lib:auth"].sources["auth.py"] = "v2"
    ws.build("//app:server")
    built = sorted(ws.built_this_run)
    hits = sorted(ws.cache_hits)
    print(f"  edited //lib:auth -> rebuilt {built}")
    print(f"  untouched -> cache hits {hits}")
    assert built == ["//app:server", "//lib:auth"]
    assert hits == ["//lib:base", "//lib:util"]
    print("  [ok] the change ripples DOWNSTREAM only; siblings are reused")


def demo_remote_cache_sharing() -> None:
    print("\nDemo 3: remote cache — CI built it, you download instead of rebuilding")
    ci = sample_workspace()
    ci.build("//app:server")                              # CI populates the cache
    # A fresh dev workspace with the SAME sources shares CI's cache (same digests).
    dev = sample_workspace()
    dev.cache = dict(ci.cache)                            # the shared remote cache
    dev.build("//app:server")
    print(f"  dev built: {dev.built_this_run}; cache_hits={len(dev.cache_hits)}")
    assert dev.built_this_run == [] and len(dev.cache_hits) == 4
    print("  [ok] content digests make the cache shareable across machines/CI")


def demo_hermeticity_matters() -> None:
    print("\nDemo 4: why hermeticity matters — a hidden input breaks the cache")
    # A NON-hermetic action folds an undeclared input (a 'clock') into its output
    # WITHOUT it being in the cache key. The key looks unchanged, so a real change
    # is wrongly served a stale cache hit — a corrupt incremental build.
    ws = sample_workspace()
    key = ws._digest("//lib:util", {})
    out_monday = hashlib.sha256((key + "clock:monday").encode()).hexdigest()
    out_tuesday = hashlib.sha256((key + "clock:tuesday").encode()).hexdigest()
    # Output depends on the clock, but the KEY (declared inputs) is identical.
    assert out_monday != out_tuesday
    print("  non-hermetic action: output changed with the clock, but cache key did NOT")
    print("  -> a shared cache would hand out Monday's bytes on Tuesday (wrong build)")
    print("  [ok] only hermetic+deterministic actions make the digest a full description")


def main() -> None:
    demo_cold_then_warm()
    demo_incremental_ripple()
    demo_remote_cache_sharing()
    demo_hermeticity_matters()
    print("\nAll demos passed (in-process build-graph model — not real Bazel).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Bazel builds an ACTION GRAPH (DAG) of TARGETS and caches each action under a
#   CONTENT DIGEST of everything that affects its output: input file CONTENT +
#   command + toolchain + deps' output digests. Same digest -> reuse; changed
#   digest -> rebuild.
# - Incrementality is a RIPPLE: a changed file bumps its target's digest, which
#   bumps every downstream dependent's key; unaffected siblings keep their digest
#   and hit the cache. That's how a 1-line change rebuilds in seconds.
# - HERMETICITY (declared inputs only + determinism) is what makes the digest a
#   COMPLETE description of the output — the precondition for correct caching. A
#   non-hermetic action (reads clock/network/undeclared files) corrupts the cache.
# - Because keys are content digests (not paths/timestamps), the cache is
#   SHAREABLE: remote cache lets CI/teammates skip work already done at that digest,
#   and remote EXECUTION runs thousands of actions on a worker farm.
# - Use Bazel at MONOREPO scale (polyglot, shared libs, big test suites, shared
#   cache); DON'T for a small single-language project where a native tool has far
#   less overhead.
# - Health = CACHE HIT RATE + critical-path length; a hit-rate drop usually means
#   a determinism/hermeticity regression, and CI slows even without code changes.
# =============================================================================


# =============================================================================
# FURTHER READING
# =============================================================================
# - Bazel Docs — Hermeticity: what "declared inputs only + determinism"
#   means and why it's the precondition for a trustworthy cache —
#   https://bazel.build/basics/hermeticity
# - Bazel Docs — Remote Caching: how content digests let CI and teammates
#   share build outputs across machines —
#   https://bazel.build/remote/caching
# - Google Engineering Tools — "Build in the Cloud: how the build system
#   works": the origin story of the Blaze/Bazel action-graph model —
#   https://google-engtools.blogspot.com/2011/08/build-in-cloud-how-build-system-works.html
# - Mokhov, Mitchell & Peyton Jones — "Build Systems a la Carte" (2018):
#   the theory tying Make, Bazel, and Shake into one design space —
#   https://www.microsoft.com/en-us/research/publication/build-systems-la-carte/
# =============================================================================
