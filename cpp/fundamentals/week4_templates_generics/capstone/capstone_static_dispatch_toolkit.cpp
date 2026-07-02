#include <concepts>
#include <cstdint>
#include <iostream>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

/*
Capstone: Compile-Time Static Dispatch Toolkit
==============================================

This capstone fuses the week's ideas -- concepts, CRTP, variadic templates, and
fold expressions -- into one runnable toolkit that performs *static* polymorphic
dispatch: every route is resolved at compile time, so there is no vtable, no
indirect branch, and every handler is a candidate for inlining. This is the
shape of a real HFT market-data / order pipeline where per-message dispatch cost
must be zero.

What it builds:
    1. A `Shape` concept and a CRTP base `ShapeBase<Derived>` giving shapes a
       uniform interface (area(), name()) with no virtual functions.
    2. A `TypeList<Ts...>` compile-time list with size and a for_each_type walk.
    3. A `StaticVisitor` that dispatches over a heterogeneous std::tuple of
       shapes using a fold expression -- one call site, N monomorphized calls.
    4. A concept-constrained aggregator that sums areas only over Shape types.

Extend it by adding new shapes (they only need area()/name()), a concept-checked
Serializer, or a compile-time TypeList filter. Everything stays branch-free on
the hot path.
*/


namespace toolkit {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// ---------------------------------------------------------------------------
// 1. CRTP base: a shape exposes area()/name() by forwarding to the derived type
//    at compile time. No vtable; the calls inline. `describe()` is shared code
//    that all shapes reuse without runtime dispatch.
// ---------------------------------------------------------------------------
template <typename Derived>
struct ShapeBase {
    double area() const { return self().area_impl(); }
    std::string name() const { return self().name_impl(); }
    std::string describe() const {
        return name() + "(area=" + std::to_string(area()) + ")";
    }

private:
    const Derived& self() const { return static_cast<const Derived&>(*this); }
};

struct Circle : ShapeBase<Circle> {
    double r;
    explicit Circle(double radius) : r(radius) {}
    double area_impl() const { return 3.141592653589793 * r * r; }
    std::string name_impl() const { return "Circle"; }
};

struct Square : ShapeBase<Square> {
    double s;
    explicit Square(double side) : s(side) {}
    double area_impl() const { return s * s; }
    std::string name_impl() const { return "Square"; }
};

struct Rectangle : ShapeBase<Rectangle> {
    double w, h;
    Rectangle(double width, double height) : w(width), h(height) {}
    double area_impl() const { return w * h; }
    std::string name_impl() const { return "Rectangle"; }
};

// ---------------------------------------------------------------------------
// 2. A Shape concept: any type modeling area()->double and name()->string. This
//    lets the aggregator reject non-shapes at the call site with a clean error.
// ---------------------------------------------------------------------------
template <typename T>
concept Shape = requires(const T& t) {
    { t.area() } -> std::convertible_to<double>;
    { t.name() } -> std::convertible_to<std::string>;
};

// ---------------------------------------------------------------------------
// 3. A compile-time TypeList and a for_each_type walk built with an index
//    sequence + comma fold. Useful for registering handler types, generating
//    tables, or static reflection-lite.
// ---------------------------------------------------------------------------
template <typename... Ts>
struct TypeList {
    static constexpr std::size_t size = sizeof...(Ts);
};

template <typename... Ts, typename F>
void for_each_type(TypeList<Ts...>, F&& f) {
    // Instantiate each type once and hand a default-constructed tag to f.
    (f(std::type_identity<Ts>{}), ...);
}

// ---------------------------------------------------------------------------
// 4. StaticVisitor: dispatch a callable over every element of a heterogeneous
//    tuple of shapes. The comma fold expands to one direct, inlinable call per
//    element -- the compile-time analogue of a runtime visitor pattern.
// ---------------------------------------------------------------------------
template <typename Tuple, typename F, std::size_t... Is>
void visit_impl(Tuple&& t, F&& f, std::index_sequence<Is...>) {
    (f(std::get<Is>(std::forward<Tuple>(t))), ...);
}

template <typename Tuple, typename F>
void static_visit(Tuple&& t, F&& f) {
    constexpr auto n = std::tuple_size_v<std::remove_reference_t<Tuple>>;
    visit_impl(std::forward<Tuple>(t), std::forward<F>(f),
               std::make_index_sequence<n>{});
}

// ---------------------------------------------------------------------------
// 5. Concept-constrained variadic aggregator: sum areas over any number of
//    Shape-modeling values via a fold. Non-shapes fail to compile here.
// ---------------------------------------------------------------------------
template <Shape... Ss>
double total_area(const Ss&... shapes) {
    return (0.0 + ... + shapes.area());  // binary left fold over areas
}

}  // namespace toolkit


// ---------------------------------------------------------------------------
// Demo driver
// ---------------------------------------------------------------------------
void demo_crtp_shapes() {
    using namespace toolkit;
    std::cout << "Demo: CRTP shapes share describe() with no virtual calls\n";
    Circle c{2.0};
    Square s{3.0};
    Rectangle r{2.0, 5.0};
    std::cout << "  " << c.describe() << '\n';
    std::cout << "  " << s.describe() << '\n';
    std::cout << "  " << r.describe() << '\n';
}

void demo_typelist() {
    using namespace toolkit;
    std::cout << "Demo: TypeList walked at compile time\n";
    using Shapes = TypeList<Circle, Square, Rectangle>;
    std::cout << "  TypeList size = " << Shapes::size << '\n';
    std::cout << "  registered:";
    for_each_type(Shapes{}, [](auto tag) {
        using T = typename decltype(tag)::type;
        // Construct a probe instance just to read its name.
        if constexpr (std::is_same_v<T, Circle>) std::cout << " Circle";
        else if constexpr (std::is_same_v<T, Square>) std::cout << " Square";
        else std::cout << " Rectangle";
    });
    std::cout << '\n';
}

void demo_static_visitor() {
    using namespace toolkit;
    std::cout << "Demo: static visitor over a heterogeneous tuple\n";
    auto shapes = std::make_tuple(Circle{1.0}, Square{2.0}, Rectangle{3.0, 4.0});
    double running = 0.0;
    static_visit(shapes, [&](const auto& shape) {
        running += shape.area();
        std::cout << "    visited " << shape.name()
                  << " area=" << shape.area() << '\n';
    });
    std::cout << "  visitor running total = " << running << '\n';
}

void demo_total_area() {
    using namespace toolkit;
    std::cout << "Demo: concept-constrained variadic total_area\n";
    std::cout << "  Shape<Circle> = " << Shape<Circle> << '\n';
    std::cout << "  total_area(Circle,Square,Rectangle) = "
              << total_area(Circle{1.0}, Square{2.0}, Rectangle{3.0, 4.0}) << '\n';
    // total_area(42) would fail: "int does not satisfy Shape".
}

int main() {
    std::cout << "Capstone: Compile-Time Static Dispatch Toolkit\n";
    std::cout << std::string(72, '=') << "\n";
    toolkit::print_topics({
        "CRTP static polymorphism (no vtable)",
        "a Shape concept guarding the interface",
        "TypeList and compile-time for_each_type",
        "static visitor over a heterogeneous tuple",
        "concept-constrained variadic aggregation",
        "fold expressions for branch-free dispatch"
    });
    demo_crtp_shapes();
    demo_typelist();
    demo_static_visitor();
    demo_total_area();
    return 0;
}
