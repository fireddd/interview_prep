#include <iostream>
#include <string>

/*
Week 0, Day 1: How a C++ Program Actually Builds
================================================

On LeetCode you paste a class into a box and hit "Run". A hidden harness
compiles it, links it, and calls your method. Real C++ makes you drive that
pipeline yourself, and interviews assume you understand it. Here it is.

Your .cpp file is a TRANSLATION UNIT (TU). Building it has three stages:

  1. PREPROCESS. Every `#include <x>` is literally replaced by the text of that
     header. `#define`/`#ifdef` are expanded. The output is one big expanded
     source. (This is why a missing include is a compile error, not a runtime
     one -- the name simply isn't there yet.)

  2. COMPILE. The compiler turns that expanded TU into an OBJECT FILE (.o) of
     machine code. It checks types and syntax. A call to a function it has only
     SEEN DECLARED (a promise it exists) compiles fine here, even if the body
     lives elsewhere.

  3. LINK. The linker stitches all object files (plus the standard library)
     into one executable, resolving each declared name to its one DEFINITION.
     "undefined reference to foo" is a LINK error: you declared and called foo
     but never defined it (or forgot to compile the file that does).

DECLARATION vs DEFINITION -- the distinction LeetCode never forces on you:
  - A declaration names something and its type:      int add(int, int);
  - A definition provides the body/storage:          int add(int a,int b){return a+b;}
Headers carry DECLARATIONS so many .cpp files can call the same function; one
.cpp provides the DEFINITION. The ONE DEFINITION RULE (ODR) says each entity has
exactly one definition across the whole program -- two definitions is a link
error, zero is a link error.

Build this file yourself and watch the stages:
    clang++ -std=c++20 -Wall -Wextra day_01_how_cpp_builds.cpp -o day01
    ./day01
Or stop after each stage to SEE the intermediate output:
    clang++ -std=c++20 -E day_01_how_cpp_builds.cpp | wc -l   # preprocessed lines
    clang++ -std=c++20 -c day_01_how_cpp_builds.cpp -o day01.o # just the object file

What you will be able to do after this lesson:
    - Explain preprocess -> compile -> link and where each kind of error arises.
    - Tell a declaration from a definition and state the ODR.
    - Read "undefined reference" as "linker couldn't find a definition".
*/


namespace curriculum {

// DECLARATION only: a promise that `banner` exists somewhere. The compiler is
// happy to compile calls to it now; the linker will demand a definition later.
void banner(const std::string& title);

// DEFINITION: the body. (In a multi-file project this could live in another
// .cpp; here it's the same TU, which is also fine.)
void banner(const std::string& title) {
    std::cout << title << '\n' << std::string(title.size(), '-') << '\n';
}

// A tiny function to show the compiler only needs the DECLARATION above to
// accept a call, and the linker binds it to the one definition.
int add(int a, int b);              // declaration
int add(int a, int b) { return a + b; }   // definition (ODR: exactly one)

void demo_pipeline() {
    banner("Compile stage accepted a call to a declared-then-defined function");
    std::cout << "  add(2, 40) = " << add(2, 40) << '\n';
    std::cout << "  If add() had NO definition, THIS would still compile,\n"
                 "  but linking would fail: 'undefined reference to add(int,int)'.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Week 0, Day 1: How a C++ Program Actually Builds\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_pipeline();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A .cpp is a translation unit; building = preprocess -> compile -> link.\n"
        "  2. #include pastes a header's text; a missing include is a COMPILE error.\n"
        "  3. Declaration = name+type (a promise); definition = the body/storage.\n"
        "  4. ODR: exactly one definition per entity program-wide.\n"
        "  5. 'undefined reference' is a LINK error: declared+called, never defined.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Phases of translation — the nine phases a translation unit
//   goes through, from preprocessing through compilation to linking
//   https://en.cppreference.com/w/cpp/language/translation_phases
// - CppCon Back to Basics: Compiling and Linking (Ben Saks, 2021) — how
//   object files, symbols, and the linker assemble TUs into one program
//   https://www.youtube.com/watch?v=cpkDQaYttR4
// =============================================================================
