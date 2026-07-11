# Recall — DevTools, Phase 4: CI/CD & Release

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track devtools/phase4_cicd_release`.

## Day 06 — CI/CD Pipelines
- Q: What is a pipeline structurally, and what does the runner do with it?
  A: A DAG OF JOBS — edges are dependencies (`test` needs `build`; `deploy` needs
     `test` AND `lint`). The runner orders jobs topologically and runs INDEPENDENT
     ones in PARALLEL WAVES to cut wall-clock time, passes ARTIFACTS between jobs,
     caches expensive unchanged work by input hash, and groups jobs into ordered
     STAGES where a stage starts only when the previous one passed.
- Q: CI vs continuous DELIVERY vs continuous DEPLOYMENT?
  A: CI = build + TEST every push to keep main green. Continuous DELIVERY = every
     green build is RELEASABLE, promoted to prod behind a MANUAL gate. Continuous
     DEPLOYMENT = every green build is AUTO-shipped to prod with no human step.
     Delivery keeps the human gate; deployment removes it.
- Q: What is fail-fast, and what happens to downstream jobs?
  A: If a job fails, its (transitively) downstream jobs are SKIPPED — a build whose
     tests failed never deploys — and the pipeline often aborts. INDEPENDENT jobs
     still run. This is the pipeline's core safety property.
- Q: What is a gate, and why does it exist?
  A: A transition that requires APPROVAL or a CONDITION (manual "promote to prod,"
     "only on main," "require 2 green envs"). It BLOCKS the pipeline until
     satisfied — where humans/policy enter an otherwise-automated flow.
- Q: Why promote the SAME artifact through stages instead of rebuilding per stage?
  A: So you ship the EXACT bytes you tested. `build` produces a versioned artifact
     that staging and prod both consume; rebuilding per stage can yield a different
     artifact (deps/timestamps), so "green in staging" stops proving "green in
     prod."
- Q: How do you make a slow pipeline fast without dropping coverage?
  A: Parallelize independent jobs, cache dependency/build steps by input hash, run
     ONLY the tests AFFECTED by the change, and split the CRITICAL PATH (longest
     chain) — the real ceiling on ship speed. Optimize the critical path, not
     average job time.
- Q: Why run each job in an ephemeral container, and how do you know the pipeline
     is healthy?
  A: A clean, ISOLATED environment per job makes results REPRODUCIBLE and prevents
     cross-build contamination. Health signals: pipeline duration + critical path,
     success/flaky-job rate, runner queue time, cache hit rate, and the DORA
     metrics (deploy frequency, lead time, change-failure rate, MTTR).

## Day 07 — GitOps & Progressive Delivery
- Q: What is GitOps, in one line, and its three defining properties?
  A: Git is the single SOURCE OF TRUTH for desired state; an in-cluster CONTROLLER
     continuously reconciles actual -> desired. Properties: PULL-based, SELF-HEALING
     (drift auto-corrected), and GIT-AS-AUDIT-LOG (every change a commit,
     revertable by `git revert`).
- Q: Why does GitOps PULL instead of push?
  A: A pull controller inside the cluster needs NO external system to hold cluster
     credentials (smaller attack surface) and reconciles CONTINUOUSLY, not just
     when a pipeline fires. Pull also gives self-healing for free.
- Q: What is the reconcile loop, and how does self-healing correct drift?
  A: Observe ACTUAL, diff against git's DESIRED, apply changes to converge —
     forever. DRIFT is any out-of-band divergence (a manual kubectl edit); the next
     reconcile reverts it back to match git, automatically and constantly. A
     converged system reconciles to a no-op.
- Q: Walk through a canary rollout — steps, gate, outcomes.
  A: Shift a small traffic % to the new version (10 -> 50 -> 100); at each step run
     automated ANALYSIS on a health metric; healthy -> PROMOTE to the next %, breach
     -> auto-ROLL-BACK to the old version. Two outcomes: promoted to 100% new, or
     rolled back to 100% old, with a small blast radius.
- Q: Canary vs blue/green vs rolling — the trade?
  A: CANARY = gradual % with analysis gates (small blast radius, needs good
     metrics). BLUE/GREEN = full parallel stack, one INSTANT cutover + instant
     switch-back (fast rollback, double capacity). ROLLING = replace a few
     instances at a time keeping capacity (cheap, slower, no instant rollback).
     Trade instant-rollback vs cost vs granularity.
- Q: What bounds the blast radius of a bad release under progressive delivery?
  A: The analysis gate at each step: on the first health BREACH the controller
     restores traffic to the last-good version and tears down the canary, so only
     the steps the canary REACHED (~10-50%) ever saw the bad version — never 100%.
- Q: How do you roll back in GitOps, and why is it not a special path?
  A: `git revert` to the previous manifest commit and let the controller RECONCILE
     the cluster back. It's the ordinary reconcile loop pointed at the last-good
     desired state — auditable (rollback is itself a commit) and idempotent, not a
     bespoke rollback code path.
- Q: When does canary NOT work?
  A: When you lack FAST, MEANINGFUL health metrics (the analysis then guesses),
     for changes you can't run in two versions at once (incompatible DB schema ->
     expand/contract migrations), and for non-idempotent, non-reversible changes
     where "roll back" isn't actually possible.
