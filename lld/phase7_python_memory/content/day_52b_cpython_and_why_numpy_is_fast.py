"""
=============================================================================
MODULE 7.x: CPython & Why NumPy Beats Python Loops
=============================================================================

GOAL: Understand what CPython actually is, WHY pure-Python loops are slow, and
WHY NumPy vectorization is fast. This is one of the most common performance
questions for data / ML / quant roles ("why is NumPy faster than a for loop?"),
and it builds directly on the boxing/contiguity ideas from day_52 (allocation
internals) and day_53 (array.array vs list).

Everything here is runnable with the STANDARD LIBRARY only (dis, timeit,
sys, array). NumPy is third-party, so where we mention it the code is
illustrative (commented) — we don't import it in this stdlib-only module.

=============================================================================
1. WHAT IS CPYTHON?
=============================================================================

"Python" is a LANGUAGE SPECIFICATION. "CPython" is the reference
IMPLEMENTATION of that spec, written in C — it's the `python3` binary almost
everyone runs. When people say "Python is slow," they almost always mean
"CPython's execution model has per-operation overhead."

How CPython runs your code:
    source .py  --compile-->  BYTECODE (.pyc)  --run by-->  the interpreter's
                                                            eval loop (a big C
                                                            switch over opcodes)

Other implementations of the SAME language exist:
    - PyPy       — a JIT compiler; often 5-50x faster on pure-Python loops.
    - Jython     — runs on the JVM.        - IronPython — runs on .NET.
    - GraalPy    — runs on GraalVM.
So "Python vs CPython": Python is the language; CPython is the default engine.

The consequence that drives everything below: in CPython every value is a
heap-allocated PyObject ("boxed"), and every operation goes through the
interpreter's dispatch plus a runtime type check. Use `dis` to SEE the bytecode
the eval loop must execute (see DEMO 1).

=============================================================================
2. WHY PURE-PYTHON LOOPS ARE SLOW
=============================================================================

For EACH element, a Python loop pays overhead that a compiled language doesn't:

  - Bytecode dispatch: the eval loop decodes and executes several opcodes per
    iteration (LOAD, BINARY_OP, STORE, compare, jump...).
  - Dynamic typing: every operation re-checks the operand types at runtime
    (is this an int? a float? does it define __add__?).
  - Boxing: each int/float is a FULL PyObject on the heap (~28 bytes for a small
    int), not a raw machine value. A Python `list` of numbers is an array of
    POINTERS to these scattered objects.
  - Pointer chasing: following those pointers to scattered heap objects causes
    CPU cache misses.
  - The GIL: CPU-bound pure-Python threads can't run in parallel, so you can't
    even thread your way out of it (see the concurrency track).

DEMO 2 times a sum-of-squares over N numbers written as a Python loop, and
DEMO 3 shows the boxing cost with sys.getsizeof.

=============================================================================
3. WHY NUMPY IS FASTER
=============================================================================

A NumPy array is NOT a list of boxed PyObjects. It stores raw C values
CONTIGUOUSLY — e.g. a single flat buffer of float64 machine numbers:

    Python list [1, 2, 3]:   [ptr]->PyInt(1)   [ptr]->PyInt(2)   [ptr]->PyInt(3)
                              (pointers to scattered, boxed objects)

    NumPy array([1,2,3]):    [ 1 | 2 | 3 ]     (raw int64s, packed, contiguous)

So a vectorized operation like `arr * 2` or `a + b`:
  - runs ONE tight C loop over the whole buffer — the type is checked ONCE up
    front, not once per element;
  - does NO per-element bytecode dispatch and NO boxing/unboxing;
  - walks contiguous memory, which is cache-friendly, and the C loop can use
    SIMD (many elements per CPU instruction) — and BLAS for linear algebra;
  - releases the GIL during the C loop, so it doesn't block other threads.

=> `arr + 1` over a million elements is ONE C loop; the pure-Python equivalent
   is a million interpreter iterations. That's the 10-100x gap.

Illustrative (NumPy is third-party — NOT run here):
    # import numpy as np
    # a = np.arange(1_000_000)
    # b = a * 2            # one vectorized C loop, no Python-level iteration
    # (a * a).sum()        # vectorized multiply + C reduction

STDLIB HALFWAY HOUSE: `array.array` (day_53) already stores contiguous C values
(so it's compact), but it has NO vectorized operations — you still iterate in
Python, so you still pay the loop overhead. NumPy's win is the CONTIGUOUS BUFFER
*plus* the C-level vectorized ops. DEMO 4 makes the array.array vs list memory
point concrete.

=============================================================================
4. INTERVIEW FRAMING
=============================================================================

Q: "Why is NumPy faster than a Python for loop?"
   Not just "because C is faster." The real answer: NumPy stores data as a
   contiguous, UNBOXED C array and runs a SINGLE vectorized C loop over it, so
   it AVOIDS the per-element Python overhead — bytecode dispatch, runtime type
   checks, and boxing — and gets cache-friendly access + SIMD, with the GIL
   released.

Q: "When does NumPy NOT help?"
   - Branchy, non-vectorizable per-element logic (can't express it as array ops).
   - Tiny arrays (the fixed setup cost dominates).
   - I/O-bound work (CPU wasn't the bottleneck).

Related: this is exactly why pandas / Polars / Spark / DB engines vectorize, and
why ML/quant hot paths avoid Python-level loops. It's the same lesson as
day_53's array.array vs list, taken one step further with vectorized C ops.
"""

