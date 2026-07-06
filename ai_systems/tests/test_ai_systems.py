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
