# Pop Quiz — DevTools, Phase 2: Infrastructure as Code

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a technology's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech infrastructure_as_code`

<!-- FORMAT: `## Technology — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Technology` + number. -->

## Terraform — `day_03_terraform.py`
1. What does "desired-state reconciliation" mean, and how does `terraform plan` figure out what to change?
2. What are the three things a plan diffs, and what is each one?
3. Name the five plan actions, and say what triggers each (create / update / replace / delete / no-op).
4. What forces a REPLACE (destroy+create) instead of an update-in-place?
5. What is the state file, why is it dangerous, and how should teams protect it?
6. What is drift, and how does Terraform handle it?
7. Why is re-applying an unchanged config a no-op, and what property is that?
8. Terraform vs Ansible — what layer does each own?

## Pulumi / CDK — `day_04_pulumi_cdk.py`
1. Pulumi/CDK vs Terraform — what is ACTUALLY different, and what is the same?
2. What does running a Pulumi/CDK program produce, and how does that feed the engine?
3. How are dependency edges captured in Pulumi/CDK, versus HCL's `depends_on`?
4. What does using a real programming language buy you over HCL?
5. What does that power cost you (the honest downside)?
6. Does CDK have its own engine? Contrast with Pulumi.
7. Why must a Pulumi/CDK program be DETERMINISTIC, and what breaks if it isn't?
8. When should you prefer HCL's declarative flatness over infra-as-real-code?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## Terraform
1. You DECLARE the infrastructure you want (desired state) and the tool figures out
   the create/update/delete steps to make reality match — you write the
   destination, it derives the path. `terraform plan` computes those steps by
   DIFFING your config against what it last recorded and a refresh of reality; it
   never asks you for imperative steps.
2. CONFIG (desired) — what your code says should exist; STATE (last-applied) —
   Terraform's own record of what it created (the state file); and the REAL WORLD
   (refresh) — what the provider says actually exists right now. The plan is the
   diff of these turned into actions.
3. CREATE (in config, not in state); UPDATE in place (in both, mutable attrs
   differ); REPLACE (an IMMUTABLE attr changed — destroy then recreate); DELETE (in
   state, not in config); NO-OP (identical, nothing to do).
4. An IMMUTABLE attribute changing — a name, region, or certain ids that can't be
   edited in place. Terraform must destroy and recreate the resource. Mutable
   attributes update in place.
5. State maps config resources to real resource ids and caches their last-known
   attrs — it's the source of truth for WHAT Terraform manages/owns. Lose or corrupt
   it and Terraform forgets what it owns. Keep it REMOTE (e.g. S3), ENCRYPTED (it can
   contain plaintext secrets), and LOCKED (e.g. DynamoDB) so two concurrent applies
   can't clobber each other.
6. Drift is a managed resource changed OUTSIDE Terraform (a console click), so the
   real world no longer matches state. `plan` refreshes and shows the divergence as
   a proposed change back toward config; `apply` reconciles the world back to
   desired. That continuous pull-to-desired-state is the whole value proposition.
7. Because the plan is DIFF-BASED and DECLARATIVE: after the first apply, config ==
   state == world, so a second plan finds no differences and proposes zero changes.
   That is IDEMPOTENCE — running it again is safe and always converges.
8. Terraform PROVISIONS infrastructure declaratively (create the VM, the network,
   the load balancer); Ansible/Chef/Puppet CONFIGURE inside a running box
   imperatively (install nginx, edit files). Different layers — don't use Terraform
   for in-instance config management.

## Pulumi / CDK
1. The FRONTEND LANGUAGE, not the model. Pulumi/CDK let you build the desired-state
   resource graph in a REAL language (Python/TypeScript/Go/C#) instead of HCL. The
   ENGINE is the same in spirit: it still diffs desired vs state vs world and does
   plan/apply/drift exactly like Terraform. You changed the syntax, not the model.
2. Running the PROGRAM REGISTERS resources with the engine — a `for` loop or a
   component instantiated N times each register nodes. The accumulated nodes ARE the
   desired resource graph, which the engine then diffs against state and the world to
   build and apply a plan.
3. By normal variable references: you pass one resource's OUTPUT (a value known only
   after create) into another resource's input, and the engine records the edge — no
   explicit `depends_on` needed. HCL captures the same edges through interpolation
   references, but Pulumi/CDK do it with plain language values.
4. Native LOOPS and CONDITIONALS (no HCL count/for_each contortions), ABSTRACTION
   (wrap a pattern like "a web service" in a class/component and instantiate it many
   times), REUSE via packages, UNIT TESTS of infra logic with normal test tools, and
   sharing types/logic with your application code.
5. A Turing-complete language invites NON-DETERMINISTIC or SIDE-EFFECTING code into
   what should be a declarative description, and a program is HARDER to review than a
   flat HCL diff (easier to build leaky abstractions). And you did NOT escape state,
   drift, or locking — that model and its risks are identical.
6. No — CDK SYNTHESIZES CloudFormation and lets THAT engine apply it. Pulumi has its
   OWN engine and state backend. Either way it's the same desired-state idea:
   program -> resource graph -> plan/apply.
7. Because the engine assumes the SAME program + inputs yields the SAME graph. If the
   program is non-deterministic (reads the clock, a random value, an external call),
   a plan can propose changes when nothing actually changed — a phantom diff — or
   accidentally fan out resources. Keep the description deterministic.
8. Simple, mostly-static infra: HCL's declarative flatness is EASIER to read, lint,
   and review than a program, and the abstraction power is wasted. Also when the org
   already has deep Terraform module investment, or a team that would abuse the
   general language to embed imperative logic in what must stay declarative.
