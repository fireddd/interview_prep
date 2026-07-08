"""
=============================================================================
Day 07 — LLM Inference & Serving
=============================================================================

Probed at: Databricks, Glean, and essentially every LLM-platform / inference
SWE loop (GenAI infra, model-serving, "make the GPU go brrr" teams).

Serving an LLM is NOT like serving a stateless web request. Two mechanics make
it its own discipline, and the interviewer wants you to name both:

  1) PREFILL vs DECODE — one request runs in two phases with opposite bottlenecks.
       PREFILL: the whole prompt is pushed through the model in ONE parallel
         pass to produce the first output token. It's a big matmul over all
         prompt tokens at once => COMPUTE-BOUND (FLOP-limited). Cost ~ prompt_len.
       DECODE: after that, the model emits ONE token at a time, each feeding
         into the next (autoregressive). Each step reads the entire model's
         weights + KV cache from GPU memory to compute a single token =>
         MEMORY-BANDWIDTH-BOUND, and it's a long serial chain. Cost ~ output_len.
     The two phases stress different hardware, which is why they're scheduled,
     batched, and even placed on different machines ("disaggregated serving").

  2) THE KV CACHE — the reason concurrency is bounded by MEMORY, not FLOPs.
       To avoid recomputing attention over the whole prefix at every decode
       step, we cache the Key/Value tensors for every token seen so far. That
       cache GROWS O(seq_len) per request and lives in scarce GPU HBM. It
       typically DOMINATES memory once you have a few concurrent long sequences.
       => The number of requests you can serve at once is capped by
          (GPU memory - weights) / (KV bytes per token * seq_len), NOT by FLOPs.

LATENCY METRICS unique to LLMs (you must quote the right one for the use case):
    TTFT  = Time To First Token  — how long until the user sees ANYTHING.
            Dominated by prefill (+ queueing). Chat/agents live and die by this.
    TPOT  = Time Per Output Token (a.k.a. ITL, inter-token latency) — the decode
            cadence, i.e. "how fast does text stream". Sets perceived speed.
    E2E   = end-to-end = TTFT + (output_tokens - 1) * TPOT + queueing.
    Throughput = total output tokens / second across ALL requests (the fleet
            metric that sets cost-per-token). Latency and throughput FIGHT.

THE CENTRAL TRADEOFF — batching trades a little per-token latency for a LOT of
throughput, because decode is bandwidth-bound: you pay to read the weights once
per step regardless of batch size, so running 32 sequences in the same step is
nearly free per-token. But HOW you batch is the whole game:

    STATIC BATCHING: gather B requests, run them together, and the batch slot
      is not freed until the LONGEST sequence in it finishes. Short requests
      sit idle in occupied slots (the GPU keeps "generating" padding), and new
      arrivals wait for the entire batch to drain => head-of-line blocking,
      wasted compute, ugly tail latency.

    CONTINUOUS (in-flight) BATCHING: schedule at the TOKEN level. Every decode
      step: evict sequences that just finished, admit waiting ones into the
      freed slots (up to max batch size AND the KV-cache budget), then step.
      The GPU stays saturated; finished short requests leave immediately; new
      requests join mid-flight. This is what vLLM/TGI/TensorRT-LLM actually do.

    ASCII — one long request (L, 6 tokens) mixed with short ones (a,b: 2 tokens),
    batch capacity = 2 slots. "." = a wasted slot (occupied but idle):

      STATIC (slot freed only when the batch's longest finishes):
        slot0:  L L L L L L | b b . . . .
        slot1:  a a . . . . | (b waits for the WHOLE first batch to drain)
        tick:   0 1 2 3 4 5   6 7 8 9 ...      <- 'a' done at t1 but slot idle to t5
      CONTINUOUS (evict + admit every step; no idle slots while work remains):
        slot0:  L L L L L L
        slot1:  a a b b . .        <- 'a' finishes at t1, 'b' admitted at t2
        tick:   0 1 2 3 4 5        <- same work, fewer ticks, lower tail latency

FURTHER LEVERS (name them at the conceptual level):
  - QUANTIZATION (INT8 / FP8 weights & KV): smaller weights + KV => less memory
    to move (faster bandwidth-bound decode) and MORE KV budget => bigger batches
    => higher throughput, at a small accuracy cost.
  - SPECULATIVE DECODING: a cheap draft model proposes k tokens; the big model
    VERIFIES them in one parallel pass, accepting the correct prefix. Turns
    several serial decode steps into one => lower TPOT with identical output.
  - COST-PER-TOKEN = (GPU $/hour) / (output tokens/hour). You lower it by raising
    throughput (batching, quantization) — which is exactly why serving teams
    obsess over keeping the batch full.

Below: a deterministic, tick-based simulator (1 tick = 1 token-generation step;
the first active tick is the prefill that yields token #1). We build a
StaticBatchScheduler and a ContinuousBatchScheduler, run the SAME mixed
workload through both, and show continuous wins on throughput AND tail latency,
that a KV budget caps concurrency, and that TTFT != total latency.
=============================================================================
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class Request:
    rid: int
    prompt_len: int       # prefill size (tokens) -> drives KV footprint & TTFT cost
    output_tokens: int    # number of decode steps this request needs
    arrival: int = 0      # tick the request shows up in the queue

    @property
    def kv_footprint(self) -> int:
        # Conservative KV reservation: prompt + all tokens we will generate.
        # This is what bounds how many sequences fit in HBM at once.
        return self.prompt_len + self.output_tokens


@dataclass
class Result:
    rid: int
    arrival: int
    first_tick: int       # tick the prefill ran (first token emitted)
    last_tick: int        # tick the final output token was emitted
    output_tokens: int

    @property
    def ttft(self) -> int:
        # From arrival through the prefill tick, inclusive => time to first token.
        return self.first_tick - self.arrival + 1

    @property
    def latency(self) -> int:
        return self.last_tick - self.arrival + 1


# --- Metrics -----------------------------------------------------------------

def _percentile(xs: List[int], p: float) -> int:
    if not xs:
        return 0
    s = sorted(xs)
    k = max(0, math.ceil(p / 100.0 * len(s)) - 1)
    return s[k]


def summarize(results: List[Result], elapsed: int) -> Dict[str, float]:
    """Fleet + per-request metrics. Throughput is total output tokens / ticks."""
    total_tokens = sum(r.output_tokens for r in results)
    lats = [r.latency for r in results]
    return {
        "throughput": total_tokens / elapsed if elapsed else 0.0,
        "elapsed": float(elapsed),
        "avg_latency": sum(lats) / len(lats) if lats else 0.0,
        "p50_latency": float(_percentile(lats, 50)),
        "p99_latency": float(_percentile(lats, 99)),
    }


# --- Scheduler: STATIC BATCHING ---------------------------------------------

class StaticBatchScheduler:
    """Fill a batch of up to `max_batch`, run it, and free the slots only when
    the LONGEST sequence in the batch finishes. Short requests waste their slot
    until then; the next batch cannot start until this one fully drains =>
    head-of-line blocking and wasted decode steps."""

    def __init__(self, max_batch: int):
        self.max_batch = max_batch

    def run(self, requests: List[Request]) -> Tuple[List[Result], int]:
        pending = sorted(requests, key=lambda r: (r.arrival, r.rid))
        results: List[Result] = []
        tick = 0
        while pending:
            batch, pending = pending[: self.max_batch], pending[self.max_batch :]
            start = tick
            batch_len = max(r.output_tokens for r in batch)  # slot held this long
            for r in batch:
                # All start together (shared prefill tick). Each emits its last
                # token after its own output_tokens, but the SLOT stays occupied
                # until `batch_len` -> that's the wasted compute.
                results.append(
                    Result(r.rid, r.arrival, start, start + r.output_tokens - 1,
                           r.output_tokens)
                )
            tick = start + batch_len  # next batch waits for the longest to finish
        return results, tick


# --- Scheduler: CONTINUOUS (IN-FLIGHT) BATCHING -----------------------------

class ContinuousBatchScheduler:
    """Token-level scheduling. Every tick: evict finished sequences, admit
    waiting ones into freed slots (bounded by BOTH max_batch and the KV-cache
    budget), then step every active sequence by one token. The GPU stays
    saturated and short requests leave the instant they're done."""

    def __init__(self, max_batch: int, kv_budget: int = 10 ** 9):
        self.max_batch = max_batch
        self.kv_budget = kv_budget
        self.peak_concurrency = 0    # max sequences resident at once (for asserts)

    def run(self, requests: List[Request]) -> Tuple[List[Result], int]:
        pending = sorted(requests, key=lambda r: (r.arrival, r.rid))
        active: List[dict] = []      # {req, remaining, first_tick, foot}
        results: List[Result] = []
        kv_used = 0
        tick = 0
        self.peak_concurrency = 0

        while pending or active:
            # 1) ADMIT: fill freed slots subject to batch size AND KV budget.
            i = 0
            while i < len(pending):
                r = pending[i]
                if (r.arrival <= tick
                        and len(active) < self.max_batch
                        and kv_used + r.kv_footprint <= self.kv_budget):
                    active.append({"req": r, "remaining": r.output_tokens,
                                   "first_tick": tick, "foot": r.kv_footprint})
                    kv_used += r.kv_footprint
                    pending.pop(i)
                else:
                    i += 1  # can't admit this one now; try the next
            self.peak_concurrency = max(self.peak_concurrency, len(active))

            if not active:
                tick += 1  # nothing ready yet (future arrivals); advance clock
                continue

            # 2) STEP: every resident sequence emits one token this tick.
            for a in active:
                a["remaining"] -= 1

            # 3) EVICT: finished sequences leave immediately, freeing KV.
            survivors: List[dict] = []
            for a in active:
                if a["remaining"] == 0:
                    r = a["req"]
                    results.append(
                        Result(r.rid, r.arrival, a["first_tick"], tick,
                               r.output_tokens)
                    )
                    kv_used -= a["foot"]
                else:
                    survivors.append(a)
            active = survivors
            tick += 1

        return results, tick


