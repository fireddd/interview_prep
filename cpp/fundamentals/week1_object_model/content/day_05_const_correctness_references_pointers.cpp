#include <iostream>
#include <memory>
#include <string>
#include <vector>

/*
Day 5: Const Correctness, References, and Pointers
==================================================

const is the cheapest, strongest documentation the compiler enforces for you.
It splits your API into read-only and mutating contracts, enables safe sharing,
and unlocks compiler optimizations. But const has depth: top-level vs low-level
const, const pointers vs pointer-to-const, const member functions and the
mutable escape hatch, logical vs bitwise const, and how const composes with
references. This lesson also nails the reference/pointer distinction (an alias
that cannot rebind or be null vs a reassignable, nullable address) so you pick
the right one and never dangle either.

Topics Covered:
    1. const objects, top-level vs low-level const
    2. pointer to const vs const pointer vs const pointer to const
    3. references: non-null, non-rebindable aliases; lvalue vs rvalue refs
    4. const member functions, the const overload pair, and mutable
    5. logical const (mutable cache) vs bitwise const
    6. const propagation, const_cast (and why it is usually a smell)
    7. dangling references/pointers and how const& binds to temporaries
    8. HFT angle: const-correct read paths, references for zero-cost views

Expert checkpoints:
    - Read any declaration right-to-left and state what is const.
    - Explain why a reference must be initialized and cannot be rebound.
    - Give the const/non-const overload pair and when each is selected.
    - Distinguish logical const (mutable member) from casting away const (UB risk).
    - Identify every dangling path when returning references or pointers.
*/


namespace curriculum {

// --- Top-level vs low-level const on pointers ------------------------------
void demo_const_pointers() {
    std::cout << "Demo: pointer-to-const vs const-pointer (read right-to-left)\n";
    int x = 1, y = 2;

    const int* p_to_const = &x;   // low-level: cannot modify *p, can rebind p
    p_to_const = &y;              // OK: rebind
    // *p_to_const = 5;           // ERROR: pointee is const

    int* const const_p = &x;      // top-level: can modify *p, cannot rebind p
    *const_p = 10;                // OK: modify pointee
    // const_p = &y;              // ERROR: pointer itself is const

    const int* const both = &y;   // cannot modify pointee, cannot rebind
    std::cout << "  x=" << x << " y=" << y
              << " *p_to_const=" << *p_to_const
              << " *both=" << *both << '\n';
}

// --- References: non-null, non-rebindable aliases --------------------------
void demo_references() {
    std::cout << "Demo: references are non-null, non-rebindable aliases\n";
    int a = 1, b = 2;
    int& r = a;      // r is another name for a; must bind at init
    r = b;           // assigns b's VALUE into a (does NOT rebind r to b)
    std::cout << "  after r=b: a=" << a << " (r still aliases a), b=" << b << '\n';

    const int& cr = a;   // read-only view; cannot write through cr
    int&& rr = 5;        // rvalue reference bound to a temporary (lifetime-extended)
    rr += 1;
    std::cout << "  const& view cr=" << cr << " rvalue-ref rr=" << rr << '\n';
}

// --- const member functions and the const overload pair --------------------
class PriceLadder {
public:
    explicit PriceLadder(std::vector<int> levels) : levels_(std::move(levels)) {}

    // const overload: called on const objects, returns read-only access.
    const int& at(std::size_t i) const { return levels_[i]; }
    // non-const overload: called on mutable objects, allows write access.
    int& at(std::size_t i) { return levels_[i]; }

    std::size_t size() const { return levels_.size(); }  // const: no mutation

private:
    std::vector<int> levels_;
};

void demo_const_member_functions() {
    std::cout << "Demo: const/non-const member overload selection\n";
    PriceLadder lad({10, 11, 12});
    lad.at(0) = 99;                       // non-const overload -> writable
    const PriceLadder& view = lad;        // const view
    std::cout << "  wrote via non-const at(0)=" << lad.at(0)
              << ", read via const at(2)=" << view.at(2)
              << " size=" << view.size() << '\n';
}

// --- Logical const: mutable member caches without breaking the contract ----
class Series {
public:
    explicit Series(std::vector<double> v) : data_(std::move(v)) {}

    // Conceptually const (does not change observable state), but caches the
    // sum in a mutable member. This is LOGICAL const, not bitwise const.
    double sum() const {
        if (!cached_) {
            sum_ = 0.0;
            for (double d : data_) sum_ += d;
            cached_ = true;               // mutable: legal inside a const method
        }
        return sum_;
    }

private:
    std::vector<double> data_;
    mutable double sum_{0.0};
    mutable bool   cached_{false};
};

void demo_logical_const() {
    std::cout << "Demo: logical const via a mutable cache\n";
    const Series s({1.0, 2.0, 3.0});      // s is const...
    std::cout << "  first sum()=" << s.sum() << " (computes + caches)\n";
    std::cout << "  second sum()=" << s.sum() << " (served from cache)\n";
}

// --- Const-correct API: read-only borrow via const reference ---------------
double average(const std::vector<double>& v) {   // zero-copy read-only view
    double total = 0.0;
    for (double d : v) total += d;
    return v.empty() ? 0.0 : total / static_cast<double>(v.size());
}

void demo_const_correct_api() {
    std::cout << "Demo: const& parameter is a zero-cost read-only view\n";
    std::vector<double> prices{100.0, 101.0, 102.0};
    std::cout << "  average=" << average(prices)
              << " (no copy, caller's data untouched)\n";
}

// --- References vs pointers: when to use which -----------------------------
// Reference: always valid, never null, cannot rebind -> mandatory relationship.
// Pointer:   nullable, rebindable, can be arithmetic'd -> optional/owning.
void configure(int& required, const int* optional) {
    required += 1;                          // reference: guaranteed present
    if (optional) required += *optional;    // pointer: may be absent
}

void demo_ref_vs_ptr() {
    std::cout << "Demo: references (mandatory) vs pointers (optional/nullable)\n";
    int cfg = 10;
    configure(cfg, nullptr);                // optional absent
    int extra = 5;
    configure(cfg, &extra);                 // optional present
    std::cout << "  cfg after two configure calls=" << cfg << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 5: Const Correctness, References, and Pointers\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_const_pointers();
    curriculum::demo_references();
    curriculum::demo_const_member_functions();
    curriculum::demo_logical_const();
    curriculum::demo_const_correct_api();
    curriculum::demo_ref_vs_ptr();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Read declarations right-to-left: 'const int*' is pointer-to-const;\n";
    std::cout << "     'int* const' is a const pointer. Top-level vs low-level const.\n";
    std::cout << "  2. A reference is a non-null alias fixed at init; assignment writes\n";
    std::cout << "     the value, it never rebinds the reference.\n";
    std::cout << "  3. const member functions promise no observable mutation; provide\n";
    std::cout << "     const/non-const overload pairs for accessors.\n";
    std::cout << "  4. mutable enables logical const (caches) without casting away const;\n";
    std::cout << "     const_cast to mutate a truly-const object is UB.\n";
    std::cout << "  5. Pass read-only args by const& for a zero-copy view; use pointers\n";
    std::cout << "     for optional/nullable/rebindable relationships.\n";
    std::cout << "  6. HFT: const-correct read paths document intent and aid the optimizer.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: cv (const/volatile) type qualifiers — const semantics for
//   objects, pointers, and member functions
//   https://en.cppreference.com/w/cpp/language/cv
// - C++ Core Guidelines Con.1 — by default, make objects immutable
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rconst-immutable
// - C++ Core Guidelines Con.2 — by default, make member functions const
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rconst-fct
// =============================================================================
