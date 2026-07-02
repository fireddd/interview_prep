#include <charconv>
#include <iostream>
#include <map>
#include <optional>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

/*
Capstone: A Typed Config/Value System
=====================================

This capstone pulls together the week's modern-idiom vocabulary into one small,
runnable system: a typed configuration store built on std::variant (the value
kinds), std::optional (fallible parses and lookups), and std::string_view
(zero-copy parsing of "key = value" lines). A std::visit-based printer and a
typed accessor round it out.

Design:
    * ConfigValue = variant<bool, long, double, std::string> -- a closed set of
      value kinds, so dispatch is non-virtual and value-semantic.
    * parse_value(string_view) tries bool, then integer, then double, then falls
      back to string. It returns the value directly (a string always parses).
    * parse_line(string_view) splits "key = value" with string_view slicing and
      returns std::optional<pair> (nullopt on a malformed / comment / blank line).
    * Config stores key -> ConfigValue and offers typed getters returning
      std::optional<T> (absent key OR wrong type -> nullopt).
    * A std::visit + overloaded{...} visitor renders each value with its type tag.

HFT relevance: a closed variant + visitor is how you model a fixed set of
message/field types with zero virtual overhead, and string_view keeps the parse
path allocation-free. optional makes "missing key" and "wrong type" explicit at
the call site instead of via sentinels or exceptions on the hot path.

Extend it: add a std::any-backed "extension" slot, section headers ([section]),
type coercion rules, or a serializer that round-trips back to text.
*/


namespace curriculum {

// The closed set of value kinds. Order matters for index()-based reasoning.
using ConfigValue = std::variant<bool, long, double, std::string>;

// The overloaded idiom: assemble one visitor from several lambdas.
template <class... Ts> struct overloaded : Ts... { using Ts::operator()...; };
template <class... Ts> overloaded(Ts...) -> overloaded<Ts...>;

// --- Zero-copy trimming with string_view -----------------------------------
std::string_view trim(std::string_view s) {
    while (!s.empty() && (s.front() == ' ' || s.front() == '\t')) s.remove_prefix(1);
    while (!s.empty() && (s.back() == ' ' || s.back() == '\t'))  s.remove_suffix(1);
    return s;
}

// --- Parsing a raw token into the most specific type that fits --------------
std::optional<bool> try_bool(std::string_view s) {
    if (s == "true"  || s == "yes" || s == "on")  return true;
    if (s == "false" || s == "no"  || s == "off") return false;
    return std::nullopt;
}

std::optional<long> try_long(std::string_view s) {
    long v = 0;
    auto* first = s.data();
    auto* last = s.data() + s.size();
    auto [ptr, ec] = std::from_chars(first, last, v);
    if (ec == std::errc{} && ptr == last) return v;   // fully consumed -> integer
    return std::nullopt;
}

std::optional<double> try_double(std::string_view s) {
    double v = 0.0;
    auto* first = s.data();
    auto* last = s.data() + s.size();
    auto [ptr, ec] = std::from_chars(first, last, v);
    if (ec == std::errc{} && ptr == last) return v;   // fully consumed -> double
    return std::nullopt;
}

// Always succeeds: string is the fallback alternative.
ConfigValue parse_value(std::string_view raw) {
    std::string_view s = trim(raw);
    if (auto b = try_bool(s))   return *b;
    if (auto i = try_long(s))   return *i;
    if (auto d = try_double(s)) return *d;
    return std::string(s);
}

// --- Parsing a "key = value" line into an optional key/value pair ----------
// Returns nullopt for blank lines, comments (#...), or lines lacking '='.
std::optional<std::pair<std::string, ConfigValue>> parse_line(std::string_view line) {
    std::string_view s = trim(line);
    if (s.empty() || s.front() == '#') return std::nullopt;   // skip blanks/comments
    auto eq = s.find('=');
    if (eq == std::string_view::npos) return std::nullopt;    // malformed
    std::string_view key = trim(s.substr(0, eq));
    std::string_view val = s.substr(eq + 1);
    if (key.empty()) return std::nullopt;
    return std::pair<std::string, ConfigValue>{std::string(key), parse_value(val)};
}

// --- The config store with typed, optional-returning accessors --------------
class Config {
public:
    void set(std::string key, ConfigValue value) {
        values_[std::move(key)] = std::move(value);
    }