import array
import dis
import sys
import timeit


# --- DEMO 1: what bytecode does the eval loop run for one add? ---

def _add(a, b):
    return a + b


def demo_bytecode():
    print("DEMO 1: the bytecode CPython's eval loop executes for `a + b`")
    dis.dis(_add)
    print("  Each opcode above is decoded + executed by the interpreter loop,")
    print("  and BINARY_OP re-checks operand types at RUNTIME.\n")


# --- DEMO 2: pure-Python loop vs a contiguous typed array ---

def sum_squares_loop(n):
    """Pure-Python loop: pays interpreter + boxing overhead per element."""
    total = 0
    for i in range(n):
        total += i * i
    return total


def demo_loop_cost():
    print("DEMO 2: timing a pure-Python sum-of-squares loop")
    n = 100_000
    t = timeit.timeit(lambda: sum_squares_loop(n), number=20)
    print(f"  sum_squares_loop({n:,}) x20  -> {t:.3f}s total")
    print("  Every iteration: LOAD/BINARY_OP/STORE dispatch + a type check +")
    print("  boxed-int allocations. NumPy would do this as one C reduction.\n")


# --- DEMO 3: boxing — a Python int is a whole heap object ---

def demo_boxing():
    print("DEMO 3: boxing — small ints are full PyObjects, not raw machine ints")
    print(f"  sys.getsizeof(0)          = {sys.getsizeof(0)} bytes (a PyObject)")
    print(f"  sys.getsizeof(2**64)      = {sys.getsizeof(2**64)} bytes")
    print("  A C int64 is 8 bytes. A Python list of ints also stores 8-byte")
    print("  POINTERS to these separate heap objects -> pointer chasing.\n")


# --- DEMO 4: contiguous typed array vs list of boxed objects (memory) ---

def demo_contiguous():
    print("DEMO 4: array.array (contiguous C values) vs list (boxed + pointers)")
    n = 100_000
    lst = list(range(n))
    arr = array.array("q", range(n))   # 'q' = signed 8-byte C ints, packed
    # list: the list's own buffer PLUS a separate PyInt object per element.
    list_total = sys.getsizeof(lst) + sum(sys.getsizeof(x) for x in lst)
    arr_total = sys.getsizeof(arr)     # one contiguous C buffer
    print(f"  list of {n:,} ints  ~ {list_total:,} bytes (buffer + boxed ints)")
    print(f"  array('q', ...)     ~ {arr_total:,} bytes (one contiguous buffer)")
    print("  NumPy is like array.array for memory, but ALSO gives vectorized C")
    print("  ops over that buffer — which is where the speed comes from.\n")


if __name__ == "__main__":
    demo_bytecode()
    demo_loop_cost()
    demo_boxing()
    demo_contiguous()
    print("[OK] day_52b: CPython execution model + why NumPy vectorization wins.")
