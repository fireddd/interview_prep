#include <algorithm>
#include <functional>
#include <iostream>
#include <memory>
#include <numeric>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Day 28: Lambdas and Closures
============================

A lambda is compiler-generated sugar for an unnamed class with an
`operator()`; the closure is an *instance* of that class whose data members are
the captured variables. Once you internalize "lambda == a struct with call
operator", every rule falls out: captures are member initializations, `mutable`
drops the implicit `const` on `operator()`, a generic lambda is a class with a
templated call operator, and the dangling-capture bug is just a member
reference/pointer outliving its referent. In HFT, lambdas are the glue for
callbacks, custom comparators on the hot path (inlined, zero indirection), and
scope-guard cleanup -- but a lambda that captures by reference and outlives its
frame is a classic latency-and-crash landmine.

Topics Covered:
    1. a lambda IS a class; the closure is an object with captured members
    2. capture by value [=], by reference [&], and named/mixed captures
    3. mutable: makes the captured-by-value copy writable across calls
    4. init-capture [x = expr] (C++14): move into a closure, rename, compute
    5. generic lambdas [](auto x) and template lambdas []<class T>(T) (C++20)
    6. the dangling-reference capture pitfall (capture &, outlive the frame)
    7. HFT angle: inlined comparators/predicates, scope guards, callback safety

Expert checkpoints:
    - Rewrite any lambda as the equivalent hand-written struct with operator().
    - Explain why operator() is const by default and what mutable changes.
    - Show a use-after-free from a by-reference capture escaping its scope.
    - Know when a capture-less lambda converts to a plain function pointer.
    - Prefer explicit captures over [=]/[&] for auditability on the hot path.
*/


