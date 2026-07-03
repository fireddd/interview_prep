# Interview Questions — phase4_orchestration

_Infrastructure curriculum. Firm-attributed questions for this phase. Firm labels
are representative of the firm's STYLE, not verbatim; day numbers point to the
prep file. Lean operational: "what do you alert on", "when would you pick X over Y"._

## Temporal / durable execution (Day 11)

- "Explain durable execution. How does a Temporal workflow survive a worker crash without checkpointing its state as a blob?" — Uber (Day 11)
- "Why must workflow code be deterministic? Give three things that are banned inside a workflow function and where each belongs instead." — Uber (Day 11)
- "Walk me through the replay mechanism. What is the event history and what exactly happens when a worker picks up a workflow task?" — Stripe (Day 11)
- "Where do you draw the line between a workflow and an activity, and why do retries and timeouts live on the activity?" — Netflix (Day 11)
- "What is a NonDeterministicError, what typically causes one after a deploy, and how do you change workflow code safely for in-flight executions?" — Coinbase (Day 11)
- "What metric pages you at 3am for a healthy Temporal deployment, and why does a rising task-queue schedule-to-start latency mean every workflow is silently stalling?" — Datadog (Day 11)
- "How would you model an order-fulfillment saga (charge, wait for warehouse, ship, compensate) as a Temporal workflow? Show the happy path and the compensation." — Uber (Day 11)
- "What is sticky execution / the workflow cache, and what does a high cache-eviction rate cost you operationally?" — Snap (Day 11)
- "Signals vs Queries vs Updates — define each and say which are recorded in history." — Stripe (Day 11)

## Airflow / batch pipelines (Day 12)

- "Why must Airflow tasks be idempotent, and how do you make a task that loads a warehouse partition idempotent?" — Airbnb (Day 12)
- "What is logical_date / execution_date, and why must a task key off it instead of datetime.now()?" — Airbnb (Day 12)
- "Explain how a backfill works and why it only produces correct output if tasks are idempotent." — Robinhood (Day 12)
- "The scheduler heartbeat is the first thing you alert on. Why — what fails silently if the scheduler stops beating?" — Stripe (Day 12)
- "Compare the Local, Celery, and Kubernetes executors. When would you pick each?" — Lyft (Day 12)
- "A DAG file is slowing down the whole deployment's scheduling. What's the likely cause and what do you monitor?" — Databricks (Day 12)
- "Why should XComs only carry small values, and what do you pass between tasks for a large dataset instead?" — Reddit (Day 12)
- "A sensor is holding a worker slot for hours ('sensor deadlock'). What's happening and how do you fix it?" — Astronomer (Day 12)
- "What do you put on an Airflow dashboard? Name five signals and what each tells you." — Snap (Day 12)

## Orchestration patterns / decision (Day 13)

- "Temporal vs Airflow in one sentence each. Give a workload that clearly belongs to each and one that belongs to neither." — Amazon (Day 13)
- "You need to orchestrate a long-running process that blocks on a human approval for days, with compensation on failure. Pick a tool and justify why NOT the others." — DoorDash (Day 13)
- "When is 'just use cron + a queue' the right answer, and when is it a trap you should have graduated off of?" — Stripe (Day 13)
- "Saga vs two-phase commit: what does each trade away, and what is the single hardest thing to monitor about a saga in production?" — Amazon (Day 13)
- "When would you reach for AWS Step Functions over Temporal, and what are the anti-patterns / limits that would push you back to Temporal?" — Amazon (Day 13)
- "Design the orchestration for a food-delivery order lifecycle (place, assign courier, wait for pickup, deliver, settle payment). Which orchestrator, what compensations, and what do you alert on?" — DoorDash (Day 13)
- "Streaming fraud scoring keeps getting proposed as an 'orchestration' problem. Why is that the wrong framing and what tool actually fits?" — Netflix (Day 13)
- "A team runs nightly ETL, a long-running onboarding workflow, and hourly cache refreshes. Would you standardize on one orchestrator or run several? Defend your answer." — Databricks (Day 13)
