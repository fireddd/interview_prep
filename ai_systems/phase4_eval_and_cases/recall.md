# Recall — Phase 4: Evaluation & Case Studies

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track ai_systems/phase4_eval_and_cases`.

## Day 08 — Evaluating LLM & RAG Systems
- Q: Why must you measure BOTH halves of a RAG system, and what does that let you do?
  A: A bad answer can come from the RETRIEVER or the GENERATOR. Measuring both
     (retrieval + generation metrics) lets you LOCALIZE the failure — otherwise you
     can't tell which half to fix.
- Q: What is the localization rule for a bad RAG answer?
  A: Low recall → fix the retriever/index/chunking (if the doc isn't retrieved the
     generator physically can't ground on it). High recall but low faithfulness →
     fix the prompt/generator/grounding.
- Q: What is faithfulness/groundedness and why is it the load-bearing generation metric?
  A: The fraction of the answer's claims that are actually SUPPORTED by the
     retrieved context — the anti-hallucination metric. A fluent, confident, WRONG
     answer scores below 1.0; nothing else catches it.
- Q: Why do you need BOTH offline and online eval — what is the offline-online gap?
  A: Offline golden/regression sets catch regressions cheaply and gate every deploy;
     online A/B + thumbs/task-success measure REAL impact. The golden set is a stale,
     narrow snapshot, so a change can improve offline yet regress online (over-fit,
     or judge disagrees with humans).
- Q: LLM-as-judge is cheap and scalable — why can't you trust it as ground truth?
  A: It's BIASED (position, verbosity, self-preference) and NOISY (inconsistent).
     Rule: CALIBRATE it against human labels, trust it only on the slice where it
     agrees, and re-check agreement whenever you change the judge model.
- Q: How do you make guardrails measurable, and how do you catch drift?
  A: Guardrails are rates, not vibes: faithfulness gate (block/regenerate below
     threshold), PII/safety block rate, refusal handling (refuse the unanswerable
     without over-refusing). For drift, re-run the golden set on a schedule and
     ALERT when a metric drops below a baseline tolerance.

## Day 08b — LLM Application Security (Prompt Injection)
- Q: State the one load-bearing idea of LLM security.
  A: The LLM is NOT a security boundary — it can't reliably tell your instructions
     from instructions embedded in the content it reads (it's all tokens). So
     "ignore malicious instructions" is not a defense; security must live in the
     SYSTEM around the model, never in its willingness to behave.
- Q: Direct vs indirect prompt injection — which is dangerous and why?
  A: DIRECT = the user types the attack (attacks their own session). INDIRECT =
     the attack rides in on content the model reads on someone else's behalf (a
     retrieved doc, web page, email, tool output). Indirect is the dangerous one:
     the victim is whoever runs the agent, and the injected instructions run with
     the victim's privileges and data.
- Q: Why is injection much worse once an agent has tools?
  A: A tool call turns "the model said something wrong" into an ACTION — send/
     delete/pay/exfiltrate. The blast radius becomes whatever the tools can do.
- Q: Name the layers of the defense.
  A: (1) LEAST PRIVILEGE + gate irreversible/egress actions behind out-of-band
     approval; (2) treat retrieved/tool content as DATA, not instructions; (3)
     EGRESS controls (allow-list recipients/domains, strip secrets); (4) authorize
     at the RESOURCE per real principal (Day 05), not via the prompt; (5) detect +
     red-team injection resistance as a release gate (Day 08). No single layer suffices.
- Q: The design tell?
  A: Assume the model WILL be tricked and bound the damage — make the dangerous
     action impossible or gated regardless of what the model decides.

## Day 08c — LLM Observability & Tracing
- Q: What does LLM observability add on top of the classic three pillars?
  A: TRACES / METRICS / LOGS plus LLM-specific signals: TOKENS and COST per step,
     the PROMPT+RESPONSE captured at each model call, and EVAL SCORES
     (faithfulness, thumbs) as first-class metrics — the online half of Day 08.
- Q: What is the unit of debugging, and why?
  A: A TRACE — a tree of SPANS, one per pipeline step (embed/retrieve/rerank/
     generate or an agent loop) — because a request is multi-step; you debug the
     path, not a single call.
- Q: What three things does a trace let you attribute or do?
  A: LATENCY attribution (decompose E2E into stages → fix the real bottleneck),
     COST attribution (sum tokens×price per request/feature/tenant — the lever Day
     15 needs), and QUALITY debugging / online eval (attach the score/verdict,
     localize per Day 08 on REAL traffic, alert on drift the golden set misses).
- Q: Why sample at scale, and what must you never drop?
  A: Storing full prompt/response for every request at high QPS is too expensive.
     NEVER drop the interesting traces — errors, guardrail blocks, thumbs-down,
     latency/cost outliers (TAIL-BASED sampling); sample only the normal ones.
- Q: How do you debug ONE bad answer out of a million?
  A: Pull its TRACE — the retrieved context, the exact prompt and response, and the
     eval scores — then localize (Day 08). Not a grep through logs.

## Day 09 — CAPSTONE: Design Glean (Enterprise RAG Search)
- Q: What are the two properties a Glean design must prove above all, and how?
  A: (a) answers are grounded + cited (grounded prompt + faithfulness gate + honest
     refusal), and (b) NO permission leak ever reaches results or the answer
     (pre-filter + ACL-on-chunk + a leak canary pinned at zero).
- Q: Describe the offline (indexing) architecture for Glean.
  A: Connectors pull docs AND their native ACLs → normalize/extract → chunk → embed
     → build BOTH a dense and a BM25 index, with ACLs DENORMALIZED onto every chunk.
     Driven by change streams (webhooks/CDC) for incremental upserts + tombstones.
- Q: Trace the online query path for Glean end to end.
  A: query+identity → PRE-FILTER to the user's permitted set → HYBRID retrieve
     (BM25 ⊕ dense, RRF fuse) → cross-encoder RERANK top-N → build grounded prompt
     within context budget → LLM answer with citations (refuse if weak) → guardrails
     (faithfulness gate, PII/safety).
- Q: Which earlier lessons does the capstone compose, and why is that the point?
  A: Embeddings/ANN (Day 2), RAG (3), hybrid+rerank (4), permissions/freshness (5),
     evaluation (8), all inside the 7-layer frame (1). Being able to run it out loud
     in ~35 min with tradeoffs named is the readiness bar for the enterprise-AI round.
- Q: How do you close a Glean answer on evaluation — offline and online?
  A: Offline: per-connector golden set with Recall@k/MRR (retrieval) and
     faithfulness/answer-relevance (generation), gated by a regression check in CI.
     Online: A/B on click/success, guardrail-block rate, and a permission-leak canary
     that must stay at exactly zero.
