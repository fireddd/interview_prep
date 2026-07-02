#!/usr/bin/env python3
"""
Timed C++ Interview Coding Drills (HFT low-latency)
===================================================

Cross-curriculum supplement, and the C++ analog of leetcode_concurrency.py. The
problems below are the exact "implement this in C++" questions that low-latency
HFT shops (HRT, Jump, Optiver/IMC, Citadel Securities, Tower, Headlands, Flow
Traders) run in the coding round: a lock-free SPSC ring, an ITCH binary parser,
a limit order book, a spinlock, an object pool, an LRU cache, a Treiber stack.
Reading a reference once is not enough -- you must be able to WRITE a correct,
warning-clean, self-checking solution cold, under a clock.

For each problem there are two standalone C++ files in cpp_drills/:
    <name>_stub.cpp      -- scaffolding with the core left as // TODO(you). It
                            COMPILES but its assert-based tests() FAIL until you
                            implement it.
    <name>_solution.cpp  -- the correct reference. Compiles clean and prints
                            "All tests passed."
Each file is self-contained: its own main() + a static tests() of asserts. Only
portable Apple-clang-17 / libc++ / C++20 facilities are used.

Usage
-----
    # See the problem list, how to practice, and smoke-test every solution:
    python3 cpp_interview_coding.py

    # From code:
    >>> from cpp_interview_coding import validate, PROBLEMS, run_timed_set
    >>> validate("spsc_ring", which="solution")   # True  (reference passes)
    >>> validate("spsc_ring", which="stub")        # False (stub fails until you fill it in)
    >>> run_timed_set(["spsc_ring", "order_book"]) # timed practice loop

Practice loop: open <name>_stub.cpp, implement the TODO(you) parts, then
    validate("<name>", which="stub")
returns True once you compile clean AND print "All tests passed." Beat the
target_minutes for each problem.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DRILLS = os.path.join(HERE, "cpp_drills")

# The pass sentinel every solution prints on success.
PASS_SENTINEL = "All tests passed."

# Compile flags shared by every drill (matches each file's header comment).
CXX_FLAGS = ["-std=c++20", "-Wall", "-Wextra", "-O2", "-pthread"]


PROBLEMS = {
    "spsc_ring": {
        "title": "Lock-free SPSC ring buffer",
        "stub_path": os.path.join(DRILLS, "spsc_ring_stub.cpp"),
        "solution_path": os.path.join(DRILLS, "spsc_ring_solution.cpp"),
        "difficulty": "medium",
        "firms": ["HRT", "Jump", "Citadel Securities", "Optiver/IMC", "Tower"],
        "target_minutes": 10,
    },
    "itch_parser": {
        "title": "NASDAQ-ITCH Add Order binary parser (big-endian)",
        "stub_path": os.path.join(DRILLS, "itch_parser_stub.cpp"),
        "solution_path": os.path.join(DRILLS, "itch_parser_solution.cpp"),
        "difficulty": "medium",
        "firms": ["Jump", "HRT", "Flow Traders", "Optiver/IMC", "Headlands"],
        "target_minutes": 12,
    },
    "order_book": {
        "title": "Price-level limit order book (add/cancel/modify, BBO)",
        "stub_path": os.path.join(DRILLS, "order_book_stub.cpp"),
        "solution_path": os.path.join(DRILLS, "order_book_solution.cpp"),
        "difficulty": "hard",
        "firms": ["Optiver/IMC", "Citadel Securities", "Tower", "HRT", "Flow Traders"],
        "target_minutes": 20,
    },
    "ttas_spinlock": {
        "title": "Test-and-test-and-set spinlock",
        "stub_path": os.path.join(DRILLS, "ttas_spinlock_stub.cpp"),
        "solution_path": os.path.join(DRILLS, "ttas_spinlock_solution.cpp"),
        "difficulty": "easy",
        "firms": ["HRT", "Jump", "Citadel Securities", "Headlands"],
        "target_minutes": 8,
    },
    "object_pool": {
        "title": "Fixed-size free-list object pool (no malloc on hot path)",
        "stub_path": os.path.join(DRILLS, "object_pool_stub.cpp"),
        "solution_path": os.path.join(DRILLS, "object_pool_solution.cpp"),
        "difficulty": "medium",
        "firms": ["Optiver/IMC", "Tower", "Jump", "Citadel Securities"],
        "target_minutes": 12,
    },
    "lru_cache": {
        "title": "O(1) get/put LRU cache",
        "stub_path": os.path.join(DRILLS, "lru_cache_stub.cpp"),
        "solution_path": os.path.join(DRILLS, "lru_cache_solution.cpp"),
        "difficulty": "medium",
        "firms": ["HRT", "Citadel Securities", "Tower", "Optiver/IMC"],
        "target_minutes": 15,
    },
    "treiber_stack": {
        "title": "Lock-free (Treiber) stack",
        "stub_path": os.path.join(DRILLS, "treiber_stack_stub.cpp"),
        "solution_path": os.path.join(DRILLS, "treiber_stack_solution.cpp"),
        "difficulty": "hard",
        "firms": ["HRT", "Jump", "Citadel Securities", "Headlands"],
        "target_minutes": 15,
    },
}


def detect_compiler():
    """Return a C++ compiler command (clang++ preferred), or None if none found."""
    for cc in ("clang++", "g++", "c++"):
        path = shutil.which(cc)
        if path:
            return path
    return None


def _run(cmd, timeout):
    """Run a command, returning (returncode, combined_output). -1 rc on timeout."""
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout.decode("utf-8", "replace") if exc.stdout else ""
        return -1, out + "\n[TIMEOUT]"


def validate(problem_id, which="solution", verbose=True, compiler=None):
    """Compile cpp_drills/<name>_<which>.cpp and run it.

    Returns True iff it compiles cleanly AND the program prints the pass
    sentinel ("All tests passed."). `which` is "stub" or "solution".

    A stub is EXPECTED to fail (its tests() asserts fire until you implement the
    TODOs); validate() reports that clearly and returns False for it.
    """
    if problem_id not in PROBLEMS:
        raise KeyError(f"unknown problem '{problem_id}'; options: {', '.join(PROBLEMS)}")
    p = PROBLEMS[problem_id]
    src = p["stub_path"] if which == "stub" else p["solution_path"]
    cc = compiler or detect_compiler()
    tag = f"{problem_id} [{which}]"
    if cc is None:
        if verbose:
            print(f"  {tag}: NO C++ COMPILER FOUND (install clang++ or g++)")
        return False
    if not os.path.exists(src):
        if verbose:
            print(f"  {tag}: MISSING SOURCE {src}")
        return False

    tmpdir = tempfile.mkdtemp(prefix="cppdrill_")
    binpath = os.path.join(tmpdir, problem_id)
    try:
        rc, out = _run([cc, *CXX_FLAGS, src, "-o", binpath], timeout=60)
        warned = bool(out.strip())
        if rc != 0:
            if verbose:
                print(f"  {tag}: COMPILE FAILED")
                for line in out.strip().splitlines()[:6]:
                    print(f"      {line}")
            return False
        if warned:
            # Zero-warning bar: report but continue to run.
            if verbose:
                print(f"  {tag}: compiled WITH WARNINGS (should be zero):")
                for line in out.strip().splitlines()[:4]:
                    print(f"      {line}")
        rc, out = _run([binpath], timeout=60)
        passed = (rc == 0) and (PASS_SENTINEL in out)
        if verbose:
            if passed and not warned:
                print(f"  {tag}: PASS")
            elif passed and warned:
                print(f"  {tag}: PASS (but had warnings)")
            elif rc == -1:
                print(f"  {tag}: TIMEOUT (a spin loop was not bounded?)")
            else:
                last = out.strip().splitlines()[-1] if out.strip() else "(no output)"
                if which == "stub":
                    print(f"  {tag}: FAILS as expected until implemented -- {last}")
                else:
                    print(f"  {tag}: FAIL -- {last}")
        return passed
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def list_problems():
    print("C++ interview coding drills (open the *_stub.cpp, implement, validate):")
    print("-" * 74)
    for pid, p in PROBLEMS.items():
        firms = ", ".join(p["firms"][:4])
        print(f"  {pid:<15} {p['title']}")
        print(f"  {'':<15} {p['difficulty']:<7} target {p['target_minutes']:>2} min "
              f"| {firms}")
    print("-" * 74)
    print("Files live in: cpp_drills/<name>_stub.cpp  and  <name>_solution.cpp")


def run_timed_set(ids=None, target_minutes_each=None, compiler=None):
    """Timed practice: for each problem, open its stub, implement it, then this
    validates + scores you against the target.

    This is interactive: it waits (input) for you to finish each stub, then
    compiles and runs YOUR stub file. Point your editor at the stub path it
    prints. EOF (no TTY) skips waiting and just validates whatever is on disk.
    """
    ids = ids or list(PROBLEMS)
    cc = compiler or detect_compiler()
    if cc is None:
        print("No C++ compiler found (clang++ or g++). Install one and retry.")
        return
    print("=" * 74)
    print("TIMED C++ CODING SET")
    print(f"Compiler: {cc}")
    print("=" * 74)
    passed = 0
    for pid in ids:
        p = PROBLEMS[pid]
        target = target_minutes_each or p["target_minutes"]
        print(f"\nPROBLEM: {pid} -- {p['title']}")
        print(f"  difficulty {p['difficulty']} | firms: {', '.join(p['firms'])}")
        print(f"  edit: {p['stub_path']}")
        print(f"  goal: implement the TODO(you) parts so tests() prints "
              f"'{PASS_SENTINEL}'")
        print(f"  target: <= {target} min")
        t0 = time.perf_counter()
        try:
            input("  [implement the stub in your editor, then press Enter to grade] ")
        except EOFError:
            print("  (no TTY -- grading the stub file as-is)")
        elapsed = (time.perf_counter() - t0) / 60.0
        ok = validate(pid, which="stub", compiler=cc)
        verdict = "PASS" if ok else "not yet"
        under = "under" if elapsed <= target else "OVER"
        print(f"  -> {verdict} in {elapsed:.1f} min ({under} the {target} min target)")
        passed += ok
    print("\n" + "=" * 74)
    print(f"{passed}/{len(ids)} implemented and passing.")
    print("Re-run until every stub passes cold, within target, with zero warnings.")
    print("=" * 74)


def smoke_test_solutions(compiler=None):
    """Compile+run every reference solution; report pass/fail. Returns count passed."""
    cc = compiler or detect_compiler()
    print("Smoke-testing reference solutions "
          f"({'compiler: ' + cc if cc else 'NO COMPILER'}):")
    if cc is None:
        print("  No C++ compiler found (clang++ or g++). Install one to run drills.")
        return 0
    passed = 0
    t0 = time.perf_counter()
    for pid in PROBLEMS:
        passed += validate(pid, which="solution", compiler=cc)
    dt = time.perf_counter() - t0
    print("-" * 74)
    print(f"{passed}/{len(PROBLEMS)} reference solutions pass "
          f"(compiled clean + '{PASS_SENTINEL}') in {dt:.1f}s")
    return passed


if __name__ == "__main__":
    print(__doc__.split("Usage")[0].strip())
    print()
    list_problems()
    print()
    n = smoke_test_solutions()
    print()
    print("To practice: open a *_stub.cpp, implement the TODO(you) parts, then")
    print("  >>> from cpp_interview_coding import validate, run_timed_set")
    print("  >>> validate('spsc_ring', which='stub')   # True once you finish it")
    print("  >>> run_timed_set()                         # timed, scored loop")
    sys.exit(0 if n == len(PROBLEMS) else 1)
