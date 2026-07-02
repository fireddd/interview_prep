#include <cassert>
#include <cstddef>
#include <cstdio>
#include <iterator>
#include <list>
#include <type_traits>
#include <vector>

/*
Solution - Day 23: Iterator Categories and Traits
==================================================
Complete, working tag-dispatch implementation.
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

// Pick the strategy from the iterator's category tag (compile-time dispatch).
template <typename It>
std::ptrdiff_t my_distance(It first, It last) {
    using Cat = typename std::iterator_traits<It>::iterator_category;
    return distance_impl(first, last, Cat{});    // tag dispatch at compile time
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
