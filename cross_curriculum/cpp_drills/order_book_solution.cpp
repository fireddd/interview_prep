// order_book_solution.cpp -- REFERENCE
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread order_book_solution.cpp
//
// Drill: a price-level limit order book supporting add / cancel / modify with
// fast best-bid / best-offer (BBO). This is the "build an order book" question
// at HRT, Jump, Optiver/IMC, Citadel Securities, Tower, Headlands, Flow Traders.
//
// Design: aggregate resting quantity per price level in an ordered map, and keep
// an order_id -> (side, price, qty) index so cancel/modify are direct lookups.
//   - bids: std::map<price, qty, greater<>>  -> begin() is the HIGHEST bid.
//   - asks: std::map<price, qty>             -> begin() is the LOWEST offer.
// BBO is begin() of each map: O(1) amortized on a red-black tree (no scan). A
// production HFT book replaces the tree with a flat array indexed by ticks for
// true O(1), but the map version is the correct, clear interview answer.
//
// NOTE: the OTHER classic C++ exchange drill is an epoll/socket TCP server that
// feeds these ops off the wire. epoll is Linux-only -- write and run that part
// on Linux; it will not compile against macOS/libc++. The book logic here is
// portable and is the piece worth drilling cold.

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
        orders_[id] = Order{side, price, qty};
        if (side == 'B') bids_[price] += qty;
        else             asks_[price] += qty;
    }

    // Remove the order entirely. Returns false if unknown.
    bool cancel(std::uint64_t id) {
        auto it = orders_.find(id);
        if (it == orders_.end()) return false;
        remove_qty(it->second.side, it->second.price, it->second.qty);
        orders_.erase(it);
        return true;
    }

    // Change an order's resting quantity (same price level). Returns false if
    // unknown or new_qty <= 0 (use cancel to remove).
    bool modify(std::uint64_t id, std::int64_t new_qty) {
        auto it = orders_.find(id);
        if (it == orders_.end() || new_qty <= 0) return false;
        Order& o = it->second;
        const std::int64_t delta = new_qty - o.qty;    // apply the delta
        if (o.side == 'B') bids_[o.price] += delta;
        else               asks_[o.price] += delta;
        o.qty = new_qty;
        return true;
    }

    std::optional<std::int64_t> best_bid() const {
        if (bids_.empty()) return std::nullopt;
        return bids_.begin()->first;                   // highest bid
    }
    std::optional<std::int64_t> best_offer() const {
        if (asks_.empty()) return std::nullopt;
        return asks_.begin()->first;                   // lowest ask
    }

    // Aggregated resting size at a price (0 if none).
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

    // Erase the level if it drops to zero so best_* never returns a stale price.
    void remove_qty(char side, std::int64_t price, std::int64_t qty) {
        if (side == 'B') { if ((bids_[price] -= qty) <= 0) bids_.erase(price); }
        else             { if ((asks_[price] -= qty) <= 0) asks_.erase(price); }
    }

    Bids bids_;
    Asks asks_;
    std::unordered_map<std::uint64_t, Order> orders_;
};

}  // namespace drill

static void tests() {
    using drill::OrderBook;
    OrderBook b;

    assert(!b.best_bid().has_value());
    assert(!b.best_offer().has_value());

    // Build a book:  bids 100(x10),101(x5)  asks 103(x8),102(x7)
    b.add(1, 'B', 100, 10);
    b.add(2, 'B', 101, 5);
    b.add(3, 'S', 103, 8);
    b.add(4, 'S', 102, 7);
    assert(b.best_bid() == 101);          // highest bid
    assert(b.best_offer() == 102);        // lowest ask
    assert(b.bid_size(100) == 10);
    assert(b.ask_size(102) == 7);

    // Add more size at the top bid -> aggregation.
    b.add(5, 'B', 101, 4);
    assert(b.bid_size(101) == 9);

    // Cancel the whole top bid level (both orders) -> BBO moves down.
    assert(b.cancel(2));
    assert(b.cancel(5));
    assert(b.best_bid() == 100);
    assert(b.bid_size(101) == 0);

    // Modify: shrink the top ask's size; price level stays, size updates.
    assert(b.modify(4, 3));               // 102 was 7, now 3
    assert(b.ask_size(102) == 3);
    assert(b.best_offer() == 102);

    // Modify the last order at a level to a bigger size.
    assert(b.modify(4, 12));
    assert(b.ask_size(102) == 12);

    // Cancel the lowest ask -> BBO offer moves up.
    assert(b.cancel(4));
    assert(b.best_offer() == 103);

    // Unknown ids are rejected.
    assert(!b.cancel(999));
    assert(!b.modify(999, 5));
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
