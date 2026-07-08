"""
=============================================================================
Day 06 — CI/CD Pipelines: The Job DAG, Gates, Fail-Fast, and Caching
=============================================================================

Probed at: every backend/platform/infra loop ("walk me through your CI/CD"),
GitLab, CircleCI-adjacent, and any team shipping continuously. The interview idea:
"a commit lands — describe everything that runs before it reaches prod, how it
runs FAST, and how a bad change is STOPPED." That's a JOB DAG + PARALLELISM +
GATES + FAIL-FAST + CACHING + ARTIFACTS.

This file SIMULATES a pipeline runner in one Python process. No real GitHub
Actions/Jenkins. Jobs are nodes in a DAG with pass/fail outcomes; the runner
orders them, runs independent ones "in parallel", stops fast on failure, honors
approval gates, and caches unchanged jobs. The point is the EXECUTION MODEL.

-----------------------------------------------------------------------------
1. HOW IT WORKS  (CI vs CD)
-----------------------------------------------------------------------------
CONTINUOUS INTEGRATION (CI): every push triggers an automated pipeline that
builds and TESTS the change so problems surface in minutes, not at release. The
goal is a always-green main branch.
CONTINUOUS DELIVERY/DEPLOYMENT (CD): every green build is automatically made
RELEASABLE (delivery) or actually SHIPPED to prod (deployment), through
progressive stages (Day 07).

A PIPELINE is a DAG of JOBS. Edges are dependencies: `test` needs `build`;
`deploy` needs `test` AND `lint`. The runner:
  - orders jobs topologically and runs INDEPENDENT jobs in PARALLEL (lint ∥ unit
    tests ∥ build the docs) to cut wall-clock time;
  - FAILS FAST: if a job fails, its downstream jobs are SKIPPED (don't deploy a
    build whose tests failed) — and often the whole pipeline aborts;
  - passes ARTIFACTS between jobs (build produces a binary/image; deploy consumes
    it) via an artifact store;
  - CACHES expensive, unchanged work (dependency installs, compiled layers) keyed
    by a hash of the inputs — same idea as Bazel/Docker (Days 01, 05).

GATES: some transitions require APPROVAL or a condition — a manual "promote to
prod" button, "only deploy on main", "require 2 green environments first". A gate
BLOCKS the pipeline until satisfied. This is where humans/policy enter an
otherwise-automated flow.

STAGES: jobs are grouped into ordered stages (build -> test -> security-scan ->
deploy-staging -> deploy-prod); a stage starts only when the previous one passed.

RUNNERS/AGENTS: jobs execute on workers (often ephemeral containers — Day 05).
Isolation + a clean environment per job is why CI results are reproducible.

-----------------------------------------------------------------------------
2. WHEN TO USE IT
-----------------------------------------------------------------------------
- Any team merging to a shared branch: CI keeps main green and catches regressions
  per-commit instead of at release.
- Shipping frequently: CD automates the path to prod with consistent gates.
- Enforcing quality/security policy uniformly (lint, tests, scans, coverage) as
  code, not as human discipline.

-----------------------------------------------------------------------------
3. WHEN NOT TO USE IT  (be honest / nuance)
-----------------------------------------------------------------------------
- Don't gate everything behind a SLOW monolithic pipeline — a 45-minute CI kills
  velocity; parallelize, cache, and run only AFFECTED tests (Day 01).
- Full CONTINUOUS DEPLOYMENT (auto-to-prod) is wrong when a change needs human/
  regulatory sign-off or when you lack the test/rollback safety net — use
  continuous DELIVERY (auto-releasable, manual promote) instead.
- Don't put secrets or long-lived credentials loosely in pipeline config — a
  compromised pipeline is a supply-chain breach.
- Flaky tests in CI are worse than no test: they train the team to ignore red.

-----------------------------------------------------------------------------
4. WHAT TO MONITOR
-----------------------------------------------------------------------------
- PIPELINE DURATION and the CRITICAL PATH (longest job chain) — the ceiling on how
  fast a change can ship; optimize the path, not random jobs.
- SUCCESS RATE and FLAKY-job rate: flakiness erodes trust and hides real failures.
- QUEUE/WAIT time for runners (starved agents stall everything).
- Cache hit rate on the expensive jobs (deps, builds).
- DORA metrics: deployment frequency, lead time for change, change-failure rate,
  MTTR — the industry health signals for a delivery pipeline.
- Time-to-red-then-green on main (how fast a broken build is detected and fixed).

-----------------------------------------------------------------------------
5. INTERVIEW FRAMING
-----------------------------------------------------------------------------
Q: "Walk me through your CI/CD pipeline."
A: A push triggers a job DAG: lint ∥ unit-test ∥ build run in parallel; on green,
   integration tests + security scan; then deploy to staging behind a gate; a
   manual approval promotes to prod (progressive rollout, Day 07). Fail-fast skips
   downstream jobs; caching + affected-test selection keep it minutes, not hours.

Q: "CI vs CD?"
A: CI = build+test every push to keep main green. Continuous DELIVERY = every green
   build is releasable (manual promote); continuous DEPLOYMENT = auto-shipped to
   prod. Delivery keeps a human gate; deployment removes it.

Q: "How do you make a slow pipeline fast?"
A: Parallelize independent jobs, cache dependency/build steps by input hash, run
   ONLY tests affected by the change, and split the critical path. Measure the
   critical path, not average job time.

Q: "How does a bad change get stopped?"
A: Fail-fast: a failed job skips its downstream jobs so a broken build never
   deploys; gates require green tests/approval before promotion; and a bad prod
   deploy is caught by health checks and auto-rolled-back (Day 07).

Q: "Why run jobs in ephemeral containers?"
A: A clean, isolated environment per job makes results reproducible and prevents
   cross-build contamination.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


# =============================================================================
# IN-PROCESS SIMULATION  (a model, NOT real CI/CD)
# =============================================================================
# A Job has a name, deps, an outcome ("pass"/"fail"), and an optional gate that
# must be approved. The runner computes parallel WAVES (jobs whose deps are all
# done), fails fast (a failed dep SKIPS dependents), and blocks on unapproved
# gates. We record run order, statuses, and which jobs were skipped.


@dataclass
class Job:
    name: str
    deps: tuple = ()
    outcome: str = "pass"       # "pass" or "fail" (the job's result when it runs)
    gate: bool = False          # requires approval before it can run


def run_pipeline(jobs: dict, approvals: set | None = None) -> tuple[dict, list]:
    """Run a DAG of jobs. Returns (status, waves): status is {name: status} where
    each status is one of pass/fail/skipped/blocked, and waves is the ordered list
    of parallel execution waves. Independent jobs form parallel WAVES; a failed or
    blocked dependency propagates as 'skipped' to everything downstream."""
    approvals = approvals or set()
    status: dict[str, str] = {}

    def deps_ready(j: Job) -> bool:
        return all(d in status for d in j.deps)

    remaining = dict(jobs)
    waves = []
    while remaining:
        # A WAVE = all jobs whose deps have a status (they can be evaluated now).
        wave = [name for name, j in remaining.items() if deps_ready(j)]
        if not wave:                       # cycle or unreachable -> stop
            for name in remaining:
                status[name] = "skipped"
            break
        waves.append(sorted(wave))
        for name in sorted(wave):
            j = remaining.pop(name)
            # If any dependency didn't pass, this job is SKIPPED (fail-fast).
            if any(status.get(d) != "pass" for d in j.deps):
                status[name] = "skipped"
            elif j.gate and name not in approvals:
                status[name] = "blocked"   # gate not approved -> blocks here
            else:
                status[name] = j.outcome   # actually "run" the job
    return status, waves


# --- pipeline builders ------------------------------------------------------

def sample_pipeline(unit_outcome: str = "pass",
                    prod_gate_approved: bool = True) -> tuple:
    """build -> (lint ∥ unit ∥ ) ; test needs build+unit; deploy_staging needs
    test; deploy_prod needs deploy_staging AND a manual gate."""
    jobs = {
        "build":          Job("build"),
        "lint":           Job("lint"),
        "unit":           Job("unit", outcome=unit_outcome),
        "integration":    Job("integration", deps=("build", "unit")),
        "deploy_staging": Job("deploy_staging", deps=("integration", "lint")),
        "deploy_prod":    Job("deploy_prod", deps=("deploy_staging",), gate=True),
    }
    approvals = {"deploy_prod"} if prod_gate_approved else set()
    return jobs, approvals


# --- Demos ------------------------------------------------------------------

def demo_parallel_waves() -> None:
    print("Demo 1: independent jobs run in parallel WAVES")
    jobs, approvals = sample_pipeline()
    status, waves = run_pipeline(jobs, approvals)
    print(f"  execution waves: {waves}")
    # build, lint, unit have no deps -> they're in the first wave (parallel).
    assert set(waves[0]) == {"build", "lint", "unit"}
    print("  [ok] the runner parallelizes jobs whose deps are satisfied")


def demo_happy_path() -> None:
    print("\nDemo 2: all green + approved gate -> everything deploys")
    jobs, approvals = sample_pipeline(unit_outcome="pass", prod_gate_approved=True)
    status, _ = run_pipeline(jobs, approvals)
    print(f"  statuses: {status}")
    assert all(v == "pass" for v in status.values())
    print("  [ok] green pipeline promotes through staging to prod")


def demo_fail_fast() -> None:
    print("\nDemo 3: fail-fast — a failed test SKIPS everything downstream")
    jobs, approvals = sample_pipeline(unit_outcome="fail")
    status, _ = run_pipeline(jobs, approvals)
    print(f"  statuses: {status}")
    assert status["unit"] == "fail"
    # Everything depending (transitively) on unit is skipped; lint (independent) passes.
    assert status["integration"] == "skipped"
    assert status["deploy_staging"] == "skipped"
    assert status["deploy_prod"] == "skipped"
    assert status["lint"] == "pass"
    print("  [ok] a broken build never reaches deploy; independent jobs still run")


def demo_gate_blocks() -> None:
    print("\nDemo 4: an unapproved gate BLOCKS promotion to prod")
    jobs, approvals = sample_pipeline(unit_outcome="pass", prod_gate_approved=False)
    status, _ = run_pipeline(jobs, approvals)
    print(f"  deploy_staging={status['deploy_staging']}, "
          f"deploy_prod={status['deploy_prod']}")
    assert status["deploy_staging"] == "pass" and status["deploy_prod"] == "blocked"
    print("  [ok] the manual gate holds the change at staging until approved")


def main() -> None:
    demo_parallel_waves()
    demo_happy_path()
    demo_fail_fast()
    demo_gate_blocks()
    print("\nAll demos passed (in-process pipeline runner — not real CI/CD).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A pipeline is a DAG OF JOBS. The runner orders them topologically and runs
#   INDEPENDENT jobs in parallel WAVES to cut wall-clock time.
# - FAIL-FAST: a failed job SKIPS its downstream jobs (a build whose tests failed
#   never deploys); independent jobs still run. This is the safety property.
# - GATES (manual approval / conditions) block a transition until satisfied — where
#   humans/policy enter an automated flow (e.g. "promote to prod").
# - Speed comes from PARALLELISM + CACHING expensive unchanged jobs by input hash +
#   running only AFFECTED tests. Optimize the CRITICAL PATH (longest chain), not
#   average job time.
# - CI = build+test every push (keep main green). Continuous DELIVERY = every green
#   build is releasable behind a manual promote; continuous DEPLOYMENT = auto-to-
#   prod. Jobs run in ephemeral containers for reproducible isolation.
# - Health: pipeline duration + critical path, success/flaky rate, runner queue
#   time, cache hit rate, and the DORA metrics (deploy frequency, lead time,
#   change-failure rate, MTTR).
# =============================================================================


# =============================================================================
# FURTHER READING
# =============================================================================
# - GitHub Actions Docs — Understanding GitHub Actions: workflows, jobs, the
#   `needs` job DAG, and the runners that execute them —
#   https://docs.github.com/en/actions/get-started/understanding-github-actions
# - Martin Fowler — "Continuous Integration": the canonical definition and
#   the practices that keep main green —
#   https://martinfowler.com/articles/continuousIntegration.html
# - Google SRE Book — Release Engineering: builds, branching, and deployment
#   treated as an engineering discipline —
#   https://sre.google/sre-book/release-engineering/
# =============================================================================
