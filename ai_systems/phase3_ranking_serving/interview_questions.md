# Interview Questions — phase3_ranking_serving

_AI/ML Systems Design, Phase 3: Ranking & Serving. Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each._

## Recommendation & ranking (Day 6)

- "Design a recommendation / ranking system for a feed. Walk me through the stages." — Uber (Day 6)
- "Why is ranking a multi-stage funnel? Why not one model over all items?" — Meta/LinkedIn (Day 6)
- "Explain the two-tower model and why it enables ANN retrieval." — Databricks (Day 6)
- "What metric do you optimize for candidate generation vs for the final ranker?" — DE Shaw (Day 6) *(answer: recall@k vs NDCG)*
- "Compute NDCG for this ranking." — Meta (Day 6)
- "What is training-serving skew and how do you avoid it?" — Databricks (Day 6) *(answer: log features at serving time)*
- "Your offline NDCG went up but the online metric didn't move. What happened?" — Uber (Day 6)
- "Design a multi-tenant feature store serving 50K QPS at sub-50ms for online inference." — Databricks (Day 6)
- "Design the feature-store read path: point-in-time correctness for training vs sub-10 ms lookups for serving. Why is one store serving both a trap?" — Uber (Day 6) *(answer: offline needs as-of joins to avoid label leakage; online needs a low-latency KV cache — different access patterns)*
- "A brand-new item has zero interactions, so your two-tower model can't retrieve it. How do you give it a fair shot without hurting everyone's feed?" — Pinterest (Day 6) *(answer: content-tower / metadata embedding + exploration bucket)*
- "Your ranker's strongest feature is click-through rate, computed from logs the ranker itself biased. Name the loop and how you break it." — Netflix (Day 6) *(answer: feedback/position-bias loop → propensity weighting, randomized exploration, position feature)*
- "Offline NDCG and online CTR disagree constantly. Beyond the generic 'metric gap', name two DATA reasons your offline eval is systematically optimistic." — LinkedIn (Day 6) *(answer: selection bias in logged labels; feature/label leakage)*

## Feature stores (Day 6b)

- "Your model regressed online but offline metrics were great. Where do you look first?" — Uber (Day 6b) *(answer: training-serving skew — point-in-time correctness + online/offline parity)*
- "What is point-in-time correctness, and what breaks without it?" — DoorDash (Day 6b) *(answer: as-of join; joining current values leaks the future into training)*
- "Why do you need a feature store rather than just computing features in the training job and again in the service?" — DE Shaw (Day 6b) *(answer: two code paths diverge → skew; define once, serve both)*
- "Walk the online vs offline store split, and how you keep them consistent." — Uber (Day 6b)

## LLM inference & serving (Day 7)

- "Design the serving layer for an LLM feature. What makes it different from serving a normal model?" — Databricks (Day 7)
- "Explain prefill vs decode. Which is compute-bound and which is memory-bandwidth-bound?" — GenAI infra (Day 7)
- "What is the KV cache, why does it dominate GPU memory, and how does it cap concurrency?" — Databricks (Day 7)
- "Static vs continuous batching — which and why? What does it do to tail latency?" — Glean (Day 7)
- "TTFT vs TPOT — which SLO matters for a chat product vs a batch summarization job?" — Databricks (Day 7)
- "You need to serve 2x the traffic on the same GPUs. What levers do you pull?" — GenAI infra (Day 7) *(answer: batching, quantization, spec decoding)*
- "How do you size an LLM deployment — by FLOPs or by something else?" — Databricks (Day 7) *(answer: KV-cache memory)*
- "Design an LLM inference-serving system for millions of requests/sec. Walk through prefill vs decode, the KV cache, continuous batching, and how you size the GPU fleet." — OpenAI (Day 7)
- "Your p99 time-to-first-token is too high under load. What levers do you pull — continuous batching, paged KV cache, speculative decoding, quantization?" — Anthropic (Day 7)
- "How do you serve many models and many tenants on a shared GPU fleet without one workload starving another?" — OpenAI (Day 7)
- "Estimate the cost per token to serve a large model, then design for a 10x traffic increase on a fixed GPU budget." — Anthropic (Day 7)
- "Add speculative decoding to a serving stack — where does the speedup come from, and what breaks if the draft model is poorly matched?" — OpenAI (Day 7)
- "Design an inference batching system: a GPU processes up to 100 inputs per batch and users submit synchronously and wait — how do you map async batch results back to the right waiting caller, and handle the case where no GPU has capacity?" — Anthropic (Day 7)
- "Design distributed search over ~1B documents at ~1M QPS combined with LLM inference: sharding, caching, avoiding hotspots, and optimizing GPU memory." — Anthropic (Day 7)
- "You cache LLM responses to cut cost. What's the cache key, what's the real hit rate for open-ended chat, and where does prefix/KV caching help when exact-match caching can't?" — Anthropic (Day 7)
- "Estimate KV-cache bytes per token for a 70B model, show how that caps concurrency at fixed HBM, then give the one config change that roughly doubles concurrency." — Databricks (Day 7) *(answer: GQA/MQA or quantized KV shrinks bytes-per-token)*

## Semantic caching (Day 7c)

