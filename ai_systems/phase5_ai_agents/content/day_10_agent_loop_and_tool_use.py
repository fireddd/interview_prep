"""
=============================================================================
Day 10 — The Agent Loop & Tool Use (Function Calling)
=============================================================================

Probed at: Anthropic, Glean, Cursor, and every "we're building an AI agent"
loop. If you can't explain the agent loop precisely, you can't design agents.

An "agent" is not a special model. It is an ORDINARY LLM call placed inside a
loop, given TOOLS, and allowed to decide its own next action until the task is
done. Everything else (MCP, skills, sub-agents, CLI harnesses) is scaffolding
around this one mechanism. Get the loop exactly right and the rest follows.

-----------------------------------------------------------------------------
TOOL USE (a.k.a. FUNCTION CALLING) — the primitive
-----------------------------------------------------------------------------
You give the model a list of TOOLS. Each tool is a NAME + DESCRIPTION + an
input JSON Schema:

    { "name": "get_weather",
      "description": "Get current weather for a city. Call this when the user
                      asks about current conditions or temperature.",
      "input_schema": {"type": "object",
                       "properties": {"city": {"type": "string"}},
                       "required": ["city"]} }

The model does NOT run the tool. It EMITS a request to run it — a `tool_use`
block with the tool name and a validated `input`. YOUR harness executes the
function and feeds the result back as a `tool_result`. The description is load-
bearing: it's how the model decides WHEN to call the tool, so say when to call
it, not just what it does.

-----------------------------------------------------------------------------
THE AGENT LOOP — the whole thing
-----------------------------------------------------------------------------
    user message ─┐
                  v
        ┌───────────────────┐   stop_reason == "tool_use"
        │   call the model   │──────────────┐
        │  (messages, tools) │              v
        └─────────┬─────────┘      execute each tool_use,
                  │ stop_reason      append ONE user message
                  │ == "end_turn"    of tool_result blocks
                  v                        │
             final answer  <───────────────┘  (loop back to the model)

Rules that trip people up:
  - APPEND the model's whole response (incl. tool_use blocks) to history BEFORE
    you run tools — the tool_result must reference the tool_use by id.
  - Every tool_use gets exactly ONE tool_result, matched by id. Miss one and
    the next call 400s.
  - PARALLEL tool use: one model turn may contain SEVERAL tool_use blocks. Run
    them concurrently and return ALL results in a SINGLE user message — do not
    split them across turns (that trains the model to stop parallelizing).
  - A failing tool returns a tool_result with is_error=true (NOT a dropped
    result) so the model can see the error and recover.
  - Terminate on stop_reason == "end_turn". Always cap iterations so a
    misbehaving model can't loop forever.

This file is a clearly-labeled IN-PROCESS SIMULATION: `FakeModel` is a scripted
policy standing in for the LLM (no network, deterministic), so the LOOP — the
part you actually design — is what runs and is testable.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


# --- Tool definitions: name + description + schema, and the impl -------------

@dataclass(frozen=True)
class Tool:
    name: str
    description: str          # tells the model WHEN to call it (load-bearing)
    input_schema: dict
    run: Callable[[dict], str]


def _get_weather(inp: dict) -> str:
    data = {"paris": "18C, cloudy", "cairo": "33C, sunny"}
    city = inp["city"].lower()
    if city not in data:
        raise KeyError(f"no weather for {inp['city']!r}")
    return data[city]


def _add(inp: dict) -> str:
    return str(inp["a"] + inp["b"])


WEATHER = Tool(
    "get_weather",
    "Get current weather for a city. Call when asked about current conditions.",
    {"type": "object", "properties": {"city": {"type": "string"}},
     "required": ["city"]},
    _get_weather,
)
ADD = Tool(
    "add", "Add two integers a and b.",
    {"type": "object", "properties": {"a": {"type": "integer"},
                                      "b": {"type": "integer"}},
     "required": ["a", "b"]},
    _add,
)


# --- Message/content blocks (mirrors the Messages API shape) -----------------

@dataclass
class ToolUse:
    id: str
    name: str
    input: dict


@dataclass
class ToolResult:
    tool_use_id: str
    content: str
    is_error: bool = False


@dataclass
class Turn:
    role: str                       # "user" | "assistant"
    text: str = ""
    tool_uses: list[ToolUse] = field(default_factory=list)
    tool_results: list[ToolResult] = field(default_factory=list)
    stop_reason: str = "end_turn"   # "end_turn" | "tool_use"


# --- A scripted stand-in for the LLM ----------------------------------------

class FakeModel:
    """Deterministic policy that emits tool_use requests, standing in for an LLM.

    A real model decides this from the prompt + tool schemas; here we hard-code
    a plan per user query so the LOOP (the thing under test) is exercised. The
    model only ever REQUESTS tools — it never executes them.
    """

    def __init__(self):
        self._uid = 0

    def _new_id(self) -> str:
        self._uid += 1
        return f"toolu_{self._uid}"

    def respond(self, history: list[Turn]) -> Turn:
        last = history[-1]
        # If the previous turn delivered tool results, summarize into a final answer.
        if last.tool_results:
            joined = "; ".join(r.content for r in last.tool_results)
            return Turn("assistant", text=f"Done: {joined}", stop_reason="end_turn")
        user = history[0].text
        if "weather" in user and " and " in user:
            # PARALLEL tool use: two cities in one turn -> two tool_use blocks.
            return Turn("assistant", stop_reason="tool_use", tool_uses=[
                ToolUse(self._new_id(), "get_weather", {"city": "Paris"}),
                ToolUse(self._new_id(), "get_weather", {"city": "Cairo"}),
            ])
        if "weather" in user:
            city = "Atlantis" if "atlantis" in user.lower() else "Paris"
            return Turn("assistant", stop_reason="tool_use",
                        tool_uses=[ToolUse(self._new_id(), "get_weather", {"city": city})])
        if "add" in user:
            return Turn("assistant", stop_reason="tool_use",
                        tool_uses=[ToolUse(self._new_id(), "add", {"a": 2, "b": 3})])
        return Turn("assistant", text="I have no tool for that.", stop_reason="end_turn")


# --- The agent loop: this is the part you design ----------------------------

def run_agent(model: FakeModel, tools: dict[str, Tool], user_text: str,
              max_iters: int = 6) -> tuple[str, list[Turn]]:
    """Drive the model↔tool loop until end_turn (or the iteration cap)."""
    history: list[Turn] = [Turn("user", text=user_text)]
    for _ in range(max_iters):
        assistant = model.respond(history)
        history.append(assistant)                 # append BEFORE running tools
        if assistant.stop_reason != "tool_use":
            return assistant.text, history

        # Execute EVERY tool_use; collect ONE result per id (parallel-safe).
        results: list[ToolResult] = []
        for tu in assistant.tool_uses:
            tool = tools.get(tu.name)
            if tool is None:
                results.append(ToolResult(tu.id, f"unknown tool {tu.name}", is_error=True))
                continue
            try:
                out = tool.run(tu.input)            # your harness runs it
                results.append(ToolResult(tu.id, out))
            except Exception as e:                  # failure -> is_error, not a drop
                results.append(ToolResult(tu.id, f"error: {e}", is_error=True))
        # ALL tool_results go back in a SINGLE user turn.
        history.append(Turn("user", tool_results=results))
    return "STOPPED: hit max iterations", history


# --- Demos ------------------------------------------------------------------

def demo_single_tool() -> None:
    print("Demo 1: one tool call, then a final answer")
    tools = {t.name: t for t in (WEATHER, ADD)}
    answer, hist = run_agent(FakeModel(), tools, "what's the weather in paris?")
    print(f"  turns: {len(hist)}  answer: {answer!r}")
    assert "18C" in answer
    # user -> assistant(tool_use) -> user(tool_result) -> assistant(end_turn)
    assert [t.role for t in hist] == ["user", "assistant", "user", "assistant"]
    assert hist[1].stop_reason == "tool_use" and hist[3].stop_reason == "end_turn"


def demo_parallel_tools() -> None:
    print("Demo 2: parallel tool use — two calls in one turn, one result turn")
    tools = {t.name: t for t in (WEATHER,)}
    answer, hist = run_agent(FakeModel(), tools, "weather in paris and cairo?")
    assert len(hist[1].tool_uses) == 2                 # two tool_use in ONE turn
    assert len(hist[2].tool_results) == 2              # both results in ONE turn
    print(f"  two tool_use blocks -> two tool_results in one user turn -> {answer!r}")
    assert "18C" in answer and "33C" in answer


def demo_tool_error_recovers() -> None:
    print("Demo 3: a failing tool returns is_error=true (never a dropped result)")
    tools = {t.name: t for t in (WEATHER,)}
    _, hist = run_agent(FakeModel(), tools, "weather in atlantis?")
    res = hist[2].tool_results[0]
    print(f"  tool_result.is_error={res.is_error}  content={res.content!r}")
    assert res.is_error is True                        # every tool_use still gets a result
    # id matches the tool_use it answers — the loop invariant that keeps the API happy.
    assert res.tool_use_id == hist[1].tool_uses[0].id


def demo_iteration_cap() -> None:
    print("Demo 4: always cap iterations so a bad policy can't loop forever")

    class LoopingModel(FakeModel):
        def respond(self, history):                    # never says end_turn
            return Turn("assistant", stop_reason="tool_use",
                        tool_uses=[ToolUse(self._new_id(), "add", {"a": 1, "b": 1})])

    answer, _ = run_agent(LoopingModel(), {"add": ADD}, "add", max_iters=3)
    print(f"  {answer!r}")
    assert answer.startswith("STOPPED")


def main() -> None:
    demo_single_tool()
    print()
    demo_parallel_tools()
    print()
    demo_tool_error_recovers()
    print()
    demo_iteration_cap()
    print("\nAll agent-loop demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - An agent is an ordinary LLM call in a LOOP with TOOLS. The model REQUESTS a
#   tool (a tool_use block); YOUR harness runs it and returns a tool_result.
#   The model never executes anything itself.
# - A tool = name + DESCRIPTION + input JSON Schema. The description decides WHEN
#   the model calls it — write "call this when…", not just what it does.
# - The loop: call model -> if stop_reason == "tool_use", append the assistant
#   turn, run every tool_use, append ONE user turn of tool_results, repeat;
#   stop on "end_turn". Always cap iterations.
# - Invariants that cause 400s if broken: append the assistant turn BEFORE
#   running tools; every tool_use needs exactly ONE tool_result matched by id.
# - Parallel tool use: one turn can carry several tool_use blocks — run them
#   concurrently and return ALL results in a SINGLE user turn (splitting them
#   trains the model to stop parallelizing).
# - A failing tool returns tool_result(is_error=true) so the model can see and
#   recover — never silently drop the result.
# - This same loop underlies MCP (Day 11 — where the tools come from), Skills
#   (Day 12 — instructions loaded on demand), and CLI/agentic harnesses
#   (Day 13 — the tool surface + context management around the loop).
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Anthropic — "Tool use (function calling) overview" — the tool_use/tool_result
#   loop, schemas, parallel tool use, tool_choice —
#   https://docs.claude.com/en/docs/agents-and-tools/tool-use/overview
# - Anthropic Engineering — "Building effective agents" — when a loop beats a
#   workflow, and the core agent patterns —
#   https://www.anthropic.com/engineering/building-effective-agents
# - Anthropic — "Implement tool use" — the request/response shapes and the
#   agentic loop end to end —
#   https://docs.claude.com/en/docs/agents-and-tools/tool-use/implement-tool-use
# =============================================================================
