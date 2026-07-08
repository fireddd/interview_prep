#include <algorithm>
#include <cmath>
#include <cstddef>
#include <functional>
#include <iostream>
#include <numeric>
#include <string>
#include <vector>

/*
Day 24: Algorithms and Numeric
==============================

The <algorithm> and <numeric> headers are a library of correct, tuned building
blocks. Reaching for a named algorithm instead of a hand-rolled loop is clearer,
harder to get wrong, and often faster (the implementation may vectorize).

Topics Covered:
    1. transform / for_each / count_if / find_if / all_of
    2. sort / stable_sort / nth_element / partial_sort and their complexities
    3. the erase-remove idiom (and C++20 std::erase / std::erase_if)
    4. <numeric>: accumulate, reduce, inner_product, partial_sum, iota
    5. lower_bound / upper_bound / binary_search on sorted ranges
    6. parallel execution policies (std::execution) and when they pay off

Expert checkpoints:
    - Explain why remove() doesn't change size and needs a following erase().
    - Contrast accumulate (sequential, ordered) with reduce (may reorder).
    - Give the complexity of sort, nth_element, and partial_sort.
    - HFT angle: nth_element for percentile latency without a full sort;
      lower_bound for O(log n) price-level lookup; execution policies only help
      when the per-element work dwarfs synchronization overhead.

    Note: parallel execution policies (std::execution::par) may require linking
    a parallel backend (e.g. -ltbb on libstdc++). This file demonstrates the
    API and stays correct with the default sequential policy.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// transform maps each element; count_if/find_if/all_of express intent directly.
void demo_transform_query() {
    std::cout << "Demo: transform + predicate queries\n";
    std::vector<int> v{1, -2, 3, -4, 5};
    std::vector<int> abs_v(v.size());
    std::transform(v.begin(), v.end(), abs_v.begin(),
                   [](int x) { return std::abs(x); });
    std::cout << "  |values| first=" << abs_v.front() << " last=" << abs_v.back() << '\n';
    std::cout << "  count negative=" << std::count_if(v.begin(), v.end(),
                                                      [](int x) { return x < 0; }) << '\n';
    auto it = std::find_if(v.begin(), v.end(), [](int x) { return x > 2; });
    std::cout << "  first >2 = " << *it << '\n';
    std::cout << "  all nonzero=" << std::boolalpha
              << std::all_of(v.begin(), v.end(), [](int x) { return x != 0; }) << '\n';
}

// sort variants trade full ordering for less work when you don't need all of it.
void demo_sorting() {
    std::cout << "Demo: sort / nth_element / partial_sort\n";
    std::vector<int> a{5, 3, 8, 1, 9, 2, 7};
    std::sort(a.begin(), a.end());                   // O(n log n) full order
    std::cout << "  sorted min=" << a.front() << " max=" << a.back() << '\n';

    std::vector<int> b{5, 3, 8, 1, 9, 2, 7};
    // nth_element: O(n) average, puts the k-th element in place, partitions rest.
    // Perfect for median/percentile without paying for a full sort.
    auto mid = b.begin() + b.size() / 2;
    std::nth_element(b.begin(), mid, b.end());
    std::cout << "  median (nth_element)=" << *mid << '\n';

    std::vector<int> c{5, 3, 8, 1, 9, 2, 7};
    std::partial_sort(c.begin(), c.begin() + 3, c.end());  // top-3 sorted only
    std::cout << "  smallest three=" << c[0] << "," << c[1] << "," << c[2] << '\n';
}

// remove() compacts kept elements to the front and returns the new logical end;
// it cannot resize the container, so you must erase() the tail. C++20 fuses both.
void demo_erase_remove() {
    std::cout << "Demo: erase-remove idiom vs C++20 std::erase_if\n";
    std::vector<int> v{1, 2, 3, 2, 4, 2, 5};
    v.erase(std::remove(v.begin(), v.end(), 2), v.end());   // classic idiom
    std::cout << "  after removing 2s size=" << v.size() << '\n';

    std::vector<int> w{1, 2, 3, 4, 5, 6};
    std::erase_if(w, [](int x) { return x % 2 == 0; });      // C++20 one-liner
    std::cout << "  after erase_if(even) size=" << w.size() << '\n';
}

// <numeric> folds a range to a value; reduce may reorder, accumulate may not.
void demo_numeric() {
    std::cout << "Demo: <numeric> accumulate / reduce / inner_product / iota\n";
    std::vector<int> v(5);
    std::iota(v.begin(), v.end(), 1);                // fill 1,2,3,4,5
    std::cout << "  iota -> 1..5 sum="
              << std::accumulate(v.begin(), v.end(), 0) << '\n';
    // reduce: like accumulate but permitted to reorder/parallelize (needs an
    // associative+commutative op to be deterministic).
    std::cout << "  reduce sum=" << std::reduce(v.begin(), v.end(), 0) << '\n';
    std::vector<int> w{2, 2, 2, 2, 2};
    std::cout << "  inner_product (dot)="
              << std::inner_product(v.begin(), v.end(), w.begin(), 0) << '\n';
    std::vector<int> ps(v.size());
    std::partial_sum(v.begin(), v.end(), ps.begin());
    std::cout << "  partial_sum last (running total)=" << ps.back() << '\n';
}

// On a sorted range, binary search gives O(log n) membership and bounds.
void demo_binary_search() {
    std::cout << "Demo: lower_bound / upper_bound on a sorted range\n";
    std::vector<int> ladder{100, 101, 102, 105, 110};   // must be sorted
    auto lo = std::lower_bound(ladder.begin(), ladder.end(), 102); // first >= 102
    auto hi = std::upper_bound(ladder.begin(), ladder.end(), 102); // first  > 102
    std::cout << "  lower_bound(102)=" << *lo
              << " upper_bound(102)=" << *hi << '\n';
    std::cout << "  binary_search(105)=" << std::boolalpha
              << std::binary_search(ladder.begin(), ladder.end(), 105) << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 24: Algorithms and Numeric\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "transform / for_each / count_if / find_if / all_of",
        "sort / nth_element / partial_sort and complexities",
        "erase-remove idiom and C++20 std::erase_if",
        "accumulate / reduce / inner_product / partial_sum / iota",
        "lower_bound / upper_bound / binary_search",
        "std::execution parallel policies (API + caveats)"
    });
    curriculum::demo_transform_query();
    curriculum::demo_sorting();
    curriculum::demo_erase_remove();
    curriculum::demo_numeric();
    curriculum::demo_binary_search();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — <algorithm> library: the full catalogue of tuned building
//   blocks to reach for instead of hand-rolled loops.
//   https://en.cppreference.com/w/cpp/algorithm
// - cppreference — std::remove: why it only reorders (returns the new logical
//   end) and must be paired with erase() — the erase-remove idiom.
//   https://en.cppreference.com/w/cpp/algorithm/remove
// - cppreference — std::nth_element: O(n)-average partial selection for a
//   percentile (e.g. p99 latency) without a full sort.
//   https://en.cppreference.com/w/cpp/algorithm/nth_element
// - cppreference — std::reduce: like accumulate but may reorder/parallelize,
//   so it needs an associative + commutative op (contrast the two).
//   https://en.cppreference.com/w/cpp/algorithm/reduce
// =============================================================================
