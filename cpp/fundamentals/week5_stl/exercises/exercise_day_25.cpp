#include <cassert>
#include <cstdio>
#include <ranges>
#include <string>
#include <vector>

/*
Exercise - Day 25: Ranges and Views (C++20)
===========================================

Problem:
    You receive a stream of raw quote prices. Build a LAZY view pipeline that:
      - keeps only valid quotes (price > 0),
      - converts each price to basis points relative to a reference,
        bps = (p - reference) / reference * 10000, truncated to long,
      - takes the first N results.
    The pipeline must allocate NO intermediate container (materialize only at the
    sink). Then use a projection to find the best (lowest-price) order in a book.

Quiz:
Q1: How many intermediate vectors does a filter|transform|take pipeline allocate?
A1: zero; views are lazy and non-owning, producing elements one at a time on demand.

Q2: What is the danger of returning a view built over a local container?
A2: the view is non-owning; once the local dies the view dangles (use-after-free).

Q3: What does the projection argument to ranges::min_element do?
A3: it maps each element to a key (e.g. &Order::price) that the comparator uses,
    so you sort/search "by" a field without writing a custom comparator.

Fill in the TODO blocks so tests() passes, then compare with the solution file.
*/


namespace curriculum {

namespace views = std::views;
namespace ranges = std::ranges;

struct Order {
    std::string id;
    double price;
};

// A lazy pipeline that materializes only at the sink.
std::vector<long> first_n_bps(const std::vector<double>& prices,
                              double reference, int n) {
    // TODO(you): build prices | filter(>0) | transform(to bps) | take(n),
    // then copy the pipeline into a single output vector and return it.
    (void)prices;
    (void)reference;
    (void)n;
    return {};
}

// Find the cheapest order using a projection (compare by .price).
const Order& best_order(const std::vector<Order>& book) {
    // TODO(you): use ranges::min_element with the &Order::price projection.
    return book.front();   // wrong: ignores price
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    std::vector<double> prices{100.5, -1.0, 101.0, 0.0, 102.0, 103.0};
    // valid: 100.5,101.0,102.0,103.0 -> bps 50,100,200,300 ; take 3
    auto bps = first_n_bps(prices, 100.0, 3);
    assert((bps == std::vector<long>{50, 100, 200}));

    // Fewer than n valid results: take() just yields what exists.
    std::vector<double> few{-5.0, 200.0, 0.0};
    auto only_one = first_n_bps(few, 100.0, 3);
    assert((only_one == std::vector<long>{10000}));  // (200-100)/100*10000

    std::vector<Order> book{{"A", 101.5}, {"B", 100.0}, {"C", 102.3}};
    assert(best_order(book).id == "B");
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
