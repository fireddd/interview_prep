#include <algorithm>
#include <cassert>
#include <cstdio>
#include <map>
#include <string>
#include <tuple>
#include <vector>

/*
Solution - Day 27: auto, Structured Bindings, and Init-Statements
=================================================================
Complete, self-checking implementation. See exercises/exercise_day_27.cpp for
the problem statement and quiz.
*/


namespace curriculum {

struct Fill { std::string symbol; double price; int qty; };

std::tuple<int, int, double> summarize(const std::vector<int>& xs) {
    int lo = xs.front(), hi = xs.front(), sum = 0;
    for (int x : xs) { lo = std::min(lo, x); hi = std::max(hi, x); sum += x; }
    return {lo, hi, static_cast<double>(sum) / static_cast<double>(xs.size())};
}

std::string lookup_symbol(const std::map<std::string, Fill>& book,
                          const std::string& id) {
    if (auto it = book.find(id); it != book.end()) {
        const auto& [key, fill] = *it;
        (void)key;
        return fill.symbol;
    }
    return {};
}

int bump_scores(std::map<std::string, int>& m, int by) {
    int total = 0;
    for (auto& [name, score] : m) {
        (void)name;
        score += by;
        total += score;
    }
    return total;
}

}  // namespace curriculum


static void tests() {
    auto [lo, hi, avg] = curriculum::summarize({5, 2, 9, 1, 7});
    assert(lo == 1);
    assert(hi == 9);
    assert(avg > 4.79 && avg < 4.81);  // 24 / 5 == 4.8

    std::map<std::string, curriculum::Fill> book{
        {"A", {"AAPL", 191.0, 100}}, {"M", {"MSFT", 430.0, 50}}};
    assert(curriculum::lookup_symbol(book, "M") == "MSFT");
    assert(curriculum::lookup_symbol(book, "A") == "AAPL");
    assert(curriculum::lookup_symbol(book, "Z") == "");

    std::map<std::string, int> scores{{"alice", 91}, {"bob", 88}};
    int total = curriculum::bump_scores(scores, 10);
    assert(scores["alice"] == 101);
    assert(scores["bob"] == 98);
    assert(total == 199);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
