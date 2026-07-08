#include <algorithm>
#include <iostream>
#include <numeric>
#include <ranges>
#include <string>
#include <vector>

/*
Day 25: Ranges and Views (C++20)
================================

C++20 ranges rework the algorithm interface. Instead of (begin, end) pairs you
pass a range object, and lazy "views" let you compose transformations into a
pipeline that does no work until iterated -- no intermediate containers.

Topics Covered:
    1. range algorithms: std::ranges::sort/find/count take a whole range
    2. views are lazy, non-owning adaptors (filter, transform, take, drop)
    3. the pipe operator | composes views left-to-right
    4. lazy evaluation: nothing runs until you iterate the final view
    5. infinite ranges (views::iota) made finite with take
    6. projections: pass a member/function to sort/find "by" a field

Expert checkpoints:
    - Explain why a view does no work at construction (lazy) and owns nothing.
    - Trace how `v | filter | transform` evaluates element-by-element on demand.
    - State the dangling pitfall: a view over a temporary outlives its data.
    - HFT angle: pipelines avoid allocating intermediate vectors and keep data
      in registers/cache; projections express "sort orders by price" cleanly.
*/


namespace curriculum {

namespace views = std::views;
namespace ranges = std::ranges;

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// Range algorithms take a whole range -- no begin()/end() boilerplate.
void demo_range_algorithms() {
    std::cout << "Demo: std::ranges algorithms take a whole range\n";
    std::vector<int> v{5, 3, 8, 1, 9, 2};
    ranges::sort(v);                                 // no (begin, end) pair
    std::cout << "  sorted min=" << v.front() << " max=" << v.back() << '\n';
    std::cout << "  count > 4 = " << ranges::count_if(v, [](int x) { return x > 4; }) << '\n';
    auto it = ranges::find(v, 8);
    std::cout << "  found 8 at index=" << (it - v.begin()) << '\n';
}

// A view is a lazy pipeline: filter then transform, composed with the pipe.
void demo_lazy_pipeline() {
    std::cout << "Demo: lazy view pipeline (filter | transform)\n";
    std::vector<int> v{1, 2, 3, 4, 5, 6, 7, 8};
    auto pipeline = v
        | views::filter([](int x) { return x % 2 == 0; })  // keep evens
        | views::transform([](int x) { return x * x; });    // square them
    // No work has happened yet. Elements are produced one at a time on iteration.
    std::cout << "  even squares:";
    for (int x : pipeline) std::cout << ' ' << x;
    std::cout << '\n';
}

// take/drop slice a range; iota can be infinite and take makes it finite.
void demo_take_drop_iota() {
    std::cout << "Demo: views::iota + take (finite slice of an infinite range)\n";
    // views::iota(1) is a conceptually infinite sequence 1,2,3,...; lazy views
    // make it safe because take() stops after 5 elements.
    auto first_five = views::iota(1) | views::take(5);
    std::cout << "  first five:";
    for (int x : first_five) std::cout << ' ' << x;
    std::cout << '\n';

    std::vector<int> v{10, 20, 30, 40, 50};
    std::cout << "  drop(2):";
    for (int x : v | views::drop(2)) std::cout << ' ' << x;
    std::cout << '\n';
}

// Projections let an algorithm operate "by" a field without a custom comparator.
struct Order {
    std::string id;
    double price;
    int qty;
};

void demo_projections() {
    std::cout << "Demo: projections sort/find by a member\n";
    std::vector<Order> book{
        {"A", 101.5, 10}, {"B", 100.0, 5}, {"C", 102.3, 8}};
    // Third argument is the projection: compare using .price, default less.
    ranges::sort(book, {}, &Order::price);
    std::cout << "  cheapest=" << book.front().id
              << " @ " << book.front().price << '\n';
    // find_if with a projection: search by price field directly.
    auto it = ranges::find_if(book, [](double p) { return p > 102.0; }, &Order::price);
    std::cout << "  first price>102 -> id=" << it->id << '\n';
}

// Views own nothing: a view over a temporary dangles once the temporary dies.
void demo_dangling_warning() {
    std::cout << "Demo: views are non-owning (dangling caution)\n";
    std::vector<int> data{1, 2, 3, 4};
    auto evens = data | views::filter([](int x) { return x % 2 == 0; });
    // 'evens' references 'data'. This is fine while 'data' is alive. Returning
    // a view built over a local vector, or over a temporary, would dangle --
    // std::ranges::dangling exists precisely to catch some of these at compile time.
    std::cout << "  evens over live data:";
    for (int x : evens) std::cout << ' ' << x;
    std::cout << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 25: Ranges and Views (C++20)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "std::ranges algorithms over whole ranges",
        "lazy non-owning views (filter/transform/take/drop)",
        "pipe operator composition",
        "lazy evaluation: no work until iterated",
        "views::iota infinite ranges bounded by take",
        "projections: operate by a member/function"
    });
    curriculum::demo_range_algorithms();
    curriculum::demo_lazy_pipeline();
    curriculum::demo_take_drop_iota();
    curriculum::demo_projections();
    curriculum::demo_dangling_warning();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — Ranges library (C++20): range algorithms that take a whole
//   range, plus lazy, non-owning view adaptors.
//   https://en.cppreference.com/w/cpp/ranges
// - cppreference — std::ranges::filter_view: a lazy view yielding only the
//   elements matching a predicate, computed on demand.
//   https://en.cppreference.com/w/cpp/ranges/filter_view
// - cppreference — std::ranges::transform_view: lazy element-wise mapping that
//   composes with | into a pipeline allocating no intermediates.
//   https://en.cppreference.com/w/cpp/ranges/transform_view
// - cppreference — std::ranges::iota_view: an (optionally infinite) sequence
//   made finite with views::take.
//   https://en.cppreference.com/w/cpp/ranges/iota_view
// =============================================================================
