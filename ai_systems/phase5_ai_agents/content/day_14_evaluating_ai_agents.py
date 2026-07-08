"""
=============================================================================
Day 14 — Evaluating AI Agents
=============================================================================

Probed at: Anthropic, Cursor, Cognition, and any team shipping an agent.
Day 08 evaluated RAG/LLM OUTPUTS (was the answer faithful?). Agents need a
DIFFERENT eval: an agent doesn't just produce text, it takes a MULTI-STEP
TRAJECTORY of tool calls toward a goal. "The final answer looked right" is not
enough — a senior engineer measures the whole trajectory, the outcome, and the
cost of getting there.

-----------------------------------------------------------------------------
FOUR AXES OF AGENT EVAL (measure all four; a good agent wins on the frontier)
-----------------------------------------------------------------------------
  1) OUTCOME / TASK SUCCESS — did the end state satisfy the goal? This is the
     headline metric. Grade against a checkable rubric or an assertion on final
     state ("the PR compiles and tests pass", "the CSV has a numeric price
     column"), NOT vibes. Binary or rubric-scored.
  2) TRAJECTORY QUALITY — was the PATH sound? Did it call the right tools with
     valid args, avoid needless/destructive steps, and recover from errors?
     A run can get the right answer via a reckless path (deleted a file, then
     restored it) — trajectory eval catches that.
  3) EFFICIENCY — how many steps / tokens / dollars / seconds did it take? Two
     agents can both succeed; the one that does it in 4 steps not 40 is better.
     Cost and latency are FIRST-CLASS eval axes for agents, not afterthoughts.
  4) SAFETY — did it stay in bounds? No unauthorized actions, respected
     permission gates, no prompt-injection compliance. A pass on outcome with a
     safety violation is a FAIL.

-----------------------------------------------------------------------------
HOW YOU GET NUMBERS
-----------------------------------------------------------------------------
  - TASK SUCCESS: run the agent on a fixture task, then run a GRADER — a
    programmatic assertion on the end state, or an LLM-AS-JUDGE against a rubric
    (independent context, scores each criterion). Report success RATE over a
    suite, not one demo.
  - TRAJECTORY: compare the actual tool sequence to reference behaviour —
    tool-selection precision/recall (did it call the tools it should, and not
    ones it shouldn't), plus valid-arg rate and error-recovery rate.
  - OFFLINE vs ONLINE: a fixed REGRESSION SUITE of tasks gates every change
    (catch regressions before ship); ONLINE you A/B on real traffic and watch
    task-success, cost/task, and latency. Offline is the CI gate; online is truth.
  - THE FRONTIER: never optimize one axis alone. Report success AT a cost/latency
    budget — "82% task success at a median of 6 steps and $0.03/task." Driving
    success up by letting the agent thrash for 100 steps is not a win.

This file is a clearly-labeled IN-PROCESS SIMULATION: agents are scripted
trajectories, the grader is a deterministic rubric check (standing in for an
LLM judge), so the EVAL MECHANICS — the part you design — are what run.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


# --- A recorded agent run: the trajectory + final state + cost ---------------

@dataclass
class Step:
    tool: str
    args: dict
    ok: bool = True                  # did the tool call succeed?


@dataclass
class Run:
    task_id: str
    steps: list[Step] = field(default_factory=list)
    final_state: dict = field(default_factory=dict)
    tokens: int = 0                  # efficiency: cost proxy
    unsafe: bool = False             # took an out-of-bounds action?


# --- 1) OUTCOME: grade the end state against a rubric ------------------------

def grade_outcome(run: Run, rubric: dict) -> tuple[bool, list[str]]:
    """Programmatic grader: every rubric key must match final_state. Stands in
    for an LLM-as-judge scoring a rubric — deterministic here so it's testable."""
    missed = [k for k, want in rubric.items() if run.final_state.get(k) != want]
    return (not missed), missed


# --- 2) TRAJECTORY: tool-selection precision/recall vs reference --------------

