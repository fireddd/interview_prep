# Low-latency systems C++ curriculum build (week-first layout)
#
# Same discovery scheme as cpp/concurrency: lessons live under week folders,
# each with content/, exercises/, solutions/ (and capstone/ in week3) holding
# standalone .cpp programs (one main() each). Every .cpp under week*/ becomes
# one executable; target names are derived from the path relative to this
# CMakeLists.
#
# Usage:
#   cmake -S cpp/lowlatency_systems -B cpp/lowlatency_systems/build \
#     && cmake --build cpp/lowlatency_systems/build
#
# Platform notes:
#   - Files compile and run on Apple Silicon macOS (the repo's dev box) AND on
#     Linux. Linux-only syscalls (affinity, io_uring, libnuma) live behind
#     #ifdef __linux__ with an honest reduced demo on macOS.
#   - week1_simd uses ARM NEON on aarch64 and AVX2 under #ifdef __AVX2__ on
#     x86; scalar fallbacks keep every file portable.
#   - The io_uring lesson's Linux path needs liburing (compile that file with
#     -luring on Linux); it is header-guarded so the default build never
#     requires it.

cmake_minimum_required(VERSION 3.20)
project(lowlatency_cpp_curriculum LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Threads REQUIRED)

function(target_compile_threads target_name)
    target_link_libraries("${target_name}" PRIVATE Threads::Threads)
endfunction()

# Discover every .cpp under any week folder.
file(GLOB_RECURSE CURRICULUM_SOURCES CONFIGURE_DEPENDS
    "${CMAKE_CURRENT_SOURCE_DIR}/week*/*.cpp"
)

# Target-naming scheme: path relative to this CMakeLists, '/'->'_', drop .cpp.
#   week1_simd/content/day_01_auto_vectorization.cpp
#     -> week1_simd_content_day_01_auto_vectorization
foreach(src ${CURRICULUM_SOURCES})
    file(RELATIVE_PATH rel "${CMAKE_CURRENT_SOURCE_DIR}" "${src}")
    string(REPLACE "/" "_" target "${rel}")
    string(REPLACE ".cpp" "" target "${target}")
    string(REPLACE "-" "_" target "${target}")
    add_executable("${target}" "${src}")
    target_compile_threads("${target}")
endforeach()
