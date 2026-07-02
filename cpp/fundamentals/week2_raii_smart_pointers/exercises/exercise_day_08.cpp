#include <cassert>
#include <cstdio>
#include <memory>
#include <utility>

/*
Exercise - Day 8: std::unique_ptr and Exclusive Ownership
=========================================================

Instructions:
    1. Read the quiz answers.
    2. Complete Stack::push and Stack::pop using std::move to transfer ownership
       of unique_ptr nodes.
    3. Complete open_connection() so it returns a unique_ptr that owns the handle
       through a custom deleter.
    4. Do NOT peek at solutions/solution_day_08.cpp until tests() passes.
    5. Compile: clang++ -std=c++20 -Wall -Wextra exercise_day_08.cpp && ./a.out

Problem:
    Build a tiny singly linked stack whose nodes are owned by std::unique_ptr
    (exclusive ownership, no shared_ptr). Implement push and pop with correct
    ownership transfer via std::move. Then define a unique_ptr with a custom
    deleter that logs when a "connection" is closed. Prove no leaks and that
    ownership moves rather than copies.

Quiz:
Q1: Why can't you copy a std::unique_ptr?
A1: Exclusive ownership means one owner, one delete. Copying would create two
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

// A stack of ints where each node exclusively owns the next via unique_ptr.
class Stack {
public:
    void push(int value) {
        auto node = std::make_unique<Node>();
        node->value = value;
        // TODO(you): transfer the current head into node->next, then make node
        // the new head_ (both via std::move -- unique_ptr is move-only).
        (void)node;  // remove once implemented
    }

    bool pop(int& out) {
        if (!head_) return false;
        out = head_->value;
        // TODO(you): advance head_ to head_->next (via std::move), releasing the
        // old head node.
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

// Custom deleter that records how many connections were closed.
inline int g_connections_closed = 0;

struct ConnDeleter {
    void operator()(int* fd) const noexcept {
        ++g_connections_closed;
        delete fd;
    }
};

using Connection = std::unique_ptr<int, ConnDeleter>;

// Open a "connection" owning a heap int holding fd; closed via ConnDeleter.
Connection open_connection(int fd) {
    // TODO(you): return a Connection that owns `new int(fd)`.
    (void)fd;
    return Connection(nullptr);
}

}  // namespace curriculum


static void tests() {
    using curriculum::Connection;
    using curriculum::Stack;

    // Stack is LIFO: last pushed is first popped.
    Stack s;
    s.push(10);
    s.push(20);
    s.push(30);
    int v = 0;
    assert(s.pop(v) && v == 30);
    assert(s.pop(v) && v == 20);
    assert(s.pop(v) && v == 10);
    assert(!s.pop(v));
    assert(s.empty());

    // Custom deleter fires exactly once when the owning unique_ptr dies.
    curriculum::g_connections_closed = 0;
    {
        Connection c = curriculum::open_connection(42);
        assert(c);
        assert(*c == 42);
    }  // deleter runs here
    assert(curriculum::g_connections_closed == 1);

    // Ownership moves, it does not copy.
    auto a = std::make_unique<int>(7);
    auto b = std::move(a);
    assert(a == nullptr);
    assert(b && *b == 7);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
