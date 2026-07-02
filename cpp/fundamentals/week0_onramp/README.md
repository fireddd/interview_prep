# Week 0 — On-Ramp (from LeetCode C++ to the real language)

If you can solve problems in C++ on LeetCode but have never built a program
outside that box, start here. This short week fills the gap between "I can use
`vector` and write a class" and "I understand what the language and compiler are
actually doing" — the assumptions the rest of `fundamentals/` builds on.

It is intentionally small (four lessons, no capstone). Read the big comment
header in each file, then build and run it, then move on.

- `content/day_01_how_cpp_builds.cpp` — translation units; preprocess → compile →
  link; declaration vs definition; the One Definition Rule; how to read
  "undefined reference".
- `content/day_02_values_references_pointers.cpp` — values vs references vs
  pointers, `const`, the parameter-passing rules, and dangling.
- `content/day_03_stack_heap_and_ownership.cpp` — stack vs heap, the three heap
  bugs, and why C++ has RAII / ownership (`unique_ptr`).
- `content/day_04_undefined_behavior_and_tools.cpp` — what undefined behavior is,
  the common sources, and the sanitizers/warnings that catch it.

## Build and run

Every file is a standalone program. Build one directly:

```sh
clang++ -std=c++20 -Wall -Wextra week0_onramp/content/day_01_how_cpp_builds.cpp -o day01
./day01
```

Or build the whole `fundamentals` module (this week is picked up automatically):

```sh
cmake -S cpp/fundamentals -B cpp/fundamentals/build && cmake --build cpp/fundamentals/build
```

Try the sanitizers on Day 4 — they are the habit that saves you later:

```sh
clang++ -std=c++20 -fsanitize=address,undefined -g \
  week0_onramp/content/day_04_undefined_behavior_and_tools.cpp -o day04 && ./day04
```

When these four feel obvious, go to `week1_object_model/`.