- "The same questions come in a thousand times a day. Cut the cost — what's your cache, and what's the key?" — Perplexity (Day 7c) *(answer: semantic cache keyed on the query embedding, not the string)*
- "What's the danger of a semantic cache, and how do you tune it?" — Glean (Day 7c) *(answer: false hits on merely-similar queries; tune the similarity threshold on a labeled set)*
- "Can you cache a personalized or permission-scoped answer? What breaks if you do it naively?" — Databricks (Day 7c) *(answer: no — scope the key or you leak one user's answer to another)*
- "How do you keep a response cache from serving stale answers after the docs change?" — Glean (Day 7c) *(answer: TTL + event-driven invalidation tied to the grounding chunks)*

## From reported interview experiences (2024–2026)

_Distilled from candidate write-ups on Medium / LeetCode-discuss / Glassdoor / interviewing.io and company engineering blogs. ML-system-design rounds reward the data/serving/eval path, not model math; the follow-up "twist" is the point. Items with ↳ Src: link the specific Medium interview write-up they were traced to._

- "How would you approach predicting ETAs for Uber rides — as an ML system, end to end?" — Uber (Day 6)
  - ↳ Twist: real-time features (live traffic, route, time-of-day, historical segment speeds), a tight serving-latency SLO (maps ETA is latency-critical), and how you monitor/evaluate the model across conditions — rain, surge, a brand-new city.
- "Design a personalized restaurant recommendation system for the Uber Eats home feed." — Uber (Day 6)
  - ↳ Twist: candidate generation → ranking funnel, cold-start for new restaurants and new eaters, low-latency serving, and marketplace constraints — availability, ETA, diversity, fairness, business rules — layered on top of the relevance score.
- "Explain how Uber uses ML for dynamic / surge pricing, then design the system." — Uber (Day 6)
  - ↳ Src: [I Failed Uber's System Design Interview — Every Question They Asked](https://medium.com/@emilyhustlenyc/i-failed-ubers-system-design-interview-last-month-here-s-every-question-they-asked-bdaf1bd6e64b) — verbatim reqs: _"calculate dynamic pricing for every hexagonal zone in a city in near real-time"_ (H3 res-7, GPS pings → Flink supply/demand counters → Redis, multiplier every 30s).
  - ↳ Twist: real-time supply/demand features per H3 hex, and the feedback loop — the price you set changes the demand you then observe, so your training labels are self-influenced.
  - ↳ Twist (reported killer follow-up): _"How do you handle surge across city boundaries where hex zones overlap different regulatory regions?"_ — a global Flink job can't hardcode per-city rules; it needs a per-hex regulatory-rules lookup. The candidate froze here and it sank the loop.
- "What ML system would you build to detect fraudulent activity on Uber in real time?" — Uber (Day 6)
  - ↳ Twist: streaming features, asymmetric costs (blocking a good rider vs paying out a fraudster), and a labeling delay — ground truth arrives days later via chargebacks/disputes.
- "Walk the Michelangelo feature store: offline features on HDFS/parquet via Spark/Hive vs online features in Cassandra keyed by entity + feature name. Where does training-serving skew come from, and how does one feature definition serving both stores prevent it?" — Uber (Day 6b)
- "Design a real-time fraud-detection system: consume Kafka with Spark Structured Streaming, do real-time feature engineering, invoke an MLflow model for inference, and land everything in Delta Lake with ACID guarantees." — Databricks (Day 6)
  - ↳ Twist: cold-start for never-seen cards/accounts, model freshness (hot-reloading a new MLflow version with no downtime), late-arriving / out-of-order events, and exactly-once so a replayed Kafka batch doesn't double-count a velocity feature.
- "Design a real-time risk-decision system for payments — score a transaction inside the authorization path under a hard latency budget." — Stripe (Day 7)
  - ↳ Twist: it's a decision system, not a classifier — a cost-asymmetric threshold, a feedback loop from chargebacks/disputes, and adversaries who adapt to your model, so concept drift is the norm, not an edge case.
- "Serve an LLM feature on a shared GPU fleet that scales toward zero when idle and back up under load — keep cost per token roughly flat as traffic swings 10x." — Databricks (Day 7)
  - ↳ Twist: continuous batching for throughput, a paged/quantized KV cache to cap memory, prompt/KV-cache reuse for repeated prefixes, and autoscaling replicas to actual demand instead of static peak provisioning.
- "Let's say we need to process terabytes of data every 10 minutes. You're using Databricks. How would you design that?" — Databricks (Day 7)
  - ↳ Src: [How I Answered 'Design a Spark Job That Processes TB Every 10 Minutes on Databricks'](https://afroinfotech.medium.com/how-i-answered-design-a-spark-job-that-processes-terabytes-of-data-every-10-minutes-on-d4e25e89f6b2)
  - ↳ Twist: the reported opening that scores is clarify-first — data source (Kafka / Event Hubs / cloud storage), format (JSON / Parquet / CSV), streaming vs batch — before any `spark.read`. It's architecting under a hard TB/10-min latency + throughput budget, not Spark syntax.
  - ↳ Lesson: requirements-gathering earns the first points; jumping to code loses them.
- "Given a list of credit-card transactions (user_id, amount, timestamp), detect suspicious users with more than 3 transactions in a 1-minute window." — Stripe (Day 6)
  - ↳ Src: [Stripe VO — Coding + System Design + Behavioral](https://medium.com/@neat_lava_bear_388/stripe-vo-interview-experience-interview-experience-coding-system-design-behavioral-a7bf34b1abcb)
  - ↳ Twist: brute-force O(n²) over intervals is the trap; the reported interviewer nudge is sliding-window + hashmap → O(n). This is exactly the real-time velocity feature that feeds a fraud score.
  - ↳ Lesson: recognize the sliding-window / velocity pattern behind any "N events in a time window" fraud framing.

## Drill notes

- Ranking (Day 6) and serving (Day 7) are where the systems interviewer probes depth. Have the NDCG math cold and the continuous-batching mechanic (evict finished, admit waiting) in one sentence.
- Always quote LLM latency AT A CONCURRENCY LEVEL — an un-qualified latency number is a tell.
