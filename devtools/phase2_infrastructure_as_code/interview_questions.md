# Interview Questions — phase2_infrastructure_as_code

_Devtools curriculum, Phase 2 (Infrastructure as Code). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each. Lean into the operational answers ("what forces a replace", "how do you protect state") — that is what these rounds test._

## Terraform (Day 03)

- "How does `terraform plan` know what to create, change, or destroy?" — HashiCorp (Day 03)
- "Update-in-place vs replace — what forces a destroy-and-recreate?" — Uber (Day 03)
- "What is the state file, why is it dangerous, and how do you protect it in a team?" — Stripe (Day 03)
- "What is drift, and walk me through how Terraform detects and reconciles it." — HashiCorp (Day 03)
- "A plan proposes to destroy a production database. What do you do, and how do you prevent this in CI?" — generic SRE (Day 03)
- "Terraform vs Ansible — which layer does each own?" — generic platform (Day 03)
- "When is Terraform the WRONG tool for a change you need to make?" — Uber (Day 03)
- "Two engineers run `apply` at the same time. What stops them from corrupting state, and what does the second one experience?" — HashiCorp (Day 03)
- "An apply fails halfway — three of five resources created. What's in state now, and is re-running safe?" — Stripe (Day 03)
- "You renamed a resource in code and the plan wants to destroy-and-recreate it. Why, and how do you rename it without an outage?" — Datadog (Day 03)

## Pulumi / CDK (Day 04)

- "Pulumi/CDK vs Terraform — what's actually different, the engine or the language?" — Pulumi (Day 04)
- "Why would a Python `for` loop beat HCL `for_each` for building infra?" — AWS (Day 04)
- "What's the risk of writing infrastructure in a general-purpose language?" — Pulumi (Day 04)
- "How are dependencies between resources captured in a Pulumi/CDK program?" — AWS (Day 04)
- "Does CDK have its own engine? What actually applies the change?" — AWS (Day 04)
- "Your IaC program plans phantom changes on a re-run with no edits. What's wrong?" — generic platform (Day 04)
- "When is HCL's declarative flatness actually the better choice?" — Pulumi (Day 04)
- "A Pulumi resource's `arn` is a promise, not a string. Why can't you branch on it with a plain `if`, and how do you actually consume it?" — Pulumi (Day 04)
- "How do you unit-test that a Pulumi/CDK program produces the right resource graph WITHOUT deploying anything?" — Snowflake (Day 04)
- "Give me one concrete line of Python in a Pulumi program that makes two runs of the same code plan different infrastructure." — Airbnb (Day 04)
