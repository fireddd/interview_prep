#include <cassert>
#include <cstdio>
#include <string>

/*
Solution - Day 34: Inlining, ODR, ABI, and Linkage
==================================================
Complete implementation with correct linkage. Build:
  clang++ -std=c++20 -Wall -Wextra -O2 solution_day_34.cpp -o day34
Inspect symbols:
  clang++ -std=c++20 -c solution_day_34.cpp && nm -C solution_day_34.o
*/


// Header-style hot helper -> inline (ODR-safe across TUs).
inline int clamp_qty(int qty, int cap) {
    return qty < 0 ? 0 : (qty > cap ? cap : qty);
}

// Implementation detail -> internal linkage, no exported symbol.
namespace {
int internal_scale(int x) { return x * 3; }
}  // namespace

// ABI-stable, unmangled entry point for a host loader.
extern "C" int plugin_entry(int px) {
    return clamp_qty(internal_scale(px), 1000);
}

const char* explain_odr() {
    return "Every entity has exactly one definition across the whole program; "
           "inline functions and templates get the identical-in-every-TU exception.";
}

const char* mangling_note() {
    return "extern \"C\" emits an unmangled symbol, so parameter types are not "
           "encoded -> only one function of that name can exist (no overloading).";
}


static void tests() {
    // clamp_qty clamps into [0, cap].
    assert(clamp_qty(1500, 1000) == 1000);
    assert(clamp_qty(-5, 1000) == 0);
    assert(clamp_qty(250, 1000) == 250);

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