# --- Workloads (deterministic) ----------------------------------------------

def mixed_workload() -> List[Request]:
    """Classic serving workload: mostly SHORT replies with a few LONG ones —
    the pattern that punishes static batching. rids 3, 7, 11 are the long ones."""
    outs = [2, 2, 2, 20, 2, 2, 2, 20, 2, 2, 2, 20]
    return [Request(rid=i, prompt_len=4, output_tokens=n) for i, n in enumerate(outs)]


# --- Demos -------------------------------------------------------------------

def demo_continuous_beats_static() -> None:
    # Same workload, same batch capacity. Continuous batching must win on BOTH
    # throughput and tail latency because it never wastes slots on finished
    # sequences and never blocks new arrivals behind a long one.
    wl = mixed_workload()
    static_res, static_elapsed = StaticBatchScheduler(max_batch=4).run(wl)
    cont_res, cont_elapsed = ContinuousBatchScheduler(max_batch=4).run(wl)

    s = summarize(static_res, static_elapsed)
    c = summarize(cont_res, cont_elapsed)

    # Same total useful work in both; only the schedule differs.
    assert sum(r.output_tokens for r in static_res) == sum(r.output_tokens for r in cont_res)
    assert c["throughput"] > s["throughput"]      # GPU stays saturated
    assert c["avg_latency"] < s["avg_latency"]    # no head-of-line blocking
    assert c["p99_latency"] < s["p99_latency"]    # tail improves too
    print(f"[ok] continuous vs static: throughput "
          f"{c['throughput']:.2f} > {s['throughput']:.2f} tok/tick; "
          f"avg latency {c['avg_latency']:.1f} < {s['avg_latency']:.1f} ticks; "
          f"p99 {c['p99_latency']:.0f} < {s['p99_latency']:.0f}")


