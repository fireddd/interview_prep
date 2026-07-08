"""
=============================================================================
Day 13 — The Agentic Harness: CLI Agents, Context Engineering, Multi-Agent
=============================================================================

Probed at: Anthropic, Cursor, Cognition, and any "design an autonomous coding
agent" round. Days 10–12 gave you the loop, the tools (MCP), and the knowledge
(skills). This day is the HARNESS around them — the engineering that makes a
long-running agent (a CLI agent like Claude Code, an IDE agent) actually work.

Three things the harness owns, and each is an interview topic:

  1) THE TOOL SURFACE — what actions the agent can take, and their shape.
  2) CONTEXT ENGINEERING — keeping a long run inside the context window.
  3) ORCHESTRATION — one agent vs a coordinator delegating to sub-agents.

-----------------------------------------------------------------------------
1) TOOL-SURFACE DESIGN — bash for breadth, dedicated tools for control
-----------------------------------------------------------------------------
A CLI coding agent's toolset is typically: bash, read, write, edit, glob, grep
(+ web). Two design forces pull against each other:

  - BASH gives the model maximum leverage (it can do almost anything) — but the
    harness only sees an opaque command STRING. It can't tell a safe `grep` from
    a dangerous `rm -rf`, so it must gate or serialize conservatively.
  - A DEDICATED TOOL (e.g. `edit`, `send_email`) gives the harness a typed,
    action-specific hook it can GATE (require confirmation for hard-to-reverse
    actions), CHECK (reject an edit if the file changed since last read),
    RENDER (show a diff), or PARALLELIZE (mark read-only tools parallel-safe).

Rule of thumb: start with bash for breadth; PROMOTE an action to a dedicated
tool when you need to gate, verify, render, or parallelize it. Reversibility is
the key axis — hard-to-reverse actions deserve their own gated tool.

-----------------------------------------------------------------------------
2) CONTEXT ENGINEERING — a long run overflows the window; manage it
-----------------------------------------------------------------------------
A multi-hour agent accumulates huge tool output. Levers, and what each does:

  - PROMPT CACHING: cache the stable prefix (frozen system prompt + tools) so
    each turn only pays for new tokens. Caching is a PREFIX match — any change
    to the prefix (a timestamp in the system prompt, reordered tools) invalidates
    everything after it. So freeze the prefix; put volatile content last.
  - CONTEXT EDITING: CLEAR stale tool results/thinking from the transcript
    (prune — the content is removed).
  - COMPACTION: SUMMARIZE earlier history into a compact note when near the
    limit (replace, don't drop).
  - MEMORY: persist learnings to a file so they survive ACROSS sessions.

Editing/compaction operate within a session; memory is cross-session. Long
agents use all three.

-----------------------------------------------------------------------------
3) ORCHESTRATION — single agent vs coordinator + sub-agents
-----------------------------------------------------------------------------
For work that fans out (read 20 files, review N modules), a COORDINATOR spawns
SUB-AGENTS, each with its OWN isolated context, and merges their results. Wins:
the coordinator's context isn't polluted by every sub-task's raw output, and
independent sub-tasks run in parallel. Cost: coordination overhead and no shared
memory between sub-agents (the coordinator must pass what each one needs).

This is a clearly-labeled IN-PROCESS SIMULATION: no real model or shell — the
tool surface, a token-budgeted compactor, and a coordinator/sub-agent fan-out
are plain Python so the HARNESS mechanics are what run and are testable.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


# --- 1) Tool surface: breadth (bash) vs control (dedicated, gated) -----------

@dataclass
class HarnessTool:
    name: str
    run: Callable[[dict], str]
    parallel_safe: bool = False       # read-only tools can run concurrently
    needs_confirm: bool = False       # hard-to-reverse -> gate behind approval


class ToolSurface:
    """Models why you PROMOTE an action from bash to a dedicated tool: the
    harness can only reason about typed, named tools — not an opaque bash string."""

    def __init__(self):
        self._tools: dict[str, HarnessTool] = {}

    def register(self, tool: HarnessTool) -> None:
        self._tools[tool.name] = tool

    def invoke(self, name: str, args: dict, approved: bool = False) -> str:
        tool = self._tools[name]
        if tool.needs_confirm and not approved:
            return "BLOCKED: needs confirmation"      # the gate a bash string can't get
        return tool.run(args)

    def parallelizable(self, names: list[str]) -> bool:
        """The harness may run these together only if ALL are parallel-safe."""
        return all(self._tools[n].parallel_safe for n in names)


# --- 2) Context engineering: a token-budgeted compactor ---------------------

@dataclass
class Transcript:
    turns: list[tuple[str, str]] = field(default_factory=list)   # (kind, text)

    def append(self, kind: str, text: str) -> None:
        self.turns.append((kind, text))

    def tokens(self) -> int:
        return sum(len(t) for _, t in self.turns)   # chars as a token proxy


def compact(transcript: Transcript, budget: int) -> Transcript:
    """When over budget, SUMMARIZE old tool-result turns into one note; keep the
    most recent turns verbatim. (Compaction summarizes; context-editing would
    instead DROP old tool results outright.)"""
    if transcript.tokens() <= budget:
        return transcript
    # Keep the system turn and the last 2 turns; summarize the middle.
    head = transcript.turns[:1]
    tail = transcript.turns[-2:]
    middle = transcript.turns[1:-2]
    summary = f"[summary of {len(middle)} earlier steps]"
    out = Transcript(list(head) + [("summary", summary)] + list(tail))
    return out


# --- 3) Orchestration: coordinator delegates to isolated sub-agents ----------

@dataclass
class SubAgentResult:
    task: str
    finding: str
    context_tokens: int              # this sub-agent's OWN context (isolated)


def sub_agent(task: str, payload: str) -> SubAgentResult:
    """A sub-agent works in its OWN context and returns only a small result —
    the coordinator never sees `payload`'s raw bulk."""
    finding = f"{task}: {len(payload)} bytes scanned"
    return SubAgentResult(task, finding, context_tokens=len(payload) + len(task))


