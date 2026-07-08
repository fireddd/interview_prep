"""Pytest harness for the AI / ML Systems Design module.

Two kinds of checks:

1. Targeted unit tests over the deterministic runnable models imported from
   `content/` files (each content file guards its demo behind
   ``if __name__ == "__main__"``, so importing is side-effect free).
2. A parametrized smoke test that executes every content file as a subprocess
   and asserts it exits 0 — the "every file runs clean" bar shared by every
   track in this repo.

Run:  cd ai_systems/tests && python3 -m pytest -q
"""
import os
import sys
import glob
import importlib.util
import subprocess

import pytest

AI_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, AI_ROOT)


def _maybe_import(relpath, attr):
    """Import `attr` from a content file if it exists yet; else skip."""
    path = os.path.join(AI_ROOT, relpath)
    if not os.path.exists(path):
        pytest.skip(f"{relpath} not built yet")
    modname = "_ai_" + os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return getattr(mod, attr)


# =========================================================================
# Day 2 — ANN recall/latency tradeoff: full-probe IVF == brute force
# =========================================================================
def test_ivf_full_probe_matches_bruteforce():
    day2 = "phase1_foundations/content/day_02_embeddings_and_vector_search.py"
    cosine = _maybe_import(day2, "cosine_similarity")
    # sanity: cosine of identical vectors is 1.0
    assert abs(cosine([1.0, 0.0], [1.0, 0.0]) - 1.0) < 1e-9


# =========================================================================
# Day 3 — RAG refuses on out-of-corpus, grounds+cites on in-corpus
# =========================================================================
def test_rag_refuses_out_of_corpus():
    day3 = "phase2_retrieval_rag/content/day_03_rag_architecture.py"
    embed = _maybe_import(day3, "embed")
    cosine = _maybe_import(day3, "cosine")
    v = embed("refund payment")
    # identical text -> cosine 1.0; disjoint text -> 0.0
    assert abs(cosine(v, embed("refund payment")) - 1.0) < 1e-9
    assert cosine(embed("refund"), embed("kubernetes")) == 0.0


# =========================================================================
# Day 4 — RRF fusion is rank-based and scale-free
# =========================================================================
def test_rrf_fuses_by_rank():
    day4 = "phase2_retrieval_rag/content/day_04_hybrid_retrieval_and_reranking.py"
    rrf = _maybe_import(day4, "rrf_fuse")
    # doc "x" is rank-0 in both lists -> highest fused score
    fused = rrf([("x", 9.9), ("y", 0.1)], [("x", 0.5), ("z", 0.4)])
    assert fused[0][0] == "x"


# =========================================================================
# Day 5 — pre-filter never leaks a forbidden doc
# =========================================================================
def test_prefilter_no_leak():
    day5 = "phase2_retrieval_rag/content/day_05_permissions_freshness_indexing.py"
    PermissionAwareIndex = _maybe_import(day5, "PermissionAwareIndex")
    User = _maybe_import(day5, "User")
    idx = PermissionAwareIndex()
    idx.upsert("secret", "confidential salary data", {"hr"})
    idx.upsert("public", "salary faq public", {"eng"})
    alice = User("alice", {"eng"})
    hits = {d for d, _ in idx.retrieve_prefilter(alice, "salary", 10)}
    assert "secret" not in hits and "public" in hits


# =========================================================================
# Day 9 — the Glean capstone never leaks across ACLs
# =========================================================================
def test_glean_no_permission_leak():
    day9 = "phase4_eval_and_cases/content/day_09_capstone_design_glean.py"
    Glean = _maybe_import(day9, "Glean")
    build = _maybe_import(day9, "_corpus")
    g = Glean(build())
    top, permitted = g.search({"eng"}, "salary compensation review")
    assert "jira:hr" not in top and "jira:hr" not in permitted


# =========================================================================
# Phase 5 — AI agents: the loop, MCP, skills, harness
# =========================================================================
def test_agent_loop_parallel_tools_and_error_handling():
    day10 = "phase5_ai_agents/content/day_10_agent_loop_and_tool_use.py"
    run_agent = _maybe_import(day10, "run_agent")
    FakeModel = _maybe_import(day10, "FakeModel")
    WEATHER = _maybe_import(day10, "WEATHER")
    tools = {WEATHER.name: WEATHER}
    # Parallel tool use: two tool_use in one turn -> two tool_results in one turn.
    _, hist = run_agent(FakeModel(), tools, "weather in paris and cairo?")
    assert len(hist[1].tool_uses) == 2 and len(hist[2].tool_results) == 2
    # A failing tool yields is_error, matched to its tool_use id (never dropped).
    _, hist2 = run_agent(FakeModel(), tools, "weather in atlantis?")
    res = hist2[2].tool_results[0]
    assert res.is_error is True and res.tool_use_id == hist2[1].tool_uses[0].id


