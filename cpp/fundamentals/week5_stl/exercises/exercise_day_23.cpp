#include <cstddef>
#include <iostream>
#include <iterator>
#include <list>
#include <string>
#include <type_traits>
#include <vector>

/*
Exercise - Day 23: Iterator Categories and Traits
==================================================

Problem:
    Write a generic distance() that works for ANY iterator category but is O(1)
    for random-access iterators and O(n) for weaker ones -- exactly the tag
    dispatch std::distance uses. Use iterator_traits to select the strategy at
    compile time. Verify it on both a vector (random-access) and a list
    (bidirectional).

Quiz:
Q1: Which iterator category can compute (last - first) in O(1)?
A1: random-access (and contiguous); it2 - it1 is a single subtraction.

Q2: Why does std::list provide its own sort() member instead of using std::sort?
A2: std::sort requires random-access iterators; list only offers bidirectional,
    so it exposes a member sort that splices nodes (a merge sort) in O(n log n).

Q3: What does std::iterator_traits<It>::iterator_category give you?
A3: the tag type (input/forward/bidirectional/random_access/contiguous) used to
    dispatch algorithms to the most efficient implementation for that iterator.

Fill in the TODO blocks, then compare with solution_demo().
*/


namespace curriculum {

// O(1) path: random-access iterators support subtraction directly.
template <typename It>
std::ptrdiff_t distance_impl(It first, It last, std::random_access_iterator_tag) {
    return last - first;
}

// O(n) path: weaker iterators must be stepped one link at a time.
template <typename It>
std::ptrdiff_t distance_impl(It first, It last, std::input_iterator_tag) {
    std::ptrdiff_t n = 0;
    for (; first != last; ++first) ++n;
    return n;
}

// Reference solution: pick the strategy from the iterator's category tag.
template <typename It>
std::ptrdiff_t my_distance(It first, It last) {
    using Cat = typename std::iterator_traits<It>::iterator_category;
    return distance_impl(first, last, Cat{});    // tag dispatch at compile time
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 23: Iterator Categories and Traits\n";
    std::cout << "  - Implement my_distance with iterator_traits tag dispatch.\n";
    std::cout << "  - Confirm O(1) for vector and O(n) walk for list.\n";
    std::cout << "  - Add a my_advance that adapts the same way.\n";
}

void solution_demo() {
    std::cout << "Reference solution demo:\n";
    std::vector<int> v{1, 2, 3, 4, 5, 6, 7};
    std::list<int> l{1, 2, 3, 4};
    std::cout << "  my_distance(vector) = "
              << curriculum::my_distance(v.begin(), v.end()) << " (O(1) path)\n";
    std::cout << "  my_distance(list)   = "
              << curriculum::my_distance(l.begin(), l.end()) << " (O(n) path)\n";

    // Prove the dispatch is compile-time by asserting the vector took O(1) route.
    static_assert(std::is_same_v<
        std::iterator_traits<std::vector<int>::iterator>::iterator_category,
        std::random_access_iterator_tag>);
    std::cout << "  static_assert: vector iterator is random-access -> OK\n";
}

int main() {
    todo_practice();
    std::cout << '\n';
    solution_demo();
    return 0;
}
