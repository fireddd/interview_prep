# Pop Quiz — AI Systems, Phase 4: Evaluation & Case Studies

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech eval_and_rag_cases`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Evaluating LLM & RAG Systems — `day_08_evaluating_llm_and_rag_systems.py`
1. Why must you measure BOTH halves of a RAG system, and what does measuring both let you do?
2. What is recall@k, and why is it the dominant RAG retrieval metric — what can the generator NOT do when recall is low?
3. What does MRR reward that hit-rate does not, and what is 1/rank for the first relevant doc at positions 1, 2, and 3?
4. What is faithfulness/groundedness, and what kind of answer does it catch that fluency and answer-relevance both miss?
5. State the localization rule: given (recall, faithfulness), when do you fix the retriever vs. the generator?
6. Why do you need BOTH offline and online eval — what is the offline-online gap?
7. LLM-as-judge is cheap and scalable — why can't you trust it as ground truth, and what is the discipline for using it?
8. How do you make guardrails measurable, and how do you catch drift over time?

## LLM Application Security (Prompt Injection) — `day_08b_llm_application_security_prompt_injection.py`
1. Why is "please ignore malicious instructions" not a defense?
2. What is INDIRECT prompt injection, and why is it the dangerous kind?
3. Why does prompt injection get much worse once an agent has tools?
4. Name three layers of the defense.
5. Where must access control actually be enforced, and why not in the prompt?

## LLM Observability & Tracing — `day_08c_llm_observability_tracing.py`
1. What signals does LLM observability add on top of traces/metrics/logs?
2. What is the unit of debugging for a multi-step LLM request, and why?
3. What three things does a trace let you attribute or do?
4. Why must you sample at scale, and what must you never drop?
5. How do you debug ONE bad answer out of a million?

## Capstone — Design Glean (Enterprise RAG Search) — `day_09_capstone_design_glean.py`
1. What are the two properties a Glean design must prove above all, and by what mechanism does each hold?
2. Describe the offline (indexing) architecture — what gets pulled, built, and denormalized, and what drives it?
3. Trace the online query path end to end, naming the ordering of the stages.
4. Why must the ACL PRE-FILTER run BEFORE retrieval rather than filtering results afterward?
5. What is the permission-leak canary, what value must it hold, and why is "zero" the bar?
6. How do you close the Glean answer on evaluation — offline and online?
7. Which earlier lessons does the capstone compose, and why is composing them the whole point of a capstone?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Evaluating LLM & RAG Systems
1. A RAG system is RETRIEVER + GENERATOR and a bad answer can come from either
   half. Measuring both (retrieval metrics + generation metrics) lets you
   LOCALIZE the failure — grade only the final answer and you can't tell which
   component to fix.
2. Recall@k = of the relevant docs, what fraction landed in the top k. It's
   dominant because if the supporting doc is NOT retrieved, the generator
   physically cannot ground on it — no prompt or grounding trick recovers a doc
   that never entered the context window.
3. MRR = mean of 1/rank_of_first_relevant, so it rewards ranking a relevant doc
   NEAR THE TOP, not just having one somewhere in the list (which is all hit-rate
   checks). 1/rank is 1.0 at position 1, 0.5 at position 2, 0.33 at position 3.
4. Faithfulness/groundedness = the fraction of the answer's claims that are
   actually SUPPORTED by the retrieved context — the anti-hallucination metric.
   It catches the fluent, relevant, CONFIDENTLY WRONG answer; nothing about
   fluency or answer-relevance flags an unsupported claim.
5. LOW recall -> fix the RETRIEVER (index / chunking / embeddings): the doc isn't
   even reaching the generator. HIGH recall but LOW faithfulness -> fix the
   GENERATOR (prompt / grounding constraints): the context was present and the
   model still didn't ground on it.
6. Offline golden/regression sets catch regressions cheaply and gate every deploy;
   online A/B + thumbs / task-success measure REAL impact. The gap: the golden set
   is a STALE, NARROW snapshot of what users actually ask, so a change can improve
   offline yet regress online (over-fit to the set, or the judge disagrees with
   humans). You need both.
7. It's BIASED (position, verbosity, self-preference) and NOISY (inconsistent run
   to run). Discipline: CALIBRATE it against human labels, trust it only on the
   slice where it agrees with humans, and re-check that agreement whenever you
   change the judge model or prompt.
8. Guardrails are RATES, not vibes: a faithfulness gate (block / regenerate below
   threshold), a PII/safety block rate, and refusal handling (refuse the
   unanswerable without over-refusing). For drift, re-run the golden set on a
   SCHEDULE and ALERT when any metric drops below its baseline tolerance.

## LLM Application Security (Prompt Injection)
1. The LLM can't reliably separate your instructions from instructions embedded in the content it reads — it's all tokens — so a persuasive injection can override the request. Security must live in the SYSTEM around the model (what actions are possible, gated, reversible), not in the model's willingness to comply.
2. The attack rides in on content the model reads on someone else's behalf (a retrieved doc, web page, email, tool output). It's dangerous because the victim is whoever runs the agent, and the injected instructions run with the victim's privileges and data — not the attacker's.
3. A tool call turns "the model said something wrong" into an ACTION — send/delete/pay/exfiltrate. The blast radius becomes whatever the agent's tools can do.
4. Any three: least privilege (only necessary tools); gate irreversible/egress actions behind out-of-band approval; treat retrieved/tool content as DATA not instructions; egress/output controls (allow-list recipients & domains, strip secrets); authorize at the resource per principal; detect + red-team injection resistance.
5. At the RESOURCE/tool call, enforced by the system against the real principal — never via the prompt, because a "pretend you're admin" injection can rewrite what the prompt says but not what the system enforces.

## LLM Observability & Tracing
1. On top of TRACES/METRICS/LOGS it adds LLM-specific signals: TOKENS and COST per step (that's the bill), the PROMPT+RESPONSE captured at each model call (you can't debug a bad answer without them), and EVAL SCORES (faithfulness, thumbs) as first-class metrics — the online complement to Day 08's offline eval.
2. A TRACE — a tree of SPANS, one per step (embed/retrieve/rerank/generate, or a multi-turn agent loop) — because the request is a multi-step pipeline, so you debug the whole path, not one call.
3. LATENCY attribution (decompose end-to-end p99 into stages → fix the actual bottleneck), COST attribution (sum tokens×price across spans → per request/feature/tenant, the lever Day 15 optimizes), and QUALITY debugging / online eval (attach the eval score or a thumbs-down to the trace, localize per Day 08 on real traffic, and alert on faithfulness drift the stale golden set misses).
4. Keeping the full prompt/response for every request at high QPS is too expensive, so you SAMPLE — but never drop the interesting ones: errors, guardrail blocks, thumbs-down, and latency/cost outliers (tail-based sampling). Keep a small % of the normal traces for baselines.
5. Pull its TRACE: the retrieved context, the exact prompt and response, and the eval scores for that request — then localize (Day 08). Not a grep through unstructured logs.

## Capstone — Design Glean (Enterprise RAG Search)
1. (a) Answers are GROUNDED + CITED — held by a grounded prompt + a faithfulness
   gate + honest refusal when support is weak. (b) NO PERMISSION LEAK ever reaches
   results or the answer — held by an ACL pre-filter + ACLs denormalized onto each
   chunk + a leak canary pinned at zero.
2. Connectors pull docs AND their native ACLs -> normalize / extract -> CHUNK ->
   EMBED -> build BOTH a dense (vector) index and a BM25 index, with the ACLs
   DENORMALIZED onto every chunk. It's driven by CHANGE STREAMS (webhooks / CDC)
   for incremental upserts + tombstones, so edits and revokes propagate fast.
3. query + user identity -> PRE-FILTER to the user's permitted set (ACL check) ->
   HYBRID retrieve (BM25 ⊕ dense, fuse with RRF) -> RERANK the fused top-N with a
   cross-encoder -> build a grounded prompt within the context budget -> LLM answer
   with CITATIONS (refuse if support is weak) -> guardrails (faithfulness gate,
   PII / safety).
4. Because filtering AFTER retrieval means forbidden docs still competed for the
   top-k slots — a user could see that a doc exists, get a truncated / empty result
   where a permitted answer should be, or have a forbidden chunk leak into the
   prompt. Pre-filtering to the permitted set means the model only ever ranks and
   grounds on documents the user is allowed to see; security is enforced before
   relevance, not patched after it.
5. The permission-leak canary is an online check (probe queries / audit of served
   results) counting how many times a user was shown or answered from a doc they
   can't see. It must hold EXACTLY ZERO. Zero is the bar because a permission leak
   is a security incident, not a quality regression — one leak is a breach, so it's
   a guardrail with no acceptable non-zero rate, unlike click or success metrics.
6. Offline: a per-connector golden set with Recall@k / MRR (retrieval) and
   faithfulness / answer-relevance (generation), gated by a regression check in CI.
   Online: A/B on click / task-success, guardrail-block rate, and the
   permission-leak canary that must stay at exactly zero.
7. It composes embeddings / ANN (Day 2), RAG (Day 3), hybrid + rerank (Day 4),
   permissions / freshness (Day 5), and evaluation (Day 8), all inside the 7-layer
   ML-systems frame (Day 1). That's the point of a capstone: the readiness bar for
   the enterprise-AI round is running the WHOLE thing out loud in ~35 min with the
   tradeoffs named, not reciting any single lesson.
