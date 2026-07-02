#include <cassert>
#include <cstddef>
#include <cstdio>
#include <memory>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 10: make_shared, enable_shared_from_this, Pitfalls
=================================================================

Instructions:
    1. Read the quiz answers.
    2. Implement Widget::handle() to return a shared_ptr that shares the existing
       control block (shared_from_this()).
    3. Do NOT peek at solutions/solution_day_10.cpp until tests() passes.
    4. Compile: clang++ -std=c++20 -Wall -Wextra exercise_day_10.cpp && ./a.out

Problem:
    Implement a Widget registry. Widget derives from enable_shared_from_this and
    exposes handle(), which returns shared_from_this() so callers can obtain a
    shared_ptr to the widget that shares its single control block. Show that
    calling shared_from_this() on a non-owned (stack) Widget throws
    std::bad_weak_ptr.

Quiz:
Q1: Why prefer make_shared over shared_ptr<T>(new T)?
A1: One allocation (object + control block co-located), no naked new, and it is
    exception-safe in the middle of a larger expression.

Q2: What must be true before you may call shared_from_this()?
A2: The object must already be owned by a shared_ptr; otherwise there is no
    control block to share and it throws std::bad_weak_ptr.

Q3: What is the double-control-block bug?
A3: Wrapping the SAME raw pointer in two independent shared_ptrs creates two
    control blocks, each with count 1, so the object is deleted twice.
*/


namespace curriculum {

class Widget : public std::enable_shared_from_this<Widget> {
public:
    explicit Widget(std::string name) : name_(std::move(name)) {}
    const std::string& name() const noexcept { return name_; }

    // Return a shared_ptr to *this that shares the existing control block.
    std::shared_ptr<Widget> handle() {
        // TODO(you): return shared_from_this(). It reuses the control block of
        // the shared_ptr that already owns this object (and throws
        // std::bad_weak_ptr if there is none).
        return nullptr;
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


static void tests() {
    using curriculum::Registry;
    using curriculum::Widget;

    // Registering shares ONE control block: use_count rises, no object copies.
    auto w = std::make_shared<Widget>("router");
    Registry reg;
    reg.add(w);
    reg.add(w);
    assert(reg.size() == 2);
    assert(w.use_count() == 3);           // w + 2 registry entries
    assert(reg.use_count_of(0) == 3);
    assert(w->name() == "router");

    // Pitfall: shared_from_this() with no owning shared_ptr throws.
    bool threw = false;
    try {
        Widget stack_widget("stack");     // not owned by any shared_ptr
        auto bad = stack_widget.handle();
        (void)bad;
    } catch (const std::bad_weak_ptr&) {
        threw = true;
    }
    assert(threw);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
