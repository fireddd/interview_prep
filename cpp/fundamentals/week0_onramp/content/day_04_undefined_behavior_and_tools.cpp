#include <cstdio>
#include <string>
#include <vector>

/*
Week 0, Day 4: Undefined Behavior and the Tools That Catch It
=============================================================

The most important word in C++ you never met on LeetCode: UNDEFINED BEHAVIOR
(UB). If your program does something the standard declares undefined -- reads
past an array, uses a freed pointer, overflows a signed int, dereferences null,
reads an uninitialized value -- the compiler is allowed to do ANYTHING: crash,
print garbage, "work" today and miscompile tomorrow at -O2. UB is not an error
the language reports; it is a promise YOU broke, and the optimizer assumes you
never break it.

This is why C++ code that "worked on my machine" explodes in production: UB often
appears to work at -O0 and breaks under optimization or a different compiler. The
fix is not to test more; it is to (a) know the common UB and (b) turn on the
tools that make UB loud.

COMMON UB YOU WILL ACTUALLY HIT:
    - out-of-bounds:      v[v.size()] or v[-1] on a std::vector
    - use-after-free:     touching memory after delete / after a container grows
    - uninitialized read: `int x; if (x > 0) ...`  (x holds garbage)
    - signed overflow:    INT_MAX + 1
    - null dereference:   *p when p == nullptr
    - dangling reference: returning a reference to a local (Day 2)

YOUR SAFETY NET -- use these from day one:
    - WARNINGS: always compile with `-Wall -Wextra`. Treat warnings as bugs.
    - ASan (AddressSanitizer): catches out-of-bounds and use-after-free at runtime.
          clang++ -std=c++20 -fsanitize=address -g file.cpp && ./a.out
    - UBSan (UndefinedBehaviorSanitizer): catches overflow, bad casts, etc.
          clang++ -std=c++20 -fsanitize=undefined -g file.cpp && ./a.out
    - Prefer .at() over [] while learning: it bounds-checks and throws instead of
      silently corrupting memory.

This program stays STRICTLY well-defined (so it's safe to run) and, in comments,
points at exactly what would be UB and which tool would flag it.

What you will be able to do after this lesson:
    - Define UB and explain why "it ran fine" proves nothing.
    - Recognize the six common UB sources above.
    - Build with -Wall -Wextra and the address/UB sanitizers.
*/


namespace curriculum {

void demo_bounds_safely() {
    std::vector<int> v{10, 20, 30};
    // v[3] would be OUT-OF-BOUNDS -> UB (ASan would abort with a clear report).
    // .at(3) instead THROWS std::out_of_range -- defined, catchable behavior:
    try {
        int bad = v.at(3);
        (void)bad;
    } catch (const std::exception& e) {
        std::printf("  v.at(3) safely threw: %s\n", e.what());
    }
    std::printf("  v.at(2) = %d (in-bounds, fine)\n", v.at(2));
}

int initialized_sum() {
    int total = 0;             // INITIALIZED. `int total;` then += would read UB.
    for (int x : {1, 2, 3, 4}) total += x;
    return total;
}

void demo_initialization() {
    std::printf("  initialized_sum() = %d (all inputs summed from a 0 seed)\n",
                initialized_sum());
    std::printf("  NOTE: `int x; use(x);` reads garbage -> UB; -Wall warns,\n"
                "  UBSan/valgrind catch it. Always initialize.\n");
}

}  // namespace curriculum


int main() {
    std::printf("Week 0, Day 4: Undefined Behavior and the Tools That Catch It\n");
    std::printf("========================================================================\n");
    curriculum::demo_bounds_safely();
    curriculum::demo_initialization();

    std::printf("\nKEY TAKEAWAYS\n");
    std::printf("------------------------------------------------------------------------\n");
    std::printf(
        "  1. UB = you broke a language rule; the compiler may then do anything.\n"
        "  2. 'It worked' proves nothing -- UB can hide until -O2 or another CPU.\n"
        "  3. Common UB: out-of-bounds, use-after-free, uninitialized read,\n"
        "     signed overflow, null deref, dangling reference.\n"
        "  4. Defenses: -Wall -Wextra, AddressSanitizer, UBSan, and .at() while\n"
        "     learning. Turn them on now -- Week 7 goes deep on this.\n");
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Undefined behavior — what UB is and why the optimizer may
//   assume it never happens
//   https://en.cppreference.com/w/cpp/language/ub
// - CppCon Back to Basics: Undefined Behavior (Sermersheim & Geller, 2021) —
//   categories of UB and how sanitizers surface it at runtime
//   https://www.youtube.com/watch?v=NpL9YnxnOqM
// =============================================================================
