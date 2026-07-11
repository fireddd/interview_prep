"""
Exercise — Day 10: The Agent Loop & Tool Use

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
Implement the AGENT LOOP by hand against a FAKE (scripted) model. The model is
a plain function returning canned responses: either a "tool_use" turn (one or
more tool_use blocks, each with an id + name + input) or an "end_turn" turn
(final text). No network, no real LLM.

Your loop must obey the two invariants that cause 400s if broken, run every
tool, feed back EXACTLY ONE tool_result per tool_use id in a SINGLE user turn,
cap iterations, and surface a failing tool as an error result (never a dropped
one) so the model can recover.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What actually IS an "agent" mechanically?
Q2. In tool use, who runs the tool — the model or your harness — and what does
    the model actually emit?
Q3. State the agent loop and its terminating condition.
Q4. Two loop invariants that cause 400s if broken?
Q5. One turn carries several tool_use blocks. How do you return the results,
    and what happens if a tool raises?

--- ANSWERS ---
A1. An ordinary LLM call placed in a LOOP, given TOOLS, allowed to choose its
    next action until done. MCP, skills, sub-agents are scaffolding around it.
A2. YOUR harness runs the tool. The model only EMITS a request — a tool_use
    block with the tool name and a validated input. The description tells the
    model WHEN to call it, so it's load-bearing.
A3. Call the model; if stop_reason == "tool_use", append the assistant turn,
    run every tool_use, append ONE user turn of tool_results, repeat; stop on
    stop_reason == "end_turn". Always cap iterations.
A4. (1) Append the assistant turn BEFORE running tools; (2) every tool_use gets
    exactly ONE tool_result matched by id.
A5. Run them (concurrently in production) and return ALL results in a SINGLE
    user turn — splitting trains the model to stop parallelizing. A failure
    returns tool_result(is_error=True), never a dropped result, so the model
    can recover.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement run_agent(fake_model, tools, max_iters):
  - `fake_model(messages)` returns a dict:
      {"stop_reason": "tool_use", "content":
          [{"id": "t1", "name": "search", "input": {...}}, ...]}
      or {"stop_reason": "end_turn", "text": "..."}
  - `tools` maps name -> callable(input_dict) -> str (may raise).
  - Loop: call the model with the running `messages` list.
      * On "end_turn": append the assistant text turn and RETURN the messages.
      * On "tool_use": FIRST append the assistant turn (role "assistant",
        the content blocks), THEN run each tool. For each tool_use build a
        tool_result {"tool_use_id": id, "content": <str>, "is_error": bool}.
        A raising / unknown tool yields is_error=True (never skip it).
        Append ONE user turn: {"role": "user", "content": [all results]}.
  - Cap at max_iters model calls; raise RuntimeError if exceeded.
Return the final `messages` list.
"""

from __future__ import annotations

from typing import Callable, Dict, List


def run_agent(fake_model: Callable[[List[dict]], dict],
              tools: Dict[str, Callable[[dict], str]],
              max_iters: int) -> List[dict]:
    # TODO(you): implement the loop. Append the assistant turn BEFORE running
    # tools; return exactly one tool_result per tool_use id; cap iterations.
    # Remove the line below and implement.
    raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

def _ref_run_agent(fake_model, tools, max_iters):
    messages: List[dict] = []
    for _ in range(max_iters):
        resp = fake_model(messages)
        if resp["stop_reason"] == "end_turn":
            messages.append({"role": "assistant", "content": resp["text"]})
            return messages
        # tool_use: append the assistant turn FIRST (invariant 1)
        blocks = resp["content"]
        messages.append({"role": "assistant", "content": blocks})
        results = []
        for b in blocks:  # exactly one result per tool_use id (invariant 2)
            fn = tools.get(b["name"])
            if fn is None:
                results.append({"tool_use_id": b["id"],
                                "content": f"unknown tool: {b['name']}",
                                "is_error": True})
                continue
            try:
                out = fn(b["input"])
                results.append({"tool_use_id": b["id"], "content": str(out),
                                "is_error": False})
            except Exception as exc:  # failure -> error result, not dropped
                results.append({"tool_use_id": b["id"],
                                "content": f"error: {exc}", "is_error": True})
        messages.append({"role": "user", "content": results})
    raise RuntimeError("agent exceeded max_iters without ending")


# =============================================================================
# TESTS
# =============================================================================

def _scripted_model(script):
    """Return a fake model that yields script[i] on the i-th call."""
    state = {"i": 0}

    def model(_messages):
        r = script[state["i"]]
        state["i"] += 1
        return r
    return model


def tests() -> None:
    tools = {
        "search": lambda inp: f"hits for {inp['q']}",
        "divide": lambda inp: str(inp["a"] // inp["b"]),  # raises on b==0
    }

    # --- happy path: one tool_use turn, then end_turn ---
    script = [
        {"stop_reason": "tool_use",
         "content": [{"id": "t1", "name": "search", "input": {"q": "mcp"}}]},
        {"stop_reason": "end_turn", "text": "done"},
    ]
    msgs = _ref_run_agent(_scripted_model(script), tools, max_iters=5)
    # assistant turn appended BEFORE the tool_result user turn
    assert msgs[0]["role"] == "assistant"
    assert msgs[1]["role"] == "user"
    assert msgs[1]["content"][0]["tool_use_id"] == "t1"       # id matches
    assert msgs[1]["content"][0]["is_error"] is False
    assert msgs[-1]["content"] == "done"                       # terminated

    # --- parallel tool_use: two blocks -> two results in ONE user turn ---
    script = [
        {"stop_reason": "tool_use", "content": [
            {"id": "a", "name": "search", "input": {"q": "x"}},
            {"id": "b", "name": "search", "input": {"q": "y"}}]},
        {"stop_reason": "end_turn", "text": "ok"},
    ]
    msgs = _ref_run_agent(_scripted_model(script), tools, max_iters=5)
    user_turn = msgs[1]
    ids = [r["tool_use_id"] for r in user_turn["content"]]
    assert ids == ["a", "b"]                    # exactly one result per id
    assert len(user_turn["content"]) == 2       # single user turn, both results

    # --- failing tool returns is_error, NOT a dropped result ---
    script = [
        {"stop_reason": "tool_use", "content": [
            {"id": "d", "name": "divide", "input": {"a": 1, "b": 0}}]},
        {"stop_reason": "end_turn", "text": "recovered"},
    ]
    msgs = _ref_run_agent(_scripted_model(script), tools, max_iters=5)
    res = msgs[1]["content"][0]
    assert res["tool_use_id"] == "d"
    assert res["is_error"] is True              # error surfaced, id preserved

    # --- unknown tool also yields an error result, never crashes the loop ---
    script = [
        {"stop_reason": "tool_use", "content": [
            {"id": "u", "name": "nope", "input": {}}]},
        {"stop_reason": "end_turn", "text": "ok"},
    ]
    msgs = _ref_run_agent(_scripted_model(script), tools, max_iters=5)
    assert msgs[1]["content"][0]["is_error"] is True

    # --- iteration cap: a model that never ends must raise ---
    forever = lambda _m: {"stop_reason": "tool_use", "content": [
        {"id": "t", "name": "search", "input": {"q": "loop"}}]}
    raised = False
    try:
        _ref_run_agent(forever, tools, max_iters=3)
    except RuntimeError:
        raised = True
    assert raised is True


if __name__ == "__main__":
    tests()
    print("All tests passed.")
