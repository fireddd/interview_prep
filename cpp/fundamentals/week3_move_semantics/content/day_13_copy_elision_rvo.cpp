#include <iostream>
#include <string>
#include <utility>
#include <vector>

/*
Day 13: Copy Elision, RVO, and NRVO
===================================

Copy elision is the compiler's license to construct an object directly in its
final storage, skipping the copy or move that the source code appears to
request. Since C++17, elision of prvalue returns is *guaranteed* by the
standard, not merely an optimization. The practical consequence for HFT code:
returning a large object by value from a factory is free -- there is no hidden
copy to fear -- and the classic advice "return by reference to avoid a copy" is
usually wrong for locals.

This file separates the two mechanisms people conflate: guaranteed elision of
prvalues (C++17 materialization) versus NRVO of named locals (still optional),
and shows the one pattern that defeats elision.

Topics Covered:
    1. guaranteed copy elision of prvalue returns (C++17)
    2. RVO for unnamed temporaries returned by value
    3. NRVO for named local returns (permitted, not guaranteed)
    4. why a copy/move constructor need not even be accessible for a prvalue
    5. the anti-pattern: `return std::move(local)` pessimizes NRVO
    6. elision through function arguments passed by value
    7. why returning a member or a reference cannot be elided

Expert checkpoints:
    - Distinguish guaranteed elision from the optional NRVO on named locals.
    - Explain why `return std::move(x)` can make code slower, not faster.
    - Predict how many constructor calls a given return path produces.
    - State when elision is impossible (multiple return paths to different names,
      returning a subobject, or returning by reference).
*/


namespace curriculum {

// A probe type that counts each kind of construction so we can *see* elision.
struct Probe {
    static int copies;
    static int moves;
    static int ctors;
    Probe()                 { ++ctors; }
    Probe(const Probe&)     { ++copies; }
    Probe(Probe&&) noexcept { ++moves; }
    Probe& operator=(const Probe&)     { return *this; }
    Probe& operator=(Probe&&) noexcept { return *this; }
};
int Probe::copies = 0;
int Probe::moves  = 0;
int Probe::ctors  = 0;

void reset() { Probe::copies = Probe::moves = Probe::ctors = 0; }
void report(const char* label) {
    std::cout << "  " << label << ": ctors=" << Probe::ctors
              << " copies=" << Probe::copies << " moves=" << Probe::moves << '\n';
}

// Returns a prvalue temporary. C++17 GUARANTEES no copy/move here: the object
// is constructed directly in the caller's storage.
Probe make_prvalue() { return Probe{}; }

// Returns a NAMED local. NRVO is permitted (and every mainstream compiler does
// it at -O0 too for this shape), but the standard does not force it.
Probe make_named() {
    Probe local;
    return local;                // NRVO candidate: still one ctor, zero moves
}

// The pessimizing anti-pattern: std::move turns the named local into an xvalue,
// which is NOT a prvalue, so guaranteed elision cannot apply -- and NRVO is
// disabled because the operand is no longer the plain name. Result: a move
// that would otherwise have been elided entirely.
//
// The compiler's own -Wpessimizing-move flags exactly this mistake. We suppress
// it *locally* because demonstrating the mistake is the whole point of the
// lesson -- do NOT copy this std::move into real code.
#if defined(__clang__)
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wpessimizing-move"
#elif defined(__GNUC__)
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wpessimizing-move"
#endif
Probe make_named_moved() {
    Probe local;
    return std::move(local);     // forces a move ctor; defeats NRVO (anti-pattern)
}
#if defined(__clang__)
#pragma clang diagnostic pop
#elif defined(__GNUC__)
#pragma GCC diagnostic pop
#endif

// Two return paths to two different named objects: NRVO cannot pick one slot,
// so a move (or copy) is used on at least one path.
Probe make_conditional(bool flag) {
    Probe a, b;
    if (flag) return a;
    return b;
}

void demo_guaranteed_elision() {
    std::cout << "Demo: guaranteed elision of a prvalue return (C++17)\n";
    reset();
    Probe p = make_prvalue();    // no copy, no move -- one ctor total
    (void)p;
    report("prvalue return");
}

void demo_nrvo() {
    std::cout << "Demo: NRVO on a named local (optional but universal here)\n";
    reset();
    Probe p = make_named();
    (void)p;
    report("named local return");
}

void demo_move_pessimization() {
    std::cout << "Demo: 'return std::move(local)' pessimizes -- adds a move\n";
    reset();
    Probe p = make_named_moved();
    (void)p;
    report("return std::move(local)");
    std::cout << "  note the extra move vs the plain named return above\n";
}

void demo_conditional_return() {
    std::cout << "Demo: multiple named return paths cannot both be elided\n";
    reset();
    Probe p = make_conditional(true);
    (void)p;
    report("conditional return");
}

void demo_prvalue_needs_no_accessible_copy() {
    std::cout << "Demo: a prvalue can initialize even a non-movable target\n";
    // Immovable has deleted copy AND move, yet this compiles and runs because
    // C++17 constructs the prvalue directly in `x` -- no constructor is called
    // on any temporary. Pre-C++17 this line was ill-formed.
    struct Immovable {
        int v;
        Immovable(int v_) : v(v_) {}
        Immovable(const Immovable&) = delete;
        Immovable(Immovable&&) = delete;
    };
    Immovable x = Immovable(99);   // guaranteed elision; no copy/move required
    std::cout << "  built an Immovable by value from a prvalue: v=" << x.v << '\n';
}

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) std::cout << "  - " << topic << '\n';
    std::cout << '\n';
}

void print_takeaways() {
    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  - Since C++17, returning a prvalue is guaranteed elision:"
                 " zero copies/moves, even for non-movable types.\n";
    std::cout << "  - NRVO on a named local is allowed but not mandated; treat"
                 " the extra move as possible, not guaranteed.\n";
    std::cout << "  - Never write 'return std::move(local)': it turns a prvalue"
                 " into an xvalue, disables NRVO, and forces a move.\n";
    std::cout << "  - Elision is impossible when returning a reference, a"
                 " subobject/member, or when paths bind to different names.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 13: Copy Elision, RVO, and NRVO\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "guaranteed elision of prvalue returns (C++17)",
        "RVO for unnamed temporaries",
        "NRVO for named locals (optional)",
        "prvalue init needs no accessible copy/move",
        "the return std::move(local) anti-pattern",
        "when elision is impossible"
    });
    curriculum::demo_guaranteed_elision();
    curriculum::demo_nrvo();
    curriculum::demo_move_pessimization();
    curriculum::demo_conditional_return();
    curriculum::demo_prvalue_needs_no_accessible_copy();
    curriculum::print_takeaways();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Copy elision — RVO/NRVO and the cases where copies/moves
//   are elided (guaranteed for prvalues since C++17)
//   https://en.cppreference.com/w/cpp/language/copy_elision
// - Scott Meyers, Effective Modern C++, Item 25 — don't apply std::move to a
//   local return value when doing so would defeat RVO
// =============================================================================
