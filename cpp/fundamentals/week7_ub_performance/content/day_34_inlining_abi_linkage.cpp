#include <iostream>
#include <string>
#include <vector>

/*
Day 34: Inlining, the ODR, ABI, Name Mangling, and LTO
======================================================

How your source becomes a fast binary is a linkage story. Each .cpp is a
translation unit (TU) compiled in isolation; the linker then stitches the
object files together. Three rules govern this: the One Definition Rule (ODR)
says every entity has exactly one definition across the program (with a
carefully-carved exception for inline functions and templates); name mangling
encodes types into symbol names so overloads and namespaces survive to the
linker; and the ABI (calling convention, layout, mangling) is the contract
that lets separately-compiled objects and shared libraries interoperate.

`inline` is the pivot. Its *primary* meaning is a linkage relaxation -- "this
definition may appear in every TU that uses it; merge them, don't complain" --
which is why header-only code works. Its *hint* to actually splice the body
into the caller is secondary and advisory; the compiler decides based on cost.
For HFT the punch line is that the hot path must be inlinable: a function the
optimizer can see through disappears, taking its call overhead, argument setup,
and (crucially) its optimization barrier with it. When code spans TUs,
Link-Time Optimization (LTO) restores that cross-TU visibility, and stable-ABI
boundaries (shared libraries, `extern "C"`) are exactly where inlining stops.

Topics Covered:
    1. translation units, object files, and the compile/link split
    2. the One Definition Rule and the inline exception that enables headers
    3. inline: linkage semantics vs the (advisory) "splice the body" hint
    4. what actually gets inlined (size, visibility, call graph) and why not
    5. name mangling; extern "C" to suppress it for a stable C ABI
    6. static / anonymous-namespace internal linkage vs external linkage
    7. LTO restoring cross-TU inlining; the ABI as a stability contract
    8. HFT angle: keep the hot path header-visible or LTO'd so it inlines

Expert checkpoints:
    - State the ODR precisely and why two differing inline definitions of the
      same function is IFNDR (ill-formed, no diagnostic required) UB.
    - Explain why `inline` on a header function is about linkage, not speed.
    - Given a symbol, decode what mangling encodes (name, namespace, params).
    - Explain why virtual calls and TU boundaries block inlining and how LTO,
      final classes, and devirtualization recover it.
*/


namespace curriculum {

// --- inline as a linkage relaxation ----------------------------------------
// A function defined in a header must be `inline` (or a template/constexpr)
// so that including it in many TUs does not violate the ODR. Every TU sees an
// identical definition; the linker merges them into one. This is the header-
// only idiom -- the "splice the body" behavior is a separate, advisory matter.
inline int scale_price(int ticks, int factor) {
    return ticks * factor;  // trivial -> the optimizer will really inline it
}

// --- Internal linkage: this symbol is private to THIS translation unit ------
// `static` at namespace scope (or an anonymous namespace) gives internal
// linkage: no exported symbol, no ODR clash with another TU's same-named
// helper, and the optimizer knows every caller -> aggressive inlining.
namespace {
int hidden_helper(int x) { return x + 1; }  // not visible to the linker
}  // namespace

static int also_internal(int x) { return x * 2; }  // same effect, older style

// --- external linkage + a fixed signature = a mangled symbol ----------------
// This function has external linkage; its C++ symbol name is mangled to encode
// the namespace and parameter types, so overloads coexist at link time.
int visible_across_tus(int a, double b) {
    return a + static_cast<int>(b);
}

// --- extern "C": suppress mangling for a stable C ABI boundary --------------
// Exported with an unmangled name ("stable_add"), so a C program, dlsym, or a
// plugin ABI can find it. The cost: no overloading and no C++ type info at the
// boundary -- exactly the price of a stable ABI.
extern "C" int stable_add(int a, int b) {
    return a + b;
}

// --- Why virtual calls resist inlining -------------------------------------
// A call through a base pointer is resolved at runtime via the vtable, so the
// compiler usually cannot inline it. Marking a class `final` (or a leaf type
// used by value) lets the optimizer devirtualize and then inline.
struct Strategy {
    virtual ~Strategy() = default;
    virtual int signal(int px) const = 0;
};

struct MomentumStrategy final : Strategy {   // `final` enables devirtualization
    int signal(int px) const override { return px > 100 ? 1 : -1; }
};

void demo_linkage_and_inlining() {
    std::cout << "Demo: inline, internal linkage, mangling, and devirtualization\n";
    std::cout << "  scale_price(250, 2)   = " << scale_price(250, 2)
              << " (inline header fn)\n";
    std::cout << "  hidden_helper(41)     = " << hidden_helper(41)
              << " (anonymous-namespace, internal linkage)\n";
    std::cout << "  also_internal(21)     = " << also_internal(21)
              << " (static, internal linkage)\n";
    std::cout << "  visible_across_tus    = " << visible_across_tus(3, 4.9)
              << " (external linkage, mangled symbol)\n";
    std::cout << "  stable_add(2,3)       = " << stable_add(2, 3)
              << " (extern \"C\", unmangled ABI symbol)\n";

    MomentumStrategy m;
    const Strategy& s = m;  // virtual dispatch; devirtualizable because final
    std::cout << "  strategy.signal(120)  = " << s.signal(120)
              << " (virtual; `final` lets the optimizer devirtualize+inline)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 34: Inlining, ODR, ABI, Name Mangling, and LTO\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_linkage_and_inlining();

    std::cout << "\nSEE THE MANGLING / LINKAGE (shell)\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  nm -C a.out        # -C demangles: _Z... -> curriculum::...\n";
    std::cout << "  c++filt _Z16visible_across_tusid  # decode a single symbol\n";
    std::cout << "  g++ -flto ...      # Link-Time Optimization: cross-TU inline\n";

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. A TU compiles alone; the linker merges object files by symbol.\n";
    std::cout << "  2. ODR: one definition program-wide; `inline`/templates get the\n";
    std::cout << "     exception that makes header-only code legal.\n";
    std::cout << "  3. `inline` is chiefly a linkage rule; the body-splice is a hint\n";
    std::cout << "     the optimizer decides by cost and visibility.\n";
    std::cout << "  4. Mangling encodes name+namespace+params; extern \"C\" turns it\n";
    std::cout << "     off for a stable ABI (at the cost of overloading/type info).\n";
    std::cout << "  5. static/anon-namespace = internal linkage = full inlinability.\n";
    std::cout << "  6. HFT: keep the hot path header-visible or use LTO so it inlines;\n";
    std::cout << "     `final` enables devirtualization across the vtable barrier.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — Definitions and ODR: the One Definition Rule and the
//   inline/template exception that makes header-only code legal.
//   https://en.cppreference.com/w/cpp/language/definition
// - cppreference — inline specifier: its primary meaning is a linkage
//   relaxation (merge definitions), not the advisory "splice the body" hint.
//   https://en.cppreference.com/w/cpp/language/inline
// - cppreference — Storage duration and linkage: internal (static / anonymous
//   namespace) vs external linkage and how it gates cross-TU visibility.
//   https://en.cppreference.com/w/cpp/language/storage_duration
// =============================================================================
