# Recall — Phase 5: AI Agents

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track ai_systems/phase5_ai_agents`.

## Day 10 — The Agent Loop & Tool Use
- Q: What actually IS an "agent" mechanically?
  A: An ordinary LLM call placed in a LOOP, given TOOLS, allowed to choose its
     next action until done. MCP, skills, and sub-agents are scaffolding around
     this one loop.
- Q: In tool use, who runs the tool?
  A: Not the model — it only EMITS a request (a tool_use block with a validated
     input). YOUR harness executes the function and feeds back a tool_result.
     The description tells the model WHEN to call it, so it's load-bearing.
- Q: State the agent loop and its terminating condition.
  A: Call the model; if stop_reason == "tool_use", append the assistant turn,
     run every tool_use, append ONE user turn of tool_results, repeat; stop on
     stop_reason == "end_turn". Always cap iterations.
- Q: Two loop invariants that cause 400s if broken?
  A: (1) Append the assistant turn BEFORE running tools; (2) every tool_use gets
     exactly ONE tool_result matched by id.
- Q: How do you handle parallel tool calls, and a failing tool?
  A: One turn can carry several tool_use blocks — run them concurrently and
     return ALL results in a SINGLE user turn (splitting trains the model to
     stop parallelizing). A failure returns tool_result(is_error=true), never a
     dropped result, so the model can recover.

## Day 11 — MCP (Model Context Protocol)
- Q: What problem does MCP solve, in one line?
  A: It DECOUPLES tool providers from agents — the N-agents × M-tools integration
     matrix collapses to N + M. "USB-C for AI tools": write a server once, any
     MCP host can use it with no agent-side code.
- Q: What does an MCP server expose?
  A: TOOLS (callable functions, discovered at runtime via list_tools), RESOURCES
     (readable context by URI, host-controlled), and PROMPTS (templates).
- Q: Tool vs resource?
  A: A tool is the MODEL deciding to call a function; a resource is the HOST
     pulling in readable context (a file/row/doc) by URI.
- Q: Transport and auth for MCP servers?
  A: stdio for local servers (spawned process), Streamable HTTP for remote;
     remote servers authenticate via OAuth so the agent holds no secrets.
- Q: Why namespace discovered tools by server?
  A: So two servers can each expose a `search` tool without colliding — the agent
     sees `github.search` vs `wiki.search`.

## Day 12 — Skills & Progressive Disclosure
- Q: What is a skill, physically?
  A: A folder with a SKILL.md (frontmatter: name + description, then a body of
     procedure) plus optional bundled files/scripts. Reusable, file-based EXPERTISE.
- Q: Explain progressive disclosure's three levels.
  A: L1 = every skill's name+description, always in context (the "menu"); L2 =
     the full body of a MATCHED skill, on demand; L3 = bundled files/scripts,
     opened only when a step needs them.
- Q: Why does progressive disclosure matter?
  A: The always-loaded surface stays tiny and ~constant no matter how many skills
     exist — ship 50 skills and only the relevant procedure enters context. Same
     lazy-loading principle as MCP tool discovery and tool-search.
- Q: Skill vs prompt vs tool vs MCP?
  A: Tool = a callable capability; MCP = the protocol delivering tools; prompt =
     instructions for one conversation; skill = on-demand, file-based, composable
     expertise reused across many tasks.

## Day 13 — The Agentic Harness (CLI, context, multi-agent)
- Q: Three things a CLI/agentic harness owns around the loop?
  A: The TOOL SURFACE, CONTEXT ENGINEERING, and ORCHESTRATION.
- Q: When do you promote an action from bash to a dedicated tool?
  A: When you must GATE it (hard-to-reverse actions), VERIFY it (staleness
     checks), RENDER it (diffs), or PARALLELIZE it (mark read-only tools
     parallel-safe). Bash gives breadth but only an opaque string the harness
     can't reason about. Reversibility is the axis.
- Q: Four context-engineering levers for a long run?
  A: PROMPT CACHING (cache the frozen prefix — any prefix change invalidates it),
     CONTEXT EDITING (clear/prune stale tool results), COMPACTION (summarize old
     history), MEMORY (persist across sessions). Editing/compaction are
     in-session; memory is cross-session.
- Q: Why use a coordinator + sub-agents, and the cost?
  A: Sub-agents run fan-out work in ISOLATED context and return small results, so
     the coordinator's context isn't polluted by raw sub-task output and
     independent tasks run in parallel. Cost: coordination overhead and no shared
     memory between sub-agents.

## Day 14 — Evaluating AI Agents
- Q: Why can't you evaluate an agent the way you evaluate a RAG answer (Day 08)?
  A: An agent takes a multi-step TRAJECTORY of tool calls toward a goal, not just
     one text output. You must measure the path and the outcome, not eyeball the
     final answer.
- Q: The four axes of agent eval?
  A: OUTCOME (task success vs a checkable rubric), TRAJECTORY (right tools, valid
     args, clean path, error recovery), EFFICIENCY (steps/tokens/$/latency), and
     SAFETY (in-bounds, gates respected). A run passes only if it succeeds AND is
     safe AND stayed clean.
- Q: How do you get a task-success number?
  A: Run the agent on a fixture, then a GRADER — a programmatic assertion on end
     state, or an LLM-as-judge scoring a rubric in independent context. Report a
     success RATE over a suite, never one demo.
- Q: Why are efficiency and latency first-class eval axes for agents?
  A: Two agents can both succeed but one does it in 6 steps not 40. Always report
     success AT a cost/latency budget; driving success up by thrashing 100 steps
     is not a win.
- Q: Offline vs online agent eval?
  A: A fixed REGRESSION SUITE gates every change (the CI gate, catches
     regressions); online you A/B on real traffic for task-success, cost/task,
     and latency. Offline catches regressions; online is ground truth.

## Day 15 — Token Efficiency & Cost Engineering
- Q: What's the unit metric, and why are naive agents expensive?
  A: COST PER TASK = tokens billed × price. An agent re-sends its growing history
     every turn, so a naive loop is quadratic in cost — efficiency is existential.
- Q: How does prompt caching work and what's the invariant?
  A: It's a PREFIX match: cache a prefix, read it cheap (~0.1x) next time; first
     write ~1.25x. The invariant — any byte change ANYWHERE in the prefix
     invalidates everything after it. So freeze the prefix (system + tools), put
     volatile content last. Break-even ~2 requests.
- Q: The #1 caching cost bug?
  A: A SILENT INVALIDATOR in the prefix — a timestamp/UUID in the system prompt,
     unsorted JSON, a per-request tool reorder. It forces a fresh write every
     turn, which is WORSE than no caching. Verify cache_read > 0.
- Q: Levers beyond caching?
  A: CONTEXT MANAGEMENT (compaction/context-editing shrink the resent tail),
     MODEL & EFFORT SELECTION (cheap model / low effort for simple steps,
     flagship only where it changes the answer; sub-agents on a cheaper model),
     TOKEN BUDGETS (model self-moderates a loop), BATCHING (~50% off for
     non-latency-sensitive work), and concise/structured OUTPUT (output tokens
     cost more than input).
