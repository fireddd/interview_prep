#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 10: make_shared, enable_shared_from_this, Pitfalls
=================================================================

Instructions:
    1. Read the quiz answers, then complete the TODOs.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile: g++ -std=c++20 -pthread exercise_day_10.cpp && ./a.out

Problem:
    Implement a Widget registry. Widget derives from enable_shared_from_this and
    exposes register_self(), which adds shared_from_this() to a registry vector
    so the widget can hand out a shared_ptr to itself safely. Show that calling
    shared_from_this() on a non-owned (stack) Widget throws std::bad_weak_ptr.
    Also demonstrate make_shared vs a raw new leak hazard in argument evaluation.

Quiz:
Q1: Why prefer make_shared over shared_ptr<T>(new T)?
A1: one allocation (object + control block co-located), no naked new, and it is
    exception-safe in the middle of a larger expression.

Q2: What must be true before you may call shared_from_this()?
A2: the object must already be owned by a shared_ptr; otherwise there is no
    control block to share and it throws std::bad_weak_ptr.

Q3: What is the double-control-block bug?
A3: wrapping the SAME raw pointer in two independent shared_ptrs creates two
    control blocks, each with count 1, so the object is deleted twice.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

class Registry;

class Widget : public std::enable_shared_from_this<Widget> {
public:
    explicit Widget(std::string name) : name_(std::move(name)) {}
    const std::string& name() const noexcept { return name_; }

    // Return a shared_ptr to *this that shares the existing control block.
    std::shared_ptr<Widget> handle() {
        // TODO: return shared_from_this() (requires an owning shared_ptr).
        return shared_from_this();
    }

private:
    std::string name_;
};

class Registry {
public:
    void add(const std::shared_ptr<Widget>& w) { widgets_.push_back(w->handle()); }
    std::size_t size() const noexcept { return widgets_.size(); }
    long use_count_of(std::size_t i) const { return widgets_[i].use_count(); }

private:
    std::vector<std::shared_ptr<Widget>> widgets_;
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 10: make_shared and pitfalls\n";
    std::cout << "  - Implement Widget::handle() via shared_from_this().\n";
    std::cout << "  - Show registering shares one control block (use_count rises).\n";
    std::cout << "  - Trigger std::bad_weak_ptr on a stack Widget.\n";
}

void solution_demo() {
    using curriculum::Registry;
    using curriculum::Widget;

    auto w = std::make_shared<Widget>("router");   // single allocation
    Registry reg;
    reg.add(w);
    reg.add(w);
    std::cout << "  registry size=" << reg.size()
              << " use_count(0)=" << reg.use_count_of(0)
              << " (shared control block, not copies of the object)\n";

    // Pitfall: shared_from_this() with no owning shared_ptr throws.
    try {
        Widget stack_widget("stack");
        auto bad = stack_widget.handle();  // no shared_ptr owns it
        std::cout << "  UNREACHABLE: " << bad->name() << '\n';
    } catch (const std::bad_weak_ptr&) {
        std::cout << "  caught std::bad_weak_ptr: shared_from_this needs an owner\n";
    }

    std::cout << "  make_shared keeps the object owned before other args evaluate,\n"
                 "  so an expression like f(make_shared<Widget>(\"x\"), risky()) cannot leak\n";
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
