# Interview Experiences — Medium deep-dive

Per-firm, round-by-round interview write-ups mined **exclusively from Medium**
(2021–2026) for the target firms. Each doc captures the loop shape, the questions
**verbatim where the author quoted them**, the interviewer's follow-ups/twists, the
candidate's approach and lesson, the outcome, and a link. Every question is tagged
by curriculum track so you can drill one track across firms.

> **What this is / isn't.** These are candidate write-ups, not an official question
> list — treat them as *what real loops looked like*, not a guarantee. Coverage is
> **Medium-only by design**, so it's uneven: a "thin" firm below means Medium is thin,
> **not** that the firm asks little. DE Shaw's and the HFT firms' deepest archives live
> on GeeksforGeeks / LeetCode-discuss / Blind / Glassdoor; where a track is documented
> off-Medium, each firm doc says so explicitly.

## Firm docs & Medium richness

| Firm | Doc | Medium articles | Richness |
|------|-----|-----------------|----------|
| Uber | [uber.md](uber.md) | 22 | ●●● rich — many first-person loops, offers + rejects |
| Stripe | [stripe.md](stripe.md) | 15 | ●●● rich — practical-coding + SD write-ups |
| DE Shaw | [de_shaw.md](de_shaw.md) | ~13 | ●●● rich (surprising) — India campus blogs (IIT Foresight etc.) |
| Databricks | [databricks.md](databricks.md) | 9 | ●● solid — VO reviews + a couple of offers |
| Optiver | [optiver.md](optiver.md) | 8 | ●● solid — onsite rounds paraphrased, not quoted |
| HRT | [hrt.md](hrt.md) | 3 (+1) | ● thin — one OA walkthrough; no round-by-round loop on Medium |
| IMC | [imc.md](imc.md) | 4 | ● thin — one real OA; no first-person SWE onsite loop on Medium |

## Track × firm coverage (what Medium reveals)

Strength = how much that firm's **Medium** write-ups probe the track.
`●●●` strong / signature · `●●` moderate · `●` thin/incidental · `—` absent on Medium
(absent ≠ never asked — see the note above).

| Track | Uber | Stripe | DE Shaw | Databricks | Optiver | HRT | IMC |
|-------|:----:|:------:|:-------:|:----------:|:-------:|:---:|:---:|
| **System Design** | ●●● | ●●● | ● | ●●● | ●●● | ● | ● |
| **LLD / Machine Coding** | ●●● | ●●● | ●●● | ●●● | ●●● | ●● | ●● |
| **Concurrency** | ● | ●● | ●●● | ●● | ●● | — | — |
| **OS** | — | — | ●●● | ● | ●● | — | — |
| **Networks** | — | ● | ● | ● | ●● | — | — |
| **DBMS** | ● | ●● | ●● | ●●● | ● | — | — |
| **AI / ML** | ●●● | — | — | ●● | — | — | — |
| **Python** | ● | ●●● | ● | ●● | ● | ● | ● |
| **Behavioral** | ●●● | ●●● | ●● | ●●● | ●●● | ●● | ● |
| **Infra** | ● | ● | — | ● | — | — | — |
| **Auth** | ● | ●● | — | ● | — | — | — |
| **DevTools** | — | — | — | — | — | — | — |

Notes on the sparse cells (from the firm docs):
- **Uber** — no dedicated concurrency/OS round surfaced on Medium; the AI column is the
  Data-Science / ML track (Michelangelo-flavored). LLD "machine coding" is the single
  biggest reject cause reported.
- **Stripe** — Python column = its signature *practical-coding* rounds (multi-part,
  graded on readability not big-O); "no LeetCode." Auth = SSRF / DNS-rebinding follow-ups.
- **DE Shaw** — unusually heavy OS + concurrency for a finance firm; DSA dominates every
  loop; Python is mostly absent (C++/Java on Medium). Some rounds are **on paper, no IDE**.
- **Databricks** — signature follow-up ladder: *"build the component → now make it
  thread-safe → survive a crash → distribute it."* DBMS = Spark/Delta internals.
- **Optiver** — SD is a common elimination gate; notably, **no lock-free / cache-line /
  memory-model / matching-engine content appears on Medium** for its SWE loop (that depth
  is off-Medium). Recurring real signal: classic LRU (hashmap+DLL, O(1)).
- **HRT / IMC** — Medium has essentially only OA walkthroughs; their concurrency /
  low-latency / C++ depth is real but documented on Blind/Glassdoor, not Medium.

## How to use
- **Prepping a track?** Read the row above, open the strong firms' docs, and jump to
  their `## Cross-track index` for that track.
- **Prepping a firm?** Read its doc top-to-bottom — the round-by-round order mirrors the
  real loop, and the coverage summary flags what to expect and where Medium is blind.
