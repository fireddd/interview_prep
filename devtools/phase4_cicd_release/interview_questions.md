# Interview Questions — phase4_cicd_release

_Devtools curriculum, Phase 4 (CI/CD & Release). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each. Lean into the operational answers ("how is a bad change stopped", "how do you roll back") — that is what these rounds test._

## CI/CD Pipelines (Day 06)

- "A commit lands — walk me through everything that runs before it reaches prod." — generic backend (Day 06)
- "CI vs continuous delivery vs continuous deployment — draw the lines." — generic platform (Day 06)
- "Your pipeline takes 45 minutes. How do you make it fast without dropping coverage?" — Uber (Day 06)
- "How does a bad change get STOPPED before it deploys?" — generic backend (Day 06)
- "What is a gate, and where do humans/policy enter an automated pipeline?" — generic infra (Day 06)
- "Why run each job in an ephemeral container?" — generic platform (Day 06)
- "Which metrics tell you the pipeline is healthy? (Hint: DORA.)" — generic SRE (Day 06)

## GitOps & Progressive Delivery (Day 07)

- "What is GitOps, and why is the controller pull-based instead of push?" — Intuit/Argo (Day 07)
- "Walk me through a canary rollout and the decision at each step." — generic platform (Day 07)
- "Canary vs blue/green vs rolling — when do you pick each?" — Uber (Day 07)
- "How does GitOps self-heal, and how do you roll back?" — Intuit/Argo (Day 07)
- "When does a canary NOT work? What do you do about database schema changes?" — generic SRE (Day 07)
- "Your canary auto-promoted a broken release. What was wrong with your setup?" — generic platform (Day 07)
- "How do you limit the blast radius of a bad deploy?" — Uber (Day 07)
