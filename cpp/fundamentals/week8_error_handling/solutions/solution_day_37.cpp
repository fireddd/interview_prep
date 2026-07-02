#include <cassert>
#include <cstdio>
#include <stdexcept>

/*
Solution - Day 37: Exceptions and Exception-Safety Guarantees
=============================================================
Strong-guarantee transfer: all validation (throwing) happens before any state
is mutated; the two assignments that commit the transfer cannot throw.
*/


namespace curriculum {

class Account {
    long long cents_;
public:
    explicit Account(long long cents) : cents_(cents) {}
    long long balance() const noexcept { return cents_; }

    void transfer_into(Account& other, long long amount) {
        if (amount <= 0)     throw std::invalid_argument("amount must be positive");
        if (amount > cents_) throw std::runtime_error("insufficient funds");
        // ---- point of no return: only nothrow ops below this line ----
        cents_ -= amount;
        other.cents_ += amount;
    }
};

}  // namespace curriculum


static void tests() {
    using curriculum::Account;

    // Successful transfer moves funds.
    Account a(10000), b(0);
    a.transfer_into(b, 2500);
    assert(a.balance() == 7500);
    assert(b.balance() == 2500);

    // Insufficient funds: strong guarantee -> both balances unchanged.
    {
        long long a_before = a.balance(), b_before = b.balance();
        bool threw = false;
        try {
            a.transfer_into(b, 999999);
        } catch (const std::runtime_error&) {
            threw = true;
        }
        assert(threw);
        assert(a.balance() == a_before);
        assert(b.balance() == b_before);
    }

    // Non-positive amount: throws invalid_argument, balances unchanged.
    {
        long long a_before = a.balance(), b_before = b.balance();
        bool threw = false;
        try {
            a.transfer_into(b, 0);
        } catch (const std::invalid_argument&) {
            threw = true;
        }
        assert(threw);
        assert(a.balance() == a_before);
        assert(b.balance() == b_before);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
