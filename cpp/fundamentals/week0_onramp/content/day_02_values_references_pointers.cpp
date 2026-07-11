#include <iostream>
#include <string>
#include <vector>

/*
Week 0, Day 2: Values, References, and Pointers
===============================================

On LeetCode you half-remember "use & to avoid copying the vector". Here is the
whole picture, because C++ makes you choose on every variable and parameter, and
getting it wrong is the #1 source of bugs for people arriving from managed
languages.

VALUE: the variable IS the data. Copying it copies the data.
    int a = 5; int b = a;   // b is an independent copy; b=9 leaves a==5

REFERENCE (T&): another NAME for an existing object. No new object, no null, must
be bound when created, can't be re-seated. Mutating the reference mutates the
original.
    int a = 5; int& r = a;  // r is just "a"; r=9 makes a==9

POINTER (T*): a variable holding an ADDRESS. Can be null, can be reassigned, must
be dereferenced with * to touch the pointee. More power, more ways to shoot your
foot (null deref, dangling).
    int a = 5; int* p = &a; // p holds a's address; *p=9 makes a==9; p can be nullptr

CONST is a promise not to modify through this name:
    const int& cr = a;      // read-only view of a (no copy)
    const std::string&      // the workhorse read-only parameter: no copy, no writes

PARAMETER PASSING -- the practical rules interviewers expect:
    - Read-only and possibly big (string, vector): pass by `const T&` (no copy).
    - Need to modify the caller's object: pass by `T&`.
    - Small and cheap (int, double, a pointer): pass by value.
    - "I want my own copy to keep/store": take by value (and std::move it in;
      you'll learn moves in Week 3).

DANGLING is the trap: a reference or pointer that outlives what it named. Never
return a reference/pointer to a local variable -- the local dies at the return
and you're left pointing at reclaimed stack memory (undefined behavior).

What you will be able to do after this lesson:
    - Predict whether a change is visible to the caller for value/ref/pointer.
    - Choose the right parameter-passing mode for a given function.
    - Spot a dangling reference/pointer before it bites.
*/


namespace curriculum {

void by_value([[maybe_unused]] int v) { v += 100; }  // mutates a local copy (discarded)
void by_reference(int& r)  { r += 100; }   // mutates the caller's object
void by_pointer(int* p)    { if (p) *p += 100; }  // may be null; must deref

std::size_t length(const std::string& s) { return s.size(); }  // read-only, no copy

void demo_semantics() {
    int x = 1;
    by_value(x);     std::cout << "  after by_value:     x=" << x << " (unchanged)\n";
    by_reference(x); std::cout << "  after by_reference: x=" << x << " (mutated)\n";
    by_pointer(&x);  std::cout << "  after by_pointer:   x=" << x << " (mutated)\n";

    std::string big = "AAPL";
    std::cout << "  length(const&) = " << length(big)
              << " (no copy of the string was made)\n";

    int a = 5;
    int& r = a;      // reference: another name for a
    int* p = &a;     // pointer: holds a's address
    r = 9;           std::cout << "  via reference r=9 -> a=" << a << '\n';
    *p = 42;         std::cout << "  via pointer *p=42 -> a=" << a << '\n';
    p = nullptr;     std::cout << "  a pointer can be null; a reference cannot\n";
    (void)p;
}

// SAFE: borrows the caller's object, which outlives the call.
const std::string& first(const std::vector<std::string>& v) { return v.front(); }
// (We deliberately do NOT show `int& bad(){ int local; return local; }` -- that
//  is the dangling-reference bug: returning a reference to a dead local.)

void demo_borrowing() {
    std::vector<std::string> syms{"MSFT", "NVDA"};
    const std::string& f = first(syms);   // valid while syms is alive
    std::cout << "  first(syms) borrows -> " << f << " (syms still in scope)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Week 0, Day 2: Values, References, and Pointers\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_semantics();
    curriculum::demo_borrowing();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Value = the data (copies are independent). Reference = another name\n"
        "     for an object. Pointer = a variable holding an address (nullable).\n"
        "  2. Pass read-only-and-big by const&, mutable by &, small by value.\n"
        "  3. const& gives a zero-copy read-only view -- the everyday parameter.\n"
        "  4. Never return a reference/pointer to a local: it dangles (UB).\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Reference declaration — lvalue/rvalue references, binding
//   rules, and reference collapsing
//   https://en.cppreference.com/w/cpp/language/reference
// - cppreference: Pointer declaration — pointer semantics, null pointers, and
//   how a pointer differs from a reference
//   https://en.cppreference.com/w/cpp/language/pointer
// =============================================================================
