#include <cassert>
#include <cstddef>
#include <cstdio>
#include <vector>

/*
Solution - Day 5: Const Correctness, References, and Pointers
=============================================================

Problem:
    Make a small OrderBook const-correct. A const OrderBook must permit reads but
    forbid writes, and the accessor should hand out read-only access on const
    objects and writable access on mutable ones. Add a logical-const cache for a
    derived value (the total resting quantity) using a mutable member.

    1. best_bid() (given) is a const/non-const overload pair.
    2. Implement total_qty() const that lazily computes and CACHES its result in
       the mutable member cached_total_ (logical const), invalidated by any
       mutation via dirty_.
    3. Implement sum_view() (zero-copy const& read) and apply() (reference =
       mandatory, pointer = optional/nullable).

Quiz:
Q1: How does the compiler pick between the const and non-const overload?
A1: by the const-qualification of the object the member is called on

Q2: What is logical const and how is it expressed?
A2: an operation that does not change the object's observable state may modify
    mutable members (e.g. a cache) even inside a const member function

Q3: When do you prefer a pointer parameter over a reference parameter?
A3: when the argument is optional/nullable or must be rebindable; a reference
    signals a mandatory, always-valid relationship
*/


namespace curriculum {

class OrderBook {
public:
    void add_bid(int price) { bids_.push_back(price); dirty_ = true; }

    // const/non-const overload pair.
    int& best_bid() { dirty_ = true; return top(); }        // writable
    const int& best_bid() const { return top_const(); }     // read-only

    // Logical const: caches the sum; mutation sets dirty_ to invalidate it.
    long long total_qty() const {
        if (dirty_) {
            cached_total_ = 0;
            for (int p : bids_) cached_total_ += p;
            dirty_ = false;
        }
        return cached_total_;
    }

    std::size_t depth() const { return bids_.size(); }

private:
    int& top() { return bids_.back(); }
    const int& top_const() const { return bids_.back(); }

    std::vector<int> bids_;
    mutable long long cached_total_{0};
    mutable bool      dirty_{true};
};

// Zero-copy read-only view via const&.
long long sum_view(const std::vector<int>& v) {
    long long s = 0;
    for (int x : v) s += x;
    return s;
}

// Reference = mandatory; pointer = optional/nullable.
void apply(int& required_out, const int* optional_bonus) {
    required_out += 1;
    if (optional_bonus) required_out += *optional_bonus;
}

}  // namespace curriculum


static void tests() {
    using curriculum::OrderBook;

    OrderBook book;
    book.add_bid(101);
    book.add_bid(102);
    book.add_bid(103);
    assert(book.depth() == 3);

    // non-const overload is writable
    book.best_bid() = 110;
    assert(book.best_bid() == 110);

    // const overload yields a read-only view with the same value
    const OrderBook& view = book;
    assert(view.best_bid() == 110);
    assert(view.depth() == 3);

    // total_qty computes then serves from cache; both calls agree
    long long t1 = view.total_qty();  // 101 + 102 + 110
    long long t2 = view.total_qty();
    assert(t1 == 313);
    assert(t2 == 313);

    // a mutation must invalidate the cache
    book.add_bid(7);
    assert(view.total_qty() == 320);

    // zero-copy const& view
    std::vector<int> data{5, 6, 7};
    assert(curriculum::sum_view(data) == 18);

    // reference mandatory, pointer optional
    int cfg = 10;
    curriculum::apply(cfg, nullptr);
    assert(cfg == 11);
    int bonus = 5;
    curriculum::apply(cfg, &bonus);
    assert(cfg == 17);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
