"""
Exercise — Day 7: LLM Serving — KV-cache concurrency & latency/cost arithmetic

Python 3 stdlib only. Deterministic. Runs to exit 0.

(The Day 7 CONTENT file already has a full continuous-vs-static batching
simulator — this exercise deliberately does NOT touch scheduling. It drills the
capacity-planning arithmetic an interviewer makes you do on a whiteboard: how
many requests fit in GPU memory, and the end-to-end latency / cost of a stream.)

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement:
  - max_concurrency(gpu_mem, weight_mem, kv_bytes_per_token, seq_len)
        = (gpu_mem - weight_mem) // (kv_bytes_per_token * seq_len)
    i.e. how many concurrent sequences fit given the KV cache is what fills HBM.
  - e2e_latency(ttft, tpot, output_tokens) = ttft + (output_tokens - 1) * tpot
  - cost_per_token(gpu_cost_per_sec, throughput_tokens_per_sec)
        = gpu_cost_per_sec / throughput_tokens_per_sec

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. Why is serving concurrency bounded by MEMORY (the KV cache), not by FLOPs?
Q2. INT8/FP8 quantization halves kv_bytes_per_token. Roughly what happens to
    max_concurrency, and why?
Q3. Prefill vs decode: which phase dominates TTFT, which dominates TPOT, and why
    is decode memory-bandwidth-bound?
Q4. For a chat/agent product which latency SLO do you optimize, and for an
    offline batch job which metric do you optimize instead?
Q5. Why does bigger batching lower cost-per-token for so little added TPOT?

--- ANSWERS ---
A1. To avoid recomputing attention over the whole prefix each decode step, you
    CACHE the K/V tensors for every token. That cache grows O(seq_len) PER
    request and lives in scarce GPU HBM; it dominates memory once a few long
    sequences are in flight. So concurrency ≈ (GPU mem − weights) / (KV
    bytes/token · seq_len). The GPU usually has spare FLOPs before it runs out
    of memory — memory is the binding constraint.
A2. It roughly DOUBLES max_concurrency: the denominator (kv_bytes_per_token ·
    seq_len) is halved, so the same free HBM holds ~2× as many sequences. That
    bigger KV budget is exactly why quantization raises throughput — more
    concurrent sequences / bigger batches per step.
A3. PREFILL (one parallel matmul over the whole prompt) produces the first token
    and dominates TTFT; it's COMPUTE-bound, cost ~ prompt_len. DECODE emits one
    token per step, each step reading ALL weights + KV from HBM to make a single
    token, so it's MEMORY-BANDWIDTH-bound; it sets TPOT, cost ~ output_len.
A4. Chat/agents live on TTFT (time to first token — how soon the user sees
    anything), with TPOT for streaming feel. An offline/batch job has no human
    waiting, so you optimize THROUGHPUT / cost-per-token instead (keep the batch
    full), accepting worse per-request latency.
A5. Decode is bandwidth-bound: you pay to read the weights ONCE per step
    regardless of batch size, so adding sequences to the same step is nearly
    free per token. Amortizing that fixed weight-read over more tokens is the
    primary lever on cost-per-token, for only a small per-token latency cost.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement the three functions below per their docstrings, then run this file;
TESTS must pass.
"""

from __future__ import annotations


def max_concurrency(gpu_mem: int, weight_mem: int,
                    kv_bytes_per_token: int, seq_len: int) -> int:
    """How many concurrent sequences fit: floor((gpu_mem - weight_mem) /
    (kv_bytes_per_token * seq_len)). Return 0 if weights alone don't fit or a
    single sequence's KV won't fit."""
    # TODO(you): free HBM after weights, divided by per-sequence KV footprint.
    # Remove the line below and implement.
    raise NotImplementedError


def e2e_latency(ttft: float, tpot: float, output_tokens: int) -> float:
    """End-to-end latency of a stream: ttft + (output_tokens - 1) * tpot.
    The first token is TTFT; each of the remaining tokens adds one TPOT."""
    # TODO(you): first token is ttft, remaining tokens cost tpot each.
    raise NotImplementedError


