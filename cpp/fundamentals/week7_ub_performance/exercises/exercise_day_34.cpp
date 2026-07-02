#include <cassert>
#include <cstdio>
#include <string>

/*
Exercise - Day 34: Inlining, ODR, ABI, and Linkage
==================================================

Problem:
    Design the linkage surface of a small strategy plugin, choosing the right
    linkage for each entity. This is a "reason about the rules" exercise: the
    code is simple; the point is picking inline / static / extern "C" correctly
    and being able to justify it -- while still returning the correct values.

      1. clamp_qty(qty, cap): a tiny hot helper meant to live in a header and
         be included by many TUs -> mark it `inline` so it does not violate the
         ODR, and so the optimizer will splice it in. It must clamp qty into
         [0, cap].

      2. internal_scale(x): an implementation detail that must NOT be exported
         as a symbol -> give it internal linkage (anonymous namespace). It
         returns x * 3.

      3. plugin_entry(px): the ABI-stable entry point a host loads via dlsym
         -> expose it with extern "C" so its name is not mangled. It returns
         clamp_qty(internal_scale(px), 1000).

      4. explain_odr(): return the One Definition Rule in one sentence.
      5. mangling_note(): return why extern "C" disables overloading.

Instructions:
    1. Fill in the TODO blocks with the correct linkage AND correct behavior.
    2. Compile clean. Then inspect symbols:
         clang++ -std=c++20 -c exercise_day_34.cpp && nm -C exercise_day_34.o
       Confirm `plugin_entry` is unmangled and `internal_scale` is absent/local.
    3. See solutions/solution_day_34.cpp only after attempting it.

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
// Clamp qty into [0, cap].
inline int clamp_qty(int /*qty*/, int /*cap*/) {
    // TODO(you): return qty clamped to [0, cap].
    return 0;
}

// TODO 2: implementation detail -> internal linkage, no exported symbol.
// (Wrap in an anonymous namespace and return x * 3.)
namespace {
int internal_scale(int /*x*/) {
    // TODO(you): return x * 3.
    return 0;
}
}  // namespace

// TODO 3: ABI-stable, unmangled entry point for a host loader.
// (Mark extern "C" and return clamp_qty(internal_scale(px), 1000).)
extern "C" int plugin_entry(int px) {
    // TODO(you): compose internal_scale + clamp_qty (this stub forgets to clamp).
    return internal_scale(px);
}

// TODO 4/5: one-line explanations.
const char* explain_odr() {
    // TODO(you): return the ODR in one sentence.
    return "";
}

const char* mangling_note() {
    // TODO(you): return why extern "C" disables overloading.
    return "";
}


static void tests() {
    // clamp_qty clamps into [0, cap].
    assert(clamp_qty(1500, 1000) == 1000);
    assert(clamp_qty(-5, 1000) == 0);
    assert(clamp_qty(250, 1000) == 250);

    // internal_scale triples its input (reachable in this TU).
    // (Verified indirectly through plugin_entry below.)

    // plugin_entry(px) == clamp_qty(px*3, 1000).
    assert(plugin_entry(100) == 300);    // 100*3 = 300, within cap
    assert(plugin_entry(500) == 1000);   // 500*3 = 1500, clamped to 1000
    assert(plugin_entry(-1) == 0);       // -3 clamped up to 0

    // Explanations are non-empty.
    assert(explain_odr()[0] != '\0');
    assert(mangling_note()[0] != '\0');
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
