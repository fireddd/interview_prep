# Pop Quiz — DevTools, Phase 4: CI/CD & Release

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech cicd_pipelines`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## CI/CD Pipelines — `day_06_cicd_pipelines.py`
1. What is a pipeline, structurally, and what does the runner do with it to cut wall-clock time?
2. Define CI vs continuous DELIVERY vs continuous DEPLOYMENT, and where the human gate sits.
3. What is "fail-fast," and what exactly happens to a job's downstream jobs when it fails?
4. What is a gate, and where do humans/policy enter an otherwise-automated flow?
5. What is an artifact, and why promote the SAME artifact through stages instead of rebuilding per stage?
6. How do you make a slow (45-minute) pipeline fast WITHOUT dropping coverage?
7. Why run each job in an ephemeral container?
8. Which metrics tell you a delivery pipeline is healthy? (Hint: critical path + DORA.)

## GitOps & Progressive Delivery — `day_07_gitops_progressive_delivery.py`
1. What is GitOps in one sentence, and what are its three defining properties?
2. Push vs pull deploys — why does GitOps PULL, and what does that buy you?
3. What is the reconcile loop, what is drift, and how does self-healing work?
4. Walk through a canary rollout — the steps, the gate, and the two outcomes.
5. Canary vs blue/green vs rolling — what does each trade?
6. What does automated rollback look like in progressive delivery, and what bounds the blast radius?
7. How do you roll back in GitOps, and why is it NOT a special code path?
8. When does canary NOT work?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## CI/CD Pipelines
1. A pipeline is a DAG OF JOBS; edges are dependencies (`test` needs `build`;
   `deploy` needs `test` AND `lint`). The runner orders jobs topologically and
   runs INDEPENDENT jobs in PARALLEL WAVES (lint ∥ unit ∥ build) to cut
   wall-clock time, passes ARTIFACTS between jobs, and CACHES expensive unchanged
   work keyed by an input hash. Jobs are grouped into ordered STAGES (build ->
   test -> scan -> deploy-staging -> deploy-prod); a stage starts only when the
   previous one passed.
2. CI = build + TEST every push so problems surface in minutes and main stays
   green. Continuous DELIVERY = every green build is made RELEASABLE, promoted to
   prod behind a MANUAL gate. Continuous DEPLOYMENT = every green build is
   auto-SHIPPED to prod with no human step. Delivery keeps the human gate;
   deployment removes it.
3. FAIL-FAST: if a job fails, its downstream (transitively dependent) jobs are
   SKIPPED — a build whose tests failed never deploys — and the pipeline often
   aborts. INDEPENDENT jobs still run (a failing unit test doesn't skip an
   unrelated lint). This is the pipeline's core safety property.
4. A gate is a transition that requires APPROVAL or a CONDITION — a manual
   "promote to prod" button, "only deploy on main," "require 2 green
   environments first." It BLOCKS the pipeline until satisfied. Gates are where
   humans/policy enter an otherwise-automated flow.
5. An artifact is the built output (a binary/image) that `build` produces and
   downstream jobs consume via an artifact store. Promote the SAME artifact
   through staging -> prod so you ship the EXACT bytes you tested; rebuilding per
   stage can produce a different artifact (different deps/timestamps), so
   "green in staging" no longer proves "green in prod."
6. PARALLELIZE independent jobs, CACHE dependency/build steps by input hash, run
   ONLY the tests AFFECTED by the change, and split the critical path. Measure and
   optimize the CRITICAL PATH (longest job chain) — the true ceiling on how fast a
   change can ship — not average job time. None of these drop coverage; they cut
   redundant and serial work.
7. A clean, ISOLATED environment per job makes results REPRODUCIBLE and prevents
   cross-build contamination (one job's leftover state poisoning another).
8. PIPELINE DURATION and the CRITICAL PATH; SUCCESS RATE and FLAKY-job rate
   (flakiness trains the team to ignore red); runner QUEUE/WAIT time; CACHE HIT
   rate on expensive jobs; and the DORA metrics — deployment frequency, lead time
   for change, change-failure rate, and MTTR.

## GitOps & Progressive Delivery
1. Git is the single SOURCE OF TRUTH for desired state; an in-cluster CONTROLLER
   continuously RECONCILES actual -> desired (pull-based). Three properties:
   PULL-based (controller pulls from git), SELF-HEALING (drift auto-corrected),
   and GIT-AS-AUDIT-LOG (every change is a commit, revertable by `git revert`).
2. A PULL controller lives inside the cluster and pulls the desired state from
   git, so NO external system needs cluster credentials — smaller attack surface
   — and it reconciles CONTINUOUSLY rather than only when a pipeline fires (a
   push deploy). Pull also gives you self-healing for free.
3. The RECONCILE LOOP observes the cluster's ACTUAL state, diffs it against git's
   DESIRED state, and applies changes to converge — repeating forever. DRIFT is
   any divergence of actual from desired (someone kubectl-edits a deployment).
   SELF-HEALING: the next reconcile reverts the out-of-band change back to match
   git, automatically and constantly.
4. Route a SMALL % of traffic to the new version (e.g. 10% -> 50% -> 100%). At
   each step run automated ANALYSIS on a health signal (error rate / latency /
   success rate). If healthy, PROMOTE to the next %; if a threshold BREACHES,
   auto-ROLL-BACK to the old version. Two outcomes: promoted to 100% new, or
   rolled back to 100% old — blast radius stays small.
5. CANARY = gradual traffic % with an analysis gate at each step (small blast
   radius, needs good metrics). BLUE/GREEN = full parallel stack (green beside
   blue), one INSTANT router cutover and instant switch-back (fast rollback, but
   double the capacity). ROLLING = replace a few instances at a time keeping
   capacity (cheap, but slower and no instant rollback). Trade instant-rollback
   vs cost vs granularity.
6. Automated analysis at each canary step gates promotion; on the first health
   BREACH the controller reverts traffic to the last-good version and tears down
   the canary — no human in the loop. The blast radius is bounded to the steps
   the canary REACHED before breaching (only ~10-50% of traffic ever saw the bad
   version), not 100%.
7. `git revert` to the previous manifest commit; the controller RECONCILES the
   cluster back to it. It's NOT a special path — rollback is just pointing DESIRED
   at the last-good commit and letting the ordinary reconcile loop converge, so
   it's auditable (the rollback is itself a commit) and idempotent.
8. When you lack FAST, MEANINGFUL health metrics — the automated analysis then
   guesses, auto-promoting a broken release or reverting a good one. Also for
   changes you can't run in two versions at once (INCOMPATIBLE DB SCHEMA — use
   expand/contract migrations) and non-idempotent, non-reversible changes where
   "roll back" isn't actually possible.
