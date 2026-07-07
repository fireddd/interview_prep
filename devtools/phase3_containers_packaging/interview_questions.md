# Interview Questions — phase3_containers_packaging

_Devtools curriculum, Phase 3 (Containers & Packaging). Firm-attributed questions are representative of the firm's STYLE, not verbatim; day numbers point to the prep file that arms you for each. Lean into the operational answers ("why did the whole image rebuild", "how do you shrink it") — that is what these rounds test._

## Docker & OCI (Day 05)

- "Why did a one-line application change rebuild my entire image, and how do you fix it?" — Docker (Day 05)
- "What is a layer, physically? How do images share storage?" — generic backend (Day 05)
- "State the layer cache rule: a change to layer N invalidates what?" — Docker (Day 05)
- "My image is 1.8GB. Walk me through getting it to ~50MB." — generic platform (Day 05)
- "Explain a multi-stage build and exactly what ends up in the final image." — Docker (Day 05)
- "Do containers isolate like VMs? What would you use for untrusted multi-tenant code?" — generic security (Day 05)
- "What does a registry store, and what does a `docker pull` actually download?" — Docker (Day 05)
- "How do you order a Dockerfile for the best build-cache hit rate?" — generic backend (Day 05)
- "Namespaces and cgroups both 'isolate' a container. Which does which, and which one stops it from eating all the host's RAM?" — Google (Day 05)
- "You `RUN rm -rf` a 500MB file in a later layer but the image didn't shrink. Why, and how do you actually remove it?" — Datadog (Day 05)
- "Two `docker pull myimage:latest` a week apart give different bytes. How is that possible, and how do you pin for reproducibility?" — Netflix (Day 05)
- "Your `docker build` is slow before any instruction runs, and a secret ended up in the image. What is the build context doing, and how do you fix both?" — Cloudflare (Day 05)
- "Distroless has no shell. Your container crash-loops in prod — how do you debug it with no `sh` to exec into?" — Snowflake (Day 05)
- "Your container ignores SIGTERM and takes 30s to die on every deploy. What's wrong with how the process was started?" — Uber (Day 05)
- "A teammate did `COPY .env` then deleted it in the next instruction. Is the secret gone? How should build-time secrets be handled?" — Stripe (Day 05)
- "The same Dockerfile built today and last month produced different dependency versions. Why isn't a Dockerfile reproducible, and what makes it so?" — Amazon (Day 05)
- "By default the process in a container runs as root. Why is that a host-security problem, and what's the fix?" — Meta (Day 05)
- "Where do writes go in a running container, and what happens to them when the container is removed?" — Confluent (Day 05)
- "In CI the Docker daemon is fresh every run, so you reinstall all dependencies even when the manifest didn't change. How do layer caching and BuildKit cache mounts fix that?" — LinkedIn (Day 05)
- "One image tag runs on both arm64 laptops and amd64 servers. What does the registry actually store to make that single tag work?" — Databricks (Day 05)
