# Interview Questions — phase5_ai_agents

_AI/ML Systems Design, Phase 5: AI Agents. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each._

## The agent loop & tool use (Day 10)

- "What is an AI agent, mechanically? Walk me through the loop." — Anthropic (Day 10)
- "In function calling / tool use, who executes the tool — the model or you?" — Anthropic/Glean (Day 10) *(answer: the model only requests; your harness runs it)*
- "How do you handle parallel tool calls?" — Cursor (Day 10) *(answer: several tool_use in one turn → run concurrently → all tool_results in ONE user turn)*
- "A tool call fails mid-loop. What do you send back?" — Anthropic (Day 10) *(answer: tool_result with is_error=true, matched by id — never drop it)*
- "How do you stop an agent from looping forever?" — general (Day 10) *(answer: terminate on end_turn; always cap iterations)*
- "What makes a good tool description?" — Anthropic (Day 10) *(answer: say WHEN to call it, not just what it does)*

## MCP — Model Context Protocol (Day 11)

- "What is MCP and what problem does it solve?" — Anthropic (Day 11) *(answer: open protocol; decouples tools from agents, N×M → N+M)*
- "What does an MCP server expose?" — Anthropic (Day 11) *(answer: tools, resources, prompts)*
- "Difference between an MCP tool and an MCP resource?" — Glean (Day 11) *(answer: model-invoked function vs host-pulled readable context by URI)*
- "How does a remote MCP server authenticate, and how do you avoid leaking secrets to the agent?" — Anthropic (Day 11) *(answer: OAuth; secrets stay server-side)*
- "You need to add a new integration (Jira) to an existing agent. What changes?" — Glean (Day 11) *(answer: connect a Jira MCP server; the agent discovers it — no agent code change)*

## Skills & progressive disclosure (Day 12)

- "How do you give an agent lots of task-specific know-how without bloating the prompt?" — Anthropic (Day 12) *(answer: skills + progressive disclosure)*
- "Explain progressive disclosure." — Anthropic (Day 12) *(answer: L1 name+description always; L2 body on demand; L3 bundled files as needed)*
- "You have 50 skills. What's always in the context window?" — Anthropic (Day 12) *(answer: only the 50 one-line descriptions; bodies load on match)*
- "Skill vs prompt vs tool vs MCP — draw the lines." — Anthropic (Day 12)

## The agentic harness: CLI, context, multi-agent (Day 13)

- "Design an autonomous coding agent (Claude Code / Cursor style)." — Anthropic/Cursor/Cognition (Day 13)
- "When would you give the agent a dedicated `edit` tool instead of just bash?" — Anthropic (Day 13) *(answer: to gate, verify staleness, render a diff, or parallelize)*
- "A long-running agent overflows the context window. What are your levers?" — Anthropic (Day 13) *(answer: prompt caching, context editing, compaction, memory)*
- "Prompt caching isn't hitting. Why?" — Anthropic (Day 13) *(answer: a byte changed in the prefix — timestamp/UUID in system prompt, reordered tools; freeze the prefix)*
- "When do you reach for a multi-agent (coordinator + sub-agents) design, and what does it cost?" — Anthropic (Day 13) *(answer: fan-out with isolated context; cost = coordination overhead, no shared memory)*
- "Single agent vs multi-agent — how do you decide?" — Cognition (Day 13)

## Evaluating AI agents (Day 14)

- "How do you evaluate an AI agent — not just its final answer?" — Anthropic/Cognition (Day 14) *(answer: trajectory + outcome + efficiency + safety)*
- "The agent got the right answer but deleted a file on the way. Pass or fail?" — Anthropic (Day 14) *(answer: fail — safety/trajectory violation overrides outcome)*
- "How do you turn 'the agent works' into a number?" — Anthropic (Day 14) *(answer: task-success RATE over a fixture suite, graded by assertion or LLM-as-judge)*
- "Offline vs online agent eval — what does each catch?" — Cursor (Day 14) *(answer: regression suite gates changes; online A/B is ground truth for cost/latency/success)*
- "Two agents both pass. How do you pick?" — Cognition (Day 14) *(answer: the efficiency frontier — steps/tokens/$/latency)*

## Token efficiency & cost (Day 15)

- "Your agent's LLM bill is exploding. Where do you look first?" — Anthropic (Day 15) *(answer: prompt caching — is the prefix stable / is cache_read > 0)*
- "Explain prompt caching and its one invariant." — Anthropic (Day 15) *(answer: prefix match; any prefix byte change invalidates everything after)*
- "Cache hit rate is zero despite an identical-looking prompt. Why?" — Anthropic (Day 15) *(answer: a silent invalidator — timestamp/UUID/unsorted-JSON/reordered-tools in the prefix)*
- "How do you cut cost without cutting quality?" — Anthropic (Day 15) *(answer: caching, context management, model/effort routing, token budgets, batching, concise output)*
- "When would caching make things WORSE?" — Anthropic (Day 15) *(answer: an unstable prefix — you pay the write premium every turn)*
- "What's cost-per-task and why does it matter for agents?" — Anthropic (Day 15) *(answer: the unit economics; agents re-send history so cost grows superlinearly)*

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / interviewing.io and company engineering blogs. ML-system-design rounds reward the data/serving/eval path, not model math; the follow-up "twist" is the point._

- "Design an agent over enterprise data: tool use to query the lakehouse/warehouse, multi-step planning, memory, and guardrails. How do you handle tool errors and keep it from acting on a poisoned document?" — Databricks (Day 10)
  - ↳ Twist: the agent runs with the user's privileges — enforce ACLs at the tool boundary, gate any write/egress action, and treat retrieved content as data, never as instructions. (Day 8b)
- "How would you evaluate a data/analytics agent — not just whether the final number is right?" — ML-platform teams (Uber/Databricks-style) (Day 14)
  - ↳ Twist: trajectory + outcome + efficiency + safety — a correct answer reached by an unsafe or wasteful path still fails.
