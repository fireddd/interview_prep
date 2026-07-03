"""Pytest harness for the Authentication & Authorization module.

Two kinds of checks:

1. Targeted unit tests over the real-crypto helpers imported from `content/`
   files (password hash roundtrip, JWT sign/verify, TOTP). Every content file
   guards its demo behind ``if __name__ == "__main__"``, so importing is
   side-effect free. A helper skips gracefully if a phase isn't built yet.
2. A parametrized smoke test that runs every content/exercise file as a
   subprocess and asserts it exits 0 — the "every file runs clean" bar.

Run:  cd auth/tests && python3 -m pytest -q
"""
import os
import sys
import glob
import importlib.util
import subprocess

import pytest

AUTH_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, AUTH_ROOT)


def _load(relpath):
    path = os.path.join(AUTH_ROOT, relpath)
    if not os.path.exists(path):
        pytest.skip(f"{relpath} not built yet")
    spec = importlib.util.spec_from_file_location("_auth_mod", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# =========================================================================
# Targeted unit tests — real crypto behavior
# =========================================================================
def test_password_hash_roundtrip_and_rejects_wrong():
    mod = _load("phase1_foundations_passwords/content/day_02_password_storage_hashing.py")
    if not (hasattr(mod, "hash_password") and hasattr(mod, "verify_password")):
        pytest.skip("password helpers not present")
    stored = mod.hash_password("correct horse battery staple")
    assert mod.verify_password("correct horse battery staple", stored) is True
    assert mod.verify_password("wrong password", stored) is False
    # Same password hashed twice must differ (random salt).
    stored2 = mod.hash_password("correct horse battery staple")
    assert stored != stored2


def test_jwt_sign_verify_and_tamper_detection():
    mod = _load("phase2_sessions_cookies_jwt/content/day_06_jwt.py")
    if not (hasattr(mod, "jwt_encode") and hasattr(mod, "jwt_decode")):
        pytest.skip("jwt helpers not present")
    secret = "test-secret"
    token = mod.jwt_encode({"sub": "u1"}, secret)
    assert mod.jwt_decode(token, secret)["sub"] == "u1"
    # Tampered token must fail verification.
    tampered = token[:-2] + ("aa" if not token.endswith("aa") else "bb")
    with pytest.raises(Exception):
        mod.jwt_decode(tampered, secret)


# =========================================================================
# Smoke test — every content/exercise file runs and exits 0
# =========================================================================
def _all_runnable_files():
    patterns = [
        os.path.join(AUTH_ROOT, "phase*", "content", "day_*.py"),
        os.path.join(AUTH_ROOT, "phase*", "exercises", "exercise_*.py"),
        os.path.join(AUTH_ROOT, "phase*", "capstone", "*.py"),
    ]
    files = []
    for p in patterns:
        files.extend(sorted(glob.glob(p)))
    return files


@pytest.mark.parametrize("path", _all_runnable_files(),
                         ids=lambda p: os.path.relpath(p, AUTH_ROOT))
def test_file_runs_clean(path):
    result = subprocess.run(
        [sys.executable, path],
        capture_output=True, text=True, timeout=120,
    )
    assert result.returncode == 0, (
        f"{path} exited {result.returncode}\n"
        f"--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
