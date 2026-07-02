#include <cassert>
#include <cstddef>
#include <cstdio>
#include <iterator>
#include <list>
#include <type_traits>
#include <vector>

/*
Exercise - Day 23: Iterator Categories and Traits
==================================================

Problem:
    Write a generic my_distance() that works for ANY iterator category but is O(1)
    for random-access iterators and O(n) for weaker ones -- exactly the tag
    dispatch std::distance uses. Use iterator_traits to select the strategy at
    compile time via an unnamed tag argument. Verify it on a vector
    (random-access), a list (bidirectional), and raw pointers (contiguous).

Quiz:
Q1: Which iterator category can compute (last - first) in O(1)?
A1: random-access (and contiguous); it2 - it1 is a single subtraction.

Q2: Why does std::list provide its own sort() member instead of using std::sort?
A2: std::sort requires random-access iterators; list only offers bidirectional,
    so it exposes a member sort that splices nodes (a merge sort) in O(n log n).

Q3: What does std::iterator_traits<It>::iterator_category give you?
A3: the tag type (input/forward/bidirectional/random_access/contiguous) used to
    dispatch algorithms to the most efficient implementation for that iterator.

Fill in the TODO blocks so tests() passes, then compare with the solution file.
*/


namespace curriculum {

// O(1) path: random-access iterators support subtraction directly.
template <typename It>
std::ptrdiff_t distance_impl(It first, It last, std::random_access_iterator_tag) {
    // TODO(you): return last - first (a single subtraction).
    (void)first;
    (void)last;
    return 0;
}

// O(n) path: weaker iterators must be stepped one link at a time.
template <typename It>
std::ptrdiff_t distance_impl(It first, It last, std::input_iterator_tag) {
    // TODO(you): walk from first to last counting steps.
    (void)first;
    (void)last;
    return 0;
}

// Pick the strategy from the iterator's category tag (compile-time dispatch).
template <typename It>
std::ptrdiff_t my_distance(It first, It last) {
    // TODO(you): read the category from iterator_traits<It> and dispatch to the
    // right distance_impl by passing a value of that tag type.
    (void)first;
    (void)last;
    return 0;
}

}  // namespace curriculum


static void tests() {
    using curriculum::my_distance;

    std::vector<int> v{1, 2, 3, 4, 5, 6, 7};
    std::list<int> l{1, 2, 3, 4};
    int arr[5] = {0, 1, 2, 3, 4};

    assert(my_distance(v.begin(), v.end()) == 7);      // random-access, O(1)
    assert(my_distance(l.begin(), l.end()) == 4);      // bidirectional, O(n)
    assert(my_distance(arr, arr + 5) == 5);            // raw pointers, O(1)

    std::vector<int> empty;
    assert(my_distance(empty.begin(), empty.end()) == 0);

    // Confirm the vector iterator really is random-access (compile-time).
    static_assert(std::is_same_v<
        std::iterator_traits<std::vector<int>::iterator>::iterator_category,
        std::random_access_iterator_tag>);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
