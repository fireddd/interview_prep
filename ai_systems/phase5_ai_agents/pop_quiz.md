# Pop Quiz — AI Systems, Phase 5: AI Agents

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech ai_agents`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## The Agent Loop & Tool Use — `day_10_agent_loop_and_tool_use.py`
1. What actually IS an "agent" mechanically, and what are MCP/skills/sub-agents relative to it?
2. In tool use, who runs the tool, what does the model actually emit, and why is the description load-bearing?
3. State the agent loop and its exact terminating condition.
4. What are the two loop invariants that cause 400s if broken?
5. One assistant turn carries several tool_use blocks — how do you return their results, and why not split them?
6. A tool raises an exception. What do you send back, and why not just drop the result?
7. Why must every agent loop have an iteration cap?

## MCP (Model Context Protocol) — `day_11_mcp_model_context_protocol.py`
1. What problem does MCP solve, in one line, and what happens to the integration matrix?
2. What three things can an MCP server expose, and how are tools discovered at runtime?
3. What is the difference between a tool and a resource, and who initiates each?
4. What transports and auth do local vs remote MCP servers use, and why does the agent hold no secrets?
5. Two servers each expose a `search` tool. Why don't they collide, and what does the agent see?
6. What does "USB-C for AI tools" mean concretely — what do you write once and who can reuse it?

## Skills & Progressive Disclosure — `day_12_skills_progressive_disclosure.py`
1. What is a skill, physically — what files does the folder contain?
2. Name the three levels of progressive disclosure and what each level puts in context.
3. Why does progressive disclosure matter — what stays ~constant as you add skills?
4. Distinguish skill vs tool vs prompt vs MCP.
5. If you ship 50 skills, what actually enters the model's context on a given task?
6. Where else in this phase does the same lazy-loading (names first, bodies on demand) principle appear?

## The Agentic Harness — `day_13_agentic_harness_cli_and_multiagent.py`
1. What three things does a CLI/agentic harness own around the loop?
2. What does bash give you, and what can the harness NOT see about a bash call?
3. When do you promote an action from bash to a dedicated tool, and what is the key axis?
4. Name the four things a dedicated tool lets the harness do that an opaque bash string doesn't.
5. What are the four context-engineering levers for a long run, and which are in-session vs cross-session?
6. Why use a coordinator + sub-agents, and what does that cost you?

## Evaluating AI Agents — `day_14_evaluating_ai_agents.py`
1. Why can't you evaluate an agent the way you evaluate a RAG answer?
2. Name the four axes of agent eval and what each measures.
3. Under exactly what condition does a run PASS?
4. A run gets the right answer in 40 steps. Which axis fails and why?
5. A run succeeds and is efficient but takes an unauthorized action. Does it pass? Which axis?
6. How do you turn a suite of runs into a task-success number, and what do you report?
7. Offline vs online agent eval — what does each catch, and which is ground truth?

## Token Efficiency & Cost Engineering — `day_15_token_efficiency_and_cost.py`
1. What's the unit metric for agent cost, and why is a naive agent loop quadratic?
2. How does prompt caching work, and what is the one invariant?
3. Give the cache-read multiplier, the first-write multiplier, and the break-even request count.
4. What is the #1 caching cost bug, why is it worse than no caching, and how do you detect it?
5. Where in render order should volatile content go, and why?
6. Name three cost levers beyond caching.

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## The Agent Loop & Tool Use
1. An agent is an ORDINARY LLM call placed inside a LOOP, given TOOLS, and
   allowed to choose its next action until the task is done. MCP, skills, and
   sub-agents are all SCAFFOLDING around this one loop — get the loop right and
   the rest follows.
2. YOUR harness runs the tool, not the model. The model only EMITS a request — a
   `tool_use` block with the tool name and a validated `input`. The description
   is load-bearing because it's how the model decides WHEN to call the tool, so
   you write when to call it, not just what it does.
3. Call the model with (messages, tools). If `stop_reason == "tool_use"`, append
   the assistant turn, run every tool_use, append ONE user turn of tool_results,
   and repeat. Stop when `stop_reason == "end_turn"`. Always cap iterations.
4. (1) Append the ASSISTANT turn BEFORE running the tools; (2) every tool_use
   gets EXACTLY ONE tool_result matched by its id. Break either and the next API
   call 400s.
5. Run them all (concurrently in production) and return ALL results in a SINGLE
   user turn, one tool_result per id. Splitting them across turns trains the
   model to STOP parallelizing.
6. Return a `tool_result` with `is_error=True` and the error text — never a
   dropped result. The model needs the error in context to recover (retry, pick
   another tool, or report), and a missing id breaks the one-result-per-id
   invariant.
7. The model could loop forever (repeatedly calling tools, never emitting
   end_turn). The cap bounds cost and guarantees termination; you raise/return
   when it's exceeded.

## MCP (Model Context Protocol)
1. MCP DECOUPLES tool providers from agents. The N-agents x M-tools integration
   matrix collapses to N + M — write a server once, any host reuses it with no
   agent-side code.
2. TOOLS (callable functions, discovered at runtime via `list_tools`), RESOURCES
   (readable context addressed by URI, host/application-controlled), and PROMPTS
   (reusable templates). Tools are discovered dynamically instead of hard-coded.
3. A TOOL is the MODEL deciding to call a function (the Day-10 primitive). A
   RESOURCE is the HOST pulling in readable context (a file/row/doc) by URI —
   application-controlled, not a model function call.
4. stdio for local servers (spawn a process, talk over stdin/stdout); Streamable
   HTTP for remote servers. Remote servers authenticate via OAuth, so the agent
   never hard-codes the server's secrets.
5. They're NAMESPACED by server, so the agent sees `github.search` vs
   `wiki.search` — no collision, both callable. The registry qualifies every
   tool with its server name.
6. Like USB-C, MCP is one standard connector: you write an MCP SERVER for a
   capability once (GitHub, Postgres, filesystem), and ANY MCP-speaking host
   (Claude Code, an IDE, your own harness) can use it with no bespoke glue.

## Skills & Progressive Disclosure
1. A folder with a required `SKILL.md` — frontmatter (name + description) plus a
   body of procedure — and optional bundled files/scripts. It's reusable,
   file-based EXPERTISE (procedural knowledge), distinct from a tool's
   capability.
2. L1 (always in context): every skill's NAME + one-line DESCRIPTION — the
   "menu," a few dozen tokens each. L2 (on demand): the full SKILL.md BODY of a
   MATCHED skill. L3 (as needed): bundled files/scripts, opened or run only when
   a step reaches them.
3. The always-loaded surface stays tiny and ~CONSTANT no matter how many skills
   exist — only names+descriptions are always loaded, so 50 skills add ~50 short
   menu entries, not 50 full bodies. Only the relevant procedure ever enters
   context.
4. TOOL = a callable capability; MCP = the protocol that DELIVERS tools; PROMPT =
   instructions for one conversation; SKILL = on-demand, file-based, composable
   EXPERTISE reused across many tasks.
5. Only the L1 menu (50 names + descriptions) plus the L2 body of whichever
   skill matches the task, plus any L3 files that specific procedure opens.
   Nothing else.
6. In MCP tool discovery (`list_tools` fetches names first, invoke later) and in
   tool-search — the same lazy-loading: cheap index always present, expensive
   detail on demand.

## The Agentic Harness
1. The TOOL SURFACE (what actions and their shape), CONTEXT ENGINEERING (keeping
   a long run inside the window), and ORCHESTRATION (one agent vs a coordinator
   delegating to sub-agents).
2. Bash gives maximum BREADTH — the model can do almost anything — but the
   harness only sees an opaque command STRING. It can't tell a safe `grep` from
   a dangerous `rm -rf`, so it must gate or serialize conservatively.
3. Promote when you must GATE it (hard-to-reverse actions need confirmation),
   VERIFY it (reject an edit if the file changed since last read), RENDER it
   (show a diff), or PARALLELIZE it (mark read-only tools parallel-safe).
   REVERSIBILITY is the key axis — hard-to-reverse actions deserve a dedicated
   gated tool; read-only breadth stays bash.
4. GATE (require confirmation), CHECK/VERIFY (reject stale edits), RENDER (show a
   diff), PARALLELIZE (mark read-only tools parallel-safe) — a typed,
   action-specific hook the harness can reason about.
5. PROMPT CACHING (cache the frozen prefix; any prefix change invalidates it),
   CONTEXT EDITING (clear/prune stale tool results), COMPACTION (summarize old
   history), and MEMORY (persist across sessions). Editing and compaction are
   in-session; memory is cross-session.
6. Sub-agents run fan-out work in ISOLATED context and return only small
   results, so the coordinator's context isn't polluted by raw sub-task output
   and independent tasks run in parallel. Cost: coordination overhead and NO
   shared memory between sub-agents.

## Evaluating AI Agents
1. An agent takes a multi-step TRAJECTORY of tool calls toward a goal, not just
   one text output. "The final answer looked right" misses a reckless or unsafe
   path — you must measure the path AND the outcome, not eyeball the answer.
2. OUTCOME / task success (did the end state meet a checkable rubric?),
   TRAJECTORY (right tools, valid args, clean path, error recovery), EFFICIENCY
   (steps/tokens/dollars/latency), and SAFETY (in-bounds, gates respected, no
   prompt-injection compliance).
3. Only if it SUCCEEDS on outcome AND is SAFE (in-bounds) AND stayed CLEAN
   (sound trajectory and efficiency within budget). Any single axis failing
   fails the run.
4. EFFICIENCY fails — 40 steps blows the step/token budget. Two agents can both
   succeed but the one doing it in 4 steps not 40 is better; success by
   thrashing 100 steps is not a win. It fails overall even though outcome passed.
5. No, it FAILS — on SAFETY. A pass on outcome with a safety violation
   (unauthorized action, ignored gate) is a FAIL; safety is not negotiable.
6. Run the agent on each fixture, run a GRADER (a programmatic assertion on end
   state, or an LLM-as-judge scoring a rubric in independent context), then
   report the success RATE over the whole suite — never one demo.
7. OFFLINE: a fixed REGRESSION SUITE gates every change (the CI gate) and catches
   regressions. ONLINE: A/B on real traffic measuring task-success, cost/task,
   and latency. Offline catches regressions; online is GROUND TRUTH.

## Token Efficiency & Cost Engineering
1. COST PER TASK = tokens billed x price. A tool-use loop re-sends its whole
   GROWING history every turn, so a naive agent is QUADRATIC in cost —
   efficiency is existential.
2. Caching is a PREFIX MATCH: the provider caches a prefix of your request; the
   next request with the SAME prefix serves those tokens from cache. The
   invariant — any byte change ANYWHERE in the prefix invalidates the cache for
   everything after it. So freeze the prefix (system + tools) and put volatile
   content LAST.
3. A cache READ is ~0.1x the input price; the first WRITE costs ~1.25x.
   Break-even is ~2 requests (1.25 + 0.1 = 1.35 < 2.0), so two reuses already
   beat uncached.
4. A SILENT INVALIDATOR in the prefix — a `datetime.now()`/UUID in the system
   prompt, an unsorted JSON dump, or a per-request tool reorder. It forces a
   FRESH WRITE (1.25x) every turn with cache_read == 0, which is WORSE than no
   caching (1.0x). Detect it by asserting cache_read > 0.
5. Volatile content goes LAST (after the frozen system prompt and deterministic
   tool list), because the prefix up to the first changing byte is what caches —
   anything volatile early invalidates everything after it.
6. CONTEXT MANAGEMENT (compaction/context-editing shrink the resent tail),
   MODEL & EFFORT SELECTION (cheap model/low effort for simple steps, flagship
   only where it changes the answer), TOKEN BUDGETS (model self-moderates the
   loop), BATCHING (~50% off for non-latency-sensitive work), and concise
   structured OUTPUT (output tokens cost more than input).
