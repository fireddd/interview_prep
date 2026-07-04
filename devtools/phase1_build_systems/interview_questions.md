# Interview Questions — phase1_build_systems

_Devtools curriculum, Phase 1 (Build Systems). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each. Lean into the operational answers ("what breaks the cache", "when would you NOT introduce Bazel") — that is what these rounds test._

## Bazel (Day 01)

- "Your CI rebuilds everything on every commit and takes 40 minutes. How does a build system make a one-line change rebuild in seconds — correctly?" — Uber (Day 01)
- "What exactly goes into a Bazel action's cache key, and why content instead of timestamps?" — Google (Day 01)
- "Explain hermeticity. Give a concrete non-hermetic action and the wrong build it causes." — Google (Day 01)
- "Why can a Bazel cache be shared across the whole team and CI? What makes remote execution possible?" — Stripe (Day 01)
- "A one-line change to a leaf library rebuilds half the repo. What's wrong, and how do you diagnose target granularity?" — Databricks (Day 01)
- "Your cache hit rate dropped from 95% to 60% overnight with no code change. Walk me through the investigation." — Two Sigma (Day 01)
- "When would you NOT introduce Bazel? Be specific about the break-even point." — Uber (Day 01)

## Make / Gradle / Buck (Day 02)

- "How does Make decide what to rebuild, and give me a case where it builds the WRONG thing." — generic backend (Day 02)
- "You changed a compiler flag but Make did nothing. Why, and how do content-addressed systems avoid it?" — generic infra (Day 02)
- "Someone restored an older version of a source file and the binary didn't update. Explain the mtime bug." — generic backend (Day 02)
- "Place Make, Gradle, and Bazel on the timestamp→content spectrum and say what each trades." — generic platform (Day 02)
- "How would you audit that your incremental builds are CORRECT (match a clean build)?" — generic infra (Day 02)
- "When is a plain Makefile the right answer over Gradle/Bazel?" — generic backend (Day 02)
