"""Pytest harness for the Devtools (Build · IaC · Containers · CI/CD) module.

Two kinds of checks, mirroring the other tracks:

1. Targeted unit tests over deterministic helpers imported from `content/` files.
   Every content file guards its demo behind ``if __name__ == "__main__"``, so
   importing a module is side-effect free.
2. A parametrized smoke test that runs every content/exercise file as a subprocess
   and asserts it exits 0 — the "every file runs clean" bar.

Run:  cd devtools/tests && python3 -m pytest -q
"""
import os
import sys
import glob
import importlib.util
import subprocess

import pytest

DEVTOOLS_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, DEVTOOLS_ROOT)


def _load(relpath, mod_name):
    path = os.path.join(DEVTOOLS_ROOT, relpath)
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


# =========================================================================
# Targeted unit tests — Phase 1 (build systems)
# =========================================================================
_bazel = _load("phase1_build_systems/content/day_01_bazel.py", "_dt_bazel")
_make = _load("phase1_build_systems/content/day_02_make_gradle_buck.py", "_dt_make")


def test_bazel_incremental_ripple_and_cache():
    ws = _bazel.sample_workspace()
    ws.build("//app:server")
    ws.reset_run()
    # No change -> all cache hits.
    ws.build("//app:server")
    assert ws.built_this_run == [] and len(ws.cache_hits) == 4
    # Edit a leaf lib -> only it and its dependent rebuild; siblings cached.
    ws.reset_run()
    ws.targets["//lib:auth"].sources["auth.py"] = "v2"
    ws.build("//app:server")
    assert sorted(ws.built_this_run) == ["//app:server", "//lib:auth"]
    assert sorted(ws.cache_hits) == ["//lib:base", "//lib:util"]


def test_make_timestamp_bug_vs_content():
    # Restored older file (mtime 4 < target 10) with different content:
    # Make wrongly reports "not stale"; the content model catches the change.
    assert _make.make_is_stale(10, [4]) is False
    recorded = _make.content_key(["new"], "cc")
    assert _make.content_is_stale(recorded, ["old-different"], "cc") is True
    # A flag change (same mtimes) is missed by Make, caught by content.
    rec = _make.content_key(["src"], "cc -O0")
    assert _make.content_is_stale(rec, ["src"], "cc -O2") is True


# =========================================================================
# Targeted unit tests — Phase 2 (infrastructure as code)
# =========================================================================
_tf = _load("phase2_infrastructure_as_code/content/day_03_terraform.py", "_dt_tf")
_pulumi = _load("phase2_infrastructure_as_code/content/day_04_pulumi_cdk.py", "_dt_pulumi")


def test_terraform_plan_update_replace_and_drift():
    config, state, world = _tf.base_config(), {}, {}
    _tf.apply(config, state, world)
    assert _tf.plan(config, state) == []                 # idempotent
    # Immutable cidr change on the subnet forces a replace.
    config["subnet"] = _tf.Resource(
        "subnet", {"cidr": "10.0.9.0/24", "vpc": "vpc"},
        immutable=("cidr",), deps=("vpc",))
    assert ("replace", "subnet") in _tf.plan(config, state)
    # Out-of-band edit is detected as drift.
    world["server"]["size"] = "xlarge"
    assert _tf.detect_drift(state, world) == ["server"]


def test_pulumi_program_builds_same_graph():
    stack = _pulumi.Stack()
    _pulumi.web_service(stack, "api", replicas=3)
    desired = stack.desired()
    assert desired["api-svc"]["deps"] == ("api-lb",)
    # The graph feeds the same diff engine: bump replicas -> update.
    state = {n: {"attrs": d["attrs"]} for n, d in desired.items()}
    stack2 = _pulumi.Stack(); _pulumi.web_service(stack2, "api", replicas=5)
    assert ("update", "api-svc") in _pulumi.diff(stack2.desired(), state)


# =========================================================================
# Targeted unit tests — Phase 3 (containers)
# =========================================================================
_docker = _load("phase3_containers_packaging/content/day_05_docker.py", "_dt_docker")


def test_docker_layer_order_controls_cache():
    Instruction = _docker.Instruction
    def good(app):
        return [Instruction("FROM", "python:3.12"),
                Instruction("COPY", "requirements.txt", "reqs"),
                Instruction("RUN", "pip install", "reqs"),
                Instruction("COPY", ". .", app)]
    cache = set()
    _docker.build(good("app-v1"), cache)
    res = _docker.build(good("app-v2"), cache)
    # Deps-first: only the app-source layer rebuilds; pip stays cached.
    assert res.built == [3] and res.cached == [0, 1, 2]


# =========================================================================
# Targeted unit tests — Phase 4 (CI/CD & release)
# =========================================================================
_ci = _load("phase4_cicd_release/content/day_06_cicd_pipelines.py", "_dt_ci")
_gitops = _load("phase4_cicd_release/content/day_07_gitops_progressive_delivery.py", "_dt_gitops")


def test_pipeline_fail_fast_and_gate():
    jobs, approvals = _ci.sample_pipeline(unit_outcome="fail")
    status, _ = _ci.run_pipeline(jobs, approvals)
    assert status["integration"] == "skipped" and status["deploy_prod"] == "skipped"
    assert status["lint"] == "pass"                      # independent job still runs
    # Unapproved gate blocks prod.
    jobs, _ = _ci.sample_pipeline(prod_gate_approved=False)
    status, _ = _ci.run_pipeline(jobs, set())
    assert status["deploy_staging"] == "pass" and status["deploy_prod"] == "blocked"


def test_gitops_self_heal_and_canary_rollback():
    desired = {"app": "v2", "replicas": 3}
    actual = dict(desired); actual["replicas"] = 1
    _gitops.reconcile(desired, actual)
    assert actual["replicas"] == 3                       # drift corrected
    # Canary breaching at 25% rolls back to the old version.
    res = _gitops.canary_rollout("v1", "v2", [5, 25, 50, 100],
                                 health=lambda v, p: p < 25)
    assert res.outcome == "rolled_back" and res.final_version == "v1"


# =========================================================================
# Smoke test — every content/exercise file runs and exits 0
# =========================================================================
def _all_runnable_files():
    patterns = [
        os.path.join(DEVTOOLS_ROOT, "phase*", "content", "day_*.py"),
        os.path.join(DEVTOOLS_ROOT, "phase*", "exercises", "exercise_*.py"),
    ]
    files = []
    for p in patterns:
        files.extend(sorted(glob.glob(p)))
    return files


@pytest.mark.parametrize("path", _all_runnable_files(),
                         ids=lambda p: os.path.relpath(p, DEVTOOLS_ROOT))
def test_file_runs_clean(path):
    result = subprocess.run(
        [sys.executable, path],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, (
        f"{path} exited {result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
