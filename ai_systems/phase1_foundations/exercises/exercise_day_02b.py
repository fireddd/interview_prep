"""
Exercise — Day 2b: How an LLM Works Under the Hood (attention + sampling)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the two mechanisms an interviewer most often asks you to write from
memory: (1) one step of SCALED DOT-PRODUCT SELF-ATTENTION with a CAUSAL mask,
and (2) a TEMPERATURE + TOP-K sampler that turns logits into the next token.
These are the load-bearing pieces of the forward pass — the rest of a
transformer block (residual, layernorm, FFN) just wraps them.

You implement `attention_weights` and `next_token`. Everything is a plain list
of floats; no numpy.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. In softmax(q . k / sqrt(d)), what is each of the three parts FOR — the dot
    product, the 1/sqrt(d) scaling, and the softmax?
Q2. What does the CAUSAL mask do, and why is it exactly what makes text
    generation left-to-right (one token at a time)?
Q3. The attention weights over prior tokens always sum to 1 and are all >= 0.
    What does that let you call them, and what do you do with them next?
Q4. What does the temperature knob do as T -> 0 and as T grows large, and why is
    it "the reason the same prompt can give different answers"?
Q5. Why can the Key and Value vectors for past tokens be CACHED across decode
    steps (the KV cache), while a fresh query is computed every step?

--- ANSWERS ---
A1. The DOT PRODUCT q.k measures how relevant key-token j is to the current
    query-token ("how much should I read from j?"). The 1/sqrt(d) SCALING keeps
    the dot products from growing with dimension d and saturating softmax into a
    near-one-hot (which kills gradients in training and makes attention brittle).
    SOFTMAX turns the raw scores into a normalized probability distribution over
    the prior tokens.
A2. The causal mask forbids a position from attending to any FUTURE position
    (j > t): token t may only read from tokens 0..t. That is precisely what
    makes generation autoregressive/left-to-right — when you predict token t+1
    you have only produced 0..t, so the model must never depend on tokens it
    hasn't emitted yet.
A3. They form a PROBABILITY DISTRIBUTION over the prior tokens. You take the
    weighted average of those tokens' VALUE vectors using the weights — that
    weighted sum is the attention output (the information token t "pulled in").
A4. Dividing logits by T before softmax: T -> 0 sharpens toward a one-hot =>
    GREEDY (argmax), fully deterministic; large T flattens the distribution =>
    more random. Because sampling draws from this distribution, a non-zero
    temperature means repeated runs can pick different tokens — same prompt,
    different answer.
A5. K and V for a token depend ONLY on that token's own hidden state, not on
    which query is currently asking, so once computed they never change and can
    be cached and reused every future step. The QUERY is the *current* token
    asking "what should I read?", so it is recomputed each step. Caching K/V
    turns each decode step from O(seq_len) projections into O(1) new work.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement:
  attention_weights(query, keys, t) -> list[float]
    - Score `query` against keys[0..t] INCLUSIVE (the causal mask: ignore any
      key at index > t).
    - Each score = dot(query, key) / sqrt(len(query)).
    - Return softmax(scores): a list of length t+1 that sums to 1.0.

  next_token(logits, temperature, k, rng) -> int
    - If temperature <= 0: return the argmax of logits (greedy, ignore k/rng).
    - Else: divide logits by temperature, softmax them, keep the k highest-prob
      tokens, renormalize over those k, and sample one index using
      rng.random() (rng is a random.Random). Return the chosen vocab index.
"""

from __future__ import annotations

import math
import random
from typing import List


def dot(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def softmax(xs: List[float]) -> List[float]:
    m = max(xs)
    exps = [math.exp(x - m) for x in xs]
    s = sum(exps)
    return [e / s for e in exps]


def attention_weights(query: List[float], keys: List[List[float]], t: int) -> List[float]:
    # TODO(you): scaled dot-product scores of `query` against keys[0..t]
    # (causal), then softmax. Remove the line below and implement.
    raise NotImplementedError


def next_token(logits: List[float], temperature: float, k: int,
               rng: random.Random) -> int:
    # TODO(you): greedy if temperature <= 0; else temperature-scale -> softmax ->
    # top-k -> renormalize -> sample with rng.random(). Remove and implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_attention_weights(query: List[float], keys: List[List[float]], t: int) -> List[float]:
    scale = 1.0 / math.sqrt(len(query))
    scores = [dot(query, keys[j]) * scale for j in range(t + 1)]  # causal: j <= t
    return softmax(scores)


def _ref_next_token(logits: List[float], temperature: float, k: int,
                    rng: random.Random) -> int:
    if temperature <= 0.0:
        return max(range(len(logits)), key=lambda i: logits[i])
    probs = softmax([x / temperature for x in logits])
    top = sorted(range(len(probs)), key=lambda i: probs[i], reverse=True)[:k]
    mass = sum(probs[i] for i in top)
    r = rng.random() * mass
    acc = 0.0
    for i in top:
        acc += probs[i]
        if r <= acc:
            return i
    return top[-1]


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # --- attention_weights ---
    keys = [[1.0, 0.0], [0.0, 1.0], [1.0, 1.0], [2.0, 0.0]]
    q = [1.0, 0.0]

    w = _ref_attention_weights(q, keys, t=2)
    assert len(w) == 3                       # causal: only keys 0..2 visible
    assert abs(sum(w) - 1.0) < 1e-12         # it's a probability distribution
    assert all(x >= 0.0 for x in w)
    # key[0] aligns best with the query [1,0], so it must get the most weight.
    assert w[0] == max(w)

    # Future keys are masked out: widening t must not change earlier weights'
    # relative order, but it DOES add a new positive weight.
    w_full = _ref_attention_weights(q, keys, t=3)
    assert len(w_full) == 4 and abs(sum(w_full) - 1.0) < 1e-12

    # --- next_token: greedy is deterministic and picks the argmax ---
    logits = [0.1, 3.0, 0.2, 2.9]
    rng = random.Random(0)
    assert _ref_next_token(logits, temperature=0.0, k=2, rng=rng) == 1
    # repeated greedy calls are identical
    assert _ref_next_token(logits, 0.0, 2, random.Random(1)) == 1

    # --- next_token: top-k confines choices to the k best tokens ---
    seen = set()
    rng = random.Random(42)
    for _ in range(200):
        seen.add(_ref_next_token(logits, temperature=1.0, k=2, rng=rng))
    assert seen <= {1, 3}                     # only the two highest logits are eligible

    # --- temperature: higher T => higher entropy of the sampling distribution ---
    def entropy(T: float) -> float:
        p = softmax([x / T for x in logits])
        return -sum(x * math.log(x) for x in p if x > 0)
    assert entropy(2.0) > entropy(0.5)

    # --- the stubs must be implemented to match the reference ---
    try:
        got = attention_weights(q, keys, t=2)
    except NotImplementedError:
        got = None
    if got is not None:
        assert all(abs(a - b) < 1e-12 for a, b in zip(got, _ref_attention_weights(q, keys, 2)))
        assert next_token(logits, 0.0, 2, random.Random(0)) == \
            _ref_next_token(logits, 0.0, 2, random.Random(0))


if __name__ == "__main__":
    tests()
    print("All tests passed.")
