# Content Authoring Standard (cpp/ track)

Every `.cpp` lesson file in `cpp/fundamentals/` and `cpp/concurrency/` must meet
this bar. It exists because the concurrency track was previously a single
templated file copied 50 times; this standard is what "real content" means here.

The reader is a **strong LeetCode-in-C++ programmer who is a beginner at the
language itself** — comfortable with `vector`/`unordered_map`/`sort`, but new to
ownership, the memory model, and systems idioms. Teach *that* person.

## Hard rules (a file that breaks any of these is not done)

1. **The file must actually implement its titled topic.** A file called
   `day_42_lock_free_stack.cpp` contains a working lock-free stack. The topic
   must live in code, not only in comments or printed strings.
2. **No dead code.** Every function defined is called (directly or transitively)
   from `main()`. No "11 demos defined, 1 called" boilerplate. If you write it,
   the reader runs it.
3. **No generic reused demo set.** Do not copy the `demo_thread / demo_mutex /
   demo_condition / …` block between files. Each file's demos are specific to
   its topic.
4. **No generation artifacts.** Delete any "counterpart to the Python lesson"
   line or similar meta-commentary. The reader is learning C++, not reading
   about how the file was made.
5. **Compiles clean** under `-std=c++20 -Wall -Wextra` with Apple clang / libc++
   (the toolchain in this repo). Prefer portable standard-library facilities.
   If a platform-specific API is used (e.g. POSIX `fork`), guard it with
   `#if defined(__unix__) || defined(__APPLE__)` and provide a portable fallback
   message.
6. **Runs to completion deterministically.** No data races (verify the hot ones
   under `-fsanitize=thread` where feasible), no reliance on `sleep` for
   correctness, no leaks the lesson doesn't explicitly call out as a teaching
   point. Threads are always joined.

## Required shape of a `content/` file

```
// includes (only what's used)

/*
Day NN: <Real Topic Title>
==========================
<2–4 paragraphs of prose that TEACH: the problem this solves, the mental model,
the C++ mechanism, and — where relevant — the HFT/systems angle. Written to the
LeetCode-graduate reader. Define jargon the first time it appears.>

What you will be able to do after this lesson:
    - <concrete capability 1>
    - <concrete capability 2>
    ...

Interview checkpoints:
    - <the exact thing an interviewer probes, phrased as a question you can now answer>
*/

namespace curriculum { /* topic-specific types + demo_*() functions */ }

int main() {
    // banner
    // call EVERY demo, in a teaching order
    // KEY TAKEAWAYS block (numbered, matches what was demonstrated)
}
```

Demos should **show the failure, then the fix** whenever there is one: run the
racy version and print the wrong/torn result, then the synchronized version and
print the correct one. Seeing `expected=40000 actual=39987` teaches more than a
paragraph about data races.

## Required shape of an `exercises/` file

The exercise must make the reader **write code before seeing the answer**.

```
/*
Exercise — Day NN: <Topic>
Problem: <what to implement, precise enough to be testable>
Quiz: Q/A pairs (keep these — they're good)
*/

namespace curriculum {
    // Stubs the reader fills in. Each throws or returns a wrong sentinel and is
    // marked // TODO(you): ...   The surrounding structure is provided.
}

// A test harness of assert()s that FAILS until the stubs are correct.
static void tests() { assert(...); }

int main() { tests(); std::puts("All tests passed."); }
```

Do **not** ship the full working solution inside the exercise file. The
reference solution goes in a sibling `solutions/` file (e.g.
`exercises/../solutions/solution_day_NN.cpp`) that the reader opens deliberately.
The exercise `main()` should fail (assertion) until the reader implements the
stubs.

## Required shape of a `capstone/` file

A capstone integrates the whole week into one non-trivial, correct program with
a real data structure or system (e.g. an actual thread pool, an actual
lock-free library, an actual saga coordinator). Same no-dead-code / compiles /
runs rules. It may leave clearly-marked extension TODOs at the end, but the core
must work.

## Concurrency-specific notes

- Always state, for each shared datum: **which invariant** it has and **which
  primitive** protects it.
- When you use `std::memory_order` other than `seq_cst`, justify it in a comment
  (the acquire/release pairing, the happens-before edge).
- Prefer RAII lock guards (`scoped_lock`, `unique_lock`, `shared_lock`) over
  manual lock/unlock. Show `scoped_lock` for multi-mutex ordering.
- For lock-free code, be honest about **memory reclamation** (the delete-under-
  contention hazard) and **ABA**; don't pretend a naive `delete` is safe.

## Fundamentals-specific notes

- Keep the strong existing style (motivation → topics → demos → KEY TAKEAWAYS).
- The exercises are the thing to fix: convert give-away `solution()` into
  stub+assert form per above.
