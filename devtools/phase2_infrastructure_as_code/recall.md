# Recall — Phase 2: Infrastructure as Code

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track devtools/phase2_infrastructure_as_code`.

## Day 03 — Terraform
- Q: What is "desired-state reconciliation," and what does the tool derive versus
     what you write?
  A: You DECLARE the infrastructure you want (the destination); the tool derives the
     create/update/delete STEPS to make reality match. Declarative, not imperative —
     you never write the steps. `terraform plan` computes them by diffing your config
     against its records and reality.
- Q: What three things does a plan diff, and what is each?
  A: CONFIG (desired — what your code says should exist), STATE (last-applied —
     Terraform's record of what it created, the state file), and the REAL WORLD
     (refresh — what the provider says exists now). The plan is that diff turned into
     ordered actions.
- Q: Name the plan actions and what triggers each.
  A: CREATE (in config, not state); UPDATE in place (in both, mutable attrs differ);
     REPLACE (an IMMUTABLE attr changed — destroy then recreate); DELETE (in state,
     not config); NO-OP (identical). Applied in dependency order (reverse on destroy).
- Q: What forces a replace instead of an update?
  A: An IMMUTABLE attribute changing (name, region, some ids) — it can't be edited in
     place, so Terraform destroys and recreates. Mutable attributes update in place.
- Q: What is the state file and why is it dangerous?
  A: It maps config resources to real ids and caches their attrs — the source of
     truth for what Terraform MANAGES/owns. Lose it and Terraform forgets what it
     owns; it can also hold plaintext secrets. Keep it REMOTE, ENCRYPTED, and LOCKED
     so concurrent applies can't corrupt it.
- Q: What is drift and how does Terraform handle it?
  A: A managed resource changed OUTSIDE Terraform (a console click), so world !=
     state. `plan` refreshes and shows the divergence; `apply` reconciles the world
     back to config. That continuous pull-to-desired-state is the core value.
- Q: Why is re-applying an unchanged config a no-op?
  A: Because the plan is diff-based and declarative: after the first apply, config ==
     state == world, so the next plan finds no differences and proposes zero changes.
     That is IDEMPOTENCE — always safe to re-run, always converges.
- Q: Terraform vs Ansible — which layer?
  A: Terraform PROVISIONS infra declaratively (create the VM/network/LB); Ansible
     CONFIGURES inside a running box imperatively (install nginx, edit files).
     Different layers — don't use Terraform for in-instance config management.

## Day 04 — Pulumi / CDK
- Q: Pulumi/CDK vs Terraform — what's actually different, and what's the same?
  A: The FRONTEND LANGUAGE changes (a real language — Python/TS/Go — instead of
     HCL); the ENGINE is the same in spirit: it still diffs desired vs state vs world
     and does plan/apply/drift. You changed the syntax, not the model — and did NOT
     escape state, drift, or locking.
- Q: What does running the program produce, and how does it feed the engine?
  A: Running the PROGRAM registers resources (a `for` loop, a component called N
     times), and the accumulated nodes ARE the desired resource graph. The engine
     diffs that graph against state and the world to build and apply a plan — the
     same desired-state pipeline as Terraform.
- Q: How are dependency edges captured, versus HCL's depends_on?
  A: By normal variable references — pass one resource's OUTPUT (a value known only
     after create) into another's input, and the engine records the edge. No explicit
     `depends_on` needed; it falls out of the program's data flow.
- Q: What does a real language buy you over HCL?
  A: Native LOOPS/CONDITIONALS (no count/for_each contortions), ABSTRACTION (wrap a
     pattern in a class/component and reuse it), UNIT-TESTABLE infra with normal test
     tools, packages for reuse, and sharing types/logic with app code.
- Q: What's the cost of infra-as-real-code?
  A: A Turing-complete language invites NON-DETERMINISTIC / side-effecting code into
     a declarative description, and a program is harder to review than a flat diff
     (leaky abstractions are easy). The state/drift/locking risks are unchanged.
- Q: Does CDK have its own engine? What about Pulumi?
  A: No — CDK SYNTHESIZES CloudFormation and lets that engine apply it. Pulumi has
     its OWN engine and state backend. Same desired-state idea either way: program ->
     graph -> plan/apply.
- Q: Why must the program be deterministic?
  A: The engine assumes the same program + inputs yields the same graph. Non-
     deterministic logic (clock, randomness, external calls) produces a PHANTOM diff
     — a plan that changes when nothing changed — or accidental resource fan-out.
     Keep the description deterministic.
- Q: When is HCL the better choice?
  A: Simple, mostly-static infra where declarative flatness is easier to read, lint,
     and review, and the abstraction power is wasted; when the org has deep Terraform
     module investment; or when a team would abuse the general language to embed
     imperative logic in what must stay declarative.
