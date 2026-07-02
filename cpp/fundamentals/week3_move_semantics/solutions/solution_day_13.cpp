#include <cassert>
#include <cstdio>
#include <utility>

/*
Solution - Day 13: Copy Elision, RVO, and NRVO
==============================================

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

// Prvalue return: guaranteed elision, zero moves.
inline Probe build_good() {
    return Probe{};
}

// Casting the local return to an xvalue defeats elision, forcing one move --
// exactly what `return std::move(p)` does (written as a static_cast to keep the
// compiler's -Wpessimizing-move quiet, since the pessimization is intentional).
inline Probe build_bad() {
    Probe p;
    return static_cast<Probe&&>(p);
}

}  // namespace practice


static void tests() {
    using practice::Probe;

    practice::reset();
    { auto p = practice::build_good(); (void)p; }
    assert(Probe::ctors == 1);
    assert(Probe::copies == 0);
    assert(Probe::moves == 0);

    practice::reset();
    { auto p = practice::build_bad(); (void)p; }
    assert(Probe::ctors == 1);
    assert(Probe::copies == 0);
    assert(Probe::moves == 1);
}


int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
