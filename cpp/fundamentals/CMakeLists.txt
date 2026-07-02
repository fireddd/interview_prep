# C++ language-fundamentals curriculum build (week-first layout)
#
# Lessons live under week folders, each with content/, exercises/, and
# capstone/ subdirectories holding standalone .cpp programs (one main() each):
#
#   week1_object_model/content/*.cpp
#   week2_raii_smart_pointers/exercises/*.cpp
#   week8_error_handling/capstone/*.cpp   ... etc.
#
# This file discovers every .cpp under week*/ and creates one executable per
# source file. Target names are derived from each file's path relative to this
# CMakeLists (see the naming scheme below), guaranteeing uniqueness.
#
# Usage:
#   cmake -S cpp/fundamentals -B cpp/fundamentals/build && cmake --build cpp/fundamentals/build
#
# The build tolerates weeks that contain no sources yet because discovery is
# glob-based (this module is authored week by week).

cmake_minimum_required(VERSION 3.20)
project(fundamentals_cpp_curriculum LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Threads REQUIRED)

function(target_compile_threads target_name)
    target_link_libraries("${target_name}" PRIVATE Threads::Threads)
endfunction()

# Discover every .cpp under any week folder, across content/exercises/capstone.
file(GLOB_RECURSE CURRICULUM_SOURCES CONFIGURE_DEPENDS
    "${CMAKE_CURRENT_SOURCE_DIR}/week*/*.cpp"
)

# Target-naming scheme: take each source's path relative to this CMakeLists,
# strip the .cpp suffix, and replace '/' and '-' with '_'. For example:
#   week1_object_model/content/day_01_value_reference_semantics.cpp
#     -> week1_object_model_content_day_01_value_reference_semantics
foreach(src ${CURRICULUM_SOURCES})
    file(RELATIVE_PATH rel "${CMAKE_CURRENT_SOURCE_DIR}" "${src}")
    string(REPLACE "/" "_" target "${rel}")
    string(REPLACE ".cpp" "" target "${target}")
    string(REPLACE "-" "_" target "${target}")
    add_executable("${target}" "${src}")
    target_compile_threads("${target}")
endforeach()
