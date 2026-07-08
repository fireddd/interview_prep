#include <cstdint>
#include <iostream>
#include <limits>
#include <memory>
#include <string>
#include <vector>

/*
Day 32: Undefined Behavior and Sanitizers
==========================================

Undefined behavior (UB) is the C++ standard's escape hatch: when a program
does something the standard leaves "undefined", the compiler is licensed to
assume it never happens and to optimize accordingly. That assumption is the
source of both C++'s speed and its most vicious bugs. A single signed overflow
or one-past-the-end read does not merely produce a wrong value -- it poisons
the whole translation: the optimizer may delete your bounds checks, reorder
your I/O, or "prove" a branch unreachable. In HFT this matters twice over: the
hot path is compiled at -O2/-O3 where UB assumptions bite hardest, and a
mispriced order from a UB-corrupted computation is a real financial loss.

The professional stance is: write UB-free code, and *prove* it with sanitizers
(ASan for memory errors, UBSan for language-level UB, TSan for data races) in
CI and in stress harnesses -- then ship optimized, sanitizer-free binaries.

Topics Covered:
    1. what UB is and why "it worked on my machine" is not a defense
    2. signed integer overflow (UB) vs unsigned wraparound (defined)
    3. out-of-bounds access and one-past-the-end pointer rules
    4. use-after-free / dangling and why the read may "succeed"
    5. other classics: null deref, shift >= width, uninitialized reads,
       invalid enum values, strict-aliasing, missing return
    6. AddressSanitizer (ASan) and UndefinedBehaviorSanitizer (UBSan)
    7. HFT angle: UB assumptions are strongest at -O2/-O3; sanitize in CI,
       fuzz the hot path, keep production builds UB-free rather than "lucky"

Expert checkpoints:
    - For any expression, state whether it is well-defined, implementation-
      defined, unspecified, or undefined -- these are four different things.
    - Explain how UB propagates *backwards* in time across the optimizer.
    - Name the sanitizer that catches each bug class and its rough overhead.
    - Give the defined alternative for every UB you would otherwise write
      (e.g. cast to unsigned before overflowing arithmetic).
*/


