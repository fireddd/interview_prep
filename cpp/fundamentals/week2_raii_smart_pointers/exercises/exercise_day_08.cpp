#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 8: std::unique_ptr and Exclusive Ownership
=========================================================

Instructions:
    1. Read the quiz answers, then complete the TODOs.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile: g++ -std=c++20 -pthread exercise_day_08.cpp && ./a.out

Problem:
    Build a tiny intrusive singly linked stack whose nodes are owned by
    std::unique_ptr (exclusive ownership, no shared_ptr). Implement push and pop
    with correct ownership transfer via std::move. Then define a unique_ptr with
    a custom lambda deleter that logs when a "connection" is closed. Prove no
    leaks and that ownership moves rather than copies.

Quiz:
Q1: Why can't you copy a std::unique_ptr?
A1: exclusive ownership means one owner, one delete. Copying would create two
    owners of one object => double free. It is move-only.

Q2: Difference between release() and get()?
A2: get() returns the raw pointer but the unique_ptr KEEPS ownership. release()
    returns the raw pointer and GIVES UP ownership (does not delete); the caller
    must delete it.

Q3: Why prefer unique_ptr over a manual new/delete pair?
A3: RAII: it deletes on every exit path including exceptions, so there is no leak
    path to forget, and it is zero-overhead vs a raw pointer with the default deleter.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// A stack of ints where each node exclusively owns the next via unique_ptr.
class Stack {
public:
    void push(int value) {
        auto node = std::make_unique<Node>();
        node->value = value;
        // TODO: transfer current head into node->next, then adopt node as head.
        node->next = std::move(head_);
        head_ = std::move(node);
    }

    bool pop(int& out) {
        if (!head_) return false;
        out = head_->value;
        // TODO: advance head_ to head_->next, releasing the old head.
        head_ = std::move(head_->next);
        return true;
    }

    bool empty() const noexcept { return head_ == nullptr; }

private:
    struct Node {
        int value = 0;
        std::unique_ptr<Node> next;  // owns the rest of the list
    };
    std::unique_ptr<Node> head_;     // whole list frees recursively at destruction
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 8: unique_ptr ownership\n";
    std::cout << "  - Implement push/pop with std::move ownership transfer.\n";
    std::cout << "  - Add a unique_ptr with a custom deleter that logs on close.\n";
    std::cout << "  - Confirm ownership moves and nothing leaks.\n";
}

void solution_demo() {
    using curriculum::Stack;

    Stack s;
    for (int i = 1; i <= 3; ++i) s.push(i * 10);
    std::cout << "  popping unique_ptr-owned stack: ";
    int v = 0;
    while (s.pop(v)) std::cout << v << ' ';
    std::cout << "\n  stack empty=" << std::boolalpha << s.empty() << '\n';

    // Custom deleter: unique_ptr manages a fake connection handle.
    std::cout << "  custom deleter demo:\n";
    auto close_conn = [](int* fd) {
        std::cout << "    closing connection fd=" << *fd << '\n';
        delete fd;
    };
    {
        std::unique_ptr<int, decltype(close_conn)> conn(new int(42), close_conn);
        std::cout << "    using connection fd=" << *conn << '\n';
    }  // deleter runs here automatically

    // Ownership moves, not copies.
    auto a = std::make_unique<int>(7);
    auto b = std::move(a);
    std::cout << "  after move: a is " << (a ? "non-null" : "null")
              << ", *b=" << *b << '\n';
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
