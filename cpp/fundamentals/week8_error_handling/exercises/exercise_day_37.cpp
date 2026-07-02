#include <iostream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 37: Exceptions and Exception-Safety Guarantees
=============================================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Problem:
    Build an `Account` whose `transfer_into(other, amount)` moves funds from
    one account to another and must provide the STRONG exception guarantee: if
    anything throws, BOTH balances are exactly as they were before the call.
    The reference solution below shows the commit-or-rollback pattern where all
    validation (the throwing part) happens before any state is mutated.

Quiz:
Q1: What are the three exception-safety guarantees, weakest to strongest?
A1: basic (valid but unspecified, no leaks), strong (commit-or-rollback), nothrow

Q2: What is the mechanism that makes stack unwinding release resources?
A2: RAII -- destructors of fully-constructed locals run as the exception propagates

Q3: How do you upgrade an operation from the basic to the strong guarantee?
A3: do all throwing work on a temporary/copy, then commit with nothrow ops (copy-and-swap)

Q4: Why must a destructor never throw?
A4: if it throws during unwinding of another exception, std::terminate is called
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// Strong-guarantee account transfer: validate first (may throw), mutate last
// (cannot throw). If validation fails, no balance was touched.
class Account {
    long long cents_;
public:
    explicit Account(long long cents) : cents_(cents) {}
    long long balance() const noexcept { return cents_; }

    // STRONG guarantee: throws before any mutation, so on throw both accounts
    // are unchanged. The two assignments at the end are nothrow.
    void transfer_into(Account& other, long long amount) {
        if (amount <= 0)          throw std::invalid_argument("amount must be positive");
        if (amount > cents_)      throw std::runtime_error("insufficient funds");
        // ---- point of no return: only nothrow ops below this line ----
        cents_ -= amount;
        other.cents_ += amount;
    }
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 37: Exception-Safety Guarantees\n";
    std::cout << "  - Implement transfer_into so it provides the STRONG guarantee.\n";
    std::cout << "  - Add a copy-and-swap setter that replaces a vector member.\n";
    std::cout << "  - Add a failure experiment: throw AFTER a partial mutation and\n";
    std::cout << "    observe the broken invariant (that is only the basic guarantee).\n";
}

void solution_demo() {
    using curriculum::Account;
    Account a(10000), b(0);

    // Successful transfer.
    a.transfer_into(b, 2500);
    std::cout << "  after ok transfer: a=" << a.balance() << " b=" << b.balance() << '\n';

    // Failing transfer must leave BOTH balances untouched (strong guarantee).
    long long a_before = a.balance(), b_before = b.balance();
    try {
        a.transfer_into(b, 999999);  // insufficient funds -> throws
    } catch (const std::exception& e) {
        std::cout << "  caught: " << e.what() << '\n';
    }
    bool unchanged = (a.balance() == a_before) && (b.balance() == b_before);
    std::cout << "  after failed transfer: a=" << a.balance() << " b=" << b.balance()
              << " unchanged=" << unchanged << " (strong guarantee held)\n";
}

int main() {
    curriculum::print_topics({
        "basic / strong / nothrow guarantees",
        "stack unwinding and RAII cleanup",
        "commit-or-rollback via validate-first",
        "destructors must not throw"
    });
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
