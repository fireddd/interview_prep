"""
=============================================================================
Day 05b — Model Adaptation: prompt vs RAG vs fine-tune vs pretrain
=============================================================================

Probed at: Databricks, Glean, DE Shaw, OpenAI/Anthropic solutions loops — "you've
got a base model and a task it isn't great at. What do you do?" The wrong answer
is "fine-tune it" as a reflex. The senior answer is a DECISION over an adaptation
spectrum, cheapest-first, driven by WHAT is missing (facts? format? skill?
latency?).

Day 03 said "RAG adds facts; fine-tune changes style/skill." This lesson makes
that a real framework and adds the mechanics you get asked about: LoRA/PEFT (why
fine-tuning doesn't mean retraining billions of weights) and DISTILLATION (making
a small model act like a big one).

-----------------------------------------------------------------------------
THE ADAPTATION SPECTRUM (cheapest-first — this ordering IS the answer)
-----------------------------------------------------------------------------
  1. PROMPTING / few-shot / better instructions — zero training, instant, free to
     change. Try this first. Fixes: wrong format, missing instructions, simple
     behavior. Limits: context window, no new facts, no durable new skill.
  2. RAG (Day 03) — inject FACTS at inference from a retrievable store. Fixes:
     the model doesn't KNOW something (private/fresh/large corpus). Gives
     freshness, citations, access control, no training. Limits: doesn't teach a
     new SKILL or STYLE; latency + context cost per call.
  3. FINE-TUNING (usually LoRA/PEFT) — update weights on task examples. Fixes: a
     durable new SKILL, a consistent FORMAT/STYLE/tone, a domain the base model
     reasons poorly in, or distilling a big-model behavior into a small one for
     latency/cost. Does NOT reliably inject facts (they go stale, and the model
     confabulates around them) — that's RAG's job.
  4. CONTINUED PRE-TRAINING / from scratch — new modality, a language/domain the
     tokenizer barely covers, or you ARE a foundation-model lab. Rarely the answer
     in a product interview; enormous data + compute.

The rule to say out loud: **RAG for KNOWLEDGE, fine-tuning for BEHAVIOR.** Most
production systems combine them: RAG-fetch the facts, fine-tune the model to use
them in your format. And you only climb the ladder when the cheaper rung is
provably insufficient (measured on an eval set, Day 08) — not on vibes.

-----------------------------------------------------------------------------
LoRA / PEFT — why "fine-tuning" isn't "retrain 70B weights"
-----------------------------------------------------------------------------
Full fine-tuning updates every weight — a full copy of the model per task, huge
memory, easy to overfit / catastrophically forget. PARAMETER-EFFICIENT FINE-
TUNING (PEFT) freezes the base weights and trains a TINY add-on. LoRA (Low-Rank
Adaptation) is the common one: for a weight matrix W (d x k), it learns a low-rank
update Δ = B·A where A is r x k and B is d x r with rank r << min(d,k). You train
only A and B — r*(d+k) parameters instead of d*k — often <1% of the model — and at
serve time compute W·x + B·(A·x). Consequences you should name:
  - Trainable params and the saved adapter shrink by orders of magnitude
    (cheaper to train, seconds to store, hot-swappable PER TENANT/TASK).
  - The base model is untouched -> serve many adapters over ONE base, and you
    can't catastrophically forget the base.
  - Quantize the frozen base (QLoRA) to fine-tune a large model on one GPU.

-----------------------------------------------------------------------------
DISTILLATION — make a small/cheap model imitate a big one
-----------------------------------------------------------------------------
Run the big "teacher" on lots of inputs, then TRAIN a small "student" to
reproduce its outputs (labels or soft probabilities). You get most of the
quality at a fraction of the latency/cost — the standard move once a big model
proves a task is doable and you need it cheap at scale. It's fine-tuning where
the labels come from a model, not humans.

This is a CLEARLY-LABELED IN-PROCESS MODEL (no real training). We compute LoRA's
parameter savings exactly, route tasks across the adaptation spectrum by what's
missing, and run a toy distillation where a student learns a teacher's rule.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Tuple


# --- LoRA parameter accounting -----------------------------------------------

def full_finetune_params(d: int, k: int) -> int:
    """Full fine-tune trains every entry of the d x k weight matrix."""
    return d * k


def lora_params(d: int, k: int, r: int) -> int:
    """LoRA trains only A (r x k) and B (d x r): r*(k+d) parameters."""
    return r * (k + d)


def lora_savings(d: int, k: int, r: int) -> float:
    """Fraction of parameters saved vs full fine-tuning."""
    return 1.0 - lora_params(d, k, r) / full_finetune_params(d, k)


# --- the adaptation decision -------------------------------------------------

@dataclass(frozen=True)
class Task:
    name: str
    missing: str      # what the base model lacks: "facts" | "format" | "skill"
                      #                            | "latency" | "new_modality"
    private_or_fresh: bool = False   # facts that live in a changing/private store


def recommend_adaptation(task: Task) -> str:
    """Cheapest-first routing over the spectrum. The ORDER is the lesson: only
    escalate when the cheaper rung can't solve what's missing."""
    if task.missing == "format":
        return "prompting"                        # instructions/few-shot first
    if task.missing == "facts":
        # knowledge -> RAG (especially private/fresh); never fine-tune facts in.
        return "rag"
    if task.missing == "skill":
        return "fine-tune (LoRA)"                 # durable new behavior
    if task.missing == "latency":
        return "distillation"                     # big teacher -> small student
    if task.missing == "new_modality":
        return "continued pretraining"
    return "prompting"


# --- a toy distillation: student learns the teacher's rule -------------------

def distill(teacher: Callable[[int], int], student_init: Callable[[int], int],
            train_inputs: List[int]) -> Callable[[int], int]:
    """Train a lookup-table 'student' to reproduce the teacher's outputs on the
    training inputs. Stands in for: run the big model, fit a small one to it."""
    table = {x: teacher(x) for x in train_inputs}   # collect teacher labels
    fallback = student_init
    def student(x: int) -> int:
        return table.get(x, fallback(x))            # learned where trained
    return student


# --- demos -------------------------------------------------------------------

def demo_lora_is_tiny() -> None:
    # A 4096x4096 attention projection: full FT = 16.8M params; LoRA r=8 = 65K.
    d = k = 4096
    r = 8
    full = full_finetune_params(d, k)
    lora = lora_params(d, k, r)
    assert lora < full // 100                        # <1% of the parameters
    assert abs(lora_savings(d, k, r) - (1 - lora / full)) < 1e-12
    print(f"[ok] LoRA r={r} on {d}x{k}: {lora:,} trainable params vs "
          f"{full:,} full ({lora_savings(d,k,r)*100:.2f}% saved) — "
          f"hot-swappable adapters over one frozen base")


def demo_rank_controls_capacity_and_cost() -> None:
    # Bigger rank r = more capacity but more params. It's the LoRA knob.
    d = k = 4096
    sizes = [(r, lora_params(d, k, r)) for r in (1, 4, 16, 64)]
    for r, p in sizes:
        print(f"  r={r:>3} -> {p:,} params")
    params = [p for _, p in sizes]
    assert params == sorted(params)                  # monotonic in r
    assert all(p < full_finetune_params(d, k) for p in params)
    print("[ok] rank r trades adapter capacity vs size; all still << full FT")


def demo_spectrum_routing() -> None:
    # The decision framework: what's MISSING picks the cheapest sufficient rung.
    cases = [
        (Task("format JSON output", "format"), "prompting"),
        (Task("answer over our private wiki", "facts", private_or_fresh=True), "rag"),
        (Task("write in our house legal style", "skill"), "fine-tune (LoRA)"),
        (Task("same quality, 10x cheaper/faster", "latency"), "distillation"),
        (Task("understand audio", "new_modality"), "continued pretraining"),
    ]
    for task, expected in cases:
        got = recommend_adaptation(task)
        assert got == expected, (task.name, got, expected)
        print(f"  {task.name:<34} missing={task.missing:<12} -> {got}")
    print("[ok] cheapest-first routing: RAG for KNOWLEDGE, fine-tune for BEHAVIOR")


def demo_distillation() -> None:
    # Teacher applies an (expensive) rule; student learns to mimic it on the
    # training inputs at ~zero cost.
    teacher = lambda x: (x * x) % 7                  # pretend this is a big model
    student0 = lambda x: 0                           # untrained student: wrong
    train = list(range(20))
    student = distill(teacher, student0, train)
    assert all(student(x) == teacher(x) for x in train)   # matches teacher here
    assert student0(5) != teacher(5)                      # was wrong before
    print(f"[ok] distillation: student reproduces teacher on {len(train)} inputs "
          f"(e.g. x=5 -> {student(5)}) — most of the quality, a fraction of cost")


def main() -> None:
    demo_lora_is_tiny()
    demo_rank_controls_capacity_and_cost()
    demo_spectrum_routing()
    demo_distillation()
    print("\nAll demos passed.")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Adaptation is a CHEAPEST-FIRST spectrum: prompting -> RAG -> fine-tuning
#   (LoRA/PEFT) -> continued pretraining. Escalate only when the cheaper rung is
#   provably insufficient on an eval set — never fine-tune as a reflex.
# - The one-liner: RAG for KNOWLEDGE (facts, fresh/private, citations, access
#   control), FINE-TUNING for BEHAVIOR (skill, format, style, or distilling a big
#   model into a small one). Fine-tuning does NOT reliably add facts.
# - LoRA/PEFT: freeze the base, train a low-rank update Δ=B·A (rank r << d,k), so
#   trainable params = r*(d+k) instead of d*k — often <1%. Cheap to train, tiny
#   to store, hot-swappable per tenant/task over one frozen base; QLoRA quantizes
#   the base to fit a big model on one GPU.
# - DISTILLATION: run a big teacher to label data, train a small student to
#   imitate it — most of the quality at a fraction of latency/cost, the standard
#   "make it cheap at scale" move.
# - Most real systems COMBINE: RAG-fetch the facts AND fine-tune the model to use
#   them in your format — knowledge and behavior are different problems.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Hu et al. 2021 — "LoRA: Low-Rank Adaptation of Large Language Models" —
#   https://arxiv.org/abs/2106.09685
# - Dettmers et al. 2023 — "QLoRA: Efficient Finetuning of Quantized LLMs" —
#   https://arxiv.org/abs/2305.14314
# - Hinton, Vinyals & Dean 2015 — "Distilling the Knowledge in a Neural Network" —
#   https://arxiv.org/abs/1503.02531
# =============================================================================
