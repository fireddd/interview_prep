#include <array>
#include <iostream>
#include <map>
#include <string>
#include <tuple>
#include <type_traits>
#include <unordered_map>
#include <utility>
#include <vector>

/*
Day 27: auto, Structured Bindings, and Init-Statements
======================================================

`auto` is not "make the compiler guess my type" -- it is a precise deduction
system with the same rules as template argument deduction. Getting those rules
into muscle memory removes a whole class of accidental copies, dangling
references, and const-stripping bugs. Structured bindings (C++17) let you crack
open pairs, tuples, arrays, and aggregates into named pieces; init-statements in
`if`/`switch` (C++17) and range-for (C++20) scope a variable to exactly the
block that uses it. In HFT these features are about *intent and zero overhead*:
`const auto&` to iterate a hot container without copying, structured bindings to
name the fields of a decoded market-data message, and `if (auto it = ...; ...)`
to keep an iterator from leaking past the lookup that produced it.

Topics Covered:
    1. auto deduction == template deduction: it strips top-level const and &
    2. auto& / const auto& / auto&& (forwarding) and decltype(auto)
    3. the classic "auto copies a reference-returning proxy" trap
    4. structured bindings over pair, tuple, array, and aggregates
    5. binding by value vs by reference (const auto& [k, v] avoids copies)
    6. init-statements: if/switch (C++17) and range-for (C++20)
    7. HFT angle: name the fields, avoid hidden copies, scope tightly

Expert checkpoints:
    - Predict the deduced type for auto, auto&, const auto&, auto&& in each case.
    - Explain why `auto` on a container element makes a copy and how to fix it.
    - State what a structured binding actually is (a hidden object + names).
    - Know that structured-binding names are NOT variables you can capture pre-C++20.
    - Use init-statements to bound a name's lifetime to its point of use.
*/


namespace curriculum {

// --- auto deduction mirrors template deduction -----------------------------
// For `auto x = expr;` the compiler deduces T exactly as for `template<class T>
// f(T x)`: top-level const and reference are stripped, so you always get an
// independent, mutable copy unless you spell out & or const.
void demo_auto_deduction() {
    std::cout << "Demo: auto strips top-level const and reference\n";
    const int ci = 42;
    const int& cr = ci;
    auto a = cr;          // int  -> const and & are dropped: a is a fresh copy
    a += 1;               // legal: a is a plain int
    const auto& b = ci;   // const int& : we asked for a reference to const
    auto&& c = ci;        // const int& : forwarding-ref binding to an lvalue
    std::cout << "  a(copy, mutable)=" << a
              << " b(const ref)=" << b
              << " c(fwd ref)=" << c << '\n';
    static_assert(std::is_same_v<decltype(a), int>);
    static_assert(std::is_same_v<decltype(b), const int&>);
}

// --- The reference-returning proxy trap ------------------------------------
// std::vector<bool> is the canonical offender: operator[] returns a *proxy*
// object, not bool&. `auto` copies the proxy (which still aliases the bit),
// which surprises everyone. The lesson generalizes to any expression-template
// or proxy type (many matrix / lazy libraries). Name the value type you want.
void demo_proxy_trap() {
    std::cout << "Demo: auto on a proxy-returning subscript\n";
    std::vector<bool> flags{false, false, false};
    auto proxy = flags[1];   // NOT bool: it is vector<bool>::reference (a proxy)
    proxy = true;            // writes back into the bitset via the proxy
    bool value = flags[2];   // spell the type when you want a real bool
    std::cout << "  flags[1] via proxy=" << flags[1]
              << " value(copy)=" << value << '\n';
}

// --- decltype(auto): perfectly preserve value category ----------------------
// `auto` decays; `decltype(auto)` deduces exactly what decltype would, keeping
// references and const. Use it in perfect-forwarding wrappers that must return
// exactly what the wrapped call returns.
std::vector<int> g_row{10, 20, 30};
decltype(auto) first_element() { return g_row[0]; }  // returns int& (not a copy)

void demo_decltype_auto() {
    std::cout << "Demo: decltype(auto) preserves reference-ness\n";
    first_element() = 99;   // works only because we returned int&, not int
    std::cout << "  g_row[0] after write through returned ref=" << g_row[0] << '\n';
    static_assert(std::is_same_v<decltype(first_element()), int&>);
}

// --- Structured bindings over map entries -----------------------------------
// `const auto& [k, v]` binds names to the members of each pair WITHOUT copying
// the (possibly large) value. Using `auto [k, v]` would copy every entry.
void demo_structured_map() {
    std::cout << "Demo: structured bindings iterate a map without copies\n";
    std::map<std::string, int> px{{"AAPL", 191}, {"MSFT", 430}, {"NVDA", 121}};
    for (const auto& [symbol, price] : px) {   // symbol/price alias the entry
        std::cout << "  " << symbol << " -> " << price << '\n';
    }
    // By-reference binding also lets you mutate in place:
    for (auto& [symbol, price] : px) price += 1;  // bump every price by 1 tick
    std::cout << "  after +1 tick, MSFT=" << px.at("MSFT") << '\n';
}

// --- Structured bindings over tuples, arrays, and aggregates ---------------
struct Quote { double bid; double ask; long size; };  // aggregate: no ctor

std::tuple<int, double, std::string> decode() { return {7, 3.14, "ok"}; }

void demo_structured_kinds() {
    std::cout << "Demo: structured bindings over tuple / array / aggregate\n";
    auto [code, ratio, status] = decode();          // unpack a tuple
    std::array<int, 3> a{1, 2, 3};
    auto [x, y, z] = a;                              // unpack a std::array
    Quote q{100.25, 100.27, 500};
    const auto& [bid, ask, sz] = q;                 // unpack an aggregate's fields
    std::cout << "  tuple: code=" << code << " ratio=" << ratio
              << " status=" << status << '\n';
    std::cout << "  array: " << x << ',' << y << ',' << z << '\n';
    std::cout << "  quote: spread=" << (ask - bid) << " size=" << sz << '\n';
}

// --- Init-statements scope a name to exactly its use ------------------------
// `if (init; condition)` keeps the looked-up iterator from leaking into the
// surrounding scope, so it cannot be reused by mistake after the branch.
void demo_init_statements() {
    std::cout << "Demo: init-statements in if / switch / range-for\n";
    std::unordered_map<std::string, int> inventory{{"widget", 3}, {"gadget", 0}};

    // C++17: iterator + structured binding, both scoped to the if/else.
    if (auto it = inventory.find("widget"); it != inventory.end()) {
        auto& [name, qty] = *it;
        std::cout << "  found " << name << " qty=" << qty << '\n';
    } else {
        std::cout << "  widget not found\n";
    }

    // switch with an init-statement: classify a scoped value.
    switch (int level = static_cast<int>(inventory.size()); level) {
        case 0:  std::cout << "  empty inventory\n"; break;
        default: std::cout << "  inventory has " << level << " skus\n"; break;
    }

    // C++20: range-based for with an init-statement -- compute the container
    // once and keep it alive for the loop without leaking it afterwards.
    for (auto snapshot = inventory; const auto& [name, qty] : snapshot) {
        std::cout << "  snapshot " << name << '=' << qty << '\n';
    }
}

}  // namespace curriculum


