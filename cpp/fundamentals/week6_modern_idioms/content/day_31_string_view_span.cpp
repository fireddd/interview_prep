#include <array>
#include <cstddef>
#include <iostream>
#include <numeric>
#include <span>
#include <string>
#include <string_view>
#include <vector>

/*
Day 31: std::string_view and std::span
=======================================

std::string_view (C++17) and std::span (C++20) are *non-owning views*: a
(pointer, length) pair that borrows a contiguous range without copying it. They
turn "accept any string-like / array-like thing" into a single, allocation-free
parameter type. The power and the peril are the same fact: a view owns
nothing. If the underlying buffer is freed, resized, or was a temporary, the
view dangles and you have undefined behavior. In HFT these types are everywhere
on the parse path -- slicing a fixed-width FIX/ITCH message into fields with
zero copies -- but every view must provably outlive nothing and be outlived by
its backing store.

Topics Covered:
    1. string_view as a non-owning (ptr, len) window over char data
    2. cheap slicing: substr/remove_prefix/remove_suffix produce more views
    3. string_view is NOT guaranteed null-terminated (do not pass to C APIs raw)
    4. std::span<T> as a non-owning view over any contiguous range
    5. static extent span<T,N> vs dynamic extent; subspan/first/last
    6. the dangling-view pitfall: temporaries, reallocation, out-of-scope buffers
    7. HFT angle: zero-copy field extraction from a fixed-layout message

Expert checkpoints:
    - Explain why `std::string_view sv = getString();` on a by-value return dangles.
    - State why string_view must not be handed to a function expecting a C string.
    - Show how span decouples an algorithm from vector/array/C-array storage.
    - Identify how push_back/reallocation invalidates an outstanding span.
    - Prefer passing views for read-only ranges; return owning types.
*/