def demo_kv_budget_caps_concurrency() -> None:
    # KV cache — not FLOPs — is what bounds concurrency. With a tight memory
    # budget, the scheduler admits fewer sequences than max_batch would allow.
    reqs = [Request(rid=i, prompt_len=6, output_tokens=4) for i in range(8)]
    foot = reqs[0].kv_footprint                    # 6 + 4 = 10 KV units each
    budget = 25                                    # room for floor(25/10) = 2
    sched = ContinuousBatchScheduler(max_batch=8, kv_budget=budget)  # batch not binding
    _res, _elapsed = sched.run(reqs)

    cap = budget // foot
    assert sched.peak_concurrency <= cap           # KV budget, not batch size, binds
    assert sched.peak_concurrency == cap           # and we DO fill up to it
    print(f"[ok] KV budget {budget} / {foot}-per-seq caps concurrency at "
          f"{sched.peak_concurrency} (<= budget), despite max_batch=8")


def demo_ttft_vs_total_latency() -> None:
    # For a single long generation, TTFT (prefill -> first token) is tiny next to
    # end-to-end latency (which pays for every decode step). Chat SLOs target
    # TTFT; batch/throughput jobs care about the total. They are DIFFERENT SLOs.
    req = Request(rid=0, prompt_len=8, output_tokens=30)
    res, _ = ContinuousBatchScheduler(max_batch=1).run([req])
    r = res[0]
    assert r.ttft == 1                             # first token after 1 prefill tick
    assert r.latency == 30                         # ttft + (output-1) decode ticks
    assert r.ttft < r.latency
    print(f"[ok] one request: TTFT={r.ttft} tick but total latency={r.latency} "
          f"ticks -> optimize TTFT for chat, total/throughput for batch jobs")