def coordinator(tasks: dict[str, str]) -> tuple[list[SubAgentResult], int]:
    """Fan out independent tasks to sub-agents; merge their SMALL results.

    Returns the results and the coordinator's OWN context size — which stays
    tiny because it holds only findings, not each sub-agent's raw input.
    """
    results = [sub_agent(t, payload) for t, payload in tasks.items()]
    coordinator_ctx = sum(len(r.finding) for r in results)
    return results, coordinator_ctx


# --- Demos ------------------------------------------------------------------

def demo_gating_hard_to_reverse() -> None:
    print("Demo 1: a dedicated tool can GATE a hard-to-reverse action; bash can't")
    surf = ToolSurface()
    surf.register(HarnessTool("grep", lambda a: "3 matches", parallel_safe=True))
    surf.register(HarnessTool("send_email", lambda a: "sent", needs_confirm=True))
    assert surf.invoke("grep", {"q": "TODO"}) == "3 matches"        # read-only, ungated
    assert surf.invoke("send_email", {}) == "BLOCKED: needs confirmation"
    assert surf.invoke("send_email", {}, approved=True) == "sent"    # after approval
    print("  grep runs freely; send_email blocks until approved")


def demo_parallel_safe_scheduling() -> None:
    print("Demo 2: the harness parallelizes only when ALL tools are read-only")
    surf = ToolSurface()
    surf.register(HarnessTool("read", lambda a: "", parallel_safe=True))
    surf.register(HarnessTool("glob", lambda a: "", parallel_safe=True))
    surf.register(HarnessTool("write", lambda a: "", parallel_safe=False))
    assert surf.parallelizable(["read", "glob"]) is True
    assert surf.parallelizable(["read", "write"]) is False          # a writer forces serial
    print("  [read, glob] -> parallel; [read, write] -> serialize")


def demo_compaction_keeps_under_budget() -> None:
    print("Demo 3: compaction summarizes old steps to stay under the token budget")
    t = Transcript()
    t.append("system", "you are a coding agent")
    for i in range(6):
        t.append("tool_result", "X" * 100)          # bulky tool outputs
    t.append("assistant", "almost done")
    before = t.tokens()
    c = compact(t, budget=250)
    print(f"  tokens {before} -> {c.tokens()} (summary + recent turns kept)")
    assert c.tokens() < before and c.tokens() <= 300
    assert c.turns[0][0] == "system" and c.turns[1][0] == "summary"


def demo_multiagent_context_isolation() -> None:
    print("Demo 4: sub-agents isolate bulk; the coordinator holds only findings")
    tasks = {"review-auth": "A" * 500, "review-billing": "B" * 500,
             "review-api": "C" * 500}
    results, coord_ctx = coordinator(tasks)
    per_agent = [r.context_tokens for r in results]
    print(f"  sub-agent contexts: {per_agent}   coordinator context: {coord_ctx}")
    # The coordinator's context is far smaller than any single sub-agent's raw input.
    assert coord_ctx < min(per_agent)
    assert {r.task for r in results} == set(tasks)


def main() -> None:
    demo_gating_hard_to_reverse()
    print()
    demo_parallel_safe_scheduling()
    print()
    demo_compaction_keeps_under_budget()
    print()
    demo_multiagent_context_isolation()
    print("\nAll agentic-harness demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A CLI/agentic harness owns three things around the Day-10 loop: the TOOL
#   SURFACE, CONTEXT ENGINEERING, and ORCHESTRATION.
# - Tool surface: bash gives breadth but only an opaque string; PROMOTE an action
#   to a dedicated, typed tool when you must GATE it (hard-to-reverse actions),
#   VERIFY it (staleness checks), RENDER it (diffs), or PARALLELIZE it (mark
#   read-only tools parallel-safe). Reversibility is the axis.
# - Context engineering keeps a long run inside the window: PROMPT CACHING (cache
#   the frozen prefix — any prefix change invalidates the cache), CONTEXT EDITING
#   (clear/prune stale tool results), COMPACTION (summarize old history), and
#   MEMORY (persist across sessions). Editing/compaction are in-session; memory
#   is cross-session.
# - Orchestration: a COORDINATOR delegates fan-out work to SUB-AGENTS with
#   ISOLATED context and merges their small results — keeping the coordinator's
#   context clean and running independent sub-tasks in parallel (Demo 4). Cost:
#   coordination overhead and no shared memory between sub-agents.
# - The full stack: agent loop (Day 10) + tools via MCP (Day 11) + on-demand
#   skills (Day 12) + this harness (surface, context, orchestration) = a
#   production agent. Interviewers probe every layer.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Anthropic Engineering — "Effective context engineering for AI agents" —
#   caching, context editing, compaction, memory for long runs —
#   https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
# - Anthropic Engineering — "How we built our multi-agent research system" —
#   coordinator/sub-agent orchestration and its tradeoffs —
#   https://www.anthropic.com/engineering/multi-agent-research-system
# - Anthropic — "Claude Code overview" — a production CLI agent's tool surface
#   and harness — https://docs.claude.com/en/docs/claude-code/overview
# =============================================================================