namespace curriculum {

// --- string_view: one parameter type for all string-likes ------------------
// Accepts std::string, string literal, char*, or a slice -- with no allocation.
std::size_t count_char(std::string_view text, char c) {
    std::size_t n = 0;
    for (char ch : text) if (ch == c) ++n;
    return n;
}

void demo_string_view_basics() {
    std::cout << "Demo: string_view accepts any string-like, no copy\n";
    std::string owned = "banana";
    std::cout << "  count 'a' in std::string  = " << count_char(owned, 'a') << '\n';
    std::cout << "  count 'a' in literal       = " << count_char("alfalfa", 'a') << '\n';
    std::cout << "  size/data are a (ptr,len) pair: len=" << std::string_view{owned}.size()
              << '\n';
}

// --- Cheap slicing produces more views (no allocation) ----------------------
// remove_prefix/remove_suffix/substr just move the pointer or shorten the
// length; they never copy characters. Perfect for tokenizing in place.
void demo_slicing() {
    std::cout << "Demo: slicing a string_view is pointer arithmetic, not copying\n";
    std::string_view sv = "  key=value  ";
    while (!sv.empty() && sv.front() == ' ') sv.remove_prefix(1);  // ltrim
    while (!sv.empty() && sv.back()  == ' ') sv.remove_suffix(1);  // rtrim
    auto eq = sv.find('=');
    std::string_view key = sv.substr(0, eq);         // view into the same buffer
    std::string_view val = sv.substr(eq + 1);
    std::cout << "  key=[" << key << "] val=[" << val << "]\n";
}

// --- The null-termination gotcha -------------------------------------------
// A string_view is a length-delimited window; the char after data()+size() may
// be anything. Never pass sv.data() to strlen/printf("%s")/fopen -- materialize
// a std::string first when a C API needs a terminator.
void demo_null_termination() {
    std::cout << "Demo: string_view is NOT guaranteed null-terminated\n";
    std::string_view sv = std::string_view{"ABCDEF"}.substr(0, 3);  // "ABC" window
    std::string c_ready(sv);   // copy to get a real, null-terminated C string
    std::cout << "  view=[" << sv << "] size=" << sv.size()
              << " -> c_str safe=[" << c_ready.c_str() << "]\n";
}

// --- std::span: the same idea for any contiguous range ----------------------
// One function works on vector, std::array, or a C array -- span erases the
// storage kind while keeping bounds. Pass by value (it is just ptr+len).
long sum(std::span<const int> xs) {
    return std::accumulate(xs.begin(), xs.end(), 0L);
}

void demo_span_basics() {
    std::cout << "Demo: std::span decouples an algorithm from its storage\n";
    std::vector<int> v{1, 2, 3, 4};
    std::array<int, 3> a{10, 20, 30};
    int raw[] = {100, 200};
    std::cout << "  sum(vector)=" << sum(v)
              << " sum(array)=" << sum(a)
              << " sum(C array)=" << sum(raw) << '\n';
}

// --- Static vs dynamic extent, and subspans ---------------------------------
// span<T, N> carries its size in the type (compile-time bounds); span<T> holds
// it at run time. first/last/subspan carve out sub-views without copying.
void demo_span_extents() {
    std::cout << "Demo: static extent, dynamic extent, and subspans\n";
    std::array<int, 6> buf{0, 1, 2, 3, 4, 5};
    std::span<int, 6> fixed{buf};             // static extent: size is in the type
    std::span<int>    dynamic = fixed;        // decays to dynamic extent
    auto head = dynamic.first(3);             // view of {0,1,2}
    auto tail = dynamic.last(2);              // view of {4,5}
    auto mid  = dynamic.subspan(2, 2);        // view of {2,3}
    std::cout << "  static extent=" << fixed.size()
              << " head0=" << head[0] << " tail0=" << tail[0]
              << " mid0=" << mid[0] << '\n';
}

// --- The dangling-view pitfalls --------------------------------------------
// (1) A view into a returned-by-value temporary dangles immediately.
// (2) A span into a vector is invalidated by any reallocation (push_back grow).
std::string make_name() { return std::string("ephemeral"); }

void demo_dangling_pitfalls() {
    std::cout << "Demo: views own nothing -- watch the backing store's lifetime\n";
    // BAD (shown as a comment): sv would point into a destroyed temporary.
    //   std::string_view sv = make_name();  // temporary dies at the ';' -> UB
    // GOOD: keep the owner alive for as long as the view is used.
    std::string keep = make_name();
    std::string_view sv = keep;                // valid while `keep` lives
    std::cout << "  safe view over kept string=[" << sv << "]\n";

    std::vector<int> data{1, 2, 3};
    std::span<int> view = data;                // aliases data's current buffer
    // data.push_back(4);   // WOULD reallocate and dangle `view` -> UB if used
    long before = std::accumulate(view.begin(), view.end(), 0L);
    std::cout << "  span sum before any realloc=" << before
              << " (never touch a span after its buffer grows)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 31: std::string_view and std::span\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_string_view_basics();
    curriculum::demo_slicing();
    curriculum::demo_null_termination();
    curriculum::demo_span_basics();
    curriculum::demo_span_extents();
    curriculum::demo_dangling_pitfalls();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. string_view and span are non-owning (ptr, len) views: they borrow a\n";
    std::cout << "     contiguous range with zero copies and zero allocation.\n";
    std::cout << "  2. Slicing a string_view (substr/remove_prefix) yields more views --\n";
    std::cout << "     pointer arithmetic, not character copies.\n";
    std::cout << "  3. string_view is NOT guaranteed null-terminated; materialize a\n";
    std::cout << "     std::string before handing data() to any C API.\n";
    std::cout << "  4. span makes one algorithm work over vector/array/C-array; span<T,N>\n";
    std::cout << "     carries the size in the type, span<T> at run time.\n";
    std::cout << "  5. A view dangles if its backing store is a temporary, goes out of\n";
    std::cout << "     scope, or (for span) is reallocated by a resize.\n";
    std::cout << "  6. HFT: extract fixed-layout message fields as views for zero-copy\n";
    std::cout << "     parsing -- but prove the buffer outlives every view.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — std::basic_string_view: a non-owning (ptr, len) window;
//   cheap substr/remove_prefix and the "not null-terminated" caveat.
//   https://en.cppreference.com/w/cpp/string/basic_string_view
// - cppreference — std::span (C++20): a non-owning view over any contiguous
//   range; static vs dynamic extent, subspan/first/last.
//   https://en.cppreference.com/w/cpp/container/span
// - C++ Core Guidelines SL.str.2 — use std::string_view to pass non-owning
//   character sequences (and why the backing store must outlive the view).
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rstr-view
// =============================================================================
