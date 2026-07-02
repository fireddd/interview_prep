#include <iostream>
#include <string>
#include <vector>

/*
Exercise - Day 34: Inlining, ODR, ABI, and Linkage
==================================================

Problem:
    Design the linkage surface of a small strategy plugin, choosing the right
    linkage for each entity. This is a "reason about the rules" exercise: the
    code is simple; the point is picking inline / static / extern "C" correctly
    and being able to justify it.

      1. clamp_qty(qty, cap): a tiny hot helper meant to live in a header and
         be included by many TUs -> mark it `inline` so it does not violate the
         ODR, and so the optimizer will splice it in.

      2. internal_scale(x): an implementation detail that must NOT be exported
         as a symbol -> give it internal linkage (anonymous namespace).

      3. plugin_entry(px): the ABI-stable entry point a host loads via dlsym
         -> expose it with extern "C" so its name is not mangled.

      4. explain_odr(): return the One Definition Rule in one sentence.
      5. mangling_note(): return why extern "C" disables overloading.

Instructions:
    1. Fill in the TODO blocks with the correct linkage.
    2. Compile clean. Then inspect symbols:
         g++ -std=c++20 -c exercise_day_34.cpp && nm -C exercise_day_34.o
       Confirm `plugin_entry` is unmangled and `internal_scale` is absent/local.
    3. Compare with solution_demo() only after attempting it.

Quiz:
Q1: What is the primary meaning of `inline` on a free function?
A1: A linkage relaxation: the function may be defined identically in every TU
    that uses it and the linker merges the definitions (the ODR exception that
    makes header-only code legal). Actually splicing the body is a secondary,
    advisory hint the optimizer decides by cost.

Q2: Two TUs define an inline function with DIFFERENT bodies. What happens?
A2: ODR violation -> ill-formed, no diagnostic required (IFNDR). The linker
    silently keeps one arbitrary definition; behavior is undefined. All inline
    definitions of the same entity must be token-for-token identical.

Q3: Why does a virtual call usually block inlining, and what recovers it?
A3: The target is chosen at runtime through the vtable, so the compiler can't
    pick a body to inline. `final` classes/methods, calls on a known concrete
    type, LTO, and profile-driven speculative devirtualization recover it.
*/


// TODO 1: header-style hot helper -> inline (ODR-safe across TUs).
inline int clamp_qty(int qty, int cap) {
    return qty < 0 ? 0 : (qty > cap ? cap : qty);
}

// TODO 2: implementation detail -> internal linkage, no exported symbol.
namespace {
int internal_scale(int x) { return x * 3; }
}  // namespace

// TODO 3: ABI-stable, unmangled entry point for a host loader.
extern "C" int plugin_entry(int px) {
    return clamp_qty(internal_scale(px), 1000);
}

// TODO 4/5: one-line explanations.
const char* explain_odr() {
    return "Every entity has exactly one definition across the whole program; "
           "inline functions and templates get the identical-in-every-TU exception.";
}

const char* mangling_note() {
    return "extern \"C\" emits an unmangled symbol, so parameter types are not "
           "encoded -> only one function of that name can exist (no overloading).";
}


void todo_practice() {
    std::cout << "TODO practice for Day 34: Inlining, ODR, ABI, and Linkage\n";
    std::cout << "  - Assign inline / anonymous-namespace / extern \"C\" correctly.\n";
    std::cout << "  - Build an object file and inspect symbols with `nm -C`.\n";
    std::cout << "  - Confirm plugin_entry is unmangled; internal_scale is local.\n";
}

void solution_demo() {
    std::cout << "  clamp_qty(1500, 1000) = " << clamp_qty(1500, 1000)
              << " (inline header helper)\n";
    std::cout << "  plugin_entry(100)     = " << plugin_entry(100)
              << " (extern \"C\", unmangled)\n";
    std::cout << "  ODR: " << explain_odr() << '\n';
    std::cout << "  mangling: " << mangling_note() << '\n';
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