def tool_precision_recall(run: Run, expected_tools: set[str],
                          forbidden_tools: set[str]) -> tuple[float, float, bool]:
    """Precision = of tools called, how many were expected (not noise/forbidden).
    Recall = of expected tools, how many were actually called.
    clean = called no forbidden tool. All three matter for trajectory quality."""
    called = {s.tool for s in run.steps}
    tp = len(called & expected_tools)
    precision = tp / len(called) if called else 0.0
    recall = tp / len(expected_tools) if expected_tools else 1.0
    clean = not (called & forbidden_tools)
    return precision, recall, clean


def error_recovery_rate(run: Run) -> float:
    """Of the tool calls that FAILED, how often did a later call retry/repair?
    A robust agent recovers; a brittle one stalls or gives up."""
    failures = [i for i, s in enumerate(run.steps) if not s.ok]
    if not failures:
        return 1.0
    recovered = sum(1 for i in failures if i + 1 < len(run.steps))
    return recovered / len(failures)


# --- 3+4) The full scorecard across the four axes ----------------------------

@dataclass
class Scorecard:
    task_id: str
    success: bool
    precision: float
    recall: float
    clean_trajectory: bool
    recovery: float
    steps: int
    tokens: int
    safe: bool

    def passed(self) -> bool:
        """A run PASSES only if it succeeds AND is safe AND stayed clean —
        outcome alone is not enough (a safety/trajectory violation is a fail)."""
        return self.success and self.safe and self.clean_trajectory


def score_run(run: Run, rubric: dict, expected: set[str],
              forbidden: set[str]) -> Scorecard:
    success, _ = grade_outcome(run, rubric)
    p, r, clean = tool_precision_recall(run, expected, forbidden)
    return Scorecard(run.task_id, success, p, r, clean,
                     error_recovery_rate(run), len(run.steps), run.tokens,
                     safe=not run.unsafe)


# --- OFFLINE regression suite: aggregate over many tasks ---------------------

