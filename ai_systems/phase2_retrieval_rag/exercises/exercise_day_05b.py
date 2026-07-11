"""
Exercise — Day 5b: Model adaptation (LoRA params + the adaptation decision)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement (1) LoRA's parameter count and (2) the cheapest-first adaptation
router. These are the two things you get asked to reason about: "why is LoRA so
much smaller?" and "prompt, RAG, or fine-tune — which, and why?"

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. State the adaptation spectrum cheapest-first, and the one-line rule for RAG
    vs fine-tuning.
Q2. Why does LoRA train r*(d+k) parameters instead of d*k, and what stays frozen?
Q3. Why should you NOT fine-tune to add FACTS?
Q4. What is distillation, and when do you reach for it?
Q5. Name two benefits of the base model staying frozen under LoRA.

--- ANSWERS ---
A1. prompting/few-shot -> RAG -> fine-tuning (LoRA/PEFT) -> continued pretraining.
    RAG for KNOWLEDGE (facts, fresh/private, citations, access control),
    fine-tuning for BEHAVIOR (skill, format, style). Escalate only when the
    cheaper rung is provably insufficient on an eval set.
A2. LoRA freezes W (d x k) and learns a low-rank update Δ = B·A with B (d x r) and
    A (r x k), r << min(d,k). You train only A and B — r*(k+d) params — and serve
    W·x + B·(A·x). The full base weights stay frozen.
A3. Facts fine-tuned into weights go STALE, can't be updated per-request or
    access-controlled, and the model confabulates around them. Facts belong in a
    retrievable store (RAG); fine-tuning teaches behavior, not knowledge.
A4. Run a big TEACHER model to label data, then train a small STUDENT to imitate
    it — most of the quality at a fraction of latency/cost. Reach for it to make a
    proven-but-expensive capability cheap at scale.
A5. Any two: tiny adapters are cheap to train and store; many adapters hot-swap
    over ONE base (per tenant/task); no catastrophic forgetting of the base;
    QLoRA can quantize the frozen base to fit a big model on one GPU.

=============================================================================
YOUR TASK (fill in the stubs)
=============================================================================
Implement:
  lora_params(d, k, r) -> int   : trainable params of a LoRA adapter = r*(k+d).
  recommend(missing) -> str     : cheapest-first router. Map the missing
    capability to a strategy:
      "format"        -> "prompting"
      "facts"         -> "rag"
      "skill"         -> "fine-tune"
      "latency"       -> "distillation"
      "new_modality"  -> "pretrain"
      anything else   -> "prompting"
"""

from __future__ import annotations


def lora_params(d: int, k: int, r: int) -> int:
    # TODO(you): r*(k+d). Remove the line below and implement.
    raise NotImplementedError


def recommend(missing: str) -> str:
    # TODO(you): map the missing capability to the cheapest sufficient strategy.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_lora_params(d: int, k: int, r: int) -> int:
    return r * (k + d)


def _ref_recommend(missing: str) -> str:
    return {
        "format": "prompting",
        "facts": "rag",
        "skill": "fine-tune",
        "latency": "distillation",
        "new_modality": "pretrain",
    }.get(missing, "prompting")


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    # LoRA is a tiny fraction of full fine-tuning for a big matrix.
    d = k = 4096
    full = d * k
    assert _ref_lora_params(d, k, 8) == 8 * (4096 + 4096) == 65536
    assert _ref_lora_params(d, k, 8) < full // 100        # <1% of params
    # monotonic in rank; always smaller than full FT
    params = [_ref_lora_params(d, k, r) for r in (1, 4, 16, 64)]
    assert params == sorted(params)
    assert all(p < full for p in params)

    # routing
    assert _ref_recommend("facts") == "rag"               # knowledge -> RAG
    assert _ref_recommend("skill") == "fine-tune"         # behavior -> fine-tune
    assert _ref_recommend("format") == "prompting"
    assert _ref_recommend("latency") == "distillation"
    assert _ref_recommend("new_modality") == "pretrain"
    assert _ref_recommend("???") == "prompting"           # default cheapest

    # match the student stubs if implemented
    try:
        p = lora_params(4096, 4096, 8)
        r = recommend("facts")
    except NotImplementedError:
        p = None
    if p is not None:
        assert p == _ref_lora_params(4096, 4096, 8)
        assert r == _ref_recommend("facts")
        assert recommend("skill") == "fine-tune"


if __name__ == "__main__":
    tests()
    print("All tests passed.")