def demo_short_request_not_blocked() -> None:
    # A short request arriving alongside a long one should NOT wait for the long
    # one under continuous batching (it does under static). Show the short one
    # finishes at its own pace.
    reqs = [Request(rid=0, prompt_len=4, output_tokens=50),   # long hog
            Request(rid=1, prompt_len=4, output_tokens=2)]    # short, should be quick
    res, _ = ContinuousBatchScheduler(max_batch=4).run(reqs)
    short = next(r for r in res if r.rid == 1)
    assert short.latency == 2                      # not stuck behind the 50-token hog
    print(f"[ok] continuous batching: short request finishes in "
          f"{short.latency} ticks, not blocked by the 50-token neighbor")


def main() -> None:
    demo_continuous_beats_static()
    demo_kv_budget_caps_concurrency()
    demo_ttft_vs_total_latency()
    demo_short_request_not_blocked()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - PREFILL is compute-bound (one parallel pass over the whole prompt -> first
#   token); DECODE is memory-bandwidth-bound and autoregressive (one token per
#   step, reading weights+KV each step). Different bottlenecks, scheduled apart.
# - The KV CACHE grows O(seq_len) per request, lives in scarce GPU HBM, and
#   usually DOMINATES memory. It — not FLOPs — caps how many sequences you can
#   batch concurrently. You size a deployment by KV memory first.
# - CONTINUOUS (in-flight) batching >> static batching for BOTH throughput and
#   tail latency: evict finished sequences and admit waiting ones every step so
#   the GPU never idles on padding and no request waits behind a long neighbor.
# - Static batching suffers head-of-line blocking: short requests sit in
#   occupied slots until the batch's longest sequence drains (wasted compute).
# - Batching trades a little per-token latency for large throughput gains,
#   because decode is bandwidth-bound: reading the weights once per step serves
#   the whole batch nearly for free per additional sequence.
# - TTFT and TPOT are SEPARATE SLOs. Chat/agents optimize TTFT (fast prefill,
#   low queueing); batch/offline jobs optimize throughput / cost-per-token.
#   Always quote a latency AT a concurrency level — "p99 TTFT at 32 in-flight".
# - QUANTIZATION (INT8/FP8) shrinks weights + KV: faster bandwidth-bound decode
#   AND more KV budget => bigger batches => higher throughput, small accuracy hit.
# - SPECULATIVE DECODING verifies several draft tokens in one parallel pass,
#   collapsing serial decode steps to cut TPOT without changing the output.
# - COST-PER-TOKEN = GPU $/hr / output-tokens/hr. Keeping the batch full (the
#   whole point of continuous batching) is the primary lever to drive it down.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Kwon et al. 2023 — "Efficient Memory Management for LLM Serving with
#   PagedAttention" (vLLM) — the KV-cache paging that lifts the concurrency
#   cap — https://arxiv.org/abs/2309.06180
# - Anyscale — "Continuous Batching for LLM Inference" — token-level (in-flight)
#   batching explained, with the throughput numbers —
#   https://www.anyscale.com/blog/continuous-batching-llm-inference
# - Leviathan, Kalman & Matias 2023 — "Fast Inference from Transformers via
#   Speculative Decoding" — cut TPOT with a draft model, identical output —
#   https://arxiv.org/abs/2211.17192
# =============================================================================
