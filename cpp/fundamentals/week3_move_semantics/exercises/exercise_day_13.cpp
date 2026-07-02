#include <cassert>
#include <cstdio>
#include <utility>

/*
Exercise - Day 13: Copy Elision, RVO, and NRVO
==============================================

Task:
    Probe counts every construction/copy/move. Implement:
      * build_good(): return a prvalue so guaranteed elision applies and ZERO
        moves occur (one ctor, no copies, no moves).
      * build_bad(): reproduce the `return std::move(local)` pessimization so
        exactly ONE extra move happens.
    tests() asserts the exact move counts, so the stubs (which do the opposite)
    will abort until fixed.

Quiz:
Q1: Since C++17, is elision of a returned prvalue guaranteed or optional?
A1: guaranteed -- the object is constructed directly in the caller's storage,
    and no copy/move ctor need even be accessible.

Q2: Is NRVO (eliding a named local return) guaranteed?
A2: no, it is permitted but optional; a move may occur if the compiler declines.

Q3: Why is `return std::move(local)` an anti-pattern?
A3: it makes the return an xvalue (not a prvalue), disabling guaranteed elision
    and NRVO, so it forces a move that would otherwise have been elided.
*/


namespace practice {

struct Probe {
    static int copies, moves, ctors;
    Probe()                 { ++ctors; }
    Probe(const Probe&)     { ++copies; }
    Probe(Probe&&) noexcept { ++moves; }
};
int Probe::copies = 0;
int Probe::moves  = 0;
int Probe::ctors  = 0;

inline void reset() { Probe::copies = Probe::moves = Probe::ctors = 0; }

// TODO(you): return a prvalue temporary directly so elision is guaranteed and
// no move happens. This stub casts a local to an xvalue (like std::move), which
// forces a move -- wrong. (static_cast is used instead of std::move only to keep
// -Wpessimizing-move quiet in this deliberately-wrong stub.)
inline Probe build_good() {
    Probe p;
    return static_cast<Probe&&>(p);
}

// TODO(you): return a named local wrapped in std::move to force the extra move.
// This stub returns a prvalue (elided, zero moves) instead -- wrong.
inline Probe build_bad() {
    return Probe{};
}

}  // namespace practice


static void tests() {
    using practice::Probe;

    // build_good: guaranteed elision of a prvalue return => no copies, no moves.
    practice::reset();
    { auto p = practice::build_good(); (void)p; }
    assert(Probe::ctors == 1);
    assert(Probe::copies == 0);
    assert(Probe::moves == 0);          // fails if build_good uses std::move

    // build_bad: `return std::move(local)` defeats elision => exactly one move.
    practice::reset();
    { auto p = practice::build_bad(); (void)p; }
    assert(Probe::ctors == 1);
    assert(Probe::copies == 0);
    assert(Probe::moves == 1);          // fails if build_bad returns a prvalue
}


int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
