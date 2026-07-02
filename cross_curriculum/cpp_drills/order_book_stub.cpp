// order_book_stub.cpp -- YOUR DRILL (implement, then compile & run)
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread order_book_stub.cpp
//
// Build a price-level limit order book: add / cancel / modify with fast
// best-bid / best-offer (BBO). This is the "build an order book" question at
// HRT, Jump, Optiver/IMC, Citadel Securities, Tower, Headlands, Flow Traders.
//
// Design: aggregate resting quantity per price level in an ordered map, keep an
// order_id -> (side, price, qty) index for direct cancel/modify.
//   - bids: std::map<price, qty, greater<>>  -> begin() is the HIGHEST bid.
//   - asks: std::map<price, qty>             -> begin() is the LOWEST offer.
// BBO is begin() of each map. Implement the five members below.
// Target: ~20 minutes. Firms: HRT, Jump, Optiver/IMC, Citadel Securities.
//
// NOTE: the OTHER classic C++ exchange drill is an epoll/socket TCP server that
// feeds these ops off the wire. epoll is Linux-only -- write and run that part
// on Linux; it will not compile against macOS/libc++.

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <map>
#include <optional>
#include <unordered_map>

namespace drill {

class OrderBook {
public:
    // side: 'B' (buy/bid) or 'S' (sell/ask). Adds qty at price for order id.
    void add(std::uint64_t id, char side, std::int64_t price, std::int64_t qty) {
        // TODO(you): record the order in orders_, and add qty to the correct
        // level map (bids_ for 'B', asks_ for 'S').
        (void)id; (void)side; (void)price; (void)qty;
    }

    // Remove the order entirely. Returns false if unknown.
    bool cancel(std::uint64_t id) {
        // TODO(you): look up the order; subtract its qty from its level (erase
        // the level if it hits zero); erase the order. Return false if unknown.
        (void)id;
        return false;
    }

    // Change an order's resting quantity (same price level). Returns false if
    // unknown or new_qty <= 0.
    bool modify(std::uint64_t id, std::int64_t new_qty) {
        // TODO(you): apply (new_qty - old_qty) as a delta to the order's level,
        // then store new_qty on the order. Return false if unknown / new_qty<=0.
        (void)id; (void)new_qty;
        return false;
    }

    std::optional<std::int64_t> best_bid() const {
        // TODO(you): highest bid price, or nullopt if no bids.
        return std::nullopt;
    }
    std::optional<std::int64_t> best_offer() const {
        // TODO(you): lowest ask price, or nullopt if no asks.
        return std::nullopt;
    }

    // Aggregated resting size at a price (0 if none). Provided.
    std::int64_t bid_size(std::int64_t price) const { return size_at(bids_, price); }
    std::int64_t ask_size(std::int64_t price) const { return size_at(asks_, price); }

private:
    struct Order { char side; std::int64_t price; std::int64_t qty; };
    using Bids = std::map<std::int64_t, std::int64_t, std::greater<std::int64_t>>;
    using Asks = std::map<std::int64_t, std::int64_t>;

    template <class M>
    static std::int64_t size_at(const M& m, std::int64_t price) {
        auto it = m.find(price);
        return it == m.end() ? 0 : it->second;
    }

    [[maybe_unused]] Bids bids_;
    [[maybe_unused]] Asks asks_;
    [[maybe_unused]] std::unordered_map<std::uint64_t, Order> orders_;
};

}  // namespace drill

static void tests() {
    using drill::OrderBook;
    OrderBook b;

    assert(!b.best_bid().has_value());
    assert(!b.best_offer().has_value());

    b.add(1, 'B', 100, 10);
    b.add(2, 'B', 101, 5);
    b.add(3, 'S', 103, 8);
    b.add(4, 'S', 102, 7);
    assert(b.best_bid() == 101);
    assert(b.best_offer() == 102);
    assert(b.bid_size(100) == 10);
    assert(b.ask_size(102) == 7);

    b.add(5, 'B', 101, 4);
    assert(b.bid_size(101) == 9);

    assert(b.cancel(2));
    assert(b.cancel(5));
    assert(b.best_bid() == 100);
    assert(b.bid_size(101) == 0);

    assert(b.modify(4, 3));
    assert(b.ask_size(102) == 3);
    assert(b.best_offer() == 102);

    assert(b.modify(4, 12));
    assert(b.ask_size(102) == 12);

    assert(b.cancel(4));
    assert(b.best_offer() == 103);

    assert(!b.cancel(999));
    assert(!b.modify(999, 5));
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
