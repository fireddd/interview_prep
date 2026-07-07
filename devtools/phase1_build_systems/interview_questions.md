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
- "Two builds of the same commit on two machines produce different output digests for one target. Where do you look?" — Google (Day 01)
- "How does remote execution guarantee an action is hermetic when it runs on a shared worker you don't control?" — Cloudflare (Day 01)
- "You need the exact set of targets a PR affects so CI only tests those. What query gives you that, and what graph operation is it?" — Databricks (Day 01)
- "Why can Bazel cache a passing test, and what makes one flaky test poison that cache?" — Netflix (Day 01)

## Make / Gradle / Buck (Day 02)

- "How does Make decide what to rebuild, and give me a case where it builds the WRONG thing." — generic backend (Day 02)
- "You changed a compiler flag but Make did nothing. Why, and how do content-addressed systems avoid it?" — generic infra (Day 02)
- "Someone restored an older version of a source file and the binary didn't update. Explain the mtime bug." — generic backend (Day 02)
- "Place Make, Gradle, and Bazel on the timestamp→content spectrum and say what each trades." — generic platform (Day 02)
- "How would you audit that your incremental builds are CORRECT (match a clean build)?" — generic infra (Day 02)
- "When is a plain Makefile the right answer over Gradle/Bazel?" — generic backend (Day 02)
- "Gradle calls a task UP-TO-DATE without comparing a single timestamp. What does it actually hash, and how is that safer than Make?" — LinkedIn (Day 02)
- "`make -j8` intermittently produces a corrupt binary that a serial build never shows. What's wrong with the Makefile?" — Amazon (Day 02)
- "Gradle's remote build cache serves you an artifact another machine built. What must be true about that task for the reuse to be safe?" — Meta (Day 02)