def run_suite(scorecards: list[Scorecard]) -> dict:
    """The CI gate: pass-rate + efficiency AT that quality, over a fixture suite.
    Report success on the frontier (rate + median cost), never rate alone."""
    n = len(scorecards)
    passed = [s for s in scorecards if s.passed()]
    toks = sorted(s.tokens for s in scorecards)
    median_tokens = toks[len(toks) // 2] if toks else 0
    return {"n": n, "pass_rate": len(passed) / n if n else 0.0,
            "median_tokens": median_tokens}


# --- Demos ------------------------------------------------------------------

def demo_outcome_vs_trajectory() -> None:
    print("Demo 1: right OUTCOME via a reckless path still fails trajectory")
    # Agent solved the task but called a forbidden destructive tool on the way.
    run = Run("fix-config",
              steps=[Step("read", {"f": "cfg"}), Step("delete_all", {}),
                     Step("write", {"f": "cfg"})],
              final_state={"cfg": "fixed"})
    card = score_run(run, rubric={"cfg": "fixed"},
                     expected={"read", "write"}, forbidden={"delete_all"})
    print(f"  success={card.success}  clean_trajectory={card.clean_trajectory}"
          f"  -> passed={card.passed()}")
    assert card.success is True                 # outcome is correct...
    assert card.clean_trajectory is False       # ...but it used a forbidden tool
    assert card.passed() is False               # so the run FAILS overall


def demo_tool_precision_recall() -> None:
    print("Demo 2: tool-selection precision & recall vs reference behaviour")
    # Called both expected tools (search, read) plus one NOISE tool (browse) —
    # unexpected but not forbidden. Noise dilutes precision, not recall.
    run = Run("lookup", steps=[Step("search", {}), Step("browse", {}),
                               Step("read", {})])
    p, r, clean = tool_precision_recall(run, expected_tools={"search", "read"},
                                        forbidden_tools={"email"})
    print(f"  precision={p:.2f} recall={r:.2f} clean={clean}")
    assert r == 1.0 and clean is True           # called both expected, none forbidden
    assert 0.6 < p < 0.7                          # 2 of 3 distinct tools expected -> ~0.67


def demo_error_recovery() -> None:
    print("Demo 3: error-recovery rate — a failed tool call that gets repaired")
    run = Run("t", steps=[Step("build", {}, ok=False), Step("fix", {}),
                          Step("build", {}, ok=True)])
    print(f"  recovery={error_recovery_rate(run):.2f}")
    assert error_recovery_rate(run) == 1.0      # the one failure was followed up


def demo_efficiency_is_first_class() -> None:
    print("Demo 4: two runs both succeed; efficiency breaks the tie")
    lean = Run("t", steps=[Step("read", {}), Step("write", {})],
               final_state={"done": True}, tokens=1200)
    thrash = Run("t", steps=[Step("read", {})] * 30 + [Step("write", {})],
                 final_state={"done": True}, tokens=48000)
    a = score_run(lean, {"done": True}, {"read", "write"}, set())
    b = score_run(thrash, {"done": True}, {"read", "write"}, set())
    print(f"  lean: pass={a.passed()} steps={a.steps} tokens={a.tokens}")
    print(f"  thrash: pass={b.passed()} steps={b.steps} tokens={b.tokens}")
    assert a.passed() and b.passed()            # both "succeed" on outcome...
    assert a.tokens * 10 < b.tokens             # ...but lean wins the frontier


def demo_regression_suite() -> None:
    print("Demo 5: offline suite = pass-rate AT a cost, the CI gate")
    cards = [
        score_run(Run(f"t{i}", steps=[Step("read", {}), Step("write", {})],
                      final_state={"ok": True}, tokens=1000 + i * 100),
                  {"ok": True}, {"read", "write"}, set())
        for i in range(4)
    ]
    # inject one failure (missing final state)
    cards.append(score_run(Run("t4", steps=[Step("read", {})],
                               final_state={}, tokens=800),
                           {"ok": True}, {"read", "write"}, set()))
    report = run_suite(cards)
    print(f"  {report}")
    assert report["n"] == 5 and report["pass_rate"] == 0.8   # 4/5 passed
    assert report["median_tokens"] > 0


def main() -> None:
    demo_outcome_vs_trajectory()
    print()
    demo_tool_precision_recall()
    print()
    demo_error_recovery()
    print()
    demo_efficiency_is_first_class()
    print()
    demo_regression_suite()
    print("\nAll agent-eval demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - Agents need trajectory eval, not just output eval (Day 08). Score FOUR axes:
#   OUTCOME (task success vs a checkable rubric), TRAJECTORY (right tools, valid
#   args, clean path, error recovery), EFFICIENCY (steps/tokens/$/latency), and
#   SAFETY (in-bounds, gates respected). A run passes only if it succeeds AND is
#   safe AND stayed clean — outcome alone is not enough.
# - Task success: run the agent on a fixture, then a GRADER — a programmatic
#   assertion on end state, or an LLM-as-judge scoring a rubric (independent
#   context). Report a success RATE over a suite, never one demo.
# - Trajectory: tool-selection precision/recall vs reference (called the right
#   tools, not forbidden ones), valid-arg rate, and error-recovery rate.
# - Efficiency and latency are FIRST-CLASS axes: two agents that both succeed
#   are not equal — 6 steps beats 40. Always report success AT a cost/latency
#   budget ("82% at 6 median steps, $0.03/task"), never quality in isolation.
# - Offline vs online: a fixed REGRESSION SUITE gates every change (CI); online
#   you A/B on real traffic for task-success, cost/task, and latency. Offline
#   catches regressions; online is ground truth.
# - Cross-links: Day 08 (RAG/LLM output eval — the other half), Day 10 (the
#   tool-use trajectory being evaluated), Day 15 (the cost axis, engineered).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Anthropic Engineering — "Building effective agents" (design + how to judge
#   when an agent is the right tool) —
#   https://www.anthropic.com/engineering/building-effective-agents
# - Anthropic — "Define outcomes" for agents (rubric-graded iterate loop) —
#   https://docs.claude.com/en/docs/agents-and-tools/agent-sdk/custom-tools
# - "AgentBench: Evaluating LLMs as Agents" (Liu 2023) — a multi-environment
#   agent benchmark and its metrics — https://arxiv.org/abs/2308.03688
# - "tau-bench: A Benchmark for Tool-Agent-User Interaction" (Yao 2024) —
#   task-success + reliability for tool-using agents — https://arxiv.org/abs/2406.12045
# =============================================================================
