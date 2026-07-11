"""
=============================================================================
Day 02b — How an LLM Works Under the Hood (tokens, attention, decoding)
=============================================================================

Probed at: Databricks, Glean, DE Shaw, and any AI-systems loop where the
interviewer follows "design an LLM feature" with "...and what is the model
actually DOING when it generates a token?" You are not asked to derive backprop
or the transformer paper's math. You ARE asked to open the box far enough to
reason about the systems consequences the rest of this track depends on:

  - WHY cost and latency are "per token" (Day 07, Day 15)   -> autoregression
  - WHY a KV cache exists and dominates serving memory (Day 07) -> attention
  - WHY prefill is one parallel pass but decode is serial (Day 07)
  - WHY the same prompt can give different answers (Day 08 eval)  -> sampling
  - WHY "context window" and "lost in the middle" are real (Day 03) -> attention

This is the SYSTEMS view of the mechanism. Training internals (backprop, the
loss, how the weights got their values) stay external — here the weights are
fixed and we watch the forward pass turn a prompt into the next token.

-----------------------------------------------------------------------------
THE MECHANISM IN ONE PARAGRAPH
-----------------------------------------------------------------------------
An LLM is a function next_token_distribution = f(tokens_so_far). Text is cut
into TOKENS (integer ids). Each id is looked up in an EMBEDDING table to a
vector, and a POSITIONAL signal is added so order matters. A stack of identical
TRANSFORMER BLOCKS then mixes those vectors; the one and only mechanism that
lets a token "see" other tokens is SELF-ATTENTION (a weighted average of the
other tokens' values, where the weights are softmax(query . key / sqrt(d))).
A CAUSAL MASK forbids a position from attending to future positions, which is
exactly what makes generation left-to-right. The final vector at the LAST
position is projected to one LOGIT per vocabulary word; softmax turns logits
into a probability distribution; a SAMPLER picks the next token. Append it and
repeat — that loop is AUTOREGRESSION, and it is why everything about serving an
LLM is "per token."

-----------------------------------------------------------------------------
WHY THE KV CACHE FALLS OUT OF THIS (the load-bearing systems fact)
-----------------------------------------------------------------------------
To produce token t+1, attention needs a KEY and VALUE vector for every earlier
token 0..t. Those keys/values depend only on each token's own hidden state, not
on t. So recomputing them every step is pure waste: cache each token's K and V
the first time you see it, and each new step computes K/V for ONLY the new
token, then attends over the cache. That cache is O(seq_len) per request, lives
in scarce GPU memory, and is why concurrency is bounded by MEMORY, not FLOPs
(Day 07). Below we prove the cache gives BIT-IDENTICAL logits to full recompute.

-----------------------------------------------------------------------------
WHAT WE BUILD (stdlib only: plain lists + math, deterministic)
-----------------------------------------------------------------------------
A tiny, fixed-weight, single-head, single-block decoder over a toy vocabulary.
We run the forward pass and watch each mechanism appear in the numbers:
  1. tokenize -> ids -> embedding + sinusoidal positional encoding
  2. one self-attention head: Q,K,V, scaled dot-product, causal mask, softmax
  3. residual + layernorm + a 2-layer feed-forward (the rest of a block)
  4. project to vocab logits -> softmax -> sample (greedy / temperature / top-k)
  5. the autoregressive generate loop
  6. KV-cache decode == full recompute (the serving optimization, proven equal)
=============================================================================
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

Vector = List[float]
Matrix = List[List[float]]


# --- Linear algebra in pure Python (no numpy) --------------------------------

def dot(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b))


def matvec(m: Matrix, v: Vector) -> Vector:
    """m is a list of ROWS; returns m @ v."""
    return [dot(row, v) for row in m]


def vadd(a: Vector, b: Vector) -> Vector:
    return [x + y for x, y in zip(a, b)]


def vscale(a: Vector, s: float) -> Vector:
    return [x * s for x in a]


def softmax(xs: Vector) -> Vector:
    """Numerically stable softmax: subtract the max before exp."""
    m = max(xs)
    exps = [math.exp(x - m) for x in xs]
    s = sum(exps)
    return [e / s for e in exps]


def relu(xs: Vector) -> Vector:
    return [x if x > 0.0 else 0.0 for x in xs]


def layernorm(x: Vector, eps: float = 1e-5) -> Vector:
    """Zero-mean, unit-variance normalize a single vector (no learned affine,
    kept minimal). Stabilizes the residual stream; every block uses it."""
    mu = sum(x) / len(x)
    var = sum((xi - mu) ** 2 for xi in x) / len(x)
    inv = 1.0 / math.sqrt(var + eps)
    return [(xi - mu) * inv for xi in x]


# --- The toy model: fixed weights over a toy vocabulary ----------------------

# A tiny vocabulary. In a real model this is 50k-200k BPE subword tokens; here a
# handful of whole words is enough to show the mechanism. The tokenizer is just
# a dict lookup (real BPE merges bytes greedily, but the interface is identical:
# text <-> list[int]).
VOCAB = ["<bos>", "the", "cat", "sat", "on", "mat", "dog", "ran", "<eos>"]
STOI: Dict[str, int] = {w: i for i, w in enumerate(VOCAB)}
ITOS: Dict[int, str] = {i: w for w, i in STOI.items()}

D_MODEL = 8      # hidden size (real models: thousands)
D_FF = 16        # feed-forward inner size (usually ~4x d_model)


def _rand_matrix(rng: random.Random, rows: int, cols: int) -> Matrix:
    """Small symmetric-range weights so the toy forward pass stays well-scaled."""
    return [[rng.uniform(-0.5, 0.5) for _ in range(cols)] for _ in range(rows)]


@dataclass
class TinyLM:
    """A single-head, single-block decoder. Weights are FIXED (a real model
    learned these during training; here we only run the forward pass)."""
    embed: Matrix = field(default_factory=list)      # vocab x d_model
    Wq: Matrix = field(default_factory=list)         # d_model x d_model
    Wk: Matrix = field(default_factory=list)
    Wv: Matrix = field(default_factory=list)
    Wo: Matrix = field(default_factory=list)         # attention output proj
    W1: Matrix = field(default_factory=list)         # FFN in:  d_ff x d_model
    W2: Matrix = field(default_factory=list)         # FFN out: d_model x d_ff

    @staticmethod
    def build(seed: int = 0) -> "TinyLM":
        rng = random.Random(seed)
        v = len(VOCAB)
        return TinyLM(
            embed=_rand_matrix(rng, v, D_MODEL),
            Wq=_rand_matrix(rng, D_MODEL, D_MODEL),
            Wk=_rand_matrix(rng, D_MODEL, D_MODEL),
            Wv=_rand_matrix(rng, D_MODEL, D_MODEL),
            Wo=_rand_matrix(rng, D_MODEL, D_MODEL),
            W1=_rand_matrix(rng, D_FF, D_MODEL),
            W2=_rand_matrix(rng, D_MODEL, D_FF),
        )


# --- Tokenizer (text <-> ids) ------------------------------------------------

def tokenize(text: str) -> List[int]:
    """Real tokenizers do byte-pair merges; the toy one splits on spaces. The
    contract is the same: a string becomes a list of integer ids the model can
    look up. UNKNOWN words would need a real subword scheme; the toy vocab is
    closed."""
    return [STOI[w] for w in text.split()]


def detokenize(ids: List[int]) -> str:
    return " ".join(ITOS[i] for i in ids)


# --- Positional encoding -----------------------------------------------------

def positional_encoding(pos: int, d: int) -> Vector:
    """Sinusoidal position signal (the original transformer's scheme). Attention
    is a permutation-invariant average, so WITHOUT this the model literally
    cannot tell "the cat sat" from "sat cat the" — position is injected here,
    added to the token embedding."""
    out: Vector = []
    for i in range(d):
        k = i // 2
        angle = pos / (10000 ** (2 * k / d))
        out.append(math.sin(angle) if i % 2 == 0 else math.cos(angle))
    return out


def embed_tokens(lm: TinyLM, ids: List[int]) -> List[Vector]:
    """id -> embedding vector + positional encoding for its slot. This is the
    input to the transformer block: one vector per token."""
    return [vadd(lm.embed[tid], positional_encoding(pos, D_MODEL))
            for pos, tid in enumerate(ids)]


# --- Self-attention: the one mechanism that mixes tokens ---------------------

def attention_scores(q: Vector, keys: List[Vector]) -> Vector:
    """Scaled dot-product scores of one query against every key, then softmax.
    softmax(q . k / sqrt(d)) -> a probability distribution over prior tokens
    ("how much should THIS token read from each earlier token?"). The 1/sqrt(d)
    keeps the dot products from saturating softmax as d grows."""
    scale = 1.0 / math.sqrt(len(q))
    raw = [dot(q, k) * scale for k in keys]
    return softmax(raw)


def self_attention(lm: TinyLM, xs: List[Vector], t: int,
                   keys: List[Vector], vals: List[Vector]) -> Vector:
    """Attention output for position t given precomputed keys/values for
    positions 0..t (the CAUSAL constraint: t sees only <= t, never the future,
    which is what makes decoding left-to-right). Returns the projected,
    weighted average of values."""
    q = matvec(lm.Wq, xs[t])
    causal_keys = keys[: t + 1]        # <-- the mask: only positions 0..t
    causal_vals = vals[: t + 1]
    weights = attention_scores(q, causal_keys)
    mixed = [0.0] * D_MODEL
    for w, v in zip(weights, causal_vals):
        mixed = vadd(mixed, vscale(v, w))
    return matvec(lm.Wo, mixed)


def feed_forward(lm: TinyLM, x: Vector) -> Vector:
    """Position-wise 2-layer MLP with ReLU. Attention MOVES information between
    tokens; the FFN is where each token does its own per-position computation.
    Together (attention + FFN, each wrapped in residual + norm) they are a
    'transformer block'; real models stack dozens."""
    return matvec(lm.W2, relu(matvec(lm.W1, x)))


def keys_values(lm: TinyLM, xs: List[Vector]) -> Tuple[List[Vector], List[Vector]]:
    """Project every token to its Key and Value. Crucially these depend ONLY on
    the token's own hidden state, not on which query is asking — that
    independence is exactly what makes the KV cache valid."""
    keys = [matvec(lm.Wk, x) for x in xs]
    vals = [matvec(lm.Wv, x) for x in xs]
    return keys, vals


# --- One transformer block + the unembedding to logits -----------------------

def block_forward(lm: TinyLM, xs: List[Vector]) -> List[Vector]:
    """Run the whole prompt through one block in ONE pass (this is 'prefill':
    all positions computed together, embarrassingly parallel -> compute-bound).
    Each position: attention sublayer (+residual, +norm) then FFN (+residual,
    +norm)."""
    keys, vals = keys_values(lm, xs)
    out: List[Vector] = []
    for t in range(len(xs)):
        attn = self_attention(lm, xs, t, keys, vals)
        h = layernorm(vadd(xs[t], attn))          # residual + norm
        ff = feed_forward(lm, h)
        out.append(layernorm(vadd(h, ff)))        # residual + norm
    return out


def logits(lm: TinyLM, hidden: Vector) -> Vector:
    """Project a hidden vector to one score per vocab token. We tie the
    unembedding to the embedding matrix (score_w = hidden . embed[w]), a common
    real-model trick. softmax(logits) is the next-token distribution."""
    return [dot(hidden, lm.embed[w]) for w in range(len(VOCAB))]


# --- Samplers: how logits become the NEXT token ------------------------------

def sample_greedy(probs: Vector) -> int:
    """Pick the argmax. Deterministic: same prompt -> same token every time."""
    return max(range(len(probs)), key=lambda i: probs[i])


def apply_temperature(lg: Vector, temperature: float) -> Vector:
    """Divide logits by T before softmax. T<1 sharpens (more greedy), T>1
    flattens (more random). T->0 is greedy; T=1 is the raw distribution. This
    knob is WHY the same prompt can give different answers (Day 08 eval must
    account for it)."""
    if temperature <= 0.0:
        # Degenerate to greedy: all mass on the argmax.
        out = [0.0] * len(lg)
        out[max(range(len(lg)), key=lambda i: lg[i])] = 1.0
        return out
    return softmax([x / temperature for x in lg])


def sample_top_k(probs: Vector, k: int, rng: random.Random) -> int:
    """Keep only the k highest-probability tokens, renormalize, sample. Caps the
    long tail of garbage tokens while still allowing variety."""
    idx = sorted(range(len(probs)), key=lambda i: probs[i], reverse=True)[:k]
    mass = sum(probs[i] for i in idx)
    r = rng.uniform(0.0, mass)
    acc = 0.0
    for i in idx:
        acc += probs[i]
        if r <= acc:
            return i
    return idx[-1]


# --- The autoregressive generate loop ----------------------------------------

def generate(lm: TinyLM, prompt: str, max_new: int, temperature: float = 0.0,
             seed: int = 0) -> List[int]:
    """The whole point: emit ONE token, append it, feed the longer sequence
    back in, repeat. This serial dependency is autoregression — token t+1 cannot
    start until token t exists — and it is why decode is serial and cost/latency
    are 'per output token' (Day 07/15)."""
    rng = random.Random(seed)
    ids = tokenize(prompt)
    for _ in range(max_new):
        xs = embed_tokens(lm, ids)
        hidden = block_forward(lm, xs)[-1]        # only the LAST position predicts next
        lg = logits(lm, hidden)
        probs = apply_temperature(lg, temperature)
        nxt = sample_greedy(probs) if temperature <= 0.0 else sample_top_k(probs, 3, rng)
        ids.append(nxt)
        if nxt == STOI["<eos>"]:
            break
    return ids


# --- KV cache: same answer, less work ----------------------------------------

def next_logits_full_recompute(lm: TinyLM, ids: List[int]) -> Vector:
    """Naive decode step: rebuild K/V for the WHOLE prefix every time. Correct
    but wasteful — O(seq_len) redundant projections per new token."""
    xs = embed_tokens(lm, ids)
    hidden = block_forward(lm, xs)[-1]
    return logits(lm, hidden)


class KVCache:
    """Cache each token's Key and Value the first time it is seen. A decode step
    then projects K/V for ONLY the new token and attends over the cache. This is
    the exact optimization every production server (vLLM/TGI) is built around;
    its O(seq_len)-per-request growth is what bounds concurrency (Day 07)."""

    def __init__(self, lm: TinyLM):
        self.lm = lm
        self.xs: List[Vector] = []      # cached hidden inputs
        self.keys: List[Vector] = []    # cached K per position
        self.vals: List[Vector] = []    # cached V per position

    def append(self, token_id: int) -> None:
        pos = len(self.xs)
        x = vadd(self.lm.embed[token_id], positional_encoding(pos, D_MODEL))
        self.xs.append(x)
        self.keys.append(matvec(self.lm.Wk, x))     # compute K,V for NEW token only
        self.vals.append(matvec(self.lm.Wv, x))

    def next_logits(self) -> Vector:
        t = len(self.xs) - 1
        attn = self_attention(self.lm, self.xs, t, self.keys, self.vals)
        h = layernorm(vadd(self.xs[t], attn))
        ff = feed_forward(self.lm, h)
        hidden = layernorm(vadd(h, ff))
        return logits(self.lm, hidden)


# --- Demos: watch each mechanism appear in the numbers -----------------------

def demo_attention_is_a_distribution() -> None:
    lm = TinyLM.build()
    ids = tokenize("<bos> the cat sat on")
    xs = embed_tokens(lm, ids)
    keys, _ = keys_values(lm, xs)
    q = matvec(lm.Wq, xs[-1])
    # Attention weights for the last token over positions 0..last.
    w_all = attention_scores(q, keys)
    assert abs(sum(w_all) - 1.0) < 1e-9          # it IS a probability distribution
    assert all(x >= 0.0 for x in w_all)
    # Causal mask: token at position 2 may only attend to 0..2, never the future.
    w_causal = attention_scores(matvec(lm.Wq, xs[2]), keys[:3])
    assert len(w_causal) == 3 and abs(sum(w_causal) - 1.0) < 1e-9
    print(f"[ok] attention weights sum to 1.0 (a distribution over prior "
          f"tokens); causal mask limits position 2 to {len(w_causal)} keys, "
          f"not {len(keys)}")


def demo_positional_encoding_matters() -> None:
    lm = TinyLM.build()
    # Same tokens, different order -> different hidden state at the last position,
    # PURELY because positional encoding was added (attention itself is order-blind).
    a = block_forward(lm, embed_tokens(lm, tokenize("the cat sat")))[-1]
    b = block_forward(lm, embed_tokens(lm, tokenize("sat cat the")))[-1]
    diff = math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
    assert diff > 1e-6                            # order changed the representation
    print(f"[ok] reordering the same tokens changes the final hidden state "
          f"(L2 diff {diff:.3f}) -> position is real, attention alone is order-blind")


def demo_temperature_controls_randomness() -> None:
    lm = TinyLM.build()
    ids = tokenize("<bos> the cat")
    hidden = block_forward(lm, embed_tokens(lm, ids))[-1]
    lg = logits(lm, hidden)

    def entropy(p: Vector) -> float:
        return -sum(x * math.log(x) for x in p if x > 0)

    cold = apply_temperature(lg, 0.5)            # sharper -> lower entropy
    hot = apply_temperature(lg, 2.0)             # flatter -> higher entropy
    assert entropy(hot) > entropy(cold)
    # T -> 0 collapses to greedy (all mass on one token).
    greedy = apply_temperature(lg, 0.0)
    assert abs(max(greedy) - 1.0) < 1e-12
    print(f"[ok] temperature is the randomness knob: entropy hot({entropy(hot):.2f}) "
          f"> cold({entropy(cold):.2f}); T->0 is greedy -> same prompt, same output")


def demo_kv_cache_equals_recompute() -> None:
    lm = TinyLM.build()
    ids = tokenize("<bos> the cat sat on the")

    # Full recompute of the next-token logits.
    full = next_logits_full_recompute(lm, ids)

    # Same logits via an incrementally-built KV cache (compute K/V per new token).
    cache = KVCache(lm)
    for tid in ids:
        cache.append(tid)
    cached = cache.next_logits()

    max_err = max(abs(a - b) for a, b in zip(full, cached))
    assert max_err < 1e-9                         # BIT-identical (up to fp noise)
    print(f"[ok] KV-cache decode == full recompute (max logit error {max_err:.2e}) "
          f"-> the cache is free correctness AND the reason concurrency is "
          f"memory-bound, not FLOP-bound")


def demo_autoregressive_generation() -> None:
    lm = TinyLM.build()
    # Greedy decode is deterministic: identical runs -> identical output.
    out1 = generate(lm, "<bos> the cat", max_new=4, temperature=0.0)
    out2 = generate(lm, "<bos> the cat", max_new=4, temperature=0.0)
    assert out1 == out2
    assert len(out1) >= len(tokenize("<bos> the cat"))   # it appended tokens
    print(f"[ok] autoregressive greedy generation is deterministic: "
          f"'{detokenize(out1)}' (one token at a time, each fed back in)")


def main() -> None:
    demo_attention_is_a_distribution()
    demo_positional_encoding_matters()
    demo_temperature_controls_randomness()
    demo_kv_cache_equals_recompute()
    demo_autoregressive_generation()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - An LLM is next_token = f(tokens_so_far): TOKENIZE text -> ids, EMBED each id
#   to a vector, ADD a positional signal, run TRANSFORMER BLOCKS, project the
#   last position to per-vocab LOGITS, softmax -> distribution, SAMPLE, append,
#   repeat. That repeat is AUTOREGRESSION.
# - SELF-ATTENTION is the only cross-token mechanism: softmax(q . k / sqrt(d))
#   is a probability distribution saying how much each token reads from each
#   earlier token; the weighted average of the values is the output. This is why
#   "context window" and "lost in the middle" (Day 03) are real.
# - The CAUSAL MASK (a position attends only to <= itself) is what makes
#   generation left-to-right and lets prefill run in one parallel pass.
# - POSITIONAL ENCODING is load-bearing: attention is order-invariant, so
#   without it "the cat sat" and "sat cat the" are identical to the model.
# - K and V depend only on each token's own state, not on the query -> they can
#   be CACHED. KV-cache decode is bit-identical to full recompute; the cache
#   grows O(seq_len) per request and is why serving concurrency is bounded by
#   MEMORY, not FLOPs (Day 07).
# - SAMPLING turns logits into a token: greedy (argmax, deterministic),
#   TEMPERATURE (the randomness knob; T->0 = greedy), top-k/top-p (cap the tail).
#   Sampling is why "same prompt, different answer" happens and why eval (Day 08)
#   must pin or account for it.
# - Cost and latency are "PER TOKEN" because decode is serial: token t+1 cannot
#   begin until token t exists (Day 07 prefill-vs-decode, Day 15 cost).
# - Training internals (backprop, the loss) are out of scope here — this is the
#   forward pass, the part that runs at serving time and drives the systems.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Vaswani et al. 2017 — "Attention Is All You Need" — the transformer &
#   scaled dot-product attention — https://arxiv.org/abs/1706.03762
# - Jay Alammar — "The Illustrated Transformer" — the canonical visual intro —
#   https://jalammar.github.io/illustrated-transformer/
# - Andrej Karpathy — "Let's build GPT: from scratch, in code, spelled out" —
#   a full nanoGPT walk-through — https://www.youtube.com/watch?v=kCc8FmEb1nY
# - Kwon et al. 2023 — "PagedAttention" (vLLM) — how the KV cache is paged in a
#   real server, the bridge to Day 07 — https://arxiv.org/abs/2309.06180
# =============================================================================
