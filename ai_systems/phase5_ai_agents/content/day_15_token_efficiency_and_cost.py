"""
=============================================================================
Day 15 — Token Efficiency & Cost Engineering
=============================================================================

Probed at: Anthropic, and any team whose LLM bill scales with usage. Day 07
covered serving MECHANICS (KV cache, batching on the GPU); this is the
APPLICATION-SIDE discipline: given an API you pay per token, how do you cut
cost and latency without cutting quality? For agents (Days 10–14) this is
existential — a long tool-use loop re-sends its whole growing history every
turn, so naive agents are quadratic in cost.

The unit metric is COST PER TASK = tokens billed × price. Every lever below
pushes it down.

-----------------------------------------------------------------------------
LEVER 1 — PROMPT CACHING (the biggest single win for agents)
-----------------------------------------------------------------------------
Caching is a PREFIX MATCH. The provider caches a prefix of your request; on the
next request with the SAME prefix, those tokens are served from cache at a
fraction of the price (a cache READ is ~0.1x input price; the first WRITE costs
~1.25x). Render order is tools -> system -> messages, so a frozen system prompt
+ deterministic tool list caches across every turn.

    THE INVARIANT: any byte change ANYWHERE in the prefix invalidates the cache
    for everything after it. So the #1 cost bug is a SILENT INVALIDATOR in the
    prefix — a `datetime.now()` or UUID in the system prompt, an unsorted JSON
    dump, a tool list that reorders per request. Every request then re-pays full
    price and cache_read is 0. Freeze the prefix; put volatile content LAST.

Break-even: with the 5-min cache, two requests already beat uncached
(1.25x write + 0.1x read = 1.35x < 2.0x). For an agent looping 20 times over a
big system prompt + tools, caching turns 20 full-price prefixes into 1 write +
19 cheap reads — often the difference between viable and bankrupt.

-----------------------------------------------------------------------------
LEVER 2 — CONTEXT MANAGEMENT (stop paying for stale tokens)
-----------------------------------------------------------------------------
A long agent transcript grows unboundedly and you re-send it every turn.
COMPACTION (summarize old history) and CONTEXT EDITING (clear old tool results)
shrink what you resend. Caching + compaction compose: cache the stable prefix,
compact the volatile tail. (Mechanics: Day 13.)

-----------------------------------------------------------------------------
LEVER 3 — MODEL & EFFORT SELECTION (right-size the compute)
-----------------------------------------------------------------------------
Don't run the flagship model at max reasoning on a classification. Route by
task: a small/cheap model (or lower "effort") for simple/high-volume steps, the
big model only where it changes the answer. In agents, spawn SUB-AGENTS on a
cheaper model for narrow sub-tasks; keep the expensive model on the main loop.

-----------------------------------------------------------------------------
LEVER 4 — TOKEN BUDGETS, BATCHING, OUTPUT SHAPE
-----------------------------------------------------------------------------
  - A TOKEN BUDGET tells the model how many tokens it has for a whole agentic
    loop; it sees a countdown and self-moderates (distinct from max_tokens,
    which is a hard cap the model is UNAWARE of).
  - BATCHING: non-latency-sensitive work (evals, backfills) runs ~50% cheaper
    via the batch API — trade latency for cost.
  - OUTPUT SHAPE: output tokens usually cost MORE than input; concise prompts,
    structured outputs, and lower effort cut generated tokens (and latency).

This file is a clearly-labeled IN-PROCESS SIMULATION: a tiny token-cost model
(input / cached-read / cache-write / output prices) makes each lever's savings
concrete and testable — no API calls.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass


# --- A tiny cost model (relative prices; real numbers vary by model) ---------
# Units are "cost units per token"; only the RATIOS matter for the lessons.
PRICE_IN = 1.0          # uncached input token
PRICE_CACHE_READ = 0.1  # cached input token (~10% of input) — the caching win
PRICE_CACHE_WRITE = 1.25   # first write to cache (~125% of input), 5-min TTL
PRICE_OUT = 5.0         # output tokens cost more than input (typical)


@dataclass
class Usage:
    fresh_in: int = 0        # uncached input tokens (full price)
    cache_read: int = 0      # served from cache (~0.1x)
    cache_write: int = 0     # written to cache (~1.25x)
    out: int = 0             # generated tokens

    def cost(self) -> float:
        return (self.fresh_in * PRICE_IN + self.cache_read * PRICE_CACHE_READ
                + self.cache_write * PRICE_CACHE_WRITE + self.out * PRICE_OUT)


# --- LEVER 1: prompt caching over an agent loop ------------------------------

def loop_cost(prefix_tokens: int, per_turn_new_in: int, out_per_turn: int,
              turns: int, *, cache: bool, prefix_stable: bool) -> float:
    """Cost of an agent loop that re-sends a fixed PREFIX (system + tools) plus
    a little new input each turn.

    cache=False: every turn re-pays the full prefix (naive agent).
    cache=True + prefix_stable: turn 1 writes the prefix, turns 2..N read it cheap.
    cache=True + prefix NOT stable (a silent invalidator): the cache never hits,
      so you pay the WRITE premium every turn and it's WORSE than no caching.
    """
    total = 0.0
    for t in range(turns):
        u = Usage(out=out_per_turn)
        if not cache:
            u.fresh_in = prefix_tokens + per_turn_new_in
        elif prefix_stable:
            if t == 0:
                u.cache_write = prefix_tokens          # first turn: write
            else:
                u.cache_read = prefix_tokens           # later turns: cheap read
            u.fresh_in = per_turn_new_in               # the volatile tail
        else:
            # silent invalidator: prefix changes each turn -> always a fresh write
            u.cache_write = prefix_tokens
            u.fresh_in = per_turn_new_in
        total += u.cost()
    return total


# --- LEVER 3: route each task to the cheapest sufficient model ---------------

MODEL_PRICE = {"small": 0.2, "mid": 1.0, "flagship": 5.0}   # relative input $/tok


def route_cost(tasks: list[tuple[str, int]], router) -> float:
    """`router(kind) -> model`; cost = tokens * that model's price. Routing simple
    steps to a cheap model and hard steps to the flagship minimizes the bill."""
    return sum(tokens * MODEL_PRICE[router(kind)] for kind, tokens in tasks)


# --- LEVER 4: batch discount -------------------------------------------------

BATCH_DISCOUNT = 0.5    # non-latency-sensitive work runs ~50% cheaper


# --- Demos ------------------------------------------------------------------

def demo_caching_beats_naive() -> None:
    print("Demo 1: caching a stable prefix across an agent loop slashes cost")
    naive = loop_cost(2000, 100, 50, turns=20, cache=False, prefix_stable=True)
    cached = loop_cost(2000, 100, 50, turns=20, cache=True, prefix_stable=True)
    print(f"  20-turn loop: naive={naive:.0f}  cached={cached:.0f}  "
          f"saved {100*(1-cached/naive):.0f}%")
    assert cached < naive * 0.5            # big win: writes once, reads cheap after


def demo_break_even() -> None:
    print("Demo 2: caching pays off from the 2nd request (5-min TTL)")
    one = loop_cost(2000, 0, 0, turns=1, cache=True, prefix_stable=True)     # write only
    one_naive = loop_cost(2000, 0, 0, turns=1, cache=False, prefix_stable=True)
    two = loop_cost(2000, 0, 0, turns=2, cache=True, prefix_stable=True)
    two_naive = loop_cost(2000, 0, 0, turns=2, cache=False, prefix_stable=True)
    print(f"  1 req: cached={one:.0f} vs naive={one_naive:.0f} (write premium)")
    print(f"  2 req: cached={two:.0f} vs naive={two_naive:.0f} (already ahead)")
    assert one > one_naive               # a single request is WORSE (paid the write)
    assert two < two_naive               # by the 2nd, caching wins


def demo_silent_invalidator() -> None:
    print("Demo 3: a timestamp in the prefix kills the cache — worse than none")
    good = loop_cost(2000, 100, 50, turns=20, cache=True, prefix_stable=True)
    broken = loop_cost(2000, 100, 50, turns=20, cache=True, prefix_stable=False)
    naive = loop_cost(2000, 100, 50, turns=20, cache=False, prefix_stable=True)
    print(f"  frozen prefix={good:.0f}   invalidated={broken:.0f}   naive={naive:.0f}")
    assert broken > naive                # paying the write premium every turn is WORST
    assert good < naive                  # the whole point — freeze the prefix


def demo_model_routing() -> None:
    print("Demo 4: route by task — cheap model for simple steps, flagship for hard")
    tasks = [("classify", 500), ("classify", 500), ("hard_reason", 500)]
    smart = route_cost(tasks, lambda k: "small" if k == "classify" else "flagship")
    allbig = route_cost(tasks, lambda k: "flagship")
    print(f"  routed={smart:.0f}  all-flagship={allbig:.0f}  "
          f"saved {100*(1-smart/allbig):.0f}%")
    assert smart < allbig * 0.6


def demo_batching_discount() -> None:
    print("Demo 5: batch the offline eval suite (Day 14) at ~50% off")
    online = Usage(fresh_in=10000, out=2000).cost()
    batched = online * BATCH_DISCOUNT
    print(f"  online={online:.0f}  batched={batched:.0f}")
    assert batched == online * 0.5


def main() -> None:
    demo_caching_beats_naive()
    print()
    demo_break_even()
    print()
    demo_silent_invalidator()
    print()
    demo_model_routing()
    print()
    demo_batching_discount()
    print("\nAll token-efficiency demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - The unit metric is COST PER TASK = tokens billed × price. Agents re-send a
#   growing history every turn, so naive agents are quadratic — efficiency is
#   existential, not a nicety.
# - PROMPT CACHING is the biggest lever: it's a PREFIX match (cache read ~0.1x,
#   first write ~1.25x), so a frozen system prompt + deterministic tool list
#   caches across every turn. Break-even is ~2 requests; a 20-turn loop pays
#   1 write + 19 cheap reads instead of 20 full prefixes.
# - The #1 cost bug is a SILENT INVALIDATOR in the prefix — a timestamp/UUID in
#   the system prompt, unsorted JSON, a per-request tool reorder. It forces a
#   fresh write every turn, which is WORSE than no caching (Demo 3). Freeze the
#   prefix; put volatile content last; verify cache_read > 0.
# - CONTEXT MANAGEMENT (compaction/context-editing, Day 13) shrinks the volatile
#   tail you resend; it composes with caching (cache the prefix, compact the tail).
# - MODEL & EFFORT SELECTION right-sizes compute: cheap model / low effort for
#   simple high-volume steps, flagship only where it changes the answer; run
#   sub-agents on a cheaper model. TOKEN BUDGETS let the model self-moderate a
#   loop (vs max_tokens, a hard cap it can't see).
# - BATCHING runs non-latency-sensitive work (evals, backfills — Day 14) ~50%
#   cheaper; output tokens cost more than input, so concise prompts + structured
#   outputs + lower effort cut both cost and latency.
# - Cross-links: Day 07 (serving-side KV cache/batching), Day 12 (progressive
#   disclosure = context savings), Day 13 (context engineering), Day 14 (cost as
#   a first-class eval axis).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Anthropic — "Prompt caching" — the prefix-match model, cache read/write
#   pricing, and break-even —
#   https://docs.claude.com/en/docs/build-with-claude/prompt-caching
# - Anthropic Engineering — "Effective context engineering for AI agents" —
#   caching, context editing, and compaction for long loops —
#   https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
# - Anthropic — "Reducing costs" — batching, model selection, and prompt-length
#   levers — https://docs.claude.com/en/docs/build-with-claude/reducing-costs
# - Anthropic — "Message Batches" — ~50% cheaper asynchronous processing —
#   https://docs.claude.com/en/docs/build-with-claude/batch-processing
# =============================================================================
