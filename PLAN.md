# Roadmap — Open Items

The current, forward-looking work list for the curriculum. The systems tracks (networks / OS /
concurrency), the C++ track, the quant track, and the LLD track are built and test-covered; what remains
is listed below, highest-impact first. For the assessment behind these items see
[`COACH_REVIEW.md`](COACH_REVIEW.md) (firm readiness) and [`REVIEW.md`](REVIEW.md) (content review).

## Current state (one-line)

The tracks in place — `networks/`, `os/`, `concurrency/` (Python), `cpp/fundamentals`, `cpp/concurrency`,
`quant/`, `lld/`, `dbms/`, `system_design/` (now incl. **phase 6 — the staff-level "driving the
conversation" layer**), `infra/`, `auth/`, `behavioral/`, and the **new `ai_systems/` track** (RAG,
retrieval, ranking, LLM serving, evaluation — the DE Shaw/Databricks/Glean differentiator) — plus
`cross_curriculum/` tooling (system-design methodology, debugging playbook, estimation drill, mock
interview, LeetCode-concurrency, C++ drills, Python↔C++ rosetta, verbal rehearsal). Every code track ships
a pytest/assert harness and all files run. **There are now three study plans to choose from** — see
[`PLANS.md`](PLANS.md): full-corpus mastery ([`LEARN_EVERYTHING_PLAN.md`](LEARN_EVERYTHING_PLAN.md)),
data/AI SWE with no HFT hedge ([`SWE_AI_PLAN.md`](SWE_AI_PLAN.md)), or SWE primary + HFT stretch
([`SWE_HFT_PLAN.md`](SWE_HFT_PLAN.md)). All three center on the primary DE Shaw/data-AI SWE loop.

## Open items

### High impact
- **Behavioral / STAR bank — verify and rehearse.** The `behavioral/` track now exists (11 drafted
  stories across conflict, failure, leadership, ownership, career-gap, plus probe banks and firm-specific
  fit). What remains: clear the ~dozen files still carrying `[FILL]`/`[VERIFY]` markers with real facts,
  and drill the stories out loud — the drafting is done, the fact-verification and reps are not.

### Medium impact
- **`ai_systems/` depth extras** — the track ships 9 runnable content days + a pytest harness (framework,
  embeddings/ANN, RAG, hybrid retrieval, permissions/freshness, ranking, LLM serving, eval, Glean
  capstone). It has no `exercises/` dir yet (content files carry in-docstring design prompts instead), and
  could gain more case studies (a recsys/feed-ranking capstone, a feature-store design, an LLM-agent
  design) if the AI loops warrant more reps.
- **OCaml coverage** for Jane Street's coding round (currently uncovered; `cpp/` covers the
  language-agnostic systems prep in the meantime).
- **Reframe the firm attributions.** The "— HRT (Day 4)" tags across the question banks read as fact but
  are largely unverifiable; add a one-line "representative of the firm's *style*, not verbatim" caveat to
  each track's `interview_questions.md` convention (some already carry it).
- **Depth extras:** a standalone NUMA capstone; an FPGA tick-to-trade lesson; deeper
  linearizability-proof treatment for the lock-free material.

### Lower impact / nice-to-have
- Company one-pagers (per-firm interview format, stack, what they probe).
- A portfolio / GitHub-presentation guide.
- Solarflare Onload / ef_vi / TCPDirect depth beyond the vendor supplement.

## Out of scope for the repo (must happen off the page)

These can't be "finished" inside a repo and are flagged so they aren't mistaken for gaps in the material:

- **Hands-on Linux profiling and kernel bypass on real hardware** — `perf c2c` / `perf stat`, TSC timing,
  DPDK/AF_XDP. The lessons scaffold this with C references; running it needs real Linux and NICs.
- **Verbal, timed practice** of the quant / market-making / mental-math rounds, out loud under a clock.
  The `quant/` timed generators and `mock_interview.py` scaffold it but can't replace saying it out loud.
- **General DS&algo coding** — drill LeetCode/NeetCode externally; intentionally not duplicated here.