def cost_per_token(gpu_cost_per_sec: float, throughput_tokens_per_sec: float) -> float:
    """Dollars per output token: gpu_cost_per_sec / throughput_tokens_per_sec."""
    # TODO(you): fleet cost / tokens produced per second.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_max_concurrency(gpu_mem: int, weight_mem: int,
                         kv_bytes_per_token: int, seq_len: int) -> int:
    free = gpu_mem - weight_mem
    if free <= 0:
        return 0
    per_seq = kv_bytes_per_token * seq_len
    return free // per_seq


def _ref_e2e_latency(ttft: float, tpot: float, output_tokens: int) -> float:
    return ttft + (output_tokens - 1) * tpot


def _ref_cost_per_token(gpu_cost_per_sec: float, throughput_tokens_per_sec: float) -> float:
    return gpu_cost_per_sec / throughput_tokens_per_sec


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    GB = 1024 ** 3

    # 80 GB GPU (A100/H100-ish), 40 GB of weights -> 40 GB free for KV.
    gpu = 80 * GB
    weights = 40 * GB
    kv_per_tok = 128 * 1024          # 128 KB / token (fp16, big model)
    seq = 2048

    base = _ref_max_concurrency(gpu, weights, kv_per_tok, seq)
    assert base > 0
    # exact: 40 GB free / (128 KB * 2048) per seq
    assert base == (40 * GB) // (kv_per_tok * seq)

    # Concurrency is bounded by KV MEMORY, not FLOPs: doubling seq_len (twice the
    # KV per sequence) roughly halves how many fit.
    longer = _ref_max_concurrency(gpu, weights, kv_per_tok, 2 * seq)
    assert longer == base // 2 or abs(longer - base // 2) <= 1

    # QUANTIZATION: halving kv_bytes_per_token (fp16 -> int8) ~doubles concurrency.
    quant = _ref_max_concurrency(gpu, weights, kv_per_tok // 2, seq)
    assert quant >= 2 * base - 1        # ~2x (allow 1 for floor rounding)

    # Weights that don't fit -> zero concurrency (no room for any KV).
    assert _ref_max_concurrency(40 * GB, 80 * GB, kv_per_tok, seq) == 0
    # Even if weights fit, a single sequence's KV must fit too.
    assert _ref_max_concurrency(weights + 1, weights, kv_per_tok, seq) == 0

    # --- latency ---
    # 1 output token = just TTFT (no per-token decode steps after the first).
    assert _ref_e2e_latency(0.5, 0.02, 1) == 0.5
    # 100 tokens: 0.5 first-token + 99 * 0.02 decode.
    assert abs(_ref_e2e_latency(0.5, 0.02, 100) - (0.5 + 99 * 0.02)) < 1e-9
    # TTFT dominates a SHORT reply; TPOT dominates a LONG one.
    short = _ref_e2e_latency(0.5, 0.02, 5)
    long = _ref_e2e_latency(0.5, 0.02, 500)
    assert short < 1.0 and long > 10.0

    # --- cost per token ---
    # $2/hr GPU = $0.000556/s; 2000 tok/s throughput.
    gpu_cost_s = 2.0 / 3600.0
    cpt_low = _ref_cost_per_token(gpu_cost_s, 2000.0)
    # Bigger batch -> higher throughput (same GPU $) -> lower cost per token.
    cpt_high_batch = _ref_cost_per_token(gpu_cost_s, 8000.0)
    assert cpt_high_batch < cpt_low
    assert abs(cpt_high_batch - cpt_low / 4.0) < 1e-15

    # cross-check learner implementations if they exist
    try:
        assert max_concurrency(gpu, weights, kv_per_tok, seq) == base
        assert e2e_latency(0.5, 0.02, 100) == _ref_e2e_latency(0.5, 0.02, 100)
        assert cost_per_token(gpu_cost_s, 2000.0) == cpt_low
    except NotImplementedError:
        pass


if __name__ == "__main__":
    tests()
    print("All tests passed.")
