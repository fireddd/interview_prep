# Roadmap — Open Items

The current, forward-looking work list for the curriculum. The systems tracks (networks / OS /
concurrency), the C++ track, the quant track, and the LLD track are built and test-covered; what remains
is listed below, highest-impact first. For the assessment behind these items see
[`COACH_REVIEW.md`](COACH_REVIEW.md) (firm readiness) and [`REVIEW.md`](REVIEW.md) (content review).

## Current state (one-line)

Seven tracks are in place — `networks/`, `os/`, `concurrency/` (Python), `cpp/fundamentals`,
`cpp/concurrency`, `quant/`, and `lld/` — plus `cross_curriculum/` tooling (system-design methodology,
debugging playbook, estimation drill, mock interview, LeetCode-concurrency, C++ drills, Python↔C++
rosetta). Every track ships a test harness and all files run; the Python `concurrency/` module gained its
`tests/` dir and `os/`/`networks/` coverage was broadened to span all phases (119 passing systems-track
tests).

## Open items

### High impact
- **Behavioral / STAR bank — verify and rehearse.** The `behavioral/` track now exists (11 drafted
  stories across conflict, failure, leadership, ownership, career-gap, plus probe banks and firm-specific
  fit). What remains: clear the ~dozen files still carrying `[FILL]`/`[VERIFY]` markers with real facts,
  and drill the stories out loud — the drafting is done, the fact-verification and reps are not.

### Medium impact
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