namespace curriculum {

// --- A lambda is just a class with operator() -------------------------------
// These two are behaviorally identical; the compiler writes the struct for you.
struct AddN {                       // hand-written equivalent of [n](int x){...}
    int n;                          // the captured-by-value member
    int operator()(int x) const { return x + n; }  // const call operator
};

void demo_lambda_is_a_class() {
    std::cout << "Demo: a lambda desugars to a struct with operator()\n";
    int n = 10;
    auto add_lambda = [n](int x) { return x + n; };  // closure: has an `n` member
    AddN add_struct{n};
    std::cout << "  lambda(5)=" << add_lambda(5)
              << " struct(5)=" << add_struct(5) << '\n';
    // A capture-less lambda is convertible to a raw function pointer:
    int (*fp)(int) = [](int x) { return x * 2; };
    std::cout << "  capture-less lambda as function pointer, fp(21)=" << fp(21) << '\n';
}

// --- Capture by value vs by reference --------------------------------------
// [=]/[v] copies at the point the closure is CREATED; [&]/[&v] aliases the
// original and sees later mutations (and dies if the original dies first).
void demo_capture_modes() {
    std::cout << "Demo: capture by value snapshots, by reference aliases\n";
    int counter = 1;
    auto by_value = [counter] { return counter; };      // frozen snapshot = 1
    auto by_ref   = [&counter] { return counter; };     // live view of counter
    counter = 100;
    std::cout << "  after counter=100: by_value()=" << by_value()
              << " by_ref()=" << by_ref() << '\n';
}

// --- mutable: make the captured copy writable -------------------------------
// operator() is const by default, so a by-value capture is read-only inside the
// body. `mutable` removes that const, giving each closure its own mutable state
// that persists across calls (like a private counter member).
void demo_mutable() {
    std::cout << "Demo: mutable lets a closure carry its own mutable state\n";
    auto next_id = [id = 0]() mutable { return ++id; };  // per-closure counter
    std::cout << "  next_id() -> " << next_id() << ' ' << next_id()
              << ' ' << next_id() << '\n';
}

// --- Init-capture: move-only types and computed captures --------------------
// [name = expr] introduces a new closure member initialized from any
// expression -- the only way to MOVE a move-only object (e.g. unique_ptr) into
// a closure, and a handy place to precompute a value once.
void demo_init_capture() {
    std::cout << "Demo: init-capture moves a unique_ptr into the closure\n";
    auto owner = std::make_unique<std::string>("hot-path buffer");
    auto printer = [p = std::move(owner)] { return *p; };  // moved, not copied
    std::cout << "  closure owns: " << printer()
              << " (original null? " << (owner == nullptr) << ")\n";
}

// --- Generic and template lambdas ------------------------------------------
// [](auto a, auto b) generates a templated operator(); C++20 adds explicit
// template-parameter lambdas []<class T>(...) so you can name and constrain T.
void demo_generic_lambda() {
    std::cout << "Demo: generic and C++20 template lambdas\n";
    auto add = [](auto a, auto b) { return a + b; };   // works for any + type
    auto first_of = []<class T>(const std::vector<T>& v) -> T {  // C++20 form
        return v.empty() ? T{} : v.front();
    };
    std::cout << "  add(2,3)=" << add(2, 3)
              << " add(1.5,2.5)=" << add(1.5, 2.5) << '\n';
    std::cout << "  first_of({7,8,9})=" << first_of(std::vector<int>{7, 8, 9}) << '\n';
}

// --- Lambdas as inlined predicates/comparators (the HFT sweet spot) --------
// Passed to <algorithm>, a lambda is a distinct type the compiler can fully
// inline -- no function-pointer indirection on the hot path.
void demo_algorithm_glue() {
    std::cout << "Demo: lambdas as inlined comparators/predicates\n";
    std::vector<int> v{5, 2, 9, 1, 7, 3};
    std::sort(v.begin(), v.end(), [](int a, int b) { return a > b; });  // descending
    auto n_big = std::count_if(v.begin(), v.end(), [](int x) { return x >= 5; });
    std::cout << "  sorted desc, top=" << v.front()
              << " count(>=5)=" << n_big << '\n';
}

// --- The dangling-capture pitfall ------------------------------------------
// Capturing by reference and letting the closure OUTLIVE the referent is
// undefined behavior. We demonstrate the SAFE fix: capture by value so the
// closure owns its state and can be stored and called later.
std::function<int()> make_counter_bad_would_dangle() {
    // int local = 41;
    // return [&local] { return local; };  // BUG: local dies at return -> UB
    int local = 41;
    return [local] { return local + 1; };  // FIX: capture by value, owns its copy
}

void demo_dangling_pitfall() {
    std::cout << "Demo: escaping closures must own their state, not alias it\n";
    auto f = make_counter_bad_would_dangle();  // safe: value-captured
    std::cout << "  stored closure returns " << f()
              << " (would be UB if captured by &)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 28: Lambdas and Closures\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_lambda_is_a_class();
    curriculum::demo_capture_modes();
    curriculum::demo_mutable();
    curriculum::demo_init_capture();
    curriculum::demo_generic_lambda();
    curriculum::demo_algorithm_glue();
    curriculum::demo_dangling_pitfall();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. A lambda is an unnamed class; the closure is an object whose\n";
    std::cout << "     members are the captures. Reason about it as a struct + operator().\n";
    std::cout << "  2. [=]/[v] snapshots at creation; [&] aliases and can dangle. Prefer\n";
    std::cout << "     explicit named captures over [=]/[&] on the hot path.\n";
    std::cout << "  3. operator() is const by default; mutable makes a by-value capture\n";
    std::cout << "     writable, giving the closure persistent private state.\n";
    std::cout << "  4. Init-capture [x = expr] is how you MOVE move-only types (unique_ptr)\n";
    std::cout << "     into a closure and precompute captured values.\n";
    std::cout << "  5. Generic lambdas templatize operator(); C++20 []<class T>(...) lets\n";
    std::cout << "     you name and constrain the type parameter.\n";
    std::cout << "  6. HFT: lambdas inline as comparators/predicates; never let a &-capture\n";
    std::cout << "     outlive its frame -- store owning (by-value) closures instead.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — Lambda expressions: captures as member initializers,
//   mutable, generic/template lambdas, and function-pointer conversion.
//   https://en.cppreference.com/w/cpp/language/lambda
// - C++ Core Guidelines F.53 — avoid capturing by reference in lambdas that
//   outlive the frame (returned, stored, or passed to another thread).
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rf-value-capture
// - Scott Meyers, "Effective Modern C++" — Items 31-32: avoid default capture
//   modes ([=]/[&]) and use init-capture to move objects into a closure.
// =============================================================================
