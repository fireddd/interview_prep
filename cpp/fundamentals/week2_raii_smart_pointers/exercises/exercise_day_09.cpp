#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 9: shared_ptr, weak_ptr, and Breaking Cycles
===========================================================

Instructions:
    1. Read the quiz answers, then complete the TODOs.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile: g++ -std=c++20 -pthread exercise_day_09.cpp && ./a.out

Problem:
    Model a parent/child tree where a Parent owns its Children with shared_ptr,
    and each Child observes its Parent with a weak_ptr (NOT shared) so there is
    no reference cycle. Implement Child::parent_name() which safely lock()s the
    weak_ptr and reports whether the parent is still alive. Prove destructors run
    (no leak) and that a child outliving its parent sees expired().

Quiz:
Q1: What does the control block hold?
A1: the strong reference count, the weak reference count, and the deleter/allocator
    (and, for make_shared, the object storage co-located with it).

Q2: Why does a strong parent<->child cycle leak?
A2: each object holds a strong ref to the other, so neither strong count ever
    reaches 0; the destructors never run and the memory is never freed.

Q3: How do you safely use a weak_ptr?
A3: call lock() to attempt promotion to shared_ptr; if the object is gone you get
    an empty shared_ptr (and expired() is true). Never dereference a weak_ptr directly.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

struct Child;

struct Parent {
    std::string name;
    std::vector<std::shared_ptr<Child>> children;  // owns children (strong)
    explicit Parent(std::string n) : name(std::move(n)) {
        std::cout << "  Parent(" << name << ") constructed\n";
    }
    ~Parent() { std::cout << "  Parent(" << name << ") destroyed\n"; }
};

struct Child {
    std::string name;
    std::weak_ptr<Parent> parent;  // observes parent (weak) -> breaks the cycle
    explicit Child(std::string n) : name(std::move(n)) {
        std::cout << "  Child(" << name << ") constructed\n";
    }
    ~Child() { std::cout << "  Child(" << name << ") destroyed\n"; }

    std::string parent_name() const {
        // TODO: lock() the weak_ptr; if alive return its name, else "<expired>".
        if (auto p = parent.lock()) return p->name;
        return "<expired>";
    }
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 9: shared_ptr / weak_ptr\n";
    std::cout << "  - Wire parent->children (shared) and child->parent (weak).\n";
    std::cout << "  - Implement Child::parent_name() via lock().\n";
    std::cout << "  - Show no leak (dtors run) and expired() when parent dies first.\n";
}

void solution_demo() {
    using curriculum::Child;
    using curriculum::Parent;

    std::weak_ptr<Parent> observer;
    {
        auto dad = std::make_shared<Parent>("Dad");
        auto kid = std::make_shared<Child>("Kid");
        dad->children.push_back(kid);
        kid->parent = dad;             // weak back-edge
        observer = dad;

        std::cout << "  dad.use_count=" << dad.use_count()
                  << " (no cycle => stays low)\n";
        std::cout << "  kid.parent_name()=" << kid->parent_name() << '\n';
        std::cout << "  observer expired? " << std::boolalpha << observer.expired() << '\n';
        // Keep a standalone child to outlive its parent.
        auto orphan = std::make_shared<Child>("Orphan");
        orphan->parent = dad;
        std::cout << "  (leaving scope: parent and children destroyed below)\n";
    }
    std::cout << "  after scope: observer expired? " << observer.expired()
              << " (parent gone, no leak)\n";
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
