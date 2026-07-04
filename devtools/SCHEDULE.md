# Developer Tooling — Study Schedule

**Target loops**: senior SWE and platform/infra rounds (Uber, DE Shaw, Google,
Stripe, Databricks, HashiCorp, Amazon, …) that probe the build/ship toolchain.

**Format**: 7 technology days across 4 phases. Each is a runnable in-process
simulation of the tool's core mechanism + the five-question structure (how it
works / when to use / when NOT / what to monitor / interview framing).

**Language**: Python 3 standard library only. The real tools (Bazel, Terraform,
Docker, Argo) can't run under stdlib, so their mechanisms are simulated and
clearly labeled — the transferable skill is the model and the decision, not the
CLI flags.

---

## How to Use This Curriculum

```
Weekend rhythm:
  Session 1 → read content/day_NN_*.py, RUN it, watch the mechanism.
  Session 2 → do the exercise; rehearse the when/when-not/what-to-monitor answers
              out loud — that is the actual interview.
  Phase end → answer interview_questions.md from cold memory.
```

Each content file is structured as: **How it works → When to use → When NOT to
use → What to monitor → Interview framing → runnable simulation → KEY TAKEAWAYS.**

---

## Fast-Track Order (highest interview-yield first)

1. **Day 1 Bazel** and **Day 5 Docker** — the two most-asked, and they share the
   content-addressed-caching idea.
2. **Day 3 Terraform** — the default IaC answer; plan/apply/state/drift come up
   constantly.
3. **Day 6 CI/CD** and **Day 7 GitOps** — "walk me through your pipeline" and "how
   do you roll back" are near-guaranteed.
4. **Day 2 / Day 4** — Make-vs-content and Pulumi-vs-Terraform for breadth and the
   crisp one-line contrasts.

---

## Phase 1 — Build Systems (Days 1–2)

| Day | Technology | What it covers |
|----|-----------|----------------|
| 1 | Bazel ⭐ | The action DAG, content-addressed cache keys, incremental ripple, hermeticity, remote cache/execution — a runnable build graph |
| 2 | Make / Gradle / Buck | Timestamp vs content staleness, Make's famous stale-build bug, the task graph + build cache, the mtime→content spectrum |

## Phase 2 — Infrastructure as Code (Days 3–4)

| Day | Technology | What it covers |
|----|-----------|----------------|
| 3 | Terraform | Desired state, the plan diff (create/update/replace/delete), dependency-ordered apply, state & locking, drift detection & reconcile |
| 4 | Pulumi / CDK | Infra in a real language, the SAME desired-state engine underneath, components/loops/tests, determinism, the general-language tradeoff |

## Phase 3 — Containers & Packaging (Day 5)

| Day | Technology | What it covers |
|----|-----------|----------------|
| 5 | Docker / OCI | Image layers & the union FS, content-addressed layer cache, instruction ORDER, multi-stage builds, registries, kernel-sharing isolation |

## Phase 4 — CI/CD & Release (Days 6–7)

| Day | Technology | What it covers |
|----|-----------|----------------|
| 6 | CI/CD pipelines | The job DAG, parallel waves, fail-fast, gates, caching/artifacts, CI vs delivery vs deployment, DORA metrics |
| 7 | GitOps & progressive delivery | The reconcile loop (pull-based, self-healing), canary vs blue/green vs rolling, automated analysis, auto-rollback |

---

## What this track deliberately leaves external

- **The actual CLIs and config syntax** (`BUILD` files, HCL, Dockerfiles, GitHub
  Actions YAML) — learn the exact syntax on the tool your target firm uses; the
  models here transfer to all of them.
- **Deep Kubernetes** — the runtime/orchestration layer lives in `infra/`
  (Phase 5); this track covers the tools that build and ship onto it.
- **Vendor-specific operational tuning** (remote-execution farm sizing, Terraform
  provider quirks, registry GC policy) — operational depth for a specific stack.