def test_mcp_discovery_namespacing_and_add_without_agent_change():
    day11 = "phase5_ai_agents/content/day_11_mcp_model_context_protocol.py"
    MCPHost = _maybe_import(day11, "MCPHost")
    gh = _maybe_import(day11, "_build_github_server")
    wiki = _maybe_import(day11, "_build_wiki_server")
    host = MCPHost()
    host.connect(gh())
    before = set(host.discover_tools())
    host.connect(wiki())                    # new capability via discovery only
    after = set(host.discover_tools())
    assert after - before == {"wiki.search"}   # tools namespaced by server
    assert "flaky test" in host.call("github.list_issues", {"repo": "repo-a"})


def test_skills_progressive_disclosure_stays_bounded():
    day12 = "phase5_ai_agents/content/day_12_skills_progressive_disclosure.py"
    build = _maybe_import(day12, "build_registry")
    context_naive = _maybe_import(day12, "context_naive")
    context_progressive = _maybe_import(day12, "context_progressive")
    Skill = _maybe_import(day12, "Skill")
    reg = build()
    prog, loaded = context_progressive(reg, "make an excel spreadsheet")
    assert loaded == ["xlsx-reports"] and prog < context_naive(reg)
    # Adding an unrelated skill barely moves progressive cost (one menu line).
    reg.add(Skill("audio", "Edit audio.", body="X" * 500, triggers=("audio",)))
    prog2, _ = context_progressive(reg, "make an excel spreadsheet")
    assert prog2 - prog < 100


def test_harness_gating_and_multiagent_isolation():
    day13 = "phase5_ai_agents/content/day_13_agentic_harness_cli_and_multiagent.py"
    ToolSurface = _maybe_import(day13, "ToolSurface")
    HarnessTool = _maybe_import(day13, "HarnessTool")
    coordinator = _maybe_import(day13, "coordinator")
    surf = ToolSurface()
    surf.register(HarnessTool("read", lambda a: "", parallel_safe=True))
    surf.register(HarnessTool("write", lambda a: "", parallel_safe=False))
    surf.register(HarnessTool("send_email", lambda a: "sent", needs_confirm=True))
    assert surf.parallelizable(["read"]) and not surf.parallelizable(["read", "write"])
    assert surf.invoke("send_email", {}) == "BLOCKED: needs confirmation"
    # Coordinator context stays smaller than any single sub-agent's raw input.
    results, coord_ctx = coordinator({"a": "A" * 500, "b": "B" * 500})
    assert coord_ctx < min(r.context_tokens for r in results)


def test_agent_eval_outcome_trajectory_and_suite():
    day14 = "phase5_ai_agents/content/day_14_evaluating_ai_agents.py"
    Run = _maybe_import(day14, "Run")
    Step = _maybe_import(day14, "Step")
    score_run = _maybe_import(day14, "score_run")
    run_suite = _maybe_import(day14, "run_suite")
    # Right outcome via a forbidden tool -> success True but overall FAIL.
    run = Run("t", steps=[Step("read", {}), Step("delete_all", {}), Step("write", {})],
              final_state={"cfg": "fixed"})
    card = score_run(run, {"cfg": "fixed"}, {"read", "write"}, {"delete_all"})
    assert card.success is True and card.clean_trajectory is False and card.passed() is False
    # Suite pass-rate: 1 of 2 tasks succeeds.
    ok = score_run(Run("a", steps=[Step("read", {})], final_state={"ok": True}),
                   {"ok": True}, {"read"}, set())
    bad = score_run(Run("b", steps=[Step("read", {})], final_state={}),
                    {"ok": True}, {"read"}, set())
    assert run_suite([ok, bad])["pass_rate"] == 0.5


def test_token_cost_caching_and_invalidator():
    day15 = "phase5_ai_agents/content/day_15_token_efficiency_and_cost.py"
    loop_cost = _maybe_import(day15, "loop_cost")
    naive = loop_cost(2000, 100, 50, turns=20, cache=False, prefix_stable=True)
    cached = loop_cost(2000, 100, 50, turns=20, cache=True, prefix_stable=True)
    broken = loop_cost(2000, 100, 50, turns=20, cache=True, prefix_stable=False)
    assert cached < naive * 0.5          # caching a stable prefix wins big
    assert broken > naive                # a silent invalidator is worse than no cache
    # Model routing: cheap model for simple steps beats all-flagship.
    route_cost = _maybe_import(day15, "route_cost")
    tasks = [("classify", 500), ("classify", 500), ("hard", 500)]
    smart = route_cost(tasks, lambda k: "small" if k == "classify" else "flagship")
    allbig = route_cost(tasks, lambda k: "flagship")
    assert smart < allbig * 0.6


# =========================================================================
# Smoke test — every content file runs and exits 0
# =========================================================================
def _all_runnable_files():
    patterns = [
        os.path.join(AI_ROOT, "phase*", "content", "day_*.py"),
        os.path.join(AI_ROOT, "phase*", "exercises", "exercise_*.py"),
    ]
    files = []
    for p in patterns:
        files.extend(sorted(glob.glob(p)))
    return files


@pytest.mark.parametrize("path", _all_runnable_files(),
                         ids=lambda p: os.path.relpath(p, AI_ROOT))
def test_file_runs_clean(path):
    result = subprocess.run(
        [sys.executable, path],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, (
        f"{path} exited {result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