    // Load a block of text (one "key = value" per line). Returns count loaded.
    int load(std::string_view text) {
        int loaded = 0;
        std::size_t start = 0;
        while (start <= text.size()) {
            std::size_t nl = text.find('\n', start);
            std::string_view line = (nl == std::string_view::npos)
                ? text.substr(start)
                : text.substr(start, nl - start);
            if (auto kv = parse_line(line)) {
                values_[kv->first] = kv->second;
                ++loaded;
            }
            if (nl == std::string_view::npos) break;
            start = nl + 1;
        }
        return loaded;
    }

    // Typed getter: nullopt if the key is missing OR holds a different type.
    template <class T>
    std::optional<T> get(std::string_view key) const {
        auto it = values_.find(std::string(key));
        if (it == values_.end()) return std::nullopt;
        if (const T* p = std::get_if<T>(&it->second)) return *p;
        return std::nullopt;
    }

    // Render every entry via a std::visit-based type-aware printer.
    void dump() const {
        for (const auto& [key, value] : values_) {
            std::string rendered = std::visit(overloaded{
                [](bool b)               { return std::string(b ? "true" : "false") + " (bool)"; },
                [](long l)               { return std::to_string(l) + " (long)"; },
                [](double d)             { return std::to_string(d) + " (double)"; },
                [](const std::string& s) { return s + " (string)"; },
            }, value);
            std::cout << "  " << key << " = " << rendered << '\n';
        }
    }

private:
    std::map<std::string, ConfigValue> values_;
};

}  // namespace curriculum


int main() {
    using namespace curriculum;
    std::cout << "Capstone: A Typed Config/Value System\n";
    std::cout << std::string(72, '=') << "\n";

    // A small config document with mixed types, a comment, and a blank line.
    std::string_view document =
        "# strategy configuration\n"
        "enabled       = true\n"
        "max_orders    = 5000\n"
        "risk_limit    = 2.5\n"
        "venue         = NASDAQ\n"
        "\n"
        "malformed line without equals\n"
        "empty_key_ignored\n";

    Config cfg;
    int loaded = cfg.load(document);
    std::cout << "Loaded " << loaded << " entries (comments/blank/malformed skipped)\n";

    std::cout << "\nParsed values (type inferred per token):\n";
    cfg.dump();

    std::cout << "\nTyped, optional-returning lookups:\n";
    std::cout << "  enabled(bool)      = "
              << cfg.get<bool>("enabled").value_or(false) << '\n';
    std::cout << "  max_orders(long)   = "
              << cfg.get<long>("max_orders").value_or(-1) << '\n';
    std::cout << "  risk_limit(double) = "
              << cfg.get<double>("risk_limit").value_or(-1.0) << '\n';
    std::cout << "  venue(string)      = "
              << cfg.get<std::string>("venue").value_or("<none>") << '\n';

    std::cout << "\nWrong-type and missing-key lookups return nullopt:\n";
    std::cout << "  max_orders as double present? "
              << cfg.get<double>("max_orders").has_value() << " (type mismatch)\n";
    std::cout << "  missing key present? "
              << cfg.get<std::string>("nonexistent").has_value() << '\n';

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. variant models a closed set of value kinds with value semantics;\n";
    std::cout << "     std::visit + overloaded{...} renders each with no virtual calls.\n";
    std::cout << "  2. optional makes 'missing key' and 'wrong type' explicit in the\n";
    std::cout << "     return type instead of sentinels or hot-path exceptions.\n";
    std::cout << "  3. string_view slices 'key = value' lines with zero allocation.\n";
    std::cout << "  4. std::from_chars gives allocation-free, locale-independent parsing\n";
    std::cout << "     with a clean fully-consumed check.\n";
    std::cout << "  5. HFT: this is the shape of a fast config/message decoder -- closed\n";
    std::cout << "     type set, no heap on the parse path, explicit failure handling.\n";
    return 0;
}
