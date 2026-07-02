#include <cassert>
#include <cstdio>
#include <ranges>
#include <string>
#include <vector>

/*
Solution - Day 25: Ranges and Views (C++20)
===========================================
Complete, working lazy-pipeline implementation.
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

// Find the cheapest order using a projection (compare by .price).
const Order& best_order(const std::vector<Order>& book) {
    auto it = ranges::min_element(book, {}, &Order::price);  // compare by .price
    return *it;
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
