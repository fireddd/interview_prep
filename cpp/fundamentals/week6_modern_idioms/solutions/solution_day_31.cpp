#include <cassert>
#include <cstddef>
#include <cstdio>
#include <numeric>
#include <span>
#include <string>
#include <string_view>
#include <vector>

/*
Solution - Day 31: std::string_view and std::span
=================================================
Complete, self-checking implementation. See exercises/exercise_day_31.cpp for
the problem statement and quiz.
*/


namespace curriculum {

std::vector<std::string_view> split(std::string_view s, char delim) {
    std::vector<std::string_view> parts;
    std::size_t start = 0;
    while (start <= s.size()) {
        std::size_t pos = s.find(delim, start);
        if (pos == std::string_view::npos) {
            parts.push_back(s.substr(start));
            break;
        }
        parts.push_back(s.substr(start, pos - start));
        start = pos + 1;
    }
    return parts;
}

double average(std::span<const int> xs) {
    if (xs.empty()) return 0.0;
    long sum = std::accumulate(xs.begin(), xs.end(), 0L);
    return static_cast<double>(sum) / static_cast<double>(xs.size());
}

std::string_view value_after(std::string_view kv, char delim) {
    std::size_t pos = kv.find(delim);
    if (pos == std::string_view::npos) return {};
    return kv.substr(pos + 1);
}

}  // namespace curriculum


static void tests() {
    auto parts = curriculum::split("AAPL,MSFT,NVDA", ',');
    assert(parts.size() == 3);
    assert(parts[0] == "AAPL");
    assert(parts[1] == "MSFT");
    assert(parts[2] == "NVDA");

    auto trailing = curriculum::split("a,", ',');
    assert(trailing.size() == 2);
    assert(trailing[0] == "a");
    assert(trailing[1] == "");

    std::vector<int> v{2, 4, 6, 8};
    assert(curriculum::average(std::span<const int>{v}) == 5.0);
    assert(curriculum::average(std::span<const int>{v}.first(2)) == 3.0);  // (2+4)/2
    assert(curriculum::average(std::span<const int>{}) == 0.0);

    int carr[]{1, 2, 3, 4, 5};
    assert(curriculum::average(std::span<const int>{carr}) == 3.0);

    assert(curriculum::value_after("symbol=AAPL", '=') == "AAPL");
    assert(curriculum::value_after("k=", '=') == "");
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
