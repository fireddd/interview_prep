#include <iostream>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 13: Copy Elision, RVO, and NRVO
==============================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: Since C++17, is elision of a returned prvalue guaranteed or optional?
A1: guaranteed -- the object is constructed directly in the caller's storage,
    and no copy/move ctor need even be accessible

Q2: Is NRVO (eliding a named local return) guaranteed?
A2: no, it is permitted but optional; a move may occur if the compiler declines

Q3: Why is `return std::move(local)` an anti-pattern?
A3: it makes the return an xvalue (not a prvalue), disabling guaranteed elision
    and NRVO, so it forces a move that would otherwise have been elided
*/


namespace curriculum {

struct Probe {
    static int copies, moves, ctors;
    Probe()                 { ++ctors; }
    Probe(const Probe&)     { ++copies; }
    Probe(Probe&&) noexcept { ++moves; }
};
int Probe::copies = 0;
int Probe::moves  = 0;
int Probe::ctors  = 0;

void reset() { Probe::copies = Probe::moves = Probe::ctors = 0; }

Probe make_prvalue()      { return Probe{}; }        // guaranteed elision
Probe make_named()        { Probe p; return p; }     // NRVO candidate
Probe make_named_moved()  { Probe p; return std::move(p); } // pessimized

void solution_demo() {
    std::cout << "Reference solution: count constructions per return style\n";
    reset(); { Probe p = make_prvalue(); (void)p; }
    std::cout << "  prvalue: ctors=" << Probe::ctors << " moves=" << Probe::moves << '\n';
    reset(); { Probe p = make_named(); (void)p; }
    std::cout << "  named:   ctors=" << Probe::ctors << " moves=" << Probe::moves << '\n';
    reset(); { Probe p = make_named_moved(); (void)p; }
    std::cout << "  moved:   ctors=" << Probe::ctors << " moves=" << Probe::moves
              << "  (extra move -- the pessimization)\n";
}

}  // namespace curriculum


// TODO: implement build_good() to return a prvalue so elision is guaranteed and
// zero moves occur. Implement build_bad() to reproduce the std::move
// pessimization so you can measure the difference.
namespace practice {

using curriculum::Probe;

Probe build_good() {
    // TODO: return a prvalue temporary directly (no named local, no std::move).
    return Probe{};
}

Probe build_bad() {
    // TODO: return a named local wrapped in std::move to force an extra move.
    Probe p;
    return std::move(p);
}

}  // namespace practice


void todo_practice() {
    std::cout << "TODO practice for Day 13: Copy Elision, RVO, and NRVO\n";
    curriculum::reset();
    { auto p = practice::build_good(); (void)p; }
    if (curriculum::Probe::moves != 0)
        std::cout << "  [ ] build_good still moves -- avoid named locals/std::move\n";

    curriculum::reset();
    { auto p = practice::build_bad(); (void)p; }
    if (curriculum::Probe::moves == 0)
        std::cout << "  [ ] build_bad did not reproduce the extra move\n";

    std::cout << "  - Explain out loud why build_good needs no accessible move ctor.\n";
}


int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_demo();
    return 0;
}
