#include <iostream>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 5: Const Correctness, References, and Pointers
=============================================================

Problem:
    Make a small OrderBook const-correct. A const OrderBook must permit reads but
    forbid writes, and the accessor should hand out read-only access on const
    objects and writable access on mutable ones. Add a logical-const cache for a
    derived value (the total resting quantity) using a mutable member.

    1. Provide a const/non-const overload pair for best_bid() so:
         - on a mutable book you can modify the returned level
         - on a const book you get a read-only reference
    2. Implement total_qty() const that lazily computes and CACHES its result in
       a mutable member (logical const), invalidated by any mutation.
    3. Show a const& parameter giving a zero-copy read-only view, and contrast a
       reference (mandatory) with a pointer (optional/nullable).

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

void solution() {
    std::cout << "Solution: const-correct OrderBook + logical const cache\n";
    OrderBook book;
    book.add_bid(101);
    book.add_bid(102);
    book.add_bid(103);

    book.best_bid() = 110;                 // non-const overload -> writable
    std::cout << "  after write, best_bid=" << book.best_bid() << '\n';

    const OrderBook& view = book;          // const view
    std::cout << "  const view best_bid=" << view.best_bid()
              << " depth=" << view.depth() << '\n';

    std::cout << "  total_qty (computes+caches)=" << view.total_qty() << '\n';
    std::cout << "  total_qty (served from cache)=" << view.total_qty() << '\n';

    std::vector<int> data{5, 6, 7};
    std::cout << "  const& zero-copy sum_view=" << sum_view(data) << '\n';

    int cfg = 10;
    apply(cfg, nullptr);                   // optional absent
    int bonus = 5;
    apply(cfg, &bonus);                    // optional present
    std::cout << "  reference-required/pointer-optional result=" << cfg << '\n';
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 5: Const Correctness / References / Pointers\n";
    std::cout << "  - Add best_ask() with the same const/non-const overload pair.\n";
    std::cout << "  - Prove const_cast-ing away const on a truly-const object is UB.\n";
    std::cout << "  - Replace the pointer parameter with std::optional<int>.\n";
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution();
    return 0;
}