int main() {
    std::cout << "Day 27: auto, Structured Bindings, and Init-Statements\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_auto_deduction();
    curriculum::demo_proxy_trap();
    curriculum::demo_decltype_auto();
    curriculum::demo_structured_map();
    curriculum::demo_structured_kinds();
    curriculum::demo_init_statements();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. auto uses template deduction: it strips top-level const and &,\n";
    std::cout << "     so `auto x = ref` gives an independent, mutable copy.\n";
    std::cout << "  2. Reach for const auto& to iterate hot containers without copying;\n";
    std::cout << "     auto&& is a forwarding reference; decltype(auto) preserves category.\n";
    std::cout << "  3. `auto` copies proxy return types (vector<bool>, expression templates);\n";
    std::cout << "     spell the value type when you want the underlying value.\n";
    std::cout << "  4. Structured bindings name the pieces of pairs/tuples/arrays/aggregates;\n";
    std::cout << "     use const auto& [k, v] to avoid copying each element.\n";
    std::cout << "  5. Init-statements (if/switch C++17, range-for C++20) scope a name to\n";
    std::cout << "     exactly the block that uses it -- no leaking iterators.\n";
    std::cout << "  6. HFT: name decoded message fields, kill hidden copies, scope tightly.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — Structured binding declaration: what `auto [a, b] = ...`
//   actually creates (a hidden object + names) over pairs/tuples/aggregates.
//   https://en.cppreference.com/w/cpp/language/structured_binding
// - cppreference — Placeholder type deduction (auto): the template-deduction
//   rules that strip top-level const/&, plus auto&& and decltype(auto).
//   https://en.cppreference.com/w/cpp/language/auto
// - cppreference — if statement: the C++17 init-statement
//   `if (auto it = ...; cond)` that scopes a name to exactly its block.
//   https://en.cppreference.com/w/cpp/language/if
// - Scott Meyers, "Effective Modern C++" — Items 5-6: prefer auto to explicit
//   types, and the invisible-proxy trap (auto copying a reference-returner).
// =============================================================================
