#include <cassert>
#include <cstdio>
#include <stdexcept>

/*
Exercise - Day 37: Exceptions and Exception-Safety Guarantees
=============================================================

Problem:
    Build an `Account` whose `transfer_into(other, amount)` moves funds from one
    account to another and provides the STRONG exception guarantee: if anything
    throws, BOTH balances are exactly as they were before the call.

    Requirements for `transfer_into(Account& other, long long amount)`:
      - throw std::invalid_argument if amount <= 0
      - throw std::runtime_error   if amount > this->balance() (insufficient funds)
      - otherwise move `amount` cents from *this to `other`
    All validation (the throwing part) must happen BEFORE any state is mutated,
    so a thrown exception leaves both balances untouched (commit-or-rollback).

    Fill in the TODO(you) body so the tests below pass.

Quiz:
Q1: What are the three exception-safety guarantees, weakest to strongest?
A1: basic (valid but unspecified state, no leaks), strong (commit-or-rollback),
    nothrow.

Q2: What mechanism makes stack unwinding release resources?
A2: RAII -- destructors of fully-constructed locals run as the exception
    propagates out of their scope.

Q3: How do you upgrade an operation from the basic to the strong guarantee?
A3: do all throwing work on a temporary/copy first, then commit with nothrow
    operations only (the copy-and-swap idiom).

Q4: Why must a destructor never throw?
A4: if it throws while another exception is already unwinding the stack,
    std::terminate is called.
*/


namespace curriculum {

// Strong-guarantee account transfer: validate first (may throw), mutate last
// (cannot throw). If validation fails, no balance is touched.
class Account {
    long long cents_;
public:
    explicit Account(long long cents) : cents_(cents) {}
    long long balance() const noexcept { return cents_; }

    // STRONG guarantee: must throw BEFORE any mutation, so on throw both
    // accounts are unchanged. Only nothrow ops may run after validation.
    void transfer_into(Account& other, long long amount) {
        // TODO(you): validate (throw std::invalid_argument / std::runtime_error)
        // BEFORE mutating, then move the funds with nothrow assignments.
        (void)other;
        (void)amount;
        throw std::logic_error("not implemented");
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