namespace curriculum {

// --- Signed overflow (UB) vs unsigned wraparound (defined) -----------------
// int overflow is UB: the optimizer may assume `x + 1 > x` always. Detect
// overflow with __builtin_add_overflow or by computing in a wider/unsigned
// type. Unsigned wraps modulo 2^N by definition -- defined, not "safe".
bool adds_overflow(int a, int b) {
    int result;
    return __builtin_add_overflow(a, b, &result);  // true if it WOULD overflow
}

int safe_add(int a, int b) {
    // Compute in unsigned (wraparound is defined) then cast back. This is the
    // portable idiom for "I want 2's-complement wrap without UB".
    return static_cast<int>(static_cast<unsigned>(a) + static_cast<unsigned>(b));
}

void demo_signed_overflow() {
    std::cout << "Demo: signed overflow is UB; unsigned wrap is defined\n";
    int big = std::numeric_limits<int>::max();
    std::cout << "  INT_MAX + 1 would overflow? " << std::boolalpha
              << adds_overflow(big, 1) << " (UB if you actually do big + 1)\n";
    std::cout << "  safe_add(INT_MAX, 1) via unsigned = " << safe_add(big, 1)
              << " (defined wraparound)\n";
    unsigned u = std::numeric_limits<unsigned>::max();
    std::cout << "  UINT_MAX + 1 = " << (u + 1u) << " (defined: wraps to 0)\n";
}

// --- Out-of-bounds and one-past-the-end ------------------------------------
// Reading v[v.size()] is UB. A pointer to one-past-the-end is legal to FORM
// and compare, but dereferencing it is UB. operator[] does not bounds-check;
// .at() throws. Use .at() / spans / ranges on cold paths, and prove hot-path
// indices are in range with invariants + UBSan/ASan in tests.
int checked_sum(const std::vector<int>& v) {
    long long acc = 0;
    for (std::size_t i = 0; i < v.size(); ++i) acc += v[i];  // i strictly < size
    return static_cast<int>(acc);
}

void demo_out_of_bounds() {
    std::cout << "Demo: bounds -- one-past-end is formable, not dereferenceable\n";
    std::vector<int> v{10, 20, 30};
    const int* end_ptr = v.data() + v.size();  // legal to form and compare
    std::cout << "  sum=" << checked_sum(v)
              << " end pointer formed OK (deref would be UB)\n";
    std::cout << "  distance to end = " << (end_ptr - v.data()) << '\n';
    // v[3] or *end_ptr here -> heap-buffer-overflow, caught instantly by ASan.
}

// --- Use-after-free / dangling ---------------------------------------------
// The freed bytes often still hold the old value, so the read "works" in
// debug and corrupts silently in production. ASan poisons freed memory and
// reports the read, the free, and the original allocation stacks.
void demo_use_after_free() {
    std::cout << "Demo: dangling reference -- the bug ASan is built to catch\n";
    auto p = std::make_unique<int>(42);
    int* raw = p.get();
    std::cout << "  before reset: *raw=" << *raw << '\n';
    p.reset();  // memory freed; `raw` now dangles
    // Reading *raw here is use-after-free UB. We DON'T do it -- we show the
    // safe discipline: never keep a raw alias past the owner's lifetime.
    raw = nullptr;
    std::cout << "  after reset:  raw nulled; never dereference a dangling ptr\n";
}

// --- Shift and other classics ----------------------------------------------
// Shifting by >= the operand width is UB (not "0"). Same class: null deref,
// reading an uninitialized value, dividing by zero, an enum holding a value
// outside its range, and reaching the end of a non-void function.
unsigned safe_shift(unsigned x, unsigned n) {
    if (n >= std::numeric_limits<unsigned>::digits) return 0;  // guard the UB
    return x << n;
}

void demo_shift_and_others() {
    std::cout << "Demo: shift width and other UBSan-visible traps\n";
    std::cout << "  1u << 31 = " << (1u << 31) << " (defined)\n";
    std::cout << "  safe_shift(1, 32) = " << safe_shift(1u, 32u)
              << " (guarded; 1u << 32 would be UB)\n";
    int denom = 3;  // never 0
    std::cout << "  12 / denom = " << (12 / denom)
              << " (dividing by 0 is UB, INT_MIN/-1 too)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 32: Undefined Behavior and Sanitizers\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_signed_overflow();
    curriculum::demo_out_of_bounds();
    curriculum::demo_use_after_free();
    curriculum::demo_shift_and_others();

    std::cout << "\nHOW TO SANITIZE (build flags, not shipped)\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  ASan:  g++ -std=c++20 -fsanitize=address -g file.cpp\n";
    std::cout << "  UBSan: g++ -std=c++20 -fsanitize=undefined -g file.cpp\n";
    std::cout << "  Both:  -fsanitize=address,undefined  (ASan ~2x, TSan ~5-15x)\n";
    std::cout << "  Trap:  -fsanitize=undefined -fno-sanitize-recover=all aborts.\n";

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. UB lets the optimizer assume it never happens; a single UB\n";
    std::cout << "     can delete checks and 'prove' branches -- backwards in time.\n";
    std::cout << "  2. Signed overflow is UB; cast to unsigned for defined wrap.\n";
    std::cout << "  3. OOB and use-after-free may 'work' by luck -- ASan finds them.\n";
    std::cout << "  4. Shift>=width, div-by-zero, missing return: UBSan; uninit reads: MSan.\n";
    std::cout << "  5. HFT: sanitize + fuzz in CI; ship UB-free optimized binaries,\n";
    std::cout << "     never binaries that merely happen to work at -O0.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - LLVM Project Blog — "What Every C Programmer Should Know About Undefined
//   Behavior", Part 1: why UB exists and the optimizations it licenses.
//   https://blog.llvm.org/2011/05/what-every-c-programmer-should-know.html
// - LLVM Project Blog — Part 2: how UB lets the optimizer delete checks and
//   "prove" branches unreachable, so bugs surface only at -O2/-O3.
//   https://blog.llvm.org/2011/05/what-every-c-programmer-should-know_14.html
// - LLVM Project Blog — Part 3: what the compiler can (and cannot) do to warn
//   you, and where sanitizers fit.
//   https://blog.llvm.org/2011/05/what-every-c-programmer-should-know_21.html
// - cppreference — Undefined behavior: the reference distinction between UB,
//   unspecified, and implementation-defined behavior.
//   https://en.cppreference.com/w/cpp/language/ub
// =============================================================================
