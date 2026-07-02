#include <cassert>
#include <cstdio>
#include <memory>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 9: shared_ptr, weak_ptr, and Breaking Cycles
===========================================================

Instructions:
    1. Read the quiz answers.
    2. Implement Child::parent_name(): lock() the weak_ptr and return the
       parent's name if it is still alive, else "<expired>".
    3. Do NOT peek at solutions/solution_day_09.cpp until tests() passes.
    4. Compile: clang++ -std=c++20 -Wall -Wextra exercise_day_09.cpp && ./a.out

Problem:
    Model a parent/child tree where a Parent owns its Children with shared_ptr,
    and each Child observes its Parent with a weak_ptr (NOT shared) so there is
    no reference cycle. Implement Child::parent_name() which safely lock()s the
    weak_ptr and reports whether the parent is still alive. Prove destructors run
    (no leak) and that a child outliving its parent sees expired().

Quiz:
Q1: What does the control block hold?
A1: The strong reference count, the weak reference count, and the deleter/allocator
    (and, for make_shared, the object storage co-located with it).

Q2: Why does a strong parent<->child cycle leak?
A2: Each object holds a strong ref to the other, so neither strong count ever
    reaches 0; the destructors never run and the memory is never freed.

Q3: How do you safely use a weak_ptr?
A3: Call lock() to attempt promotion to shared_ptr; if the object is gone you get
    an empty shared_ptr (and expired() is true). Never dereference a weak_ptr directly.
*/


namespace curriculum {

// Observable state: how many Parent/Child objects are currently alive.
inline int g_parents_alive = 0;
inline int g_children_alive = 0;

struct Child;

struct Parent {
    std::string name;
    std::vector<std::shared_ptr<Child>> children;  // owns children (strong)
    explicit Parent(std::string n) : name(std::move(n)) { ++g_parents_alive; }
    ~Parent() { --g_parents_alive; }
};

struct Child {
    std::string name;
    std::weak_ptr<Parent> parent;  // observes parent (weak) -> breaks the cycle
    explicit Child(std::string n) : name(std::move(n)) { ++g_children_alive; }
    ~Child() { --g_children_alive; }

    std::string parent_name() const {
        // TODO(you): lock() the weak_ptr. If it yields a live shared_ptr, return
        // that parent's name; otherwise return "<expired>".
        return "unimplemented";
    }
};

}  // namespace curriculum


static void tests() {
    using curriculum::Child;
    using curriculum::g_children_alive;
    using curriculum::g_parents_alive;
    using curriculum::Parent;

    // 1) No cycle: weak back-edge keeps the parent's strong count low, and a
    //    live parent is reported by name.
    {
        auto dad = std::make_shared<Parent>("Dad");
        auto kid = std::make_shared<Child>("Kid");
        dad->children.push_back(kid);
        kid->parent = dad;  // weak back-edge -> no cycle

        assert(dad.use_count() == 1);  // only `dad` holds a strong ref to Parent
        assert(kid->parent_name() == "Dad");

        std::weak_ptr<Parent> obs = dad;
        assert(!obs.expired());
    }
    // Everything destroyed at scope exit -> no leak.
    assert(g_parents_alive == 0);
    assert(g_children_alive == 0);

    // 2) A child that outlives its parent sees an expired weak_ptr.
    std::weak_ptr<Parent> observer;
    std::shared_ptr<Child> orphan;
    {
        auto dad = std::make_shared<Parent>("Dad");
        orphan = std::make_shared<Child>("Orphan");
        orphan->parent = dad;
        observer = dad;
        assert(!observer.expired());
        assert(orphan->parent_name() == "Dad");
    }
    assert(observer.expired());
    assert(orphan->parent_name() == "<expired>");

    orphan.reset();
    assert(g_parents_alive == 0);
    assert(g_children_alive == 0);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
