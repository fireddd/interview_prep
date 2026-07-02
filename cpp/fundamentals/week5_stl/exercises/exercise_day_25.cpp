#include <iostream>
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
      - takes the first N results.
    The pipeline must allocate NO intermediate container. Then use a projection
    to find the best (lowest-price) order in a small book.

Quiz:
Q1: How many intermediate vectors does a filter|transform|take pipeline allocate?
A1: zero; views are lazy and non-owning, producing elements one at a time on demand.

Q2: What is the danger of returning a view built over a local container?
A2: the view is non-owning; once the local dies the view dangles (use-after-free).

Q3: What does the projection argument to ranges::min_element do?
A3: it maps each element to a key (e.g. &Order::price) that the comparator uses,
    so you sort/search "by" a field without writing a custom comparator.

Fill in the TODO blocks, then compare with solution_demo().
*/


namespace curriculum {

namespace views = std::views;
namespace ranges = std::ranges;

struct Order {
    std::string id;
    double price;
};

// Reference solution: a lazy pipeline that materializes only at the sink.
std::vector<long> first_n_bps(const std::vector<double>& prices,
                              double reference, int n) {
    auto pipeline = prices
        | views::filter([](double p) { return p > 0.0; })            // valid only
        | views::transform([reference](double p) {                    // to basis points
              return static_cast<long>((p - reference) / reference * 10000.0);
          })
        | views::take(n);                                             // first n

    std::vector<long> out;                        // the ONLY allocation, at the sink
    for (long bps : pipeline) out.push_back(bps);
    return out;
}

// Reference solution: find the cheapest order using a projection.
const Order& best_order(const std::vector<Order>& book) {
    auto it = ranges::min_element(book, {}, &Order::price);  // compare by .price
    return *it;
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 25: Ranges and Views\n";
    std::cout << "  - Build a filter|transform|take pipeline with no temp vector.\n";
    std::cout << "  - Use a projection to find the min-price order.\n";
    std::cout << "  - Explain where evaluation actually happens (the sink loop).\n";
}

void solution_demo() {
    std::cout << "Reference solution demo:\n";
    std::vector<double> prices{100.5, -1.0, 101.0, 0.0, 102.0, 103.0};
    auto bps = curriculum::first_n_bps(prices, 100.0, 3);
    std::cout << "  first 3 valid bps vs 100.0:";
    for (long b : bps) std::cout << ' ' << b;
    std::cout << '\n';

    std::vector<curriculum::Order> book{
        {"A", 101.5}, {"B", 100.0}, {"C", 102.3}};
    const auto& best = curriculum::best_order(book);
    std::cout << "  best order id=" << best.id << " price=" << best.price << '\n';
}

int main() {
    todo_practice();
    std::cout << '\n';
    solution_demo();
    return 0;
}
