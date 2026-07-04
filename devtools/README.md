# Developer Tooling — Build · Infrastructure-as-Code · Containers · CI/CD

A hands-on tour of the **engineering-workflow tools** senior SWE and platform
interviews expect you to know by name and by tradeoff — build systems (Bazel,
Make/Gradle/Buck), Infrastructure-as-Code (Terraform, Pulumi/CDK), containers
(Docker/OCI), and the release pipeline (CI/CD, GitOps & progressive delivery).

Where `infra/` teaches the **runtime** data-platform building blocks (Kafka,
Flink, Kubernetes) and `system_design/` teaches how systems fit together, this
track teaches the **tools that build, package, and ship** those systems — and,
just as importantly, when NOT to reach for each and what breaks in production.

## A recurring idea you'll see across the track

Three of these tools are the *same mechanism* wearing different clothes, and
noticing that is a senior-level signal:

- **Content-addressed caching**: Bazel hashes an action's inputs; Docker hashes a
  layer's inputs; both skip work when the hash is unchanged and both invalidate
  everything "downstream" of a change. (Days 01, 05.)
- **Desired-state reconciliation**: Terraform, Pulumi/CDK, and GitOps controllers
  all diff a declared *desired* state against *actual* state and converge — the
  difference is the frontend language and whether reconciliation is one-shot or
  continuous. (Days 03, 04, 07.)

## Every lesson answers the five questions an interviewer actually asks

For each technology, the content file is structured around exactly what a strong
candidate can speak to:

1. **How it works** — the core architecture and mechanism (not marketing).
2. **When to use it** — the workloads it's the right tool for.
3. **When NOT to use it** — the anti-patterns and what to use instead.
4. **What to monitor** — the health signals (cache hit rate, drift, canary
   analysis, DORA metrics).
5. **Interview framing** — the questions asked and the crisp answers.

Plus a small **runnable in-process simulation** of the core mechanism — a
content-addressed build DAG, a Terraform-style plan/apply reconciler, Docker layer
cache invalidation, a CI job-DAG runner with fail-fast and gates, a GitOps
reconcile loop with a canary rollout — clearly labeled as a simulation, following
the repo's `infra/` and `lld/` convention. Python can't run Bazel or Terraform,
but it can run the *idea* so it sticks.

## Layout

```
devtools/
  phase1_build_systems/          # Days 1-2  — Bazel, Make/Gradle/Buck
  phase2_infrastructure_as_code/ # Days 3-4  — Terraform, Pulumi/CDK
  phase3_containers_packaging/   # Day 5     — Docker/OCI, layers, multi-stage
  phase4_cicd_release/           # Days 6-7  — CI/CD pipelines, GitOps & progressive delivery
  tests/                         # pytest harness (unit tests on the sims + "every file runs" smoke test)
  SCHEDULE.md  PROGRESS.md
```

## How to use it

```
Per lesson:
  1. Read content/day_NN_*.py, then RUN it and watch the mechanism work.
  2. Do exercises/exercise_day_NN.py — answer the "when would you (not) use this"
     and "what would you monitor" prompts before revealing the reference.
  3. At the end of a phase, answer interview_questions.md from cold memory.
```

Run anything directly:

```bash
cd devtools/phase1_build_systems/content && python3 day_01_bazel.py
cd devtools/tests && python3 -m pytest -q
```

## Why this matters for the loop

"You used Bazel — what actually goes in the cache key, and what breaks it?" is a
real question. So is "walk me through a `terraform plan`", "why did a one-line
change rebuild my whole Docker image", and "how does a canary rollout decide to
promote or roll back?" These are **operational maturity** signals: they separate
someone who *ran* the toolchain from someone who only used it. This track is built
to make you fluent in exactly those conversations.

See [`SCHEDULE.md`](SCHEDULE.md) and [`PROGRESS.md`](PROGRESS.md).
